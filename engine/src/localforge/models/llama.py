"""llama.cpp-local specialization of the OpenAI-compatible adapter."""

from __future__ import annotations

import csv
import hashlib
import ipaddress
import json
import os
import re
import secrets
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from pydantic import Field, HttpUrl, field_validator

from localforge.domain._base import SchemaModel, ShortText
from localforge.models.openai_compatible import (
    AsyncHttpJsonTransport,
    ChatCompletionTransport,
    OpenAICompatibleProvider,
)
from localforge.models.profiles import (
    BASELINE_MODEL,
    CANDIDATE_MODEL,
    thinking_for_request,
)

LLAMA_COMMIT = "5f436dddb440a288ee5611d7d1eca564a6aca9f4"
QWEN_REVISION = "13fb94bfda8c8cf22497dc57b78f391a9acb426a"
QWEN_FILENAME = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
QWEN_SHA256 = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
QWEN_BYTES = 4_683_073_536
MODEL_ALIAS = "Qwen2.5-Coder-7B-Instruct-Q4_K_M"


@dataclass(frozen=True, slots=True)
class VerifiedModelArtifact:
    path: Path
    byte_length: int
    sha256: str
    revision: str


class ModelArtifactVerifier:
    """Stream and pin the exact model before any process can load it."""

    def __init__(
        self, *, expected_sha256: str = QWEN_SHA256,
        expected_bytes: int = QWEN_BYTES, revision: str = QWEN_REVISION,
    ) -> None:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256) or expected_bytes <= 0:
            raise ValueError("model artifact pin is invalid")
        self.expected_sha256 = expected_sha256
        self.expected_bytes = expected_bytes
        self.revision = revision

    def verify(self, path: Path) -> VerifiedModelArtifact:
        path = Path(path).absolute()
        if not path.is_file() or path.is_symlink():
            raise ValueError("model artifact must be a regular non-symlink file")
        before = path.stat()
        if before.st_size != self.expected_bytes:
            raise ValueError("model artifact size differs from the approved pin")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while block := stream.read(4 * 1024 * 1024):
                digest.update(block)
        after = path.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (
            after.st_size, after.st_mtime_ns, after.st_ino
        ):
            raise ValueError("model artifact changed during verification")
        observed = digest.hexdigest()
        if observed != self.expected_sha256:
            raise ValueError("model artifact SHA-256 differs from the approved pin")
        return VerifiedModelArtifact(path, before.st_size, observed, self.revision)


@dataclass(frozen=True, slots=True)
class LlamaServerProfile:
    """Explicit one-slot default and unpromoted two-slot qualification profile."""

    slots: int = 1
    context_per_slot: int = 4096
    gpu_layers: int = 99

    def __post_init__(self) -> None:
        legacy = self.slots in {1, 2} and self.context_per_slot == 4096
        candidate = (self.slots, self.context_per_slot, self.gpu_layers) == (1,8192,23)
        if not (legacy or candidate):
            raise ValueError("M8 permits only explicit 4096-token one/two-slot profiles")
        if not 0 <= self.gpu_layers <= 99:
            raise ValueError("GPU layer count is outside the M8 diagnostic range")

    def arguments(
        self, *, model_path: Path, port: int, api_key_file: Path,
    ) -> tuple[str, ...]:
        if not 1 <= port <= 65535:
            raise ValueError("llama.cpp port is invalid")
        arguments = (
            "--model", str(model_path), "--alias", MODEL_ALIAS,
            "--host", "127.0.0.1", "--port", str(port),
            "--api-key-file", str(api_key_file),
            "--parallel", str(self.slots),
            "--ctx-size", str(self.context_per_slot * self.slots),
            "--flash-attn", "on", "--n-gpu-layers", str(self.gpu_layers),
            "--batch-size", "512", "--ubatch-size", "128",
            "--no-context-shift", "--fit", "off", "--no-cache-prompt",
            "--cors-origins", "localhost",
        )
        if self.slots == 2:
            arguments += ("--kv-unified", "--kv-unified-per-slot", "4096")
        return arguments


@dataclass(frozen=True, slots=True)
class LlamaServerEvidence:
    pid: int
    port: int
    slots: int
    context_per_slot: int
    free_vram_mib: int
    binary_sha256: str
    log_path: Path


def effective_server_limits(log_text: str) -> tuple[int, int, bool]:
    matches = re.findall(
        r"initializing, n_slots = (\d+), n_ctx_slot = (\d+), kv_unified = '(true|false)'",
        log_text,
    )
    if not matches:
        raise ValueError("llama.cpp did not report effective slot/context limits")
    slots, context, unified = matches[-1]
    return int(slots), int(context), unified == "true"


class LlamaServerManager:
    """Own one pinned local server process; never expose tools or a public bind."""

    def __init__(
        self, *, binary: Path, model: VerifiedModelArtifact,
        state_root: Path, cuda_bin: Path,
        profile: LlamaServerProfile | None = None,
        port: int = 8080,
    ) -> None:
        self.binary = Path(binary).resolve()
        self.model = model
        self.state_root = Path(state_root).resolve()
        self.cuda_bin = Path(cuda_bin).resolve()
        self.profile = profile or LlamaServerProfile()
        if model.sha256 == CANDIDATE_MODEL.sha256 and (
            self.profile.slots,self.profile.context_per_slot,self.profile.gpu_layers
        ) != (1,CANDIDATE_MODEL.context,CANDIDATE_MODEL.gpu_layers):
            raise ValueError('candidate artifact requires its approved launch profile')
        if self.profile.context_per_slot == CANDIDATE_MODEL.context and (
            model.sha256 != CANDIDATE_MODEL.sha256 or model.byte_length != CANDIDATE_MODEL.byte_length
            or model.revision != CANDIDATE_MODEL.revision
        ):
            raise ValueError('candidate launch profile does not match the verified artifact')
        self.model_alias = CANDIDATE_MODEL.alias if model.sha256 == CANDIDATE_MODEL.sha256 else BASELINE_MODEL.alias
        self.port = port
        self.process: subprocess.Popen[bytes] | None = None
        self.token: str | None = None
        self.token_file: Path | None = None
        self.log_path: Path | None = None
        self._log_stream = None

    @staticmethod
    def _private_key_file(path: Path, token: str) -> None:
        with path.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(token + "\n")
        if os.name == "nt":
            identity = subprocess.run(
                ["whoami.exe", "/user", "/fo", "csv", "/nh"],
                check=True, capture_output=True, text=True,
            )
            sid = next(csv.reader(identity.stdout.splitlines()))[1]
            subprocess.run(
                ["icacls.exe", str(path), "/inheritance:r", "/grant:r",
                 f"*{sid}:F", "*S-1-5-18:F"],
                check=True, capture_output=True, text=True,
            )
        else:
            path.chmod(0o600)

    @staticmethod
    def _free_vram_mib() -> int:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            check=True, capture_output=True, text=True, timeout=15,
        )
        return int(result.stdout.splitlines()[0].strip())

    def _model_ready(self) -> bool:
        assert self.token is not None
        request = Request(
            f"http://127.0.0.1:{self.port}/v1/models",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        try:
            with urlopen(request, timeout=2) as response:
                payload = json.load(response)
        except (OSError, URLError, ValueError):
            return False
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            return False
        return any(
            isinstance(item, dict) and item.get("id") == self.model_alias
            for item in payload.get("data", [])
        )

    def start(self, *, timeout_seconds: int = 180) -> LlamaServerEvidence:
        if self.process is not None:
            raise RuntimeError("llama.cpp server is already owned by this manager")
        if not self.binary.is_file() or not (self.cuda_bin / "cudart64_12.dll").is_file():
            raise FileNotFoundError("pinned llama.cpp binary or CUDA runtime is missing")
        if not 1 <= timeout_seconds <= 600:
            raise ValueError("server startup timeout is outside policy")
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.token = secrets.token_urlsafe(32)
        identity = secrets.token_hex(8)
        self.token_file = self.state_root / f"llama-key-{identity}.txt"
        self.log_path = self.state_root / f"llama-server-{identity}.log"
        try:
            self._private_key_file(self.token_file, self.token)
            self._log_stream = self.log_path.open("wb")
            environment = os.environ.copy()
            environment["PATH"] = str(self.cuda_bin) + os.pathsep + environment.get("PATH", "")
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            arguments = list(self.profile.arguments(
                    model_path=self.model.path, port=self.port,
                    api_key_file=self.token_file,
                ))
            arguments[arguments.index('--alias')+1] = self.model_alias
            if self.model_alias == CANDIDATE_MODEL.alias:
                arguments += ['--chat-template-kwargs','{"enable_thinking":true}',
                    '--reasoning-budget',str(CANDIDATE_MODEL.thinking_budget)]
            self.process = subprocess.Popen(
                [str(self.binary), *arguments],
                cwd=self.binary.parent, env=environment,
                stdin=subprocess.DEVNULL, stdout=self._log_stream,
                stderr=subprocess.STDOUT, creationflags=flags,
            )
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"llama.cpp exited during startup; inspect {self.log_path}")
                if self._model_ready():
                    log_text = self.log_path.read_text(encoding="utf-8", errors="replace")
                    slots, context, unified = effective_server_limits(log_text)
                    if slots != self.profile.slots or context != self.profile.context_per_slot:
                        raise RuntimeError("llama.cpp effective slot/context limits differ from policy")
                    if self.profile.slots == 2 and not unified:
                        raise RuntimeError("two-slot qualification did not enable unified KV")
                    free = self._free_vram_mib()
                    if free < 512:
                        raise RuntimeError("post-load free VRAM is below the 512 MiB gate")
                    return LlamaServerEvidence(
                        pid=self.process.pid, port=self.port, slots=slots,
                        context_per_slot=context, free_vram_mib=free,
                        binary_sha256=self._binary_sha256(),
                        log_path=self.log_path,
                    )
                time.sleep(0.5)
            raise TimeoutError(f"llama.cpp did not become ready; inspect {self.log_path}")
        except BaseException:
            self.stop()
            raise

    def _binary_sha256(self) -> str:
        digest = hashlib.sha256()
        with self.binary.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                digest.update(block)
        return digest.hexdigest()

    def stop(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                subprocess.run(
                    ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                    check=False, capture_output=True, timeout=15,
                )
        self.process = None
        if self._log_stream is not None:
            self._log_stream.close()
            self._log_stream = None
        if self.token_file is not None:
            self.token_file.unlink(missing_ok=True)
        self.token = None

    def provider(self) -> OpenAICompatibleProvider:
        if self.process is None or self.process.poll() is not None or self.token is None:
            raise RuntimeError("local llama.cpp server is not running")
        return build_llama_provider(LlamaCppEndpoint(
            base_url=f"http://127.0.0.1:{self.port}/v1",
            model=self.model_alias, bearer_token=self.token,
        ))


class LlamaCppEndpoint(SchemaModel):
    base_url: HttpUrl = HttpUrl("http://127.0.0.1:8080/v1")
    model: ShortText = "Qwen2.5-Coder-7B-Instruct-Q4_K_M"
    bearer_token: str = Field(min_length=16, max_length=4096)
    request_timeout_seconds: int = Field(default=300, ge=1, le=3600)

    @field_validator("base_url")
    @classmethod
    def endpoint_is_loopback_http(cls, value: HttpUrl) -> HttpUrl:
        parsed = urlsplit(str(value))
        try:
            address = ipaddress.ip_address(parsed.hostname or "")
        except ValueError as exc:
            raise ValueError("llama.cpp endpoint must use a literal loopback address") from exc
        if parsed.scheme != "http" or not address.is_loopback:
            raise ValueError("llama.cpp endpoint must use plain HTTP on loopback")
        return value

    @field_validator("bearer_token")
    @classmethod
    def token_is_header_safe(cls, value: str) -> str:
        if "\r" in value or "\n" in value:
            raise ValueError("llama.cpp bearer token must be header-safe")
        return value


class LlamaCppProvider(OpenAICompatibleProvider):
    """Keep constrained worker steps within their explicit profile budget."""

    def _request_options(self, request):
        options = dict(super()._request_options(request))
        if self.model != CANDIDATE_MODEL.alias:
            return options
        enabled = thinking_for_request(request) is not False
        options['chat_template_kwargs'] = {'enable_thinking':enabled}
        if enabled:
            options['reasoning_budget_tokens'] = CANDIDATE_MODEL.thinking_budget
        else:
            # Explicit template mode avoids the pinned server's failed
            # zero-budget reasoning transition observed in the live probe.
            options.pop('reasoning_budget_tokens',None)
        return options


def build_llama_provider(
    endpoint: LlamaCppEndpoint,
    *,
    transport: ChatCompletionTransport | None = None,
    clock: Callable[[], datetime] | None = None,
) -> OpenAICompatibleProvider:
    """Build the adapter only; process/model installation remains M8 scope."""

    spec = CANDIDATE_MODEL if endpoint.model == CANDIDATE_MODEL.alias else BASELINE_MODEL
    options = {'cache_prompt':False,'repeat_penalty':spec.repeat_penalty,'repeat_last_n':256}
    for key in ('top_p','top_k','min_p','presence_penalty','seed'):
        if (value := getattr(spec,key)) is not None:
            options[key] = value
    return LlamaCppProvider(
        base_url=str(endpoint.base_url),
        model=endpoint.model,
        transport=transport or AsyncHttpJsonTransport(),
        bearer_token=endpoint.bearer_token,
        provider_name="openai_compatible",
        # Keep each model's measured sampler explicit. Baseline defaults retain
        # their repetition guard; candidate parameters are separately pinned.
        provider_options=options,
        health_timeout_seconds=min(endpoint.request_timeout_seconds, 10),
        clock=clock,
    )
