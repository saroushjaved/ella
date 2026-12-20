"""One-shot desktop import into an existing local Git worktree.

Read-only review first. A single separate confirmation authorizes only the
reviewed Python CLI draft, never planning, work, or supervisor access.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import BinaryIO, Callable
from uuid import UUID, uuid4

from localforge.conductor.ipc import ControlRequest, ControlResponse, IPCError, request
from localforge.conductor.owner_lock import StateRootOwner
from localforge.errors import LocalForgeError
from localforge.security.paths import inspect_directory, read_verified_regular_file, validate_relative_path


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _read(stream: BinaryIO, fields: set[str]) -> dict:
    frame = stream.readline(16385)
    if len(frame) > 16384 or not frame.endswith(b"\n"):
        raise ValueError
    data = json.loads(frame.decode("utf-8"), object_pairs_hook=_unique)
    if type(data) is not dict or set(data) != fields:
        raise ValueError
    return data


def _write(stream: BinaryIO, **result):
    stream.write(json.dumps(result, separators=(",", ":")).encode() + b"\n")
    stream.flush()


def _path(text: str) -> Path:
    if not text or text.startswith(("//", "\\", ":")) or len(text) > 2048:
        raise ValueError
    path = Path(text)
    if not path.is_absolute() or path.parent == path:
        raise ValueError
    validate_relative_path("/".join(path.parts[1:]))
    if os.name == "nt":
        import ctypes
        if not re.fullmatch(r"[A-Za-z]:", path.drive) or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3:
            raise ValueError
    inspect_directory(path, trusted_root=Path(path.anchor))
    if path.resolve(strict=True) != path:
        raise ValueError
    return path


def _head(repo: Path) -> str:
    # Reading bounded, regular Git metadata avoids running Git or writing its
    # scratch files before the operator approves the repository.
    git = repo / ".git"
    inspect_directory(git, trusted_root=repo)

    def read(path: Path, limit: int) -> str:
        return read_verified_regular_file(path, trusted_root=git, max_bytes=limit)[0].decode("utf-8").strip()

    head = read(git / "HEAD", 1024)
    if head.startswith("ref: refs/heads/"):
        ref = validate_relative_path(head[5:])
        if not re.fullmatch(r"refs/heads/[A-Za-z0-9_./-]+", ref):
            raise ValueError
        # Validate each existing parent before accessing a loose reference.
        directory = git
        for part in ref.split("/")[:-1]:
            directory /= part
            if not directory.exists():
                break
            inspect_directory(directory, trusted_root=git)
        if (git / ref).exists():
            head = read(git / ref, 100)
        else:
            lines = read(git / "packed-refs", 1 << 20).splitlines()
            (head,) = [line.split(" ", 1)[0] for line in lines if line.endswith(" " + ref)]
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", head):
        raise ValueError
    return head


def _snapshot(data: dict):
    repo = _path(data["repository"])
    state = _path(data["stateRoot"])
    if state == repo or repo in state.parents or state in repo.parents:
        raise ValueError
    def identity(path):
        info = inspect_directory(path, trusted_root=Path(path.anchor))
        return info.device, info.inode
    return state, repo, identity(state), identity(repo), identity(repo / ".git"), _head(repo)


def run(source: BinaryIO, sink: BinaryIO, send: Callable = request) -> int:
    try:
        data = _read(source, {"repository", "stateRoot", "objective", "reviewId"})
        if any(type(value) is not str or any(
                unicodedata.category(ch) in {"Cc", "Cf"} and ch not in "\n\t" for ch in value)
               for value in data.values()):
            raise ValueError
        objective = data["objective"]
        uid = UUID(data["reviewId"])
        if uid.version != 4 or str(uid) != data["reviewId"] or not objective.strip() or len(objective) > 2048:
            raise ValueError
        snapshot = _snapshot(data)
        state, repo, *_, head = snapshot
        endpoint = StateRootOwner(state).pipe_endpoint

        def call(command: str, *, project=None, arguments=None) -> ControlResponse:
            operation = uid if command == "init" else uuid4()
            response = send(endpoint, ControlRequest(operation_id=operation, command=command,
                            project_id=project, arguments=arguments or {}), timeout_seconds=30)
            if response.operation_id != operation or response.status != "completed":
                raise ValueError
            if command != "projects" and (response.project_id != uid or response.project_version != 0):
                raise ValueError
            return response

        if type(call("projects").result.get("projects")) is not list:
            raise ValueError
        began = time.monotonic()
        _write(sink, state="ready", reviewId=str(uid), head=head)
        decision = _read(source, {"reviewId", "confirmed"})
        if (decision["confirmed"] is not True or decision["reviewId"] != str(uid)
                or time.monotonic() - began > 180 or _snapshot(data) != snapshot):
            raise ValueError
        call("init", arguments={"repository": str(repo), "objective": objective, "reviewed_head": head})
        report = call("status", project=uid).result["report"]
        review = call("inspect", project=uid, arguments={"desktop_review": True}).result
        if (report["project_status"] != "draft" or report["budget"]["supervisor_enabled"] is not False
                or report["tasks"]["total"] != 0 or review["profile"] != "python_cli"
                or review["objective_sha256"] != hashlib.sha256(objective.encode()).hexdigest()):
            raise ValueError
        _write(sink, state="saved", reviewId=str(uid))
        return 0
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, IPCError, LocalForgeError):
        _write(sink, state="failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(run(sys.stdin.buffer, sys.stdout.buffer) if len(sys.argv) == 1 else 2)
