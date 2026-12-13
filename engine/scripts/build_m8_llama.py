"""Build the approved llama.cpp pin with workspace-local CUDA 12.8.1."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "build" / "m8-llama-source"
BUILD = ROOT / "build" / "m8-llama-build"
CUDA = ROOT / "build" / "m8-cuda-toolkit"
LOG = ROOT / "logs" / "m8-llama-build.log"
PIN = "5f436dddb440a288ee5611d7d1eca564a6aca9f4"
VS = Path(r"C:\Program Files\Microsoft Visual Studio\18\Community")
VSDEVCMD = VS / "Common7" / "Tools" / "VsDevCmd.bat"
CMAKE = VS / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "CMake" / "bin" / "cmake.exe"
NINJA = VS / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "Ninja" / "ninja.exe"


def developer_environment() -> dict[str, str]:
    BUILD.mkdir(parents=True, exist_ok=True)
    bootstrap = BUILD / "m8-developer-environment.cmd"
    bootstrap.write_text(
        '@echo off\r\n'
        f'call "{VSDEVCMD}" -arch=x64 -host_arch=x64 -vcvars_ver=14.29 >nul\r\n'
        'if errorlevel 1 exit /b 1\r\nset\r\n', encoding="ascii",
    )
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", str(bootstrap)],
        check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError(f"VsDevCmd failed ({result.returncode}): {result.stdout}\n{result.stderr}")
    environment = os.environ.copy()
    for line in result.stdout.splitlines():
        if "=" in line and not line.startswith("="):
            name, value = line.split("=", 1)
            environment[name] = value
    environment["PATH"] = str(CUDA / "bin") + os.pathsep + environment["PATH"]
    environment["CUDA_PATH"] = str(CUDA)
    return environment


def run(command: list[str], environment: dict[str, str], log) -> None:
    print("$ " + subprocess.list2cmdline(command), file=log, flush=True)
    print("$ " + subprocess.list2cmdline(command), flush=True)
    result = subprocess.run(
        command, cwd=ROOT, env=environment,
        stdout=log, stderr=subprocess.STDOUT, check=False,
    )
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, command)


def main() -> int:
    revision = subprocess.check_output(
        ["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True,
    ).strip()
    if revision != PIN:
        raise RuntimeError(f"llama.cpp source is not the approved commit: {revision}")
    for required in (VSDEVCMD, CMAKE, NINJA, CUDA / "bin" / "nvcc.exe"):
        if not required.is_file():
            raise FileNotFoundError(required)
    environment = developer_environment()
    BUILD.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("w", encoding="utf-8") as log:
        print(f"approved_llama_commit={revision}", file=log, flush=True)
        run([str(CMAKE), "-S", str(SOURCE), "-B", str(BUILD),
             "-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={NINJA}",
             "-DCMAKE_BUILD_TYPE=Release", "-DGGML_CUDA=ON",
             "-DCMAKE_CUDA_ARCHITECTURES=120",
             f"-DCMAKE_CUDA_COMPILER={CUDA / 'bin' / 'nvcc.exe'}",
             f"-DCUDAToolkit_ROOT={CUDA}",
             "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_CURL=OFF",
             "-DLLAMA_BUILD_UI=OFF", "-DLLAMA_USE_PREBUILT_UI=OFF"], environment, log)
        run([str(CMAKE), "--build", str(BUILD), "--target",
             "llama-server", "llama-bench", "--parallel", "12"], environment, log)
    print(f"Build completed; log: {LOG}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
