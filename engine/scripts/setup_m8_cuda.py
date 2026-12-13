"""Assemble the approved CUDA 12.8.1 redistributables without changing the driver.

The NVIDIA release manifest supplies exact URLs, lengths, and SHA-256 values.
Only the four packages linked by the pinned llama.cpp CUDA target are needed.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "build" / "cuda-redistrib-12.8.1.json"
MANIFEST_URL = "https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.8.1.json"
MANIFEST_SHA256 = "249e28a83008d711d5f72880541c8be6253f6d61608461de4fcb715554a6cf17"
DOWNLOADS = ROOT / "build" / "m8-cuda-downloads"
TOOLKIT = ROOT / "build" / "m8-cuda-toolkit"
BASE_URL = "https://developer.download.nvidia.com/compute/cuda/redist/"
PACKAGES = ("cuda_cccl", "cuda_cudart", "cuda_nvcc", "libcublas")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def package_info(manifest: dict, name: str) -> tuple[str, int, str]:
    entry = manifest[name]["windows-x86_64"]
    relative = entry["relative_path"]
    parts = PurePosixPath(relative).parts
    if len(parts) != 3 or parts[0] != name or parts[1] != "windows-x86_64":
        raise ValueError(f"unexpected NVIDIA package path: {relative}")
    expected_size = int(entry["size"])
    expected_sha = entry["sha256"]
    if expected_size <= 0 or len(expected_sha) != 64:
        raise ValueError(f"invalid NVIDIA package metadata: {name}")
    return relative, expected_size, expected_sha


def download(name: str, relative: str, size: int, expected_sha: str) -> Path:
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    destination = DOWNLOADS / f"{name}.zip"
    if not destination.exists() or destination.stat().st_size != size:
        subprocess.run(
            ["curl.exe", "--fail", "--location", "--retry", "3",
             "--retry-delay", "5", "--continue-at", "-", "--output",
             str(destination), BASE_URL + relative],
            check=True,
        )
    actual_size = destination.stat().st_size
    actual_sha = sha256(destination)
    if actual_size != size or actual_sha != expected_sha:
        raise ValueError(
            f"{name} failed pinned verification: size={actual_size}, sha256={actual_sha}"
        )
    print(f"verified {name}: {actual_size} bytes, sha256={actual_sha}", flush=True)
    return destination


def extract(archive: Path, name: str, relative_path: str) -> None:
    TOOLKIT.mkdir(parents=True, exist_ok=True)
    expected_root = PurePosixPath(relative_path).name.removesuffix(".zip")
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            if "\\" in member.filename or ":" in member.filename:
                raise ValueError(f"unsafe ZIP path: {member.filename}")
            raw = PurePosixPath(member.filename)
            parts = raw.parts
            if not parts or parts[0] != expected_root:
                raise ValueError(f"unexpected ZIP root: {member.filename}")
            if any(part in {"", ".", ".."} for part in parts) or raw.is_absolute():
                raise ValueError(f"unsafe ZIP path: {member.filename}")
            if member.is_dir() or len(parts) == 1:
                continue
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError(f"ZIP symlink is forbidden: {member.filename}")
            relative = Path(*parts[1:])
            if relative.parts[0] == "LICENSE":
                continue
            target = TOOLKIT / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as source:
                if target.exists():
                    existing = target.read_bytes()
                    incoming = source.read()
                    if existing != incoming:
                        raise ValueError(f"CUDA packages disagree on {relative}")
                else:
                    with target.open("wb") as output:
                        shutil.copyfileobj(source, output, 1024 * 1024)
    print(f"assembled {name} into {TOOLKIT}", flush=True)


def main() -> int:
    if not MANIFEST.is_file():
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl.exe", "--fail", "--location", "--retry", "3",
                        "--output", str(MANIFEST), MANIFEST_URL], check=True)
    if sha256(MANIFEST) != MANIFEST_SHA256:
        raise ValueError("NVIDIA redistributable manifest differs from its approved pin")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("release_label") != "12.8.1":
        raise ValueError("NVIDIA manifest is not CUDA 12.8 Update 1")
    for name in PACKAGES:
        relative, size, expected_sha = package_info(manifest, name)
        extract(download(name, relative, size, expected_sha), name, relative)
    required = (
        TOOLKIT / "bin" / "nvcc.exe",
        TOOLKIT / "include" / "cuda_runtime.h",
        TOOLKIT / "lib" / "x64" / "cudart.lib",
        TOOLKIT / "lib" / "x64" / "cublas.lib",
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise ValueError(f"assembled CUDA toolkit lacks required files: {missing}")
    print(f"CUDA toolkit ready: {TOOLKIT}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
