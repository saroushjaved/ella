"""M8 reproducible local GPU qualification; no cloud model calls."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

from localforge.models.llama import (
    LLAMA_COMMIT,
    MODEL_ALIAS,
    QWEN_REVISION,
    LlamaServerManager,
    LlamaServerProfile,
    ModelArtifactVerifier,
)
from localforge.models.protocol import (
    CancellationToken,
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRole,
    parse_worker_action,
    worker_action_schema,
)

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "build" / "m8-model" / "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
BIN = ROOT / "build" / "m8-llama-build" / "bin"
CUDA_BIN = ROOT / "build" / "m8-cuda-toolkit" / "bin"
LOGS = ROOT / "logs"


def command_output(command: list[str], *, timeout: int = 60) -> str:
    result = subprocess.run(command, check=True, capture_output=True, text=True,
                            timeout=timeout, encoding="utf-8", errors="replace",
                            env={**os.environ, "PATH": str(CUDA_BIN) + os.pathsep +
                                 str(BIN) + os.pathsep + os.environ.get("PATH", "")})
    return result.stdout.strip()


def inventory() -> dict[str, object]:
    artifact = ModelArtifactVerifier().verify(MODEL)
    gpu = command_output([
        "nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free,power.draw,pstate",
        "--format=csv,noheader",
    ])
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "windows": platform.platform(), "ram_bytes": _ram_bytes(),
        "gpu": gpu, "llama_commit": LLAMA_COMMIT,
        "model_revision": QWEN_REVISION, "model_sha256": artifact.sha256,
        "model_bytes": artifact.byte_length,
        "cuda_compiler": command_output([str(CUDA_BIN / "nvcc.exe"), "--version"]),
        "server_devices": command_output([str(BIN / "llama-server.exe"), "--list-devices"]),
        "sampling": {"temperature": 0.0, "max_output_tokens": 256},
    }


def _ram_bytes() -> int:
    output = command_output(["powershell.exe", "-NoProfile", "-Command",
                             "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"])
    return int(output)


async def structured_smoke(manager: LlamaServerManager) -> dict[str, object]:
    provider = manager.provider()
    health = await provider.health()
    if health.status.value != "healthy":
        raise RuntimeError(f"provider health failed: {health.detail}")
    cases = (
        ("complete", ("Return a complete action with summary 'ready', empty changed_paths, "
                      "empty requested_check_ids and empty risks. Do not call a tool.")),
        ("tool", ("Return a tool action named read_file with arguments path='tracked.txt'. "
                  "Do not return complete.")),
    )
    outcomes = []
    for expected, instruction in cases:
        request = ModelRequest(
            call_id=uuid4(), operation_id=uuid4(), session_id=uuid4(),
            attempt_id=uuid4(), role=ModelRole.WORKER,
            provider=provider.provider, model=MODEL_ALIAS,
            source_hash="0" * 64, context_hash="1" * 64,
            prompt_version="m8-structured-smoke-v1",
            messages=(
                ModelMessage(role=MessageRole.SYSTEM,
                             content="Return exactly one JSON action matching the supplied schema."),
                ModelMessage(role=MessageRole.USER, content=instruction),
            ), response_schema=worker_action_schema(),
            estimated_input_tokens=2048, max_input_tokens=4096,
            max_output_tokens=256, temperature=0.0, timeout_seconds=300,
        )
        started = time.perf_counter()
        response = await provider.complete(request, cancel=CancellationToken())
        action = parse_worker_action(response.content)
        if action.action != expected:
            raise RuntimeError(f"structured smoke returned {action.action}, wanted {expected}")
        outcomes.append({"expected": expected, "action": action.model_dump(mode="json"),
                         "latency_seconds": round(time.perf_counter() - started, 3),
                         "input_tokens": response.usage.input_tokens,
                         "output_tokens": response.usage.output_tokens})
    streaming = await asyncio.to_thread(streaming_latency, manager)
    return {"health": health.status.value, "cases": outcomes,
            "streaming_latency": streaming}


def streaming_latency(manager: LlamaServerManager) -> dict[str, object]:
    """Measure first generated token and peak VRAM with a local SSE request."""

    assert manager.token is not None
    total_vram = int(command_output([
        "nvidia-smi", "--query-gpu=memory.total",
        "--format=csv,noheader,nounits",
    ]).splitlines()[0])
    stop = threading.Event()
    free_samples: list[int] = []

    def sample_vram() -> None:
        while not stop.is_set():
            try:
                free_samples.append(int(command_output([
                    "nvidia-smi", "--query-gpu=memory.free",
                    "--format=csv,noheader,nounits",
                ], timeout=5).splitlines()[0]))
            except (OSError, ValueError, subprocess.CalledProcessError):
                pass
            stop.wait(0.2)

    monitor = threading.Thread(target=sample_vram, daemon=True)
    monitor.start()
    payload = json.dumps({
        "model": MODEL_ALIAS,
        "messages": [{"role": "user", "content":
                      "Write the numbers 1 through 60, separated by commas."}],
        "max_tokens": 128, "temperature": 0.0, "stream": True,
    }).encode("utf-8")
    request = Request(
        f"http://127.0.0.1:{manager.port}/v1/chat/completions",
        data=payload, headers={"Authorization": f"Bearer {manager.token}",
                               "Content-Type": "application/json"},
    )
    started = time.perf_counter()
    first_token: float | None = None
    chunks = 0
    try:
        with urlopen(request, timeout=300) as response:
            for raw in response:
                line = raw.strip()
                if not line.startswith(b"data: ") or line == b"data: [DONE]":
                    continue
                message = json.loads(line[6:])
                choices = message.get("choices", [])
                if choices and choices[0].get("delta", {}).get("content"):
                    if first_token is None:
                        first_token = time.perf_counter() - started
                    chunks += 1
        elapsed = time.perf_counter() - started
    finally:
        stop.set()
        monitor.join(timeout=10)
    if first_token is None:
        raise RuntimeError("streaming smoke returned no generated tokens")
    return {"time_to_first_token_seconds": round(first_token, 3),
            "total_latency_seconds": round(elapsed, 3), "content_chunks": chunks,
            "minimum_free_vram_mib": min(free_samples) if free_samples else None,
            "peak_used_vram_mib":
            total_vram - min(free_samples) if free_samples else None}


def smoke(slots: int) -> dict[str, object]:
    artifact = ModelArtifactVerifier().verify(MODEL)
    manager = LlamaServerManager(
        binary=BIN / "llama-server.exe", model=artifact,
        state_root=LOGS / "m8-server", cuda_bin=CUDA_BIN,
        profile=LlamaServerProfile(slots=slots), port=18080,
    )
    try:
        evidence = manager.start(timeout_seconds=300)
        outcome = asyncio.run(structured_smoke(manager))
        return {
            "profile": {"slots": slots, "context_per_slot": 4096,
                        "gpu_layers": 99, "flash_attention": True,
                        "batch": 512, "microbatch": 128, "fit": False},
            "server": {"pid": evidence.pid, "free_vram_mib": evidence.free_vram_mib,
                       "binary_sha256": evidence.binary_sha256,
                       "log_path": str(evidence.log_path)},
            "structured": outcome,
        }
    finally:
        manager.stop()


def benchmark() -> list[dict[str, object]]:
    results = []
    environment = {**os.environ, "PATH": str(CUDA_BIN) + os.pathsep +
                   str(BIN) + os.pathsep + os.environ.get("PATH", "")}
    for prompt in (512, 2048):
        command = [str(BIN / "llama-bench.exe"), "-m", str(MODEL),
                   "-p", str(prompt), "-n", "128", "-r", "5",
                   "-ngl", "99", "-fa", "1", "-o", "json"]
        started = time.perf_counter()
        completed = subprocess.run(command, cwd=BIN, env=environment, check=False,
                                   capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=1800)
        (LOGS / f"m8-llama-bench-p{prompt}.stdout.json").write_text(
            completed.stdout, encoding="utf-8")
        (LOGS / f"m8-llama-bench-p{prompt}.stderr.log").write_text(
            completed.stderr, encoding="utf-8")
        if completed.returncode:
            raise RuntimeError(f"llama-bench p{prompt} failed: {completed.returncode}")
        results.append({"prompt_tokens": prompt, "generation_tokens": 128,
                        "repetitions": 5, "elapsed_seconds":
                        round(time.perf_counter() - started, 3),
                        "measurements": json.loads(completed.stdout)})
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("inventory", "smoke", "bench"))
    parser.add_argument("--slots", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    LOGS.mkdir(parents=True, exist_ok=True)
    if args.mode == "inventory":
        result = inventory()
    elif args.mode == "smoke":
        result = smoke(args.slots)
    else:
        result = benchmark()
    output = LOGS / f"m8-{args.mode}{'-two-slot' if args.mode == 'smoke' and args.slots == 2 else ''}.json"
    output.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"output": str(output), "result": result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
