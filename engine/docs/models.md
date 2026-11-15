# LocalForge M8 local model qualification

The approved baseline is a native Windows llama.cpp server at commit
`5f436dddb440a288ee5611d7d1eca564a6aca9f4` (`b10948`), built with CUDA
12.8 Update 1 and CUDA architecture 120. It serves
`Qwen/Qwen2.5-Coder-7B-Instruct-GGUF` revision
`13fb94bfda8c8cf22497dc57b78f391a9acb426a`, file
`qwen2.5-coder-7b-instruct-q4_k_m.gguf`, SHA-256
`509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`
and exact length 4,683,073,536 bytes. `ModelArtifactVerifier` checks the entire
file before llama.cpp may load it. The server binds only to `127.0.0.1`, uses
a fresh bearer token held in an ACL-restricted local file, and is shut down by
its owner. No cloud inference is part of M8.

The reproducible workspace-local preparation commands from the repository
root are:

```powershell
git clone https://github.com/ggml-org/llama.cpp.git build\m8-llama-source
git -C build\m8-llama-source checkout --detach 5f436dddb440a288ee5611d7d1eca564a6aca9f4
& .\.venv\Scripts\python.exe scripts\setup_m8_cuda.py
New-Item -ItemType Directory -Force build\m8-model | Out-Null
curl.exe --fail --location --retry 3 --continue-at - --output build\m8-model\qwen2.5-coder-7b-instruct-q4_k_m.gguf 'https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf'
& .\.venv\Scripts\python.exe -c "from pathlib import Path; from localforge.models.llama import ModelArtifactVerifier; print(ModelArtifactVerifier().verify(Path('build/m8-model/qwen2.5-coder-7b-instruct-q4_k_m.gguf')))"
& .\.venv\Scripts\python.exe scripts\build_m8_llama.py
```

The CUDA setup script fetches NVIDIA's 12.8.1 redistributable manifest and
verifies its pinned SHA-256, then verifies each downloaded CCCL, cudart, nvcc,
and cuBLAS archive. It does not replace the display driver. The build script
requires the installed Visual Studio 2026 Community MSVC 14.29 toolset, CMake,
and Ninja at their current local paths. It checks the llama.cpp source commit
before configuring `GGML_CUDA=ON` and `CMAKE_CUDA_ARCHITECTURES=120`. Optional
upstream web UI downloads are disabled. Its full log is
`logs/m8-llama-build.log`.

The qualified default is one decoding slot and 4096 tokens per slot with
flash attention on, 99 GPU layers, batch 512, microbatch 128, context shifting
off, automatic memory fit off, and at least 512 MiB post-load free VRAM. The
two-slot profile is only a test configuration: 8192 total context,
`--parallel 2 --kv-unified --kv-unified-per-slot 4096`. The manager checks the
effective slot/context values in the server startup log, plus live free VRAM.
It does not switch to two slots automatically.

Qualification commands:

```powershell
& .\.venv\Scripts\python.exe scripts\hardware_benchmark.py inventory
& .\.venv\Scripts\python.exe scripts\hardware_benchmark.py smoke
& .\.venv\Scripts\python.exe scripts\hardware_benchmark.py smoke --slots 2
& .\.venv\Scripts\python.exe scripts\hardware_benchmark.py bench
& .\.venv\Scripts\python.exe scripts\m8_e2e.py --start-index 7 --tasks 3 --continue-on-failure
& .\.venv\Scripts\python.exe scripts\m8_e2e.py --start-index 11 --tasks 27 --continue-on-failure
& .\.venv\Scripts\python.exe scripts\m8_e2e.py --summary-only
```

The end-to-end script uses the real M7 conductor, Qwen provider, Git candidate
and integration, and the M6 Windows Sandbox with the pinned offline Python
runtime. Each trial creates its own repository and protected test contract.
Its generated code is not executed on the host. Model/tool exchanges and
trial outcomes are written under `logs/`; trial state is under ignored
`build/m8-e2e-state/`. Do not rerun an existing trial index; resume at the
next unused index. `progress.md` records the current index and pending process.

Measurements on 2026-09-23/24, Windows build 26200, RTX 5060 (8151 MiB), driver
581.42, MSVC 19.29.30159 and CUDA compiler 12.8.93:

| Measurement | Result |
| --- | ---: |
| `llama-bench` prompt 512, five runs | 3218.10 ± 36.68 tokens/s |
| `llama-bench` prompt 2048, five runs | 3153.40 ± 16.68 tokens/s |
| `llama-bench` generation 128 after prompt 512, five runs | 71.96 ± 0.55 tokens/s |
| `llama-bench` generation 128 after prompt 2048, five runs | 72.55 ± 0.12 tokens/s |
| One-slot cold-start post-load free VRAM | 1393 MiB |
| One-slot streaming first token / total latency | 0.040 s / 1.752 s |
| One-slot minimum streaming free VRAM | 1408 MiB |
| Two-slot cold-start post-load free VRAM | 1317 MiB |
| Two-slot streaming first token / total latency | 0.041 s / 1.802 s |
| Two-slot minimum streaming free VRAM | 1274 MiB |
| One-slot protected end-to-end tasks | 30/30 passed; 0 provider errors |
| End-to-end task duration | 98.938 s mean; 92.224–119.035 s |
| Lowest one-slot post-load free VRAM across the task run | 1156 MiB |

The raw measurements are in `logs/m8-bench.json`, with the build/GPU inventory
in `logs/m8-inventory.json`. Structured JSON and tool-envelope smoke results
are in `logs/m8-smoke.json` and `logs/m8-smoke-two-slot.json`. The final
30-task record is `logs/m8-qualification-summary.json`: 30 passed, 0 failed,
120 schema-valid model responses, no provider error, no Astra call, and no
missing qualification index. Trial 10 was interrupted before a signed Sandbox
result and was excluded; the counted set is 7–9 and 11–37.

The two-slot profile remains unpromoted. Its smoke passed the 8K total-context
and VRAM gates, but its single-stream latency was slightly slower and no
30-task two-slot comparison demonstrated the required 10% throughput gain.
The deterministic one-slot profile therefore remains the supported default.
