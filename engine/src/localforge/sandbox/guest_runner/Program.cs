using System.Diagnostics;
using System.IO.Pipes;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;

namespace LocalForge.GuestRunner;

internal static class Program
{
    private const string Input = @"C:\LocalForgeInput";
    private const string Output = @"C:\LocalForgeOutput";
    private const string Work = @"C:\LocalForgeWork";
    private const string Seal = @"C:\LocalForgeSeal";
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower
    };

    private static int Main(string[] args)
    {
        try
        {
            if (string.Equals(Path.GetFileName(Environment.ProcessPath), "exporter.exe", StringComparison.OrdinalIgnoreCase))
            {
                Require(args.Length == 0, "exporter takes no arguments");
                ExportResult();
                return 0;
            }
            if (args.Length > 0)
            {
                Require(args.Length is 2 or 3 && args[0] == "--canonical-sha256",
                    "unknown diagnostic command");
                using JsonDocument diagnostic = ReadJson(args[1], 16 * 1024 * 1024);
                Console.WriteLine(args.Length == 3
                    ? HashCanonical(diagnostic.RootElement, args[2])
                    : HashCanonical(diagnostic.RootElement));
                return 0;
            }
            Run();
            return 0;
        }
        catch (Exception error)
        {
            // Do not write an unbound result on failure. The host fails closed
            // when its single expected mailbox file is absent.
            Console.Error.WriteLine($"LocalForge guest runner failed: {error.GetType().Name}: {error.Message}");
            return 1;
        }
    }

    private static void Run()
    {
        using JsonDocument requestDocument = ReadJson(Path.Combine(Input, "request.json"), 16 * 1024 * 1024);
        using JsonDocument policyDocument = ReadJson(Path.Combine(Input, "policy.json"), 4 * 1024 * 1024);
        JsonElement request = requestDocument.RootElement;
        JsonElement policy = policyDocument.RootElement;
        Require(request.GetProperty("schema_version").GetInt32() == 1, "unsupported request schema");
        Require(policy.GetProperty("schema_version").GetInt32() == 1, "unsupported policy schema");
        Require(HashCanonical(request, "request_hash") == Value(request, "request_hash"), "request hash mismatch");
        Require(HashFile(Path.Combine(Input, "runner.exe")) == Value(request, "runner_sha256"), "runner hash mismatch");
        Require(Path.GetFullPath(Environment.ProcessPath ?? "") == Path.GetFullPath(Path.Combine(Input, "runner.exe")),
            "runner launched from an unexpected path");
        ValidatePolicy(policy, request);
        ValidateInventory(Path.Combine(Input, "source"), request.GetProperty("source_entries"),
            Value(request, "source_hash"));
        ValidateInventory(Path.Combine(Input, "runtime"), request.GetProperty("environment_entries"),
            Value(request, "environment_hash"));
        DateTimeOffset created = DateTimeOffset.Parse(Value(request, "created_at"));
        DateTimeOffset expires = DateTimeOffset.Parse(Value(request, "expires_at"));
        Require(created <= DateTimeOffset.UtcNow && DateTimeOffset.UtcNow < expires, "request is outside its lifetime");
        string runId = Value(request, "run_id");
        Require(Guid.TryParse(runId, out _), "invalid run ID");
        Require(!Directory.Exists(Seal), "sealed result root already exists");
        Directory.CreateDirectory(Seal);
        TrustedTool("icacls.exe", Seal, "/inheritance:r");
        TrustedTool("icacls.exe", Seal, "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F");
        string sealedRun = Path.Combine(Seal, runId);
        Directory.CreateDirectory(sealedRun);
        string privateRoot = Path.Combine(Work, runId);
        Require(!Directory.Exists(privateRoot), "private work directory already exists");
        Directory.CreateDirectory(privateRoot);
        string sourceRoot = Path.Combine(privateRoot, "source");
        string tempRoot = Path.Combine(privateRoot, "temp");
        Directory.CreateDirectory(tempRoot);
        CopyInventory(Path.Combine(Input, "source"), sourceRoot, request.GetProperty("source_entries"));
        ValidateInventory(sourceRoot, request.GetProperty("source_entries"), Value(request, "source_hash"),
            rejectExtra: false);

        string user = "lf_" + Guid.NewGuid().ToString("N")[..16];
        string password = Convert.ToHexString(RandomNumberGenerator.GetBytes(24)) + "aA1!";
        bool userCreated = false;
        try
        {
            TrustedTool("net.exe", "user", user, password, "/add", "/y");
            userCreated = true;
            TrustedTool("icacls.exe", privateRoot, "/grant", $"{user}:(OI)(CI)M", "/T");
            IntPtr token = Native.LogonStandardUser(user, password);
            try
            {
                DateTimeOffset started = DateTimeOffset.UtcNow;
                var commands = new List<object>();
                foreach (JsonElement check in request.GetProperty("checks").EnumerateArray())
                {
                    int remaining = checked((int)Math.Floor((expires - DateTimeOffset.UtcNow).TotalSeconds));
                    Require(remaining > 0, "request expired before all checks completed");
                    commands.Add(RunCheck(token, check, request.GetProperty("limits"), sourceRoot,
                        tempRoot, Math.Min(remaining, check.GetProperty("timeout_seconds").GetInt32())));
                }
                // Job handles have closed by this point. Recheck original bytes
                // before the protected mailbox is written.
                ValidateInventory(sourceRoot, request.GetProperty("source_entries"),
                    Value(request, "source_hash"), rejectExtra: false);
                DateTimeOffset finished = DateTimeOffset.UtcNow;
                Require(finished <= expires, "verification completed after request expiry");
                var result = new Dictionary<string, object?>
                {
                    ["schema_version"] = 1,
                    ["run_id"] = runId,
                    ["operation_id"] = Value(request, "operation_id"),
                    ["session_id"] = Value(request, "session_id"),
                    ["attempt_id"] = Value(request, "attempt_id"),
                    ["nonce"] = Value(request, "nonce"),
                    ["request_hash"] = Value(request, "request_hash"),
                    ["source_hash"] = Value(request, "source_hash"),
                    ["policy_hash"] = Value(request, "policy_hash"),
                    ["environment_hash"] = Value(request, "environment_hash"),
                    ["started_at"] = started.ToString("yyyy-MM-ddTHH:mm:ss.ffffffZ"),
                    ["finished_at"] = finished.ToString("yyyy-MM-ddTHH:mm:ss.ffffffZ"),
                    ["commands"] = commands,
                    ["source_unchanged"] = true,
                    ["process_tree_stopped"] = true,
                    ["error_class"] = null
                };
                JsonElement resultElement = JsonSerializer.SerializeToElement(result, JsonOptions);
                result["result_hash"] = HashCanonical(resultElement);
                byte[] bytes = CanonicalBytes(JsonSerializer.SerializeToElement(result, JsonOptions));
                Require(bytes.Length <= request.GetProperty("limits").GetProperty("max_result_bytes").GetInt32(),
                    "result exceeds mailbox cap");
                string path = Path.Combine(sealedRun, "result.json");
                using var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
                stream.Write(bytes);
                stream.Flush(true);
            }
            finally
            {
                Native.Close(token);
            }
        }
        finally
        {
            if (userCreated)
            {
                try { TrustedTool("net.exe", "user", user, "/delete"); }
                catch { /* Sandbox is disposable; host stops it after exec. */ }
            }
        }
    }

    private static void ExportResult()
    {
        using JsonDocument requestDocument = ReadJson(Path.Combine(Input, "request.json"), 16 * 1024 * 1024);
        JsonElement request = requestDocument.RootElement;
        Require(HashCanonical(request, "request_hash") == Value(request, "request_hash"), "request hash mismatch");
        Require(HashFile(Path.Combine(Input, "exporter.exe")) == Value(request, "runner_sha256"),
            "exporter hash mismatch");
        Require(Path.GetFullPath(Environment.ProcessPath ?? "") == Path.GetFullPath(Path.Combine(Input, "exporter.exe")),
            "exporter launched from an unexpected path");
        string runId = Value(request, "run_id");
        Require(Guid.TryParse(runId, out _), "invalid run ID");
        string source = Path.Combine(Seal, runId, "result.json");
        using JsonDocument resultDocument = ReadJson(source,
            request.GetProperty("limits").GetProperty("max_result_bytes").GetInt32());
        JsonElement result = resultDocument.RootElement;
        Require(HashCanonical(result, "result_hash") == Value(result, "result_hash"), "sealed result hash mismatch");
        foreach (string field in new[] { "run_id", "operation_id", "session_id", "attempt_id", "nonce",
            "request_hash", "source_hash", "policy_hash", "environment_hash" })
            Require(Value(result, field) == Value(request, field), $"sealed result {field} mismatch");
        Require(Directory.Exists(Output) && !Directory.EnumerateFileSystemEntries(Output).Any(),
            "export mailbox is absent or not empty");
        byte[] bytes = File.ReadAllBytes(source);
        using var stream = new FileStream(Path.Combine(Output, "result.json"),
            FileMode.CreateNew, FileAccess.Write, FileShare.None);
        stream.Write(bytes);
        stream.Flush(true);
    }

    private static object RunCheck(IntPtr token, JsonElement check, JsonElement limits,
        string sourceRoot, string tempRoot, int timeoutSeconds)
    {
        string commandId = Value(check, "command_id");
        string executableName = Value(check, "executable");
        Require(executableName is "python" or "ruff", "unrecognized executable");
        string executable = Path.Combine(Input, "runtime", executableName,
            executableName == "python" ? "python.exe" : "ruff.exe");
        Require(File.Exists(executable), "pinned executable missing");
        string working = Value(check, "working_directory");
        string directory = working == "." ? sourceRoot : SafeChild(sourceRoot, working);
        Require(Directory.Exists(directory), "check working directory missing");
        var argv = check.GetProperty("argv").EnumerateArray().Select(item => item.GetString()
            ?? throw new InvalidDataException("null command argument")).ToArray();
        string commandLine = string.Join(" ", new[] { Quote(executable) }.Concat(argv.Select(Quote)));
        var environment = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["SystemRoot"] = Environment.GetFolderPath(Environment.SpecialFolder.Windows),
            ["WINDIR"] = Environment.GetFolderPath(Environment.SpecialFolder.Windows),
            ["TEMP"] = tempRoot,
            ["TMP"] = tempRoot,
            ["PATH"] = Environment.SystemDirectory + ";" +
                Environment.GetFolderPath(Environment.SpecialFolder.Windows)
        };
        var allowed = check.GetProperty("environment_allowlist").EnumerateArray()
            .Select(item => item.GetString()).ToHashSet(StringComparer.Ordinal);
        if (allowed.Contains("PYTHONHASHSEED")) environment["PYTHONHASHSEED"] = "0";
        if (allowed.Contains("PYTHONUTF8")) environment["PYTHONUTF8"] = "1";
        int stdoutCap = check.GetProperty("max_stdout_bytes").GetInt32();
        int stderrCap = check.GetProperty("max_stderr_bytes").GetInt32();
        using var stdin = new AnonymousPipeServerStream(PipeDirection.Out, HandleInheritability.Inheritable);
        using var stdout = new AnonymousPipeServerStream(PipeDirection.In, HandleInheritability.Inheritable);
        using var stderr = new AnonymousPipeServerStream(PipeDirection.In, HandleInheritability.Inheritable);
        var stdoutTask = Capture(stdout, stdoutCap);
        var stderrTask = Capture(stderr, stderrCap);
        var watch = Stopwatch.StartNew();
        (uint ExitCode, bool TimedOut) execution;
        try
        {
            execution = Native.RunInJob(token, executable, commandLine, directory,
                new IntPtr(long.Parse(stdin.GetClientHandleAsString())),
                new IntPtr(long.Parse(stdout.GetClientHandleAsString())),
                new IntPtr(long.Parse(stderr.GetClientHandleAsString())),
                timeoutSeconds, limits.GetProperty("memory_mb").GetInt32(),
                limits.GetProperty("max_processes").GetInt32(),
                limits.GetProperty("cpu_rate_percent").GetInt32(), environment);
        }
        finally
        {
            stdin.DisposeLocalCopyOfClientHandle();
            stdout.DisposeLocalCopyOfClientHandle();
            stderr.DisposeLocalCopyOfClientHandle();
        }
        byte[] outBytes = stdoutTask.GetAwaiter().GetResult();
        byte[] errBytes = stderrTask.GetAwaiter().GetResult();
        watch.Stop();
        bool outTruncated = stdoutTask.Result.Length > stdoutCap;
        bool errTruncated = stderrTask.Result.Length > stderrCap;
        // Capture returns one sentinel byte above the requested cap.
        outBytes = outBytes[..Math.Min(outBytes.Length, stdoutCap)];
        errBytes = errBytes[..Math.Min(errBytes.Length, stderrCap)];
        string status = execution.TimedOut ? "timeout" : execution.ExitCode == 0 ? "pass" : "fail";
        return new Dictionary<string, object?>
        {
            ["schema_version"] = 1,
            ["command_id"] = commandId,
            ["status"] = status,
            ["exit_code"] = execution.TimedOut ? null : unchecked((int)execution.ExitCode),
            ["duration_ms"] = watch.ElapsedMilliseconds,
            ["stdout_base64"] = Convert.ToBase64String(outBytes),
            ["stderr_base64"] = Convert.ToBase64String(errBytes),
            ["stdout_sha256"] = Sha(outBytes),
            ["stderr_sha256"] = Sha(errBytes),
            ["stdout_truncated"] = outTruncated,
            ["stderr_truncated"] = errTruncated
        };
    }

    private static async Task<byte[]> Capture(Stream stream, int cap)
    {
        using var data = new MemoryStream();
        byte[] buffer = new byte[8192];
        int read;
        while ((read = await stream.ReadAsync(buffer)) > 0)
        {
            int keep = Math.Min(read, Math.Max(0, cap + 1 - checked((int)data.Length)));
            if (keep > 0) data.Write(buffer, 0, keep);
        }
        return data.ToArray();
    }

    private static void ValidatePolicy(JsonElement policy, JsonElement request)
    {
        Require(Value(policy, "profile") == "python" && Value(policy, "policy_version") == "v1",
            "unsupported protected profile");
        string manifest = HashCanonical(policy, "manifest_hash", "policy_hash");
        Require(manifest == Value(policy, "manifest_hash"), "profile manifest hash mismatch");
        var domain = new Dictionary<string, string>
        {
            ["domain"] = "localforge-python-check-policy-v1",
            ["manifest_hash"] = manifest
        };
        string policyHash = Sha(CanonicalBytes(JsonSerializer.SerializeToElement(domain)));
        Require(policyHash == Value(policy, "policy_hash") && policyHash == Value(request, "policy_hash"),
            "protected policy hash mismatch");
        var approved = policy.GetProperty("checks").EnumerateArray().ToDictionary(
            item => Value(item, "command_id"), item => HashCanonical(item));
        foreach (JsonElement requested in request.GetProperty("checks").EnumerateArray())
        {
            Require(approved.TryGetValue(Value(requested, "command_id"), out string? expected) &&
                expected == HashCanonical(requested), "check differs from protected profile");
            Require(!requested.GetProperty("network_enabled").GetBoolean(), "networked check forbidden");
        }
    }

    private static void ValidateInventory(string root, JsonElement entries, string expectedHash,
        bool rejectExtra = true)
    {
        Require(Directory.Exists(root), "inventory root missing");
        var documents = new List<object>();
        var expected = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement entry in entries.EnumerateArray())
        {
            string relative = Value(entry, "path");
            string path = SafeChild(root, relative);
            Require(expected.Add(Path.GetFullPath(path)), "duplicate inventory path");
            Require(File.Exists(path) && (File.GetAttributes(path) & FileAttributes.ReparsePoint) == 0,
                "inventory contains missing or reparse file");
            long length = entry.GetProperty("byte_length").GetInt64();
            Require(new FileInfo(path).Length == length, "inventory byte length mismatch");
            Require(HashFile(path) == Value(entry, "sha256"), "inventory file hash mismatch");
            documents.Add(new Dictionary<string, object>
            {
                ["path"] = relative,
                ["sha256"] = Value(entry, "sha256"),
                ["byte_length"] = length,
                ["mode"] = Value(entry, "mode")
            });
        }
        string inventoryHash = Sha(CanonicalBytes(JsonSerializer.SerializeToElement(documents)));
        Require(inventoryHash == expectedHash, "inventory hash mismatch");
        if (rejectExtra)
        {
            foreach (string file in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
                Require(expected.Contains(Path.GetFullPath(file)), "inventory contains extra file");
        }
    }

    private static void CopyInventory(string sourceRoot, string targetRoot, JsonElement entries)
    {
        Directory.CreateDirectory(targetRoot);
        foreach (JsonElement entry in entries.EnumerateArray())
        {
            string relative = Value(entry, "path");
            string target = SafeChild(targetRoot, relative);
            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
            File.Copy(SafeChild(sourceRoot, relative), target, overwrite: false);
        }
    }

    private static string SafeChild(string root, string relative)
    {
        Require(!string.IsNullOrWhiteSpace(relative) && !Path.IsPathRooted(relative), "absolute child path");
        string[] components = relative.Split('/');
        foreach (string component in components)
        {
            Require(component.Length > 0 && component is not "." and not ".." &&
                !component.Contains(':') && !component.Contains('\\') &&
                component.TrimEnd('.', ' ') == component,
                "unsafe inventory component");
        }
        string path = Path.GetFullPath(Path.Combine(new[] { root }.Concat(components).ToArray()));
        Require(path.StartsWith(Path.GetFullPath(root) + Path.DirectorySeparatorChar,
            StringComparison.OrdinalIgnoreCase), "child path escaped its root");
        return path;
    }

    private static JsonDocument ReadJson(string path, int cap)
    {
        Require(new FileInfo(path).Length <= cap, "input JSON exceeds cap");
        JsonDocument document = JsonDocument.Parse(File.ReadAllBytes(path));
        RejectDuplicateProperties(document.RootElement);
        return document;
    }

    private static void RejectDuplicateProperties(JsonElement element)
    {
        if (element.ValueKind == JsonValueKind.Object)
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (JsonProperty property in element.EnumerateObject())
            {
                Require(seen.Add(property.Name), "duplicate input JSON property");
                RejectDuplicateProperties(property.Value);
            }
        }
        else if (element.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in element.EnumerateArray()) RejectDuplicateProperties(child);
        }
    }

    private static string Value(JsonElement element, string property) =>
        element.GetProperty(property).GetString() ?? throw new InvalidDataException($"null {property}");

    private static string HashFile(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).ToLowerInvariant();
    private static string Sha(byte[] data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();
    private static string HashCanonical(JsonElement element, params string[] excluded) =>
        Sha(CanonicalBytes(element, excluded));

    private static byte[] CanonicalBytes(JsonElement element, params string[] excluded)
    {
        using var stream = new MemoryStream();
        using (var writer = new Utf8JsonWriter(stream, new JsonWriterOptions
            { Indented = false, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }))
            WriteCanonical(writer, element, excluded.Length == 0 ? null : excluded.ToHashSet(StringComparer.Ordinal));
        return stream.ToArray();
    }

    private static void WriteCanonical(Utf8JsonWriter writer, JsonElement value, HashSet<string>? excluded = null)
    {
        switch (value.ValueKind)
        {
            case JsonValueKind.Object:
                writer.WriteStartObject();
                foreach (JsonProperty item in value.EnumerateObject().OrderBy(item => item.Name, StringComparer.Ordinal))
                {
                    if (excluded?.Contains(item.Name) == true) continue;
                    writer.WritePropertyName(item.Name);
                    WriteCanonical(writer, item.Value);
                }
                writer.WriteEndObject();
                break;
            case JsonValueKind.Array:
                writer.WriteStartArray();
                foreach (JsonElement item in value.EnumerateArray()) WriteCanonical(writer, item);
                writer.WriteEndArray();
                break;
            default:
                value.WriteTo(writer);
                break;
        }
    }

    private static string Quote(string value)
    {
        // Windows CommandLineToArgvW quoting; no command shell is involved.
        var output = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in value)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') output.Append('\\', slashes * 2 + 1);
            else output.Append('\\', slashes);
            slashes = 0;
            output.Append(c);
        }
        output.Append('\\', slashes * 2).Append('"');
        return output.ToString();
    }

    private static void TrustedTool(string tool, params string[] arguments)
    {
        var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, tool))
        {
            UseShellExecute = false,
            CreateNoWindow = true
        };
        foreach (string argument in arguments) start.ArgumentList.Add(argument);
        using var process = Process.Start(start) ?? throw new InvalidOperationException($"cannot start {tool}");
        if (!process.WaitForExit(30_000))
        {
            process.Kill(entireProcessTree: true);
            throw new TimeoutException($"{tool} timed out");
        }
        Require(process.ExitCode == 0, $"{tool} failed with exit {process.ExitCode}");
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
