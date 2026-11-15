from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore

SHA1 = "a" * 40
SHA256 = "b" * 64
NOW = datetime(2026, 9, 16, tzinfo=timezone.utc)


@pytest.fixture
def project() -> Project:
    return Project(
        id=uuid4(),
        objective="Persist deterministic conductor state",
        repository_path="D:/work/project",
        profile=ProjectProfile.PYTHON_CLI,
        initial_sha=SHA1,
        integration_ref="refs/localforge/integration",
        integration_tip=SHA1,
        plan_version=1,
        architecture_hash=SHA256,
        policy_snapshot={"network": False},
        supervisor_policy=SupervisorPolicySnapshot(
            enabled=True,
            automatic=True,
            max_calls_per_project=6,
            max_input_tokens_per_call=20_000,
            max_output_tokens_per_call=3_000,
            max_project_cost_usd=3.0,
        ),
        status=ProjectStatus.READY,
        version=0,
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def database(tmp_path: Path) -> SQLiteStore:
    store = SQLiteStore(tmp_path / "state")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture
def state_store(database: SQLiteStore) -> StateStore:
    return StateStore(database, clock=lambda: NOW)
