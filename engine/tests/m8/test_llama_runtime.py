from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

from localforge.models.llama import (
    LlamaServerProfile,
    ModelArtifactVerifier,
    effective_server_limits,
)
from localforge.models.protocol import worker_action_schema
from scripts import setup_m8_cuda


def test_model_pin_rejects_wrong_size_or_hash(tmp_path: Path) -> None:
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"approved fixture")
    pinned = ModelArtifactVerifier(
        expected_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
        expected_bytes=model.stat().st_size, revision="test-revision",
    )
    artifact = pinned.verify(model)
    assert artifact.path == model.absolute()
    assert artifact.sha256 == pinned.expected_sha256
    model.write_bytes(b"short")
    with pytest.raises(ValueError, match="size differs"):
        pinned.verify(model)
    model.write_bytes(b"tampered fixture")
    with pytest.raises(ValueError, match="SHA-256 differs"):
        pinned.verify(model)


def test_server_profiles_are_explicit_and_effective_limits_are_checked(tmp_path: Path) -> None:
    model = tmp_path / "model.gguf"
    token = tmp_path / "key.txt"
    one = LlamaServerProfile().arguments(model_path=model, port=8080, api_key_file=token)
    assert one[one.index("--parallel") + 1] == "1"
    assert one[one.index("--ctx-size") + 1] == "4096"
    assert "--fit" in one and one[one.index("--fit") + 1] == "off"
    assert "--kv-unified" not in one
    two = LlamaServerProfile(slots=2).arguments(
        model_path=model, port=8081, api_key_file=token,
    )
    assert two[two.index("--ctx-size") + 1] == "8192"
    assert two[-3:] == ("--kv-unified", "--kv-unified-per-slot", "4096")
    assert effective_server_limits(
        "server_context: initializing, n_slots = 2, n_ctx_slot = 4096, kv_unified = 'true'"
    ) == (2, 4096, True)
    with pytest.raises(ValueError, match="did not report"):
        effective_server_limits("unrelated startup text")
    with pytest.raises(ValueError, match="one/two-slot"):
        LlamaServerProfile(slots=3)


def test_cuda_zip_rejects_path_escape(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(setup_m8_cuda, "TOOLKIT", tmp_path / "toolkit")
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("cuda_nvcc-windows-x86_64-12.8.93-archive/../escape", "x")
    with pytest.raises(ValueError, match="unsafe ZIP path"):
        setup_m8_cuda.extract(
            archive, "cuda_nvcc",
            "cuda_nvcc/windows-x86_64/cuda_nvcc-windows-x86_64-12.8.93-archive.zip",
        )
    assert not (tmp_path / "escape").exists()


def test_worker_grammar_requires_action_discriminator() -> None:
    schema = worker_action_schema()
    assert "action" in schema["$defs"]["ToolAction"]["required"]
    assert "action" in schema["$defs"]["CompletionAction"]["required"]
    assert {"changed_paths", "requested_check_ids", "risks"}.issubset(
        schema["$defs"]["CompletionAction"]["required"]
    )
