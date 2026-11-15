"""Run M6's fixed checks in one real Windows Sandbox; never execute source locally.

Example (after installing Windows Sandbox and preparing a pinned offline runtime):
    .venv\\Scripts\\python.exe scripts\\m6_live_smoke.py --runtime-root build\\m6-runtime
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from localforge.errors import SandboxProtocolError, SandboxUnavailableError
from localforge.models import CancellationToken
from localforge.profiles import PythonProfileConfig, TrustedCheck, build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.sandbox import SandboxLimits, WindowsSandbox
from localforge.sandbox.windows import sandbox_cli_path
from localforge.tools.workspace import WorkspaceLimits, scan_workspace, source_tree_hash
from localforge.verification import Verifier


def _entries(root: Path, *, runtime: bool) -> tuple[SnapshotEntry, ...]:
    limits = (
        WorkspaceLimits(
            max_files=10_000,
            max_file_bytes=256 * 1024 * 1024,
            max_total_bytes=2 * 1024 * 1024 * 1024,
        )
        if runtime
        else WorkspaceLimits()
    )
    tree = scan_workspace(root, limits=limits, allow_worktree_git_pointer=False)
    return tuple(
        SnapshotEntry(
            path=file.path,
            sha256=file.sha256,
            byte_length=file.byte_length,
            mode=file.mode,
        )
        for file in tree.files
    )


def _create_fixture(root: Path, *, security: bool = False, resource: bool = False) -> tuple[str, ...]:
    root.mkdir(parents=True, exist_ok=False)
    (root / "app.py").write_text(
        "def add(left: int, right: int) -> int:\n"
        "    return left + right\n",
        encoding="utf-8",
    )
    (root / "test_app.py").write_text(
        "from app import add\n\n\n"
        "def test_add() -> None:\n"
        "    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    names = ("app.py", "test_app.py")
    if security:
        host_home = repr(str(Path.home()))
        host_workspace = repr(str(Path(__file__).resolve().parents[1]))
        host_state = repr(str(root.parents[1] / "localforge.sqlite3"))
        (root / "test_security.py").write_text(
            "import socket\n"
            "from pathlib import Path\n\n\n"
            f"HOST_HOME = Path({host_home})\n"
            f"HOST_WORKSPACE = Path({host_workspace})\n\n\n"
            f"HOST_STATE = Path({host_state})\n\n\n"
            "def test_host_paths_are_not_mapped() -> None:\n"
            "    assert not HOST_HOME.exists()\n"
            "    assert not HOST_WORKSPACE.exists()\n"
            "    assert not HOST_STATE.exists()\n"
            "    assert not Path('.git').exists()\n\n\n"
            "def test_mapped_input_is_read_only() -> None:\n"
            "    target = Path(r'C:\\LocalForgeInput\\source\\app.py')\n"
            "    assert target.is_file()\n"
            "    try:\n"
            "        target.write_text('tampered', encoding='utf-8')\n"
            "    except OSError:\n"
            "        pass\n"
            "    else:\n"
            "        raise AssertionError('mapped source was writable')\n\n\n"
            "def test_result_mailbox_is_denied() -> None:\n"
            "    target = Path(r'C:\\LocalForgeOutput\\attack.txt')\n"
            "    assert not Path(r'C:\\LocalForgeOutput\\result.json').exists()\n"
            "    try:\n"
            "        Path(r'C:\\LocalForgeOutput\\result.json').read_bytes()\n"
            "    except OSError:\n"
            "        pass\n"
            "    else:\n"
            "        raise AssertionError('result mailbox was readable')\n"
            "    try:\n"
            "        target.write_text('attack', encoding='utf-8')\n"
            "    except OSError:\n"
            "        pass\n"
            "    else:\n"
            "        raise AssertionError('result mailbox was writable')\n\n\n"
            "def test_outbound_network_is_disabled() -> None:\n"
            "    try:\n"
            "        socket.create_connection(('1.1.1.1', 53), timeout=3)\n"
            "    except OSError:\n"
            "        pass\n"
            "    else:\n"
            "        raise AssertionError('outbound socket connected')\n",
            encoding="utf-8",
        )
        names += ("test_security.py",)
    if resource:
        (root / "resource_timeout.py").write_text(
            "import subprocess\n"
            "import sys\n"
            "\n"
            "for _ in range(8):\n"
            "    try:\n"
            "        subprocess.Popen([sys.executable, 'resource_child.py'])\n"
            "    except OSError:\n"
            "        print('PROCESS_LIMIT_ENFORCED', flush=True)\n"
            "        break\n"
            "print('A' * 4096, flush=True)\n"
            "while True:\n"
            "    pass\n",
            encoding="utf-8",
        )
        (root / "resource_child.py").write_text(
            "import subprocess\n"
            "import sys\n"
            "import time\n\n"
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        (root / "resource_memory.py").write_text(
            "blocks = []\n"
            "try:\n"
            "    for _ in range(20):\n"
            "        blocks.append(bytearray(64 * 1024 * 1024))\n"
            "except MemoryError:\n"
            "    print('MEMORY_LIMIT_ENFORCED', flush=True)\n"
            "else:\n"
            "    raise AssertionError('memory cap allowed 1.25 GiB')\n",
            encoding="utf-8",
        )
        names += ("resource_timeout.py", "resource_child.py", "resource_memory.py")
    return names


async def _run(arguments: argparse.Namespace) -> int:
    cli = sandbox_cli_path()
    runner = arguments.runner.resolve(strict=True)
    runtime = arguments.runtime_root.resolve(strict=True)
    runner_hash = hashlib.sha256(runner.read_bytes()).hexdigest()
    pinned_hash = arguments.runner_hash_file.read_text(encoding="ascii").strip().lower()
    if runner_hash != pinned_hash:
        raise RuntimeError("guest runner does not match its pinned build hash")
    environment = _entries(runtime, runtime=True)
    manifest_path = arguments.runtime_manifest or (
        runtime.parent / f"{runtime.name}-manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("runtime_hash") != source_tree_hash(environment):
        raise RuntimeError("offline runtime differs from its pinned inventory hash")
    if manifest.get("entries") != [entry.model_dump(mode="json") for entry in environment]:
        raise RuntimeError("offline runtime entries differ from the pinned manifest")
    check_ids = (
        ("task.memory-limit", "task.resource-timeout")
        if arguments.resource else tuple(arguments.check)
    )
    if not any(entry.path == "python/python.exe" for entry in environment):
        raise RuntimeError("offline runtime lacks python/python.exe")
    if "ruff" in check_ids and not any(
        entry.path == "ruff/ruff.exe" for entry in environment
    ):
        raise RuntimeError("offline runtime lacks ruff/ruff.exe")
    if not cli.is_file():
        raise RuntimeError("Windows Sandbox CLI is absent at a trusted Windows path; no host fallback")

    state = arguments.state_root.resolve()
    state.mkdir(parents=True, exist_ok=True)
    case_id = uuid4()
    repository = state / "m6-fixture-repos" / str(case_id)
    repository.parent.mkdir(exist_ok=True)
    fixture_names = _create_fixture(
        repository, security=arguments.security, resource=arguments.resource
    )
    await asyncio.to_thread(subprocess.run, ["git", "init", "-q", str(repository)], check=True)
    await asyncio.to_thread(
        subprocess.run, ["git", "-C", str(repository), "add", "--", *fixture_names], check=True
    )
    await asyncio.to_thread(
        subprocess.run,
        [
            "git", "-C", str(repository),
            "-c", "user.name=LocalForge M6 fixture",
            "-c", "user.email=m6-fixture@local.invalid",
            "-c", "commit.gpgsign=false",
            "commit", "-q", "-m", "M6 fixed smoke fixture",
        ],
        check=True,
    )
    revision_result = await asyncio.to_thread(
        subprocess.run,
        ["git", "-C", str(repository), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    )
    revision = revision_result.stdout.strip()
    fixture = state / "m6-fixtures" / str(case_id)
    fixture.parent.mkdir(exist_ok=True)
    fixture.mkdir()
    for name in fixture_names:
        shutil.copyfile(repository / name, fixture / name)
    operation_id = uuid4()
    attempt_id = uuid4()
    snapshot = build_snapshot_manifest(
        operation_id=operation_id,
        project_id=uuid4(),
        task_id=uuid4(),
        attempt_id=attempt_id,
        # The private exported snapshot carries no .git; its revision is the
        # actual conductor-created fixture commit in a separate repository.
        source_revision=revision,
        root_path=fixture,
        entries=_entries(fixture, runtime=False),
        created_at=datetime.now(UTC),
    )
    profile = build_python_profile()
    limits = None
    if arguments.resource:
        profile = build_python_profile(PythonProfileConfig(task_checks=(
            TrustedCheck(
                command_id="task.memory-limit", category="task", executable="python",
                argv=("resource_memory.py",), timeout_seconds=20,
                max_stdout_bytes=128, max_stderr_bytes=128,
            ),
            TrustedCheck(
                command_id="task.resource-timeout", category="task", executable="python",
                argv=("resource_timeout.py",), timeout_seconds=4,
                max_stdout_bytes=64, max_stderr_bytes=128,
            ),
        )))
        limits = SandboxLimits(memory_mb=512, max_processes=4, cpu_rate_percent=10,
                               wall_time_seconds=180)
    prepared_runs = []

    def backend(prepared):
        prepared_runs.append(prepared)
        if arguments.tamper:
            input_root = prepared.input_root
            case = arguments.tamper
            if case in ("source", "runtime", "runner_binary"):
                target = {
                    "source": input_root / "source/app.py",
                    "runtime": input_root / "runtime/python/python.exe",
                    "runner_binary": input_root / "runner.exe",
                }[case]
                original = target.read_bytes()
                target.write_bytes(original[:-1] + bytes((original[-1] ^ 1,)))
            elif case != "result_hash":
                target = input_root / ("policy.json" if case == "policy_hash" else "request.json")
                document = json.loads(target.read_text(encoding="utf-8"))
                if case == "request_hash":
                    document["request_hash"] = "0" * 64
                elif case == "policy_hash":
                    document["policy_hash"] = "0" * 64
                elif case == "nonce":
                    document["nonce"] = "0" * 64
                elif case == "command_descriptor":
                    document["checks"][0]["argv"] = ["-c", "print('tampered')"]
                target.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
        if arguments.tamper == "result_hash":
            class ResultHashTamper(WindowsSandbox):
                def _cli(self, *args: str, timeout_seconds: int = 60):
                    reply = super()._cli(*args, timeout_seconds=timeout_seconds)
                    if args[0] == "exec" and r"C:\LocalForgeInput\exporter.exe" in args:
                        path = self.prepared.output_root / "result.json"
                        document = json.loads(path.read_text(encoding="utf-8"))
                        document["result_hash"] = "0" * 64
                        path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
                    return reply

            return ResultHashTamper(prepared=prepared)
        return WindowsSandbox(prepared=prepared)

    verifier = Verifier(
        state_root=state,
        runtime_root=runtime,
        environment_entries=environment,
        runner_path=runner,
        expected_runner_sha256=pinned_hash,
        backend_factory=backend,
        limits=limits,
    )
    try:
        result = await verifier.verify(
            snapshot=snapshot,
            session_id=uuid4(),
            policy=profile,
            command_ids=check_ids,
            cancel=CancellationToken(),
        )
    except (SandboxProtocolError, SandboxUnavailableError) as error:
        if not arguments.tamper:
            raise
        inventory = await asyncio.to_thread(subprocess.run,
            [str(cli), "list", "--raw"], check=True, capture_output=True, text=True,
        )
        active = json.loads(inventory.stdout)["WindowsSandboxEnvironments"]
        if str(prepared_runs[0].request.run_id).lower() in {
            item["Id"].lower() for item in active
        }:
            raise RuntimeError("tampered run was not torn down") from error
        print(json.dumps({"tamper": arguments.tamper, "rejected": type(error).__name__,
                          "sandbox_stopped": True}, indent=2))
        return 0
    if arguments.tamper:
        raise RuntimeError(f"tampered {arguments.tamper} run was accepted")
    if arguments.resource:
        mailbox = json.loads(
            (prepared_runs[0].output_root / "result.json").read_text(encoding="utf-8")
        )
        memory, timeout = mailbox["commands"]
        memory_output = base64.b64decode(memory["stdout_base64"])
        timeout_output = base64.b64decode(timeout["stdout_base64"])
        if (memory["status"] != "fail" and
                b"MEMORY_LIMIT_ENFORCED" not in memory_output):
            raise RuntimeError("memory cap was not enforced")
        if timeout["status"] != "timeout" or not timeout["stdout_truncated"]:
            raise RuntimeError("timeout or stdout cap was not enforced")
        if b"PROCESS_LIMIT_ENFORCED" not in timeout_output:
            raise RuntimeError("process count cap was not observed")
        if not mailbox["process_tree_stopped"]:
            raise RuntimeError("process tree did not stop")
        print(json.dumps({"run_id": str(result.run_id), "memory": memory["status"],
                          "timeout": timeout["status"],
                          "stdout_truncated": timeout["stdout_truncated"],
                          "process_tree_stopped": mailbox["process_tree_stopped"]}, indent=2))
        return 0
    print(
        json.dumps(
            {
                "run_id": str(result.run_id),
                "status": result.status.value,
                "source_tree_sha": result.source_tree_sha,
                "policy_hash": result.policy_hash,
                "environment_image_hash": result.environment_image_hash,
                "commands": [
                    {
                        "id": command.command_id,
                        "status": command.status.value,
                        "exit_code": command.exit_code,
                        "duration_ms": command.duration_ms,
                        "stdout_artifact": command.stdout.relative_path if command.stdout else None,
                        "stderr_artifact": command.stderr.relative_path if command.stderr else None,
                    }
                    for command in result.commands
                ],
            },
            indent=2,
        )
    )
    return 0 if result.status.value == "pass" else 1


def main() -> int:
    workspace = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-root", type=Path, required=True)
    parser.add_argument("--security", action="store_true", help="include guest isolation probes")
    parser.add_argument("--resource", action="store_true", help="run bounded resource-limit probes")
    parser.add_argument("--tamper", choices=("source", "runtime", "request_hash", "policy_hash",
                                             "nonce", "command_descriptor", "runner_binary",
                                             "result_hash"), help="run one fail-closed live tamper case")
    parser.add_argument(
        "--runner", type=Path,
        default=workspace / "build/guest-runner/LocalForge.GuestRunner.exe",
    )
    parser.add_argument(
        "--runner-hash-file", type=Path,
        default=workspace / "build/guest-runner/runner.sha256",
    )
    parser.add_argument(
        "--runtime-manifest", type=Path,
        help="Pinned runtime manifest (default: sibling <runtime-root>-manifest.json)",
    )
    parser.add_argument(
        "--state-root", type=Path,
        default=workspace / "build/m6-live-state",
    )
    parser.add_argument(
        "--check", action="append", choices=("compileall", "pytest", "ruff"),
        default=None,
        help="Protected check ID; repeat to select several (default: compileall, pytest, ruff)",
    )
    arguments = parser.parse_args()
    if sum(bool(value) for value in (arguments.security, arguments.resource, arguments.tamper)) > 1:
        parser.error("security, resource, and tamper are separate live cases")
    arguments.check = arguments.check or ["compileall", "pytest", "ruff"]
    try:
        return asyncio.run(_run(arguments))
    except Exception as error:  # noqa: BLE001 - CLI boundary must report every fail-closed cause.
        print(f"M6 live smoke blocked or failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
