from __future__ import annotations

from pathlib import Path
import json

import pytest
from pydantic import ValidationError

from localforge.__main__ import main
from localforge.config import Settings
from localforge.errors import ConfigurationError


def test_canonical_defaults_match_approved_capacity_and_supervisor_policy() -> None:
    settings = Settings()

    assert settings.runtime.logical_workers == 2
    assert settings.runtime.inference_slots == 1
    assert settings.context.request_context_tokens == 4096
    assert settings.context.worker_input_tokens == 2816
    assert settings.context.max_output_tokens == 1024
    assert settings.supervisor.model == "gpt-6-astra"
    assert settings.supervisor.max_calls_per_project == 6
    assert settings.supervisor.max_input_tokens_per_call == 20_000
    assert settings.supervisor.max_output_tokens_per_call == 3_000
    assert settings.supervisor.max_project_cost_usd == 3.0
    assert settings.supervisor.max_global_cost_usd_per_day == 10.0
    assert settings.sandbox.network_enabled is False


def test_provider_union_emits_a_discriminator_in_json_schema() -> None:
    schema = json.dumps(Settings.model_json_schema(), sort_keys=True)
    assert '"discriminator"' in schema
    assert '"propertyName": "provider"' in schema


def test_toml_loads_discriminated_provider_and_cli_normalizes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "localforge.toml"
    path.write_text(
        """
state_root = "D:/localforge-state"

[worker]
provider = "openai_compatible"
base_url = "http://127.0.0.1:9000/v1"
model = "local-test-model"
request_timeout_seconds = 30

[reviewer]
provider = "responses"
model = "mock-reviewer"
request_timeout_seconds = 30

[supervisor]
model = "gpt-6-astra"
""".strip(),
        encoding="utf-8",
    )

    settings = Settings.from_toml(path)
    assert settings.worker.provider == "openai_compatible"
    assert settings.reviewer.provider == "responses"
    assert main(["config", "validate", str(path)]) == 0
    assert '"state_root":"D:/localforge-state"' in capsys.readouterr().out


@pytest.mark.parametrize(
    "update",
    [
        {"runtime": {"logical_workers": 1, "inference_slots": 2}},
        {"context": {"request_context_tokens": 4096, "worker_input_tokens": 3000, "max_output_tokens": 1000, "safety_margin_tokens": 256}},
        {"worker": {"provider": "unknown", "model": "x"}},
        {"sandbox": {"network_enabled": True}},
        {"supervisor": {"max_calls_per_project": -1}},
    ],
)
def test_invalid_configuration_fails_closed(update: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate(update)


def test_malformed_and_oversized_toml_fail_closed(tmp_path: Path) -> None:
    malformed = tmp_path / "malformed.toml"
    malformed.write_text("not = [valid", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        Settings.from_toml(malformed)

    oversized = tmp_path / "oversized.toml"
    oversized.write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(ConfigurationError, match="1 MiB"):
        Settings.from_toml(oversized)
