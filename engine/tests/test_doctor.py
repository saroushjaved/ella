import json
import subprocess
import sys
from pathlib import Path

import pytest

from localforge.__main__ import main
from localforge.doctor import (
    COMMON_CHECK_IDS, OUTPUT_LIMIT, WINDOWS_CHECK_IDS, Check, Evidence, _command_check, _dotnet_check,
    _environment_check, _gpu_check, _probe, _python_check, _trusted_which,
    _windows_probe, collect_report,
)


def evidence(stdout="", *, exit_code=0, **kwargs):
    return Evidence(["fake.exe"], "fixture", exit_code=exit_code, stdout=stdout, **kwargs)


@pytest.mark.parametrize("version,bits,machine,status", [
    ((3, 12, 1), 64, "AMD64", "pass"), ((3, 13, 0), 64, "x86_64", "pass"),
    ((3, 11, 9), 64, "AMD64", "block"), ((3, 12, 1), 32, "AMD64", "block"),
    ((3, 12, 1), 64, "ARM64", "block"),
])
def test_python_compatibility(version, bits, machine, status):
    assert _python_check(version, bits, machine).status == status


def test_project_environment_requires_its_own_venv(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='localforge'\n")
    expected = tmp_path / ".venv"
    assert _environment_check(str(expected), "C:/Python", tmp_path).status == "pass"
    foreign = _environment_check(str(tmp_path / "other-venv"), "C:/Python", tmp_path)
    assert foreign.status == "block"
    assert foreign.facts["expected_prefix"] == str(expected.resolve())


def test_project_environment_requires_project_root(tmp_path):
    assert _environment_check(str(tmp_path / ".venv"), "C:/Python", tmp_path).status == "block"


def test_missing_command_does_not_spawn():
    def forbidden(_):
        pytest.fail("Missing command was executed")
    check = _command_check("absent", [], "Install it", "M0", forbidden, lambda _: None)
    assert check.status == "block"
    assert check.action == "Install it"
    assert check.evidence == []


def test_trusted_lookup_rejects_current_directory(monkeypatch, tmp_path):
    rogue = tmp_path / "rogue.exe"
    rogue.write_bytes(b"not executable")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("PATHEXT", ".EXE")
    assert _trusted_which("rogue") is None


@pytest.mark.parametrize("result", [
    evidence("", exit_code=1), evidence("ok", timed_out=True),
    evidence("ok", truncated=True), evidence("ok", error="PermissionError"), evidence(""),
])
def test_unsuccessful_probe_never_passes(result):
    check = _command_check("tool", [], "Fix tool", "M0", lambda _: result, lambda _: "tool.exe")
    assert check.status == "block"


@pytest.mark.parametrize("output,expected", [("8.0.402 [C:/sdk]", "pass"),
    ("10.0.100 [C:/sdk]", "pass"), ("6.0.100 [C:/sdk]", "block"),
    ("Microsoft.NETCore.App 8.0.22 [C:/runtime]", "block"), ("", "block")])
def test_dotnet_runtime_is_not_sdk(output, expected):
    check = Check("dotnet", "pass", "", "", "M6", evidence=[evidence(output)])
    assert _dotnet_check(check).status == expected


def test_gpu_records_all_devices_without_claiming_qualification():
    check = Check("gpu", "pass", "", "", "M8", evidence=[
        evidence("RTX 5060, 8151, 1445, 581.42\nOther, 4000, 1000, 581.42\n")])
    result = _gpu_check(check)
    assert result.status == "warn"
    assert result.facts["gpus"][0]["free_mib"] == 6706
    assert len(result.facts["gpus"]) == 2


@pytest.mark.parametrize("output", ["", "N/A", "GPU, 100, 200, x", "GPU, 100, -1, x", "GPU, N/A, 1, x"])
def test_invalid_gpu_data_fails_closed(output):
    check = Check("gpu", "pass", "", "", "M8", evidence=[evidence(output)])
    assert _gpu_check(check).status == "block"


@pytest.mark.parametrize("output,expected", [
    ('{"state":"Enabled"}', "pass"), ('{"state":"EnablePending"}', "block"),
    ('{"state":"Disabled"}', "block"), ("[]", "block"), ("not json", "block"),
])
def test_windows_feature_states(output, expected):
    check = _windows_probe("windows_sandbox_feature", "fixed script", lambda _: evidence(output), lambda _: "powershell.exe")
    assert check.status == expected


def test_access_denied_is_unknown_capability_not_missing_feature():
    denied = evidence("", exit_code=1, stderr="Access is denied")
    result = _windows_probe("windows_sandbox_feature", "fixed", lambda _: denied, lambda _: "powershell.exe")
    assert result.status == "block"
    assert "could not be inspected" in result.summary
    assert "elevated" in result.action
    assert result.evidence[0].stderr == "Access is denied"


@pytest.mark.parametrize("facts,expected", [
    ({"hypervisor_present": True, "firmware_virtualization": False, "slat": False}, "pass"),
    ({"firmware_virtualization": True, "slat": True}, "pass"),
    ({"firmware_virtualization": True, "slat": False}, "block"),
    ({"hypervisor_present": "true"}, "block"),
])
def test_virtualization_boolean_evidence(facts, expected):
    check = _windows_probe("virtualization", "fixed", lambda _: evidence(json.dumps(facts)), lambda _: "powershell.exe")
    assert check.status == expected


def test_report_has_timestamp_evidence_and_required_stages():
    report = collect_report(system="Linux", which=lambda _: None)
    assert report["schema_version"] == 1
    assert report["captured_at"].endswith("+00:00")
    assert report["ready"] is False
    assert report["development_ready"] is False
    assert all(c["status"] in {"pass", "warn", "block"} for c in report["checks"])
    assert any(c["required_for"] == "M6" for c in report["checks"])
    assert {c["id"] for c in report["checks"]} == COMMON_CHECK_IDS
    assert all(c["action"] for c in report["checks"] if c["status"] == "block")


def test_windows_report_has_complete_unique_inventory():
    report = collect_report(system="Windows", runner=lambda _: evidence(""), which=lambda _: None)
    ids = [check["id"] for check in report["checks"]]
    assert set(ids) == WINDOWS_CHECK_IDS
    assert len(ids) == len(set(ids))


def test_missing_vswhere_never_executes_path_program_named_msvc(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    seen = []
    def runner(argv):
        seen.append(argv)
        return evidence("")
    collect_report(system="Windows", runner=runner,
                   which=lambda name: str(tmp_path / "msvc.exe") if name == "msvc" else None)
    assert not any(argv and argv[0].endswith("msvc.exe") for argv in seen)


def test_no_user_tool_or_shell_string_in_cli():
    with pytest.raises(SystemExit) as caught:
        main(["exec", "echo", "bad"])
    assert caught.value.code == 2


def test_cli_report_and_exit_codes(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr("localforge.__main__.collect_report", lambda: {"ready": False, "checks": []})
    target = tmp_path / "report.json"
    assert main(["doctor", "--output", str(target)]) == 1
    assert json.loads(capsys.readouterr().out) == json.loads(target.read_text())
    with pytest.raises(SystemExit) as caught:
        main(["doctor", "--output", str(target)])
    assert caught.value.code == 2
    monkeypatch.setattr("localforge.__main__.collect_report", lambda: {"ready": True})
    assert main(["doctor"]) == 0


def test_cli_report_io_error_is_a_clean_usage_error(monkeypatch, tmp_path):
    monkeypatch.setattr("localforge.__main__.collect_report", lambda: {"ready": False})
    parent_file = tmp_path / "not-a-directory"
    parent_file.write_text("occupied")
    with pytest.raises(SystemExit) as caught:
        main(["doctor", "--output", str(parent_file / "report.json")])
    assert caught.value.code == 2


def test_probe_timeout_captures_partial_output():
    result = _probe([sys.executable, "-c", "import time; print('started', flush=True); time.sleep(30)"], timeout=1)
    assert result.timed_out
    assert result.error == "timeout"
    assert result.termination is not None
    assert "started" in result.stdout
    assert result.duration_ms < 10000


def test_probe_caps_output_and_records_nonzero_exit():
    result = _probe([sys.executable, "-c", f"import sys; print('x' * {OUTPUT_LIMIT * 2}); sys.exit(3)"])
    assert result.exit_code == 3
    assert result.truncated
    assert len(result.stdout.encode()) <= OUTPUT_LIMIT


def test_probe_spawn_failure_is_evidence(tmp_path):
    result = _probe([str(tmp_path / "not-a-program.exe")])
    assert result.exit_code is None
    assert result.error == "FileNotFoundError"


def test_probe_preserves_arguments_without_shell_expansion():
    value = "a b; $(not-a-command) & echo no"
    result = _probe([sys.executable, "-c", "import sys; print(sys.argv[1])", value])
    assert result.exit_code == 0
    assert result.stdout.strip() == value
