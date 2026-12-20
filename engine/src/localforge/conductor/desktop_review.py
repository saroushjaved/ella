"""Bounded, private operator projection for a single authenticated project.

The catalog, CLI summaries and MCP schemas deliberately exclude this projection.
It contains relative file names and check IDs, never paths to the worktree, model
prose, commands, original objectives, credentials, artifact contents or raw logs.
"""
from __future__ import annotations

import hashlib
import json
from uuid import UUID

from localforge.conductor.service import ConductorReport
from localforge.domain.attempt import AttemptKind, AttemptStatus, FailureClass
from localforge.domain.project import Project
from localforge.domain.task import TaskKind, TaskStatus, ValidationPolicy
from localforge.errors import ConcurrentUpdateError
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.store import StateStore
from localforge.profiles.python import validate_check_id
from localforge.security import validate_relative_path


def record_publication(store: StateStore, outcome: ConductorReport) -> None:
    """Retain bounded workspace-relative names verified against the frozen tree."""
    from datetime import UTC, datetime
    from uuid import uuid4

    names = []
    for value in outcome.changed_paths[:128]:
        name = validate_relative_path(value)
        if len(json.dumps(names + [name], ensure_ascii=False).encode("utf-8")) > 8192:
            break
        names.append(name)
    EventAppender(store.database).append(EventDraft(
        event_id=uuid4(), project_id=outcome.project_id, task_id=outcome.task_id,
        attempt_id=outcome.attempt_id, entity_type="integration", entity_id=outcome.integration_id,
        event_type="verified_change_set", entity_version=1, occurred_at=datetime.now(UTC),
        payload={"paths": names, "total": len(outcome.changed_paths),
                 "published_sha": outcome.integrated_sha},
    ))


def inspect_plan(store: StateStore, project: Project) -> dict:
    plan, attempts, changes = [], [], []
    remaining = 22000
    with store.database.read_transaction() as db:
        args = (str(project.id),)
        current = db.execute("SELECT version FROM projects WHERE id=?", args).fetchone()
        if not current or current[0] != project.version:
            raise ConcurrentUpdateError("project changed")
        total = db.execute("SELECT count(*) FROM tasks WHERE project_id=?", args).fetchone()[0]
        rows = db.execute("""SELECT id,kind,status,write_scope_json,validation_policy_json
            FROM tasks WHERE project_id=? ORDER BY priority DESC,created_at,id LIMIT 64""", args)
        for row in rows:
            policy = ValidationPolicy.model_validate_json(row["validation_policy_json"])
            scopes = [validate_relative_path(path) for path in json.loads(row["write_scope_json"])]
            dependencies = db.execute("""SELECT prerequisite_id FROM task_dependencies
                WHERE task_id=? ORDER BY position""", (row["id"],))
            item = {
                "id": str(UUID(row["id"])), "kind": TaskKind(row["kind"]).value,
                "status": TaskStatus(row["status"]).value,
                "scope": scopes,
                "requires": [str(UUID(dep[0])) for dep in dependencies],
                "checks": [validate_check_id(name) for name in policy.required_command_ids],
            }
            remaining -= len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
            if remaining < 0:
                break
            plan.append(item)
        for row in db.execute("""SELECT a.task_id,a.kind,a.status,a.ordinal,a.failure_class
            FROM attempts a JOIN tasks t ON t.id=a.task_id WHERE t.project_id=?
            ORDER BY a.created_at DESC,a.id LIMIT 12""", args):
            attempts.append({
                "task": str(UUID(row["task_id"])), "kind": AttemptKind(row["kind"]).value,
                "status": AttemptStatus(row["status"]).value, "ordinal": int(row["ordinal"]),
                "error": FailureClass(row["failure_class"]).value if row["failure_class"] else None,
            })
        remaining = 8400
        for row in db.execute("""SELECT e.payload_json,i.published_sha FROM events e
            JOIN integrations i ON i.id=e.entity_id AND i.project_id=e.project_id AND i.task_id=e.task_id
            WHERE e.project_id=? AND e.event_type='verified_change_set' AND i.state='published'
            ORDER BY e.sequence DESC LIMIT 8""", args):
            payload = json.loads(row["payload_json"])
            if payload.get("published_sha") != row["published_sha"]:
                continue
            item = {"sha": row["published_sha"], "total": int(payload["total"]),
                    "paths": [validate_relative_path(path) for path in payload["paths"]]}
            remaining -= len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
            if remaining < 0:
                break
            changes.append(item)
    return {"objective_sha256": hashlib.sha256(project.objective.encode()).hexdigest(),
            "plan_sha256": project.architecture_hash, "profile": project.profile.value,
            "steps": plan, "omitted": total - len(plan), "attempts": attempts, "changes": changes}
