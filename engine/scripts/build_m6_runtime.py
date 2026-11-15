"""Build a Git-free, offline Windows Python runtime for M6 from pinned local inputs.

This copies a trusted CPython installation and only pytest's locked dependencies.
It never downloads or executes project code. Refuses to replace an existing image.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tomllib
import zipfile
from importlib import metadata
from pathlib import Path

from localforge.repository.exchange import SnapshotEntry
from localforge.tools.workspace import WorkspaceLimits, scan_workspace, source_tree_hash

PACKAGES = {
    "pytest": "pytest",
    "iniconfig": "iniconfig",
    "packaging": "packaging",
    "pluggy": "pluggy",
    "colorama": "colorama",
}
RUNTIME_LIMITS = WorkspaceLimits(
    max_files=10_000,
    max_file_bytes=256 * 1024 * 1024,
    max_total_bytes=2 * 1024 * 1024 * 1024,
)
RUFF_VERSION = "0.16.8"
RUFF_ARCHIVE_SHA256 = "7985e06caf14b0077cb68da41edbf812e1d9654fe4c144d72b71138e96350129"


def _locked_versions(path: Path) -> dict[str, str]:
    with path.open("rb") as stream:
        document = tomllib.load(stream)
    versions = {
        package["name"]: package["version"]
        for package in document["package"]
        if package["name"] in PACKAGES
    }
    if set(versions) != set(PACKAGES):
        raise RuntimeError("uv.lock lacks one of the fixed pytest runtime packages")
    for name, version in versions.items():
        if metadata.version(name) != version:
            raise RuntimeError(f"installed {name} differs from uv.lock {version}")
    return versions


def _single_distribution(site_packages: Path, name: str, version: str) -> Path:
    choices = tuple(site_packages.glob(f"{name.replace('-', '_')}-*.dist-info"))
    if len(choices) != 1 or choices[0].name.lower() != f"{name}-{version}.dist-info".lower():
        raise RuntimeError(f"expected exactly one installed {name} {version} distribution")
    return choices[0]


def _copy_package(source_site: Path, target_site: Path, name: str, version: str) -> None:
    module = source_site / PACKAGES[name]
    if not module.is_dir():
        raise RuntimeError(f"installed {name} module directory is missing")
    distribution = _single_distribution(source_site, name, version)
    shutil.copytree(module, target_site / module.name)
    shutil.copytree(distribution, target_site / distribution.name)
    if name == "pytest":
        private_module = source_site / "_pytest"
        if not private_module.is_dir():
            raise RuntimeError("installed _pytest package is missing")
        shutil.copytree(private_module, target_site / "_pytest")
        shim = source_site / "py.py"
        if not shim.is_file():
            raise RuntimeError("installed pytest compatibility shim py.py is missing")
        shutil.copy2(shim, target_site / "py.py")


def _inventory(root: Path) -> tuple[tuple[SnapshotEntry, ...], int]:
    tree = scan_workspace(root, limits=RUNTIME_LIMITS, allow_worktree_git_pointer=False)
    entries = tuple(
        SnapshotEntry(
            path=file.path,
            sha256=file.sha256,
            byte_length=file.byte_length,
            mode=file.mode,
        )
        for file in tree.files
    )
    return entries, tree.total_bytes


def _copy_ruff(archive: Path, target: Path) -> str:
    archive_bytes = archive.read_bytes()
    if hashlib.sha256(archive_bytes).hexdigest() != RUFF_ARCHIVE_SHA256:
        raise RuntimeError("Ruff release archive differs from the pinned SHA-256")
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        if len(members) != 1 or members[0].filename != "ruff.exe":
            raise RuntimeError("Ruff archive has an unexpected member inventory")
        if members[0].file_size > 64 * 1024 * 1024:
            raise RuntimeError("Ruff executable exceeds the archive size cap")
        target.parent.mkdir()
        with bundle.open(members[0]) as source, target.open("xb") as destination:
            shutil.copyfileobj(source, destination)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def main() -> int:
    workspace = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--python-root", type=Path,
        default=workspace / ".tools/python/cpython-3.12.12-windows-x86_64-none",
    )
    parser.add_argument("--venv", type=Path, default=workspace / ".venv")
    parser.add_argument("--lock", type=Path, default=workspace / "uv.lock")
    parser.add_argument("--output", type=Path, default=workspace / "build/m6-runtime")
    parser.add_argument(
        "--ruff-archive", type=Path,
        default=workspace / ".cache/downloads/ruff-0.16.8-x64.zip",
    )
    arguments = parser.parse_args()
    python_root = arguments.python_root.resolve(strict=True)
    site = (arguments.venv / "Lib/site-packages").resolve(strict=True)
    output = arguments.output.resolve()
    manifest_path = output.parent / f"{output.name}-manifest.json"
    if output.exists() or manifest_path.exists():
        raise RuntimeError("runtime output or manifest already exists; choose a new output name")
    if sys.version_info[:3] != (3, 12, 12) or sys.platform != "win32":
        raise RuntimeError("this M6 image requires the pinned Windows CPython 3.12.12")
    versions = _locked_versions(arguments.lock.resolve(strict=True))
    ruff_archive = arguments.ruff_archive.resolve(strict=True)
    _inventory(python_root)
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(python_root, output / "python")
    target_site = output / "python/Lib/site-packages"
    for name, version in versions.items():
        _copy_package(site, target_site, name, version)
    ruff_sha256 = _copy_ruff(ruff_archive, output / "ruff/ruff.exe")
    entries, total = _inventory(output)
    if not any(entry.path == "python/python.exe" for entry in entries):
        raise RuntimeError("runtime image lacks python/python.exe")
    image_hash = source_tree_hash(entries)
    manifest = {
        "schema_version": 1,
        "runtime_hash": image_hash,
        "python_version": "3.12.12",
        "packages": versions,
        "ruff_version": RUFF_VERSION,
        "ruff_archive_sha256": RUFF_ARCHIVE_SHA256,
        "ruff_executable_sha256": ruff_sha256,
        "file_count": len(entries),
        "total_bytes": total,
        "entries": [entry.model_dump(mode="json") for entry in entries],
    }
    manifest_bytes = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    print(json.dumps({
        "runtime_root": str(output),
        "manifest": str(manifest_path),
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "runtime_hash": image_hash,
        "file_count": len(entries),
        "total_bytes": total,
        "packages": versions,
        "ruff_version": RUFF_VERSION,
        "ruff_executable_sha256": ruff_sha256,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
