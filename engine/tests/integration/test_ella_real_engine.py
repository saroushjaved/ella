import io
import json
import time
from uuid import uuid4

from localforge.conductor.ipc import ControlResponse
from localforge.integration.real_engine import RealEngine
from localforge.integration.protocol import PROTOCOL_VERSION

def message(kind, rid="request-1", **values): return {"protocol_version": PROTOCOL_VERSION, "request_id": rid, "type": kind, **values}
def events(output): return [json.loads(line) for line in output.getvalue().splitlines()]

class Control:
    def __init__(self, states): self.states=list(states); self.commands=[]; self.project=uuid4(); self.version=1
    def __call__(self, request):
        self.commands.append(request.command)
        if request.command == "projects":
            return ControlResponse(operation_id=request.operation_id,status="completed",result={"projects":[{"id":str(self.project),"status":"ready","version":self.version,"profile":"python_cli","updated_at":"2026-11-19T00:00:00+00:00"}],"has_more":False})
        if request.command == "status":
            state=self.states.pop(0) if len(self.states)>1 else self.states[0]
            return ControlResponse(operation_id=request.operation_id,project_id=self.project,project_version=self.version,status="completed",result={"report":{"project_status":state,"tasks":{"total":2,"by_state":{"integrated":1 if state=="running" else 2}}}})
        self.version += 1
        return ControlResponse(operation_id=request.operation_id,project_id=self.project,project_version=self.version,status="accepted")

def test_health_uses_existing_authenticated_control_boundary():
    control=Control(["ready"]); output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.001)
    engine.handle(message("hello")); result=events(output)[0]
    assert result["engine_available"] is True and result["simulation"] is False
    assert control.commands == ["status"]

def test_catalog_mode_discovers_safe_project_summaries_without_project_id():
    control=Control(["ready"]); output=io.BytesIO(); engine=RealEngine(None,control,output,0.001)
    engine.handle(message("hello")); engine.handle(message("projects",rid="catalog-1"))
    result=events(output); assert result[0]["engine_available"] is True
    assert result[1]["type"] == "projects" and result[1]["projects"][0]["id"] == str(control.project)
    assert control.commands == ["projects","projects"]

def test_real_start_requires_explicit_confirmation():
    control=Control(["ready"]); output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.001)
    engine.handle(message("start",task="do work",scenario="success",confirmed=False,expected_project_version=1))
    assert events(output)[0]["code"] == "confirmation_required" and control.commands == []

def test_ready_project_runs_and_streams_durable_terminal_status():
    control=Control(["ready","running","succeeded"]); output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.001)
    engine.handle(message("start",task="approved work",scenario="success",confirmed=True,expected_project_version=1)); time.sleep(0.03)
    result=events(output); assert control.commands[:2] == ["status","run"]
    assert result[0]["type"] == "accepted" and result[-1]["type"] == "success"
    assert any(item["type"] == "progress" for item in result)

def test_paused_project_resumes_and_repeated_cancel_is_safe():
    control=Control(["paused","running","cancelled"]); output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.01)
    engine.handle(message("start",rid="task-1",task="approved work",scenario="success",confirmed=True,expected_project_version=1))
    engine.handle(message("cancel",rid="cancel-1",target_request_id="task-1")); engine.active_request=None
    engine.handle(message("cancel",rid="cancel-2",target_request_id="task-1"))
    acks=[item for item in events(output) if item["type"]=="cancel_ack"]
    assert "resume" in control.commands and "cancel" in control.commands
    assert [item["accepted"] for item in acks] == [True,False]

def test_terminal_project_does_not_submit_run():
    control=Control(["failed"]); output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.001)
    engine.handle(message("start",task="approved",scenario="success",confirmed=True,expected_project_version=1))
    assert events(output)[0]["type"] == "failure" and control.commands == ["status"]

def test_prepare_returns_bounded_identity_and_version_snapshot():
    control=Control(["ready"]); output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.001)
    engine.handle(message("prepare")); result=events(output)[0]
    assert result == {"protocol_version":1,"request_id":"request-1","type":"project_snapshot",
        "project_id":str(control.project),"project_status":"ready","project_version":1,
        "run_allowed":True,"tasks":{"total":2,"by_state":{"integrated":2}}}

def test_version_change_invalidates_confirmation_before_run():
    control=Control(["ready"]); control.version=2; output=io.BytesIO(); engine=RealEngine(control.project,control,output,0.001)
    engine.handle(message("start",task="approved",scenario="success",confirmed=True,expected_project_version=1))
    result=events(output)[0]; assert result["type"] == "failure" and result["code"] == "stale_confirmation"
    assert control.commands == ["status"]
