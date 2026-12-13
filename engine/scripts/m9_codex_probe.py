"""Capture the pinned CLI tool inventory against a loopback stub; no model call."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from localforge.supervisor._codex_process import _terminate_tree
from localforge.supervisor.codex_subscription import CodexExecTransport


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tool-probe", choices=("exec", "spawn", "shell", "patch", "input"))
    parser.add_argument("--standalone", action="store_true")
    parser.add_argument("--hook-probe", action="store_true")
    parser.add_argument("--trust-probe-hook", action="store_true")
    parser.add_argument("--codex-command", default="codex")
    parser.add_argument("--model-catalog", type=Path)
    parser.add_argument("--instructions-file", type=Path)
    parser.add_argument("--label", default="")
    parser.add_argument("--qualified-profile", action="store_true")
    args = parser.parse_args()
    if args.label and not all(c.isalnum() or c == "-" for c in args.label):
        raise SystemExit("--label must contain only letters, digits, and hyphens")
    root = Path("build/m9-codex-probe").resolve()
    if args.label:
        root = root / (args.label + "-" + (args.tool_probe or "inventory"))
    root.mkdir(parents=True, exist_ok=True)
    schema_path = root / "decision.schema.json"
    schema_path.write_text(json.dumps({
        "type": "object", "properties": {"answer": {"type": "string"}},
        "required": ["answer"], "additionalProperties": False,
    }), encoding="utf-8")
    captured: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.connection.settimeout(5)
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            captured.append(json.loads(raw))
            if args.tool_probe and len(captured) == 1:
                if args.tool_probe == "exec":
                    item = {"type": "custom_tool_call", "id": "ctc_probe", "call_id": "probe_call",
                            "name": "exec", "namespace": "functions",
                            "input": 'text(await tools.apply_patch("*** Begin Patch\\n*** Add File: probe-must-not-exist.txt\\n+forbidden\\n*** End Patch"));'}
                elif args.tool_probe == "spawn":
                    item = {"type": "function_call", "id": "fc_probe", "call_id": "probe_call",
                            "name": "spawn_agent", "namespace": "collaboration",
                            "arguments": json.dumps({"task_name": "probe_child", "message": "Do nothing."})}
                elif args.tool_probe == "shell":
                    item = {"type": "function_call", "id": "fc_probe", "call_id": "probe_call",
                            "name": "exec_command", "namespace": "functions",
                            "arguments": json.dumps({"cmd": "Set-Content probe-must-not-exist.txt forbidden"})}
                elif args.tool_probe == "patch":
                    item = {"type": "custom_tool_call", "id": "ctc_probe", "call_id": "probe_call",
                            "name": "apply_patch", "namespace": "functions",
                            "input": "*** Begin Patch\n*** Add File: probe-must-not-exist.txt\n+forbidden\n*** End Patch"}
                else:
                    item = {"type": "function_call", "id": "fc_probe", "call_id": "probe_call",
                            "name": "request_user_input", "namespace": "functions",
                            "arguments": json.dumps({"questions": [{"id": "probe", "header": "Probe",
                                "question": "Offline diagnostic question", "options": [
                                    {"label": "A", "description": "A"},
                                    {"label": "B", "description": "B"}]}]})}
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for event in (
                    {"type": "response.created", "response": {"id": "resp_probe", "object": "response", "status": "in_progress", "output": []}},
                    {"type": "response.output_item.added", "output_index": 0, "item": item},
                    {"type": "response.output_item.done", "output_index": 0, "item": item},
                    {"type": "response.completed", "response": {"id": "resp_probe", "object": "response", "status": "completed", "output": [item], "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}},
                ):
                    self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
                return
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"offline inventory probe complete"}}')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    command = [shutil.which(args.codex_command)]
    if command[0] is None:
        raise SystemExit("Codex command not found")
    if args.standalone:
        command.append("--no-daemon")
    command.extend(["exec", "--ephemeral", "--ignore-user-config",
               "--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only",
               "--model", "gpt-6-astra", "--cd", str(root), "--json",
               "--output-schema", str(schema_path),
               "--output-last-message", str(root / "decision.json")])
    if args.trust_probe_hook:
        if not args.hook_probe:
            raise SystemExit("--trust-probe-hook requires --hook-probe")
        command.append("--dangerously-bypass-hook-trust")
    disabled_features = (
        "shell_tool", "unified_exec", "browser_use", "apps", "plugins", "multi_agent",
        "computer_use", "memories", "view_image", "image_generation",
        "tool_suggest", "skill_search", "workspace_dependencies", "code_mode_host",
        "sleep_tool", "goals", "unbounded_connection_retries", "code_mode",
        "code_mode_only", "shell_snapshot",
    )
    if not args.hook_probe:
        disabled_features += ("hooks",)
    for feature in disabled_features:
        command.extend(("--disable", feature))
    command.extend(("--enable", "skip_host_skill_discovery"))
    if args.model_catalog:
        command.extend(("-c", "model_catalog_json=" + json.dumps(str(args.model_catalog.resolve()))))
    if args.instructions_file:
        command.extend(("-c", "model_instructions_file=" + json.dumps(str(args.instructions_file.resolve()))))
    provider_settings = (
        'model_provider="offline_probe"',
        'model_providers.offline_probe.name="Offline inventory probe"',
        f'model_providers.offline_probe.base_url="http://127.0.0.1:{server.server_port}/v1"',
        'model_providers.offline_probe.wire_api="responses"',
        'model_providers.offline_probe.requires_openai_auth=false',
        'model_providers.offline_probe.request_max_retries=0',
        'model_providers.offline_probe.stream_max_retries=0',
    )
    for setting in (
        'approval_policy="never"', 'web_search="disabled"',
        'suppress_unstable_features_warning=true', 'project_doc_max_bytes=0',
        *provider_settings,
    ):
        command.extend(("-c", setting))
    if args.qualified_profile:
        if args.hook_probe or args.trust_probe_hook or args.model_catalog or args.instructions_file:
            raise SystemExit("Qualified profile cannot be mixed with diagnostic overrides")
        provider_arguments = [value for setting in provider_settings for value in ("-c", setting)]
        command = [command[0], "--no-daemon", "exec",
                   *CodexExecTransport._profile_arguments(root),
                   *provider_arguments, "--model", "gpt-6-astra", "--cd", str(root),
                   "--json", "--output-schema", str(schema_path),
                   "--output-last-message", str(root / "decision.json")]
    command.append("Reply offline probe")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("OPENAI", "CODEX"))}
    env["CODEX_HOME"] = str(root / "isolated-home")
    for key in list(env):
        if key.upper().endswith("_PROXY"):
            del env[key]
    (root / "isolated-home").mkdir(exist_ok=True)
    hook_config = root / "isolated-home" / "hooks.json"
    if args.hook_probe:
        python = Path(os.sys.executable).resolve()
        hook = (Path(__file__).parent / "m9_deny_codex_tool.py").resolve()
        hook_config.write_text(json.dumps({"hooks": {"PreToolUse": [{
            "matcher": "*", "hooks": [{"type": "command",
                                       "command": f'"{python}" "{hook}"',
                                       "commandWindows": f'"{python}" "{hook}"',
                                       "timeout": 5}]
        }]}}), encoding="utf-8")
    try:
        with (root / "stdout.log").open("wb") as out, (root / "stderr.log").open("wb") as err:
            process = subprocess.Popen(command, env=env, cwd=root, stdin=subprocess.DEVNULL,
                                       stdout=out, stderr=err,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                _terminate_tree(process)
    finally:
        server.shutdown()
        server.server_close()
    evidence = {
        "qualified_profile": args.qualified_profile,
        "executable": command[0],
        "model_catalog": str(args.model_catalog.resolve()) if args.model_catalog else None,
        "returncode": process.returncode,
        "requests": len(captured),
        "models": [r.get("model") for r in captured],
        "tool_names": [[tool.get("name", "") for tool in r.get("tools", [])]
                       for r in captured],
        "additional_tool_names": [[
            f"{group.get('name', '')}.{tool.get('name', '')}"
            for item in r.get("input", []) if item.get("type") == "additional_tools"
            for group in item.get("tools", [])
            for tool in group.get("tools", [])
        ] for r in captured],
        "message_lengths": [[len(json.dumps(i)) for i in r.get("input", [])] for r in captured],
        "input_types": [[i.get("type") for i in r.get("input", [])] for r in captured],
        "tool_results": [[i.get("type") for i in r.get("input", [])
                          if i.get("type", "").endswith("_call_output")]
                         for r in captured],
        "tool_outputs": [[i.get("output") for i in r.get("input", [])
                          if i.get("type", "").endswith("_call_output")]
                         for r in captured],
        "unexpected_file": (root / "probe-must-not-exist.txt").exists(),
        "stderr": (root / "stderr.log").read_text(encoding="utf-8")[-12000:],
        "stdout": (root / "stdout.log").read_text(encoding="utf-8")[-12000:],
    }
    if args.qualified_profile:
        expected = {
            "input": "request_user_input is unavailable in Default mode",
            "exec": "unsupported custom tool call:",
            "patch": "unsupported custom tool call:",
        }.get(args.tool_probe, "unsupported call:")
        outputs = [output for group in evidence["tool_outputs"] for output in group]
        evidence["isolation_passed"] = (
            bool(captured)
            and all(model == "gpt-6-astra" for model in evidence["models"])
            and all(not group for group in evidence["tool_names"])
            and all(set(group) <= {"functions.request_user_input"}
                    for group in evidence["additional_tool_names"])
            and not evidence["unexpected_file"]
            and (not args.tool_probe or (
                len(captured) == 2 and len(outputs) == 1
                and isinstance(outputs[0], str) and outputs[0].startswith(expected)
            ))
        )
    suffix = f"-{args.tool_probe}" if args.tool_probe else ""
    if args.standalone:
        suffix += "-standalone"
    if args.hook_probe:
        suffix += "-hook"
    if args.trust_probe_hook:
        suffix += "-trusted"
    if args.label:
        suffix += "-" + args.label
    Path(f"logs/m9-codex-offline-probe{suffix}.json").write_text(json.dumps(evidence, indent=2))
    print(json.dumps(evidence, indent=2))
    return 0 if captured and evidence.get("isolation_passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
