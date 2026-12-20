"""Opt-in, Windows-only, local validation of P12-DAYS-01 on isolated Git copies.

Build tests/Phase12Execution.cpp in build-dev with MinGW using the
ellaExecutionServiceTests includes_CXX.rsp + linkLibs.rsp and output
p12-execution/Phase12Execution.exe. From ella_v1 run
engine/.venv/Scripts/python.exe -I tests/Phase12Execution.py --phase12-local-copy

A stock, empty-assets owner tests admission failure, never a guest/model.
Other owners use the production IPC/ControlService with explicitly scripted
planner, worker and sandbox receipts. Only the independent validation process
compiles and tests exact source bytes from an allowlisted one-line change.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
from uuid import UUID, uuid4

from localforge.conductor.control import ControlService
from localforge.conductor.ipc import ControlRequest, NamedPipeServer, IPCError, request
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.runtime import ProjectRuntime, _RecordingToolExecutor, _RecordingVerifier
from localforge.conductor.service import Conductor
from localforge.models import ScriptedInferenceProvider, ScriptedResponse
from localforge.models.protocol import PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.repository.exchange import SnapshotEntry
from localforge.repository.manager import RepositoryManager
from localforge.sandbox import SandboxCommandResult, SandboxCommandStatus, build_sandbox_result
from localforge.tools.workspace import scan_workspace, source_tree_hash
from localforge.verification import Verifier

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build-dev"
BASE = BUILD / "p12-execution"
ACTOR = BASE / "Phase12Execution.exe"
MODULE = "assistant_arithmetic.py"
SOURCE = ROOT / "engine/src/localforge/integration" / MODULE
ORIGINAL = SOURCE.read_bytes()
PIN = "a6e545e4bf54fc138fe56e00da16582cad5736ac8e7e28089d0aefdf6ff9c3c6"
OLD = b'_UNIT = r"hours?|minutes?|seconds?"'
NEW = b'_UNIT = r"hours?|minutes?|seconds?|days?"'
EXPECTED = ORIGINAL.replace(OLD, NEW)
TITLE = "Add day and days support to the copied checked_subtraction time planner."
CRITERIA = ("10 days minus 2 days for design and 3 days for review leaves 5 days. "
            "A follow-up setting design to 1 day leaves 6. Reject mixed hours and days. "
            "Preserve existing hours and date handling.")
OBJECTIVE = TITLE + "\n\nAcceptance criteria\n" + CRITERIA
CHECKS = ("compileall", "pytest")
WORKER_CHECKS = CHECKS + ("ruff",)  # The scripted profile also requests a finishing lint receipt.
PLAN = PlanAction(summary="P12-DAYS-01", tasks=(PlanTaskDraft(key="days", title=TITLE,
    description=CRITERIA, write_scope=(MODULE,), required_check_ids=CHECKS),))
TEST_FILE = "test_time.py"
TESTS = b'''from assistant_arithmetic import checked_subtraction as answer

PLAN = "I have 10 days. Allocate 2 days for design and 3 days for review. How many days remain?"


def test_hours():
    assert answer("I have 8 hours. 3 hours for design. How many hours remain?", [])["remaining"] == 5


def test_iso_date():
    assert answer("2026-12-20", []) is None


def test_no_implicit_conversion():
    assert answer("I have 8 days. 3 hours for testing. How many days remain?", []) is None


def test_day_plural():
    assert answer(PLAN, []) == {"remaining": 5, "unit": "days", "steps": ["10 - 2 = 8", "8 - 3 = 5"]}


def test_day_singular():
    assert answer("I have 1 day. 1 day for testing. How much time remains?", [])["remaining"] == 0


def test_follow_up():
    history = [{"role": "user", "text": PLAN}, {"role": "user", "text": "Set design to 1 day."}]
    assert answer("How many days remain?", history)["remaining"] == 6


def test_reject_unit_change():
    history = [{"role": "user", "text": PLAN}, {"role": "user", "text": "Set design to 1 hour."}]
    assert answer("How many days remain?", history) is None
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def clean_env(root):
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "PATH","WINDIR","SYSTEMROOT","PROCESSOR_ARCHITECTURE","COMSPEC","SYSTEMDRIVE",
        "USERDOMAIN","USERNAME","NUMBER_OF_PROCESSORS","PATHEXT"}}
    env.update(TMP=str(root), TEMP=str(root), ELLA_PHASE12_COPY="P12-DAYS-01",
               ELLA_ENGINE_PYTHON=sys.executable, QT_PLUGIN_PATH=str(BUILD),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
               GIT_AUTHOR_NAME="ELLA Fixture", GIT_AUTHOR_EMAIL="fixture@localhost",
               GIT_COMMITTER_NAME="ELLA Fixture", GIT_COMMITTER_EMAIL="fixture@localhost",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env["PATH"] = str(BUILD) + os.pathsep + env.get("PATH", "")
    return env


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, env=clean_env(repo.parent),
                          check=True, capture_output=True, timeout=20).stdout


class FixtureChecks:
    """Protocol fixture only. No guest binaries, host commands or live code."""
    def __init__(self, prepared):
        self.root = prepared.run_root / "input/source"

    async def run(self, request, *, cancel):
        cancel.raise_if_cancelled()
        check((self.root / MODULE).read_bytes() == EXPECTED, "candidate outside approved patch")
        check((self.root / TEST_FILE).read_bytes() == TESTS, "protected regression changed")
        commands = []
        for descriptor in request.checks:
            output = b"Deterministic protocol receipt. No VM, compile, pytest or lint executed by this check."
            commands.append(SandboxCommandResult(command_id=descriptor.command_id,
                status=SandboxCommandStatus.PASS, exit_code=0, duration_ms=0,
                stdout_base64=base64.b64encode(output).decode(), stderr_base64="",
                stdout_sha256=sha(output), stderr_sha256=sha(b""),
                stdout_truncated=False, stderr_truncated=False).model_dump(mode="json"))
        return build_sandbox_result(run_id=request.run_id, operation_id=request.operation_id,
            session_id=request.session_id, attempt_id=request.attempt_id, nonce=request.nonce,
            request_hash=request.request_hash, source_hash=request.source_hash, policy_hash=request.policy_hash,
            environment_hash=request.environment_hash, started_at=request.created_at,
            finished_at=request.created_at, commands=tuple(commands),
            source_unchanged=True, process_tree_stopped=True, error_class=None)


class Replay(ProjectRuntime):
    """Deterministic collaborators, production scheduler, tool broker and Git integration."""
    def __init__(self, project, control):
        self.project_id, self.control, self.session_id = project.id, control, uuid4()
        self.root = control.root.parent
        self.state_root = control.root / "projects" / project.id.hex
        check(project.repository_path == str(self.root / "r") and project.objective == OBJECTIVE
              and not project.supervisor_policy.enabled, "wrong replay project")
        self.manager = RepositoryManager(self.root / "r", self.state_root)
        self.profile = control.profile
        runtime = self.root / "fixture-runtime"
        payload = b"non-executable protocol fixture"
        files = []
        for name in ("python/python.exe", "ruff/ruff.exe"):
            path = runtime / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            files.append(SnapshotEntry(path=name, sha256=sha(payload), byte_length=len(payload)))
        runner = self.root / "fixture-runner.txt"
        runner.write_bytes(payload)
        self.environment_hash = source_tree_hash(tuple(files))
        self.verifier = _RecordingVerifier(Verifier(state_root=self.state_root, runtime_root=runtime,
            environment_entries=tuple(files), runner_path=runner,
            expected_runner_sha256=sha(payload), backend_factory=FixtureChecks), self)
        self.conductor = Conductor(store=control.store, manager=self.manager,
            verifier=self.verifier, profile=self.profile, provider_factory=self.provider,
            trial_verifier=self.trial_verify, tool_executor=_RecordingToolExecutor(self),
            state_root=self.state_root, session_id=self.session_id, logical_workers=1)

    async def ready(self):
        return None

    async def plan(self, project):
        return PLAN

    async def escalate(self, project, tasks):
        return None

    def stop_recovered_execution(self, prepared):
        raise RuntimeError("No guest exists in the replay.")

    def provider(self, task, attempt):
        root = self.state_root / "worker-inputs" / attempt.id.hex
        check((root / MODULE).read_bytes() == ORIGINAL, "invalid worker preimage")
        check((root / TEST_FILE).read_bytes() == TESTS, "tests changed before claim")
        delay = 40 if self.root.name == "c" or attempt.ordinal == 1 else 0

        def action(kind, **kwargs):
            return ScriptedResponse(json.dumps({"schema_version":1,"action":kind,**kwargs}),
                                    delay_seconds=delay if kwargs.get("name")=="read_file" else 0)

        (self.root / f"worker-{attempt.ordinal}.txt").write_text(str(attempt.id))
        return ScriptedInferenceProvider((
            action("tool", name="read_file", arguments={"path":MODULE}),
            action("tool", name="apply_patch", arguments={
                "expected_source_hash":scan_workspace(root).source_hash, "edits":[
                    {"operation":"update","path":MODULE,"preimage_sha256":PIN,
                     "content":EXPECTED.decode("utf-8")}]}),
            *(action("tool", name="run_check", arguments={"command_id":key}) for key in WORKER_CHECKS),
            action("complete", summary="P12-DAYS-01 scripted worker", changed_paths=[MODULE],
                   requested_check_ids=list(WORKER_CHECKS), risks=["Mock guest checks require independent tests."]),
        ))


async def fixture_owner(root):
    loop = asyncio.get_running_loop()
    with StateRootOwner(root / "s") as owner:
        db = SQLiteStore(owner.state_root)
        control = ControlService(store=StateStore(db), owner=owner, runtime_factory=Replay)
        def handler(message):
            if message.command == "init":
                check(message.arguments.get("repository")==str(root / "r") and
                      message.arguments.get("objective")==OBJECTIVE and
                      set(message.arguments)=={"objective","repository","reviewed_head"}, "invalid fixture import")
            else:
                check(message.command in {"projects","status","inspect","plan","run","resume","pause","cancel"}
                      and (message.command=="inspect" or not message.arguments), "unexpected fixture request")
            return asyncio.run_coroutine_threadsafe(control.handle(message),loop).result(20)
        server = NamedPipeServer(owner.pipe_endpoint,handler)
        server.start()
        done = asyncio.Event()
        def on_eof():
            os.read(0,1)
            loop.call_soon_threadsafe(done.set)
        threading.Thread(target=on_eof, daemon=True).start()
        try:
            await asyncio.wait_for(done.wait(),timeout=110)
        finally:
            control.begin_shutdown()
            await asyncio.to_thread(server.close)
            await control.close()
            db.close()


def ipc(root, command, project=None, **kw):
    message = ControlRequest(operation_id=uuid4(), command=command,
                             project_id=UUID(project) if project else None, **kw)
    return request(StateRootOwner(root / "s").pipe_endpoint,message,timeout_seconds=10)


@contextlib.contextmanager
def owner(root):
    if root.name=="p":
        check(not any((root / "assets").iterdir()),"production validation requires empty test assets")
        command = ["-m","localforge.conductor.server","--state-root",str(root / "s"),
                   "--assets-root",str(root / "assets"),"--owned-stdin"]
    else:
        command = [str(Path(__file__).resolve()),"--fixture-owner",root.parent.name,root.name]
    with (root / "owner.log").open("ab") as log:
        child = subprocess.Popen([sys.executable,"-I","-B",*command],cwd=root,env=clean_env(root),
                                 stdin=subprocess.PIPE,stdout=log,stderr=log)
        try:
            for _ in range(140):
                check(child.poll() is None,"owner stopped")
                try:
                    if ipc(root,"projects").status=="completed":
                        break
                except IPCError:
                    time.sleep(.05)
            else:
                raise RuntimeError("owner not ready")
            yield child
        finally:
            child.stdin.close()
            try:
                child.wait(12)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(5)
                raise


def actor(root, action, name=""):
    proc = subprocess.run([str(ACTOR), root.parent.name + "/" + root.name,action],
                          cwd=BUILD,env=clean_env(root),timeout=75,capture_output=True)
    if not proc.stdout:
        raise RuntimeError(("empty Qt result",proc.returncode,proc.stderr[:200]))
    result = json.loads(proc.stdout)
    write(root / f"{name or action}.json",result)
    print(root.name, action, result.get("state"), result.get("result"), result.get("elapsedMs"),flush=True)
    check(proc.returncode==0 and "error" not in result,result.get("error","actor failed"))
    return result


def seed(root):
    root.mkdir()
    for sub in ("r","s","assets"):
        (root / sub).mkdir()
    repo = root / "r"
    git(repo,"init","--quiet","--initial-branch=main")
    (repo / MODULE).write_bytes(ORIGINAL)
    (repo / TEST_FILE).write_bytes(TESTS)
    git(repo,"add","--",MODULE,TEST_FILE)
    git(repo,"commit","--quiet","-m","Unchanged ELLA time planner and independent regression criteria")
    check(not git(repo,"status","--porcelain"),"baseline not clean")
    check(git(repo,"show","HEAD:"+MODULE)==ORIGINAL,"baseline differs")
    return git(repo,"rev-parse","HEAD").decode().strip()


def verify(root, source, cases):
    root.mkdir()
    check(source in (ORIGINAL, EXPECTED),"disallowed program")
    (root / MODULE).write_bytes(source)
    (root / TEST_FILE).write_bytes(TESTS)
    records = []
    jobs = [("compileall",["-m","compileall","-q","-f",MODULE,TEST_FILE]),
            ("pytest",["-m","pytest","--noconftest","-p","no:cacheprovider","--tb=short","-q",TEST_FILE])]
    for command,args in jobs:
        t0=time.monotonic()
        proc=subprocess.run([sys.executable,"-I","-B",*args],cwd=root,env=clean_env(root),
                            timeout=15,capture_output=True,text=True)
        records.append({"command":command,"args":args,"exit":proc.returncode,"elapsedMs":round(1000*(time.monotonic()-t0)),
                        "output":proc.stdout.replace(str(root),".")})
    write(root / "checks.json",records)
    check(records[0]["exit"]==0 and records[1]["exit"]==(0 if source==EXPECTED else 1)
          and cases in records[1]["output"],"independent check results")
    return records


def audit(root, project, name):
    result = ipc(root,"status",project)
    check(result.status=="completed","status receipt")
    write(root / (name+".json"), result.result)
    return result.result


def final_db(root):
    db = sqlite3.connect((root/"s/localforge.sqlite3").as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        data = {table:[dict(row) for row in db.execute("SELECT "+columns+" FROM "+table)]
                for table,columns in {
                    "projects":"id,status,version,initial_sha,integration_tip",
                    "tasks":"id,status,version,integrated_sha",
                    "attempts":"id,ordinal,status,failure_class,previous_attempt_id",
                    "integrations":"id,state,task_id,published_sha",
                    "control_operations":"id,command,status,project_id",
                }.items()}
        data["integrity_check"]=db.execute("PRAGMA integrity_check").fetchone()[0]
        data["foreign_key_violations"]=len(db.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        db.close()
    write(root/"ledger.json",data)
    check(data["integrity_check"]=="ok" and data["foreign_key_violations"]==0,"ledger integrity")
    return data


def production(root):
    baseline = seed(root)
    with owner(root):
        project = actor(root,"import")["projectId"]
        plan = actor(root,"plan")
        check(plan["state"]=="failed","unexpected production planning")
        # Authorize only this narrow supplied plan to test separate review/run
        # when the qualified planning model and protected runtime are absent.
        snapshot = ipc(root,"status",project)
        check(snapshot.result["report"]["project_status"]=="draft","expected unplanned draft")
        approval = ipc(root,"plan",project,expected_version=snapshot.project_version,
                       arguments={"plan":PLAN.model_dump(mode="json")})
        check(approval.status=="completed","operator plan rejected")
        write(root/"operator-plan.json",PLAN.model_dump(mode="json"))
        stale = ipc(root,"run",project,expected_version=snapshot.project_version)
        check(stale.error_type=="stale_project_version","stale review permitted")
        run = actor(root,"run")
        check(run["state"]=="failed","unexpected production run")
        status = audit(root,project,"after-run")
    for n in (1,2):
        with owner(root):
            check(actor(root,"inspect",f"reopen-{n}")["snapshot"]["status"]=="ready","expected ready")
    db=final_db(root)
    check(not db["attempts"] and not db["integrations"] and db["projects"][0]["integration_tip"]==baseline,
          "unexpected production mutations")
    check(not git(root/"r","status","--porcelain"),"dirty production copy")
    return {"project":project,"baseline":baseline,"status":"blocked","plan":plan["result"],
            "operatorPlanAccepted":True,"staleRunRejected":stale.error_type,
            "run":run["result"],"operations":status["operations"],
            "missingAssets":["build/m6-runtime-manifest.json","build/guest-runner/LocalForge.GuestRunner.exe",
                             "build/m8-llama-build/bin/llama-server.exe"],"reopens":2}


def wait_claim(root, number):
    marker = root / f"worker-{number}.txt"
    for _ in range(200):
        if marker.is_file() and marker.stat().st_size==36:
            return marker.read_text()
        time.sleep(.05)
    raise RuntimeError("scripted worker did not enter its bounded wait")


def replay(root):
    baseline = seed(root)
    with owner(root) as child:
        project = actor(root,"import")["projectId"]
        plan = actor(root,"plan")
        check(plan["state"]=="planned","scripted plan rejected")
        review = actor(root,"inspect","approved-plan")
        check(review["snapshot"]["status"]=="ready","operator review")
        run = actor(root,"detach")
        receipt = run["historyAfter"][0]["operation"]
        first = wait_claim(root,1)
        opened = actor(root,"inspect","before-interrupt")
        check(opened["snapshot"]["observeAllowed"] and opened["historyBefore"][0]["operation"]==receipt,
              "running operation lost on observer exit")
        observer_state=opened["historyBefore"][0]["state"]
        write(root/"observer-check.json",{"operation":receipt,"ownerState":"running",
              "observedDesktopState":observer_state,"expectedDesktopState":"interrupted",
              "passed":observer_state=="interrupted"})
        if root.name=="c":
            paused=actor(root,"pause")
            check(paused["state"]=="paused" and paused["historyAfter"][0]["operation"]==receipt,
                  "pause receipt mismatch")
            second=actor(root,"detach","second-start")
            check(second["historyAfter"][0]["action"]=="resume","incorrect resume")
            wait_claim(root,2)
            cancelled=actor(root,"cancel")
            check(cancelled["state"]=="cancelled" and
                  cancelled["historyAfter"][0]["operation"]==second["historyAfter"][0]["operation"],
                  "cancellation mismatch")
        else:
            # Only our test-owned deterministic process. The provider is in a
            # bounded sleep, prior to tool use. No guest or executable is active.
            check((root/"worker-1.txt").read_text()==first and child.poll() is None,"owner changed")
            child.kill()
            child.wait(5)
    if root.name=="r":
        with owner(root):
            reopened=actor(root,"inspect","after-interrupt")
            check(reopened["snapshot"]["recoverAllowed"],"recovery unavailable")
            pending=audit(root,project,"interrupted")
            check(any(item["operation_id"]==receipt and item["error_type"]=="operation_interrupted"
                      for item in pending["operations"]),"interruption not recorded")
            result=actor(root,"recover")
            check(result["state"]=="succeeded" and result["progress"]==100,"failed to finish replay")
    expected="succeeded" if root.name=="r" else "cancelled"
    for n in (1,2):
        with owner(root):
            check(actor(root,"inspect",f"reopen-{n}")["snapshot"]["status"]==expected,
                  "terminal state not durable")
            snapshot=audit(root,project,f"terminal-{n}")
            check(not any(item["status"] in {"pending","accepted"} for item in snapshot["operations"]),
                  "unexpected active work")
    db=final_db(root)
    statuses=[a["status"] for a in sorted(db["attempts"],key=lambda a:a["ordinal"])]
    check(len(db["projects"])==len(db["tasks"])==1 and len(statuses)==2,"unexpected task or attempt count")
    check(statuses==["interrupted","passed" if root.name=="r" else "cancelled"],"bad attempt status")
    check(sum(op["command"]=="run" for op in db["control_operations"])==1 and
          sum(op["command"]=="resume" for op in db["control_operations"])==1,"duplicate work")
    tip=db["projects"][0]["integration_tip"]
    repo=root/"r"
    check(not git(repo,"status","--porcelain") and git(repo,"rev-parse","HEAD").decode().strip()==baseline,
          "original worktree changed")
    check(git(repo,"rev-parse","refs/localforge/"+UUID(project).hex+"/integration").decode().strip()==tip,
          "unbound integration")
    if root.name=="r":
        check(len(db["integrations"])==1 and db["integrations"][0]["published_sha"]==tip,"publication mismatch")
        check(git(repo,"diff","--name-only",baseline,tip).decode().strip()==MODULE,"extra files changed")
        check(git(repo,"show",tip+":"+MODULE)==EXPECTED,"published candidate differs")
        check(git(repo,"show",tip+":"+TEST_FILE)==TESTS,"protected tests modified")
        (root/"change.patch").write_bytes(git(repo,"diff",baseline,tip))
        verify(root/"independent",git(repo,"show",tip+":"+MODULE),"7 passed")
    else:
        check(baseline==tip and not db["integrations"],"cancelled work published")
    return {"project":project,"baseline":baseline,"tip":tip,"operation":receipt,"attempts":statuses,
            "observerHistoryCheck":"passed" if observer_state=="interrupted" else "failed",
            "reopens":2,"status":expected,"warning":"Scripted worker and guest responses. Git integration, receipts and independent tests are real."}


def main():
    key=uuid4().hex[:6]
    output=BASE/key
    output.mkdir()
    print("Run",key,flush=True)
    started=time.monotonic()
    result={"id":"P12-DAYS-01","utc":datetime.now(UTC).isoformat(),"provider":"none inside this harness",
            "python":sys.version.split()[0],"externalCalls":0,"apiCost":0,"vmCount":0,
            "appSha256":sha((BUILD/"appSecondBrain.exe").read_bytes()),"actorSha256":sha(ACTOR.read_bytes()),
            "sourceSha256":PIN,"acceptedSha256":sha(EXPECTED),"run":key}
    write(output/"summary.json",result)
    try:
        for name,pin in (("p12-qwen-days.md","85d117fcb4143e1f8d0ac5f4e8ebe79507e83c84e037475039514aa75b1472a6"),
                         ("p12-qwen-unit.txt","e39cc354df211a4eeb5ebd78c7afbb30358ec205d61b91ba99a22bfbf5c2bfae")):
            data=(BUILD/name).read_bytes()
            check(sha(data)==pin,"reviewed Qwen input changed")
            (output/name).write_bytes(data)
            result[name]=pin
        change=(output/"p12-qwen-unit.txt").read_bytes().strip()
        check(change==NEW and ORIGINAL.replace(OLD,change)==EXPECTED,"unexpected candidate")
        check(NEW in (output/"p12-qwen-days.md").read_bytes(),"review does not match accepted candidate")
        verify(output/"baseline",ORIGINAL,"3 failed, 4 passed")
        verify(output/"candidate",EXPECTED,"7 passed")
        result["softwareIndependent"]="baseline failed 3 of 7, candidate passed all 7"
        for name, fn in (("p",production),("r",replay),("c",replay)):
            t0=time.monotonic()
            try:
                result[name]=fn(output/name)
            except Exception as exc:
                result[name]={"error":str(exc),"type":type(exc).__name__}
                print(name,result[name],flush=True)
            result[name]["elapsedMs"]=round((time.monotonic()-t0)*1000)
            write(output/"summary.json",result)
        check(not any("error" in result[k] for k in "prc"),"validation errors")
    finally:
        result["unchangedSource"]=sha(SOURCE.read_bytes())==PIN
        result["elapsedMs"]=round((time.monotonic()-started)*1000)
        write(output/"summary.json",result)
        check(result["unchangedSource"],"source changed")


if __name__=="__main__":
    check(sys.flags.isolated and not sys.flags.optimize and BASE.resolve()==BASE and
          sha(ORIGINAL)==PIN and ORIGINAL.count(OLD)==1, "source or root differs from approved copy")
    if sys.argv[1:]==["--phase12-local-copy"]:
        main()
    elif len(sys.argv)==4 and sys.argv[1]=="--fixture-owner" and re.fullmatch("[0-9a-f]{6}",sys.argv[2]) and sys.argv[3] in {"r","c"}:
        root=BASE/sys.argv[2]/sys.argv[3]
        check(root.resolve()==root and (root/"r"/MODULE).read_bytes()==ORIGINAL and
              (root/"r"/TEST_FILE).read_bytes()==TESTS and os.environ.get("ELLA_PHASE12_COPY")=="P12-DAYS-01",
              "expected isolated fixture repository")
        asyncio.run(fixture_owner(root))
    else:
        raise SystemExit("Pass --phase12-local-copy only for an authorized local validation.")
