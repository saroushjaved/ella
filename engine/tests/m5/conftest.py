from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

from localforge.context.bundle import build_context_bundle
from localforge.domain.execution import ContextBundle, InstructionItem
from localforge.domain.task import TaskContract
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.tools import ToolExecutor

NOW = datetime(2026, 9, 21, tzinfo=timezone.utc)
OPERATION_ID = UUID("10000000-0000-4000-8000-000000000001")
SESSION_ID = UUID("20000000-0000-4000-8000-000000000002")
PROJECT_ID = UUID("30000000-0000-4000-8000-000000000003")
TASK_ID = UUID("40000000-0000-4000-8000-000000000004")
ATTEMPT_ID = UUID("50000000-0000-4000-8000-000000000005")
REVISION = "a" * 40


class RecordingDispatcher:
    def __init__(self) -> None:
        self.requests = []

    async def dispatch(self, request):
        self.requests.append(request)
        return {"accepted": True, "command_id": request.check.command_id}


def action_json(action: str, **values: object) -> str:
    return json.dumps(
        {"schema_version": 1, "action": action, **values},
        sort_keys=True,
        separators=(",", ":"),
    )


def _write(root: Path, relative: str, content: bytes) -> None:
    target = root.joinpath(*relative.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def make_context(*, estimated_tokens: int = 1000) -> ContextBundle:
    policy = "LOCALFORGE TRUSTED TEST POLICY"
    instruction = InstructionItem(
        source="localforge:test-policy",
        content=policy,
        sha256=hashlib.sha256(policy.encode()).hexdigest(),
        priority=0,
        token_estimate=32,
    )
    return build_context_bundle(
        source_revision=REVISION,
        selection_policy_version="context-v1",
        task_contract=TaskContract(
            objective="Update the fixture through typed tools.",
            constraints=("Do not access the host directly.",),
            expected_output="A verified source change.",
        ),
        instruction_items=(instruction,),
        file_items=(),
        diff_items=(),
        test_items=(),
        previous_attempt_items=(),
        token_budget=max(estimated_tokens, 1),
        estimated_tokens=estimated_tokens,
        omitted_item_hashes=(),
    )


@pytest.fixture
def worker_fixture(tmp_path: Path):
    source = tmp_path / "source"
    workspace = tmp_path / "workspace"
    source.mkdir()
    files = {
        "src/app.py": b"def value():\n    return 1\n",
        "tests/test_app.py": b"from src.app import value\n",
    }
    for relative, content in files.items():
        _write(source, relative, content)
    shutil.copytree(source, workspace)
    entries = tuple(
        SnapshotEntry(
            path=relative,
            sha256=hashlib.sha256(content).hexdigest(),
            byte_length=len(content),
        )
        for relative, content in sorted(files.items())
    )
    manifest = build_snapshot_manifest(
        operation_id=OPERATION_ID,
        project_id=PROJECT_ID,
        task_id=TASK_ID,
        attempt_id=ATTEMPT_ID,
        source_revision=REVISION,
        root_path=source.resolve(),
        entries=entries,
        created_at=NOW,
    )
    dispatcher = RecordingDispatcher()
    executor = ToolExecutor(check_dispatcher=dispatcher)
    session = executor.open_session(
        operation_id=OPERATION_ID,
        session_id=SESSION_ID,
        attempt_id=ATTEMPT_ID,
        source_revision=REVISION,
        workspace_root=workspace.resolve(),
        baseline_manifest=manifest,
        write_scope=("src",),
        allowed_check_ids=("pytest",),
        check_manifest=build_python_profile(),
    )
    return {
        "source": source,
        "workspace": workspace,
        "executor": executor,
        "session": session,
        "dispatcher": dispatcher,
        "context": make_context(),
    }
