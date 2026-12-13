"""Bounded deterministic repository reference search."""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import Protocol

from localforge.errors import ContextSourceError
from localforge.security import FileIdentity, inspect_regular_file, validate_relative_path


class ReferenceSearch(Protocol):
    def search(self, root: Path, terms: tuple[str, ...]) -> tuple[str, ...]: ...


def _inside(path: Path, root: Path) -> bool:
    try:
        common = os.path.commonpath((os.fspath(path), os.fspath(root)))
    except ValueError:
        return False
    return os.path.normcase(common) == os.path.normcase(os.fspath(root))


def _resolve_rg(executable: str | Path | None) -> Path:
    requested = Path(executable or "rg")
    candidates: list[Path] = []
    if requested.is_absolute():
        candidates.append(requested)
    elif requested.parent != Path("."):
        raise ContextSourceError("trusted ripgrep path must be absolute or a bare name")
    else:
        current = Path.cwd().resolve()
        names = (
            (requested.name,)
            if requested.suffix
            else ((requested.name + ".exe",) if os.name == "nt" else (requested.name,))
        )
        for raw_directory in os.environ.get("PATH", "").split(os.pathsep):
            if not raw_directory:
                continue
            try:
                directory = Path(raw_directory).resolve()
            except OSError:
                continue
            # CWD and its descendants can be controlled by the target project.
            if directory == current or current in directory.parents:
                continue
            candidates.extend(directory / name for name in names)
    path = next((candidate.resolve() for candidate in candidates if candidate.is_file()), None)
    if path is None:
        raise ContextSourceError("trusted ripgrep executable is unavailable")
    if os.name == "nt" and path.suffix.casefold() != ".exe":
        raise ContextSourceError("trusted ripgrep executable must be a native .exe")
    try:
        inspect_regular_file(path, require_single_link=False)
    except Exception as exc:
        raise ContextSourceError(f"trusted ripgrep executable is unsafe: {exc}") from exc
    return path


class RipgrepReferenceSearch:
    """Run one fixed-argument, no-shell literal reference search."""

    def __init__(
        self,
        executable: str | Path | None = None,
        *,
        timeout_seconds: float = 5.0,
        output_limit_bytes: int = 1024 * 1024,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("ripgrep timeout must be positive")
        if output_limit_bytes < 1:
            raise ValueError("ripgrep output limit must be positive")
        self.executable = _resolve_rg(executable)
        self.executable_identity: FileIdentity = inspect_regular_file(
            self.executable, require_single_link=False
        )
        self.timeout_seconds = timeout_seconds
        self.output_limit_bytes = output_limit_bytes

    def search(self, root: Path, terms: tuple[str, ...]) -> tuple[str, ...]:
        absolute_root = Path(os.path.abspath(os.fspath(root)))
        if _inside(self.executable, absolute_root):
            raise ContextSourceError("ripgrep executable cannot come from the untrusted snapshot")
        normalized_terms = tuple(sorted(set(terms), key=lambda value: value.encode("utf-8")))
        if not normalized_terms:
            return ()
        if any(not term or "\x00" in term for term in normalized_terms):
            raise ContextSourceError("ripgrep search terms must be nonempty NUL-free text")
        argv = [
            os.fspath(self.executable),
            "--no-config",
            "--hidden",
            "--no-ignore",
            "--text",
            "--fixed-strings",
            "--files-with-matches",
            "--max-count",
            "1",
            "--path-separator",
            "/",
        ]
        for term in normalized_terms:
            argv.extend(("-e", term))
        # CreateProcess rejects a long working directory even when the verified
        # snapshot and ripgrep support long file paths. Search that exact root
        # from its short drive root instead; never broaden the search target.
        long_windows_root = os.name == "nt" and len(os.fspath(absolute_root)) >= 248
        target = os.fspath(absolute_root) if long_windows_root else "."
        argv.extend(("--", target))
        stdout, stderr, return_code = self._run(
            argv, Path(absolute_root.anchor) if long_windows_root else absolute_root)
        if return_code not in {0, 1}:
            detail = stderr.decode("utf-8", errors="replace").strip()
            raise ContextSourceError(
                f"bounded ripgrep reference search failed with exit {return_code}: {detail[:512]}"
            )
        if return_code == 1:
            return ()
        paths: set[str] = set()
        try:
            rendered = stdout.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ContextSourceError("ripgrep emitted non-UTF-8 path output") from exc
        for line in rendered.splitlines():
            value = line.removeprefix("./").removeprefix(".\\").replace("\\", "/")
            if long_windows_root:
                prefix = absolute_root.as_posix().rstrip("/") + "/"
                if not value.casefold().startswith(prefix.casefold()):
                    raise ContextSourceError("ripgrep emitted a path outside the verified snapshot")
                value = value[len(prefix):]
            paths.add(validate_relative_path(value))
        return tuple(sorted(paths, key=lambda value: value.encode("utf-8")))

    def _run(self, argv: list[str], cwd: Path) -> tuple[bytes, bytes, int]:
        if (
            inspect_regular_file(self.executable, require_single_link=False)
            != self.executable_identity
        ):
            raise ContextSourceError("trusted ripgrep executable changed before launch")
        environment = {
            key: os.environ[key]
            for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")
            if key in os.environ
        }
        environment["NO_COLOR"] = "1"
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=creation_flags,
            )
            if (
                inspect_regular_file(self.executable, require_single_link=False)
                != self.executable_identity
            ):
                process.kill()
                process.wait()
                raise ContextSourceError("trusted ripgrep executable changed during launch")
        except OSError as exc:
            raise ContextSourceError(f"could not start trusted ripgrep: {exc}") from exc
        assert process.stdout is not None
        assert process.stderr is not None
        buffers = {"stdout": bytearray(), "stderr": bytearray()}
        lock = threading.Lock()
        overflow = threading.Event()

        def read_stream(name: str, stream: object) -> None:
            reader = stream
            while True:
                chunk = reader.read(64 * 1024)  # type: ignore[attr-defined]
                if not chunk:
                    return
                with lock:
                    total = len(buffers["stdout"]) + len(buffers["stderr"])
                    remaining = self.output_limit_bytes - total
                    if remaining > 0:
                        buffers[name].extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        overflow.set()
                        process.kill()
                        return

        threads = [
            threading.Thread(target=read_stream, args=("stdout", process.stdout), daemon=True),
            threading.Thread(target=read_stream, args=("stderr", process.stderr), daemon=True),
        ]
        for thread in threads:
            thread.start()
        try:
            return_code = process.wait(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.wait()
            raise ContextSourceError("bounded ripgrep reference search timed out") from exc
        finally:
            for thread in threads:
                thread.join(timeout=1.0)
            readers_alive = any(thread.is_alive() for thread in threads)
            if readers_alive:
                process.kill()
                process.wait()
            process.stdout.close()
            process.stderr.close()
            if readers_alive:
                raise ContextSourceError("ripgrep output reader did not terminate")
        if overflow.is_set():
            raise ContextSourceError("ripgrep reference output exceeded its byte limit")
        return bytes(buffers["stdout"]), bytes(buffers["stderr"]), return_code
