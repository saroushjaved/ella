"""Bounded, noninteractive Git execution with a trusted plumbing directory."""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from localforge.errors import GitCommandError, RepositoryAdmissionError
from localforge.security.paths import inspect_directory, inspect_regular_file

DEFAULT_GIT_TIMEOUT_SECONDS = 60
DEFAULT_GIT_OUTPUT_LIMIT = 32 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class GitResult:
    returncode: int
    stdout: bytes
    stderr: bytes


@dataclass(frozen=True, slots=True)
class AdmittedRepository:
    root: Path
    git_dir: Path
    common_dir: Path
    object_dir: Path
    index_path: Path
    scratch_git_dir: Path
    initial_sha: str
    integration_ref: str
    integration_tip: str
    object_format: str

    @property
    def zero_oid(self) -> str:
        return "0" * (64 if self.object_format == "sha256" else 40)


class GitProcess:
    """Execute only argv-based Git commands with bounded captured output."""

    def __init__(
        self,
        state_root: Path,
        *,
        executable: str = "git",
        timeout_seconds: int = DEFAULT_GIT_TIMEOUT_SECONDS,
        output_limit: int = DEFAULT_GIT_OUTPUT_LIMIT,
    ) -> None:
        resolved = self._trusted_executable(executable, state_root)
        if resolved is None:
            raise RepositoryAdmissionError(f"Git executable was not found: {executable}")
        self.executable = str(Path(resolved).resolve())
        inspect_regular_file(Path(self.executable), require_single_link=False)
        self.state_root = state_root.resolve()
        self.state_root.mkdir(parents=True, exist_ok=True)
        runtime_parent = self.state_root / "git-runtime" / "sessions"
        runtime_parent.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = runtime_parent / uuid.uuid4().hex
        self.runtime_dir.mkdir(exist_ok=False)
        self.hooks_dir = self.runtime_dir / "hooks-disabled"
        self.template_dir = self.runtime_dir / "empty-template"
        self.template_dir.mkdir(parents=True, exist_ok=True)
        inspect_directory(self.template_dir)
        self.timeout_seconds = timeout_seconds
        self.output_limit = output_limit

    @staticmethod
    def _trusted_executable(executable: str, state_root: Path) -> str | None:
        requested = Path(executable)
        if requested.is_absolute():
            candidate = requested.resolve()
            if os.name == "nt" and candidate.suffix.casefold() != ".exe":
                return None
            return str(candidate) if candidate.is_file() else None
        current = Path.cwd().resolve()
        state = state_root.resolve()
        if os.name == "nt" and requested.suffix and requested.suffix.casefold() != ".exe":
            return None
        suffixes = [""] if requested.suffix else ([".exe"] if os.name == "nt" else [""])
        if os.name != "nt" and not requested.suffix:
            suffixes = [""]
        for raw_directory in os.environ.get("PATH", "").split(os.pathsep):
            if not raw_directory:
                continue
            try:
                directory = Path(raw_directory).resolve()
            except OSError:
                continue
            if directory == current or current in directory.parents:
                continue
            if directory == state or state in directory.parents:
                continue
            for suffix in suffixes:
                candidate = directory / (executable if not suffix else executable + suffix)
                if candidate.is_file():
                    return str(candidate.resolve())
        return None

    def _verify_runtime(self) -> None:
        inspect_directory(self.runtime_dir)
        inspect_directory(self.template_dir, trusted_root=self.runtime_dir)
        if self.hooks_dir.exists():
            raise GitCommandError("disabled hooks path unexpectedly exists")
        try:
            if next(self.template_dir.iterdir(), None) is not None:
                raise GitCommandError("trusted Git template directory is not empty")
        except OSError as exc:
            raise GitCommandError("could not verify trusted Git runtime") from exc

    @staticmethod
    def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            taskkill = (
                Path(os.environ.get("SystemRoot", r"C:\Windows"))
                / "System32"
                / "taskkill.exe"
            )
            if taskkill.is_file():
                try:
                    subprocess.run(
                        [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                        check=False,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass

    def _environment(self, overrides: Mapping[str, str] | None) -> dict[str, str]:
        environment = {
            key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")
        }
        environment.update(
            {
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_ATTR_NOSYSTEM": "1",
                "GIT_NO_REPLACE_OBJECTS": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_OPTIONAL_LOCKS": "0",
                "GCM_INTERACTIVE": "Never",
                "GIT_PAGER": "cat",
                "LC_ALL": "C",
            }
        )
        if overrides:
            environment.update(overrides)
        return environment

    def run(
        self,
        arguments: Sequence[str],
        *,
        cwd: Path | None = None,
        git_dir: Path | None = None,
        work_tree: Path | None = None,
        object_dir: Path | None = None,
        index_file: Path | None = None,
        input_bytes: bytes | None = None,
        check: bool = True,
        environment: Mapping[str, str] | None = None,
    ) -> GitResult:
        self._verify_runtime()
        command = [
            self.executable,
            "--no-pager",
            "--no-replace-objects",
            "-c",
            f"core.hooksPath={self.hooks_dir}",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.autocrlf=false",
            "-c",
            "core.safecrlf=false",
            "-c",
            "core.protectNTFS=true",
            "-c",
            "core.longpaths=true",
            "-c",
            "core.protectHFS=true",
            "-c",
            "commit.gpgSign=false",
            "-c",
            "tag.gpgSign=false",
            "-c",
            "advice.detachedHead=false",
        ]
        if git_dir is not None:
            command.append(f"--git-dir={git_dir}")
        if work_tree is not None:
            command.append(f"--work-tree={work_tree}")
        command.extend(arguments)
        allowed_identity = {
            "GIT_AUTHOR_NAME",
            "GIT_AUTHOR_EMAIL",
            "GIT_COMMITTER_NAME",
            "GIT_COMMITTER_EMAIL",
            "GIT_AUTHOR_DATE",
            "GIT_COMMITTER_DATE",
        }
        env_overrides = dict(environment or {})
        forbidden = set(env_overrides) - allowed_identity
        if forbidden:
            raise GitCommandError(
                f"Git environment override is not allowed: {min(forbidden)}"
            )
        if object_dir is not None:
            env_overrides["GIT_OBJECT_DIRECTORY"] = str(object_dir)
        if index_file is not None:
            env_overrides["GIT_INDEX_FILE"] = str(index_file)

        started = time.monotonic()
        try:
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=self._environment(env_overrides),
                stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                start_new_session=os.name != "nt",
            )
        except OSError as exc:
            raise GitCommandError(f"could not start Git command {arguments[0]!r}: {exc}") from exc

        stdout = bytearray()
        stderr = bytearray()
        truncated = threading.Event()
        output_lock = threading.Lock()
        writer_error: list[OSError] = []

        def drain(stream: object, destination: bytearray) -> None:
            assert hasattr(stream, "read")
            try:
                while chunk := stream.read(64 * 1024):  # type: ignore[attr-defined]
                    with output_lock:
                        remaining = self.output_limit - len(stdout) - len(stderr)
                        if remaining > 0:
                            destination.extend(chunk[:remaining])
                        if len(chunk) > max(remaining, 0):
                            truncated.set()
            finally:
                stream.close()  # type: ignore[attr-defined]

        def write_input() -> None:
            assert process.stdin is not None
            try:
                process.stdin.write(input_bytes or b"")
            except BrokenPipeError:
                pass
            except OSError as exc:
                writer_error.append(exc)
            finally:
                try:
                    process.stdin.close()
                except OSError:
                    pass

        assert process.stdout is not None and process.stderr is not None
        readers = (
            threading.Thread(target=drain, args=(process.stdout, stdout), daemon=True),
            threading.Thread(target=drain, args=(process.stderr, stderr), daemon=True),
        )
        for reader in readers:
            reader.start()
        writer = None
        if process.stdin is not None:
            writer = threading.Thread(target=write_input, daemon=True)
            writer.start()
        try:
            remaining_time = max(0.001, self.timeout_seconds - (time.monotonic() - started))
            returncode = process.wait(timeout=remaining_time)
        except subprocess.TimeoutExpired as exc:
            self._terminate_process_tree(process)
            for thread in (*readers, *((writer,) if writer is not None else ())):
                thread.join(timeout=5)
            raise GitCommandError(
                f"Git command {arguments[0]!r} exceeded {self.timeout_seconds} seconds"
            ) from exc
        except BaseException:
            self._terminate_process_tree(process)
            raise
        for thread in (*readers, *((writer,) if writer is not None else ())):
            thread.join(timeout=5)
            if thread.is_alive():
                self._terminate_process_tree(process)
                raise GitCommandError("Git subprocess I/O did not terminate cleanly")
        if writer_error:
            raise GitCommandError(f"could not write Git subprocess input: {writer_error[0]}")
        result = GitResult(returncode, bytes(stdout), bytes(stderr))
        if truncated.is_set():
            raise GitCommandError(
                f"Git command {arguments[0]!r} exceeded the {self.output_limit}-byte output limit"
            )
        if check and returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace").strip()[-4096:]
            raise GitCommandError(
                f"Git command {arguments[0]!r} failed with exit {returncode}: {detail}"
            )
        return result


def runtime_name(repository_root: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(repository_root.resolve())).encode()).hexdigest()[:24]
