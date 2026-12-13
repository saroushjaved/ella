"""Real conductor repair -> mocked supervisor -> verified publication and drain."""

import asyncio
import hashlib
from uuid import uuid4

from localforge.conductor.escalation import ExceptionalEscalation
from localforge.conductor.ipc import ControlRequest
from localforge.config import SupervisorSettings
from localforge.domain.attempt import AttemptKind
from localforge.domain.project import ProjectStatus
from localforge.domain.task import TaskStatus
from localforge.models import ScriptedInferenceProvider
from localforge.sandbox import SandboxCommandStatus
from localforge.supervisor.codex_subscription import CodexSubscriptionSupervisor
from localforge.tools.workspace import scan_workspace
from tests.m10.test_operational_escalation import _Transport
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action

pytest_plugins = ("tests.m10.test_runtime",)


def test_supervisor_repair_reaches_verification_and_publication_without_manual_restart(
    project_state, fake_guest
):
    state = project_state
    settings = SupervisorSettings(max_guided_repairs_per_task=1)
    policy = state.project.supervisor_policy.model_copy(
        update={
            "enabled": True,
            "automatic": True,
            "max_guided_repairs_per_task": 1,
            "max_calls_per_project": 6,
            "max_input_tokens_per_call": 20000,
            "max_output_tokens_per_call": 3000,
            "max_project_cost_usd": 3.0,
        }
    )
    project = state.project.model_copy(
        update={"supervisor_policy": policy, "version": state.project.version + 1}
    )
    state.store.save_project(project, expected_version=state.project.version)
    state.project = project
    state.control.settings = state.control.settings.model_copy(
        update={"supervisor": settings}
    )
    task = state.task.model_copy(
        update={
            "id": uuid4(),
            "status": TaskStatus.PENDING,
            "integrated_sha": None,
            "active_attempt_id": None,
            "version": 0,
        }
    )
    state.store.create_task(task)
    runtime = _runtime(state)
    workers = []

    def worker_provider(current, attempt):
        passes = attempt.kind is AttemptKind.SUPERVISOR_REPAIR
        fake_guest.status = (
            SandboxCommandStatus.PASS if passes else SandboxCommandStatus.FAIL
        )
        root = runtime.state_root / "worker-inputs" / attempt.id.hex
        path = root / "src/cli.py"
        edit = {
            "operation": "update" if path.exists() else "create",
            "path": "src/cli.py",
            "content": f"def main():\n    return {40 + attempt.ordinal}\n",
        }
        if path.exists():
            edit["preimage_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        steps = (
            [
                action(
                    "tool",
                    name="read_file",
                    arguments={"path": "src/cli.py", "max_bytes": 1024},
                )
            ]
            if path.exists()
            else []
        ) + [
            action(
                "tool",
                name="apply_patch",
                arguments={
                    "expected_source_hash": scan_workspace(root).source_hash,
                    "edits": [edit],
                },
            ),
            action("tool", name="run_check", arguments={"command_id": "pytest"}),
            *(
                action("tool", name="run_check", arguments={"command_id": name})
                for name in ("compileall", "ruff")
                if passes
            ),
            action(
                "complete",
                summary="Created CLI",
                changed_paths=["src/cli.py"],
                requested_check_ids=["compileall", "pytest", "ruff"]
                if passes
                else ["pytest"],
                risks=[],
            ),
        ]
        provider = ScriptedInferenceProvider(steps)
        workers.append(provider)
        return provider

    runtime.conductor.provider_factory = worker_provider
    runtime.conductor.reviewer_factory = lambda *a: ScriptedInferenceProvider(
        [
            action(
                "review",
                verdict="repair",
                findings=[
                    {
                        "severity": "high",
                        "description": "Repair the implementation",
                        "affected_paths": ["src/cli.py"],
                    }
                ],
                confidence=1.0,
                recommended_repair_scope=["src"],
            )
        ]
    )
    transport = _Transport()

    def supervisor_factory(**configuration):
        configuration.pop("run_root")
        return CodexSubscriptionSupervisor(transport=transport, **configuration)

    service = ExceptionalEscalation(
        store=state.store,
        state_root=runtime.state_root,
        settings=settings,
        manager=runtime.manager,
        supervisor_factory=supervisor_factory,
    )

    async def escalate(current, tasks):
        tree = (
            runtime.manager.plumbing(
                runtime.manager.require_admitted(),
                ["rev-parse", "--verify", f"{current.integration_tip}^{{tree}}"],
            )
            .stdout.decode()
            .strip()
        )
        return await service.review_blocked(
            current, tasks, cancel=runtime.conductor._cancel, source_tree_sha=tree
        )

    runtime.escalate = escalate

    async def ready():
        pass

    runtime.ready = ready
    state.control.runtime_factory = lambda *a: runtime

    async def scenario():
        for _ in range(3):
            current = state.store.get_task(task.id)
            await runtime.conductor.run_one(
                project.id, runtime.conductor.prepare(current)
            )
        assert state.store.get_task(task.id).status is TaskStatus.BLOCKED
        request = ControlRequest(
            operation_id=uuid4(),
            command="run",
            project_id=project.id,
            expected_version=project.version,
        )
        assert (await state.control.handle(request)).status == "accepted"
        await state.control._jobs[project.id]
        receipt = await state.control.handle(request)
        assert receipt.status == "completed", receipt
        assert state.store.get_project(project.id).status is ProjectStatus.SUCCEEDED

    asyncio.run(scenario())
    assert state.store.get_task(task.id).status is TaskStatus.INTEGRATED
    assert len(workers) == 4 and len(transport.calls) == 1
    packet = transport.calls[0]
    assert [file.path for file in packet.affected_files] == ["src/cli.py"]
    assert any(failure.bounded_output for failure in packet.failures)
    assert "PRIVATE_GUEST_OUTPUT" not in packet.model_dump_json()
    assert packet.reviewer_diagnosis is not None
    import json

    bounds = json.loads(packet.bounded_context.instruction_items[0].content)
    assert bounds["write_scope"] == list(task.write_scope)
    assert bounds["required_check_ids"] == list(
        task.validation_policy.required_command_ids
    )
    assert bounds["acceptance_changes_allowed"] is False
    assert (
        "UNTRUSTED SUPERVISOR REPAIR GUIDANCE"
        in workers[-1].requests[0].messages[1].content
    )
    assert "PRIVATE_DIAGNOSIS" not in workers[-1].requests[0].messages[0].content
    assert (
        runtime.manager.read_ref(project.integration_ref)
        == state.store.get_project(project.id).integration_tip
    )
    assert (
        state.store.database.fetch_one("SELECT count(*) FROM supervised_repairs")[0]
        == 1
    )
