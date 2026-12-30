"""Build the Windows x64 release on Linux. Every downloaded runtime is hash-checked."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

PACKAGING = Path(__file__).resolve().parent
ROOT = PACKAGING.parent
PYTHON = "3.13.17"
PY_HASH = "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"
LOCK = PACKAGING / "windows.lock"
QT = {
    "QtCore.pyd",
    "QtGui.pyd",
    "QtWidgets.pyd",
    "QtNetwork.pyd",
    "pyside6.abi3.dll",
    "Qt6Core.dll",
    "Qt6Gui.dll",
    "Qt6Widgets.dll",
    "Qt6Network.dll",
    "plugins/platforms/qwindows.dll",
    "plugins/platforms/qoffscreen.dll",
    "plugins/styles/qmodernwindowsstyle.dll",
    "plugins/imageformats/qico.dll",
    "plugins/imageformats/qjpeg.dll",
}


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(cache, offline):
    cache.mkdir(exist_ok=True, parents=True)
    runtime = cache / "python.nupkg"
    if not offline:
        if not runtime.exists():
            url = f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg"
            with urllib.request.urlopen(url, timeout=100) as response, runtime.open("wb") as dest:
                shutil.copyfileobj(response, dest)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "download",
                "--only-binary=:all:",
                "--platform",
                "win_amd64",
                "--python-version",
                "3.13",
                "--abi",
                "cp313",
                "--implementation",
                "cp",
                "--no-deps",
                "--require-hashes",
                "--dest",
                cache,
                "-r",
                LOCK,
            ],
            check=True,
        )
    if sha(runtime) != PY_HASH:
        raise ValueError("Unexpected Python runtime. Clear the build cache and retry.")
    packages = []
    for line in LOCK.read_text().splitlines():
        pin, digest = line.split(" --hash=sha256:")
        name, version = pin.split("==")
        wheel = next((w for w in cache.glob(f"{name}-{version}-*.whl") if sha(w) == digest), None)
        if not wheel:
            raise ValueError(f"Missing verified Windows wheel for {pin}")
        packages.append(wheel)
    return runtime, packages


def install_file(archive, info, name, target):
    parts = PurePosixPath(name).parts
    if not parts or ".." in parts or "\\" in name or ":" in name or name.startswith("/"):
        raise ValueError(f"Unexpected archive entry {name!r}")
    path = target / name
    path.parent.mkdir(exist_ok=True, parents=True)
    with archive.open(info) as source, path.open("xb") as output:
        shutil.copyfileobj(source, output)


def need_file(name):
    # Retain upstream licenses and distribution metadata. No pip, tests, UI designer,
    # optional video codecs, development headers or unrelated Qt modules.
    if ".dist-info/" in name or "license" in name.lower():
        return True
    if name.startswith("PySide6/"):
        rel = name.split("/", 1)[1]
        return rel in QT or (rel.endswith(".py") and rel.startswith(("_", "support/")))
    if name.startswith(
        (
            "cv2/opencv_videoio_ffmpeg",
            "cv2/data/",
            "numpy/_core/include/",
            "onnxruntime/tools/",
            "onnxruntime/transformers/",
            "onnxruntime/quantization/",
        )
    ):
        return False
    return not name.endswith((".pyc", ".pyi", ".lib", ".h", ".hpp", ".pxd")) and not (
        {"test", "tests", "__pycache__"} & set(PurePosixPath(name).parts)
    )


def assemble(stage, runtime, packages):
    app = stage / "ELLA"
    python = app / "runtime"
    site = python / "Lib/site-packages"
    site.mkdir(parents=True)
    with ZipFile(runtime) as archive:
        for item in archive.infolist():
            if not item.filename.startswith("tools/") or item.is_dir():
                continue
            name = item.filename[6:]
            if name.startswith(
                (
                    "include/",
                    "libs/",
                    "Scripts/",
                    "Lib/site-packages/",
                    "Lib/test/",
                    "Lib/ensurepip/",
                    "Lib/idlelib/",
                    "Lib/tkinter/",
                    "Lib/venv/",
                )
            ):
                continue
            if need_file(name):
                install_file(archive, item, name, python)
    (python / "python313._pth").write_text(".\nDLLs\nLib\nLib/site-packages\nimport site\n")
    for package in packages:
        with ZipFile(package) as archive:
            for item in archive.infolist():
                name = item.filename
                if ".data/" in name:
                    raise ValueError(f"Non-flat wheel {package.name} requires a layout review.")
                if not item.is_dir() and need_file(name):
                    install_file(archive, item, name, site)
    for dll in (site / "shiboken6").glob("*140*.dll"):
        shutil.copy2(dll, python)
    shutil.copytree(
        ROOT / "ella", site / "ella", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    shutil.copytree(PACKAGING / "licenses", app / "licenses")
    shutil.copy2(LOCK, app / "licenses")
    shutil.copy2(ROOT / "LICENSE", app / "LICENSE.txt")
    shutil.copy2(ROOT / "docs/Quickstart.md", app / "Quickstart.md")
    shutil.copy2(ROOT / "docs/MCP.md", app / "MCP.md")
    for name in ("launcher.c", "launcher.rc", "setup.nsi"):
        shutil.copy2(PACKAGING / name, stage)
    shutil.copy2(ROOT / "ella/ella.ico", stage)
    cc = shutil.which("x86_64-w64-mingw32-gcc-win32") or "x86_64-w64-mingw32-gcc"
    subprocess.run(
        [
            "x86_64-w64-mingw32-windres",
            "--preprocessor=" + cc,
            "--preprocessor-arg=-E",
            "--preprocessor-arg=-xc",
            "--preprocessor-arg=-DRC_INVOKED",
            "launcher.rc",
            "-O",
            "coff",
            "-o",
            "launcher.o",
        ],
        cwd=stage,
        check=True,
    )
    subprocess.run(
        [
            cc,
            "-Os",
            "-municode",
            "-mwindows",
            "-s",
            "-Wall",
            "launcher.c",
            "launcher.o",
            "-o",
            "ELLA/ELLA.exe",
        ],
        cwd=stage,
        check=True,
    )
    return app


def package(stage, app, destination):
    files = sorted(x for x in app.rglob("*") if x.is_file())
    total = sum(f.stat().st_size for f in files)

    def install_path(f):
        rel = f.relative_to(app).as_posix().replace("/", "\\").replace("$", "$$")
        return '"$INSTDIR\\' + rel + '"'

    remove = ["Delete " + install_path(f) for f in files]
    remove.extend(
        "RMDir " + install_path(d) for d in sorted(app.rglob("*"), reverse=True) if d.is_dir()
    )
    (stage / "remove.nsh").write_text("\n".join(remove) + "\n", encoding="utf-8-sig")
    print(f"Bundled {len(files)} files ({total // 2**20} MiB). Building installer.", flush=True)
    subprocess.run(
        ["makensis", "-V2", f"-DSIZE_KB={total // 1024}", "setup.nsi"], cwd=stage, check=True
    )
    portable = stage / "ELLA-Portable.zip"
    with ZipFile(portable, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, path.relative_to(stage))
    with ZipFile(portable) as archive:
        if archive.testzip() is not None:
            raise ValueError("Portable ZIP verification failed.")
    destination.mkdir(exist_ok=True, parents=True)
    sums = []
    for artifact in [stage / "ELLA-Setup.exe", portable]:
        digest = sha(artifact)
        target = destination / artifact.name
        shutil.copy2(artifact, target)
        if sha(target) != digest:
            raise IOError("Artifact integrity error")
        sums.append(digest + "  " + target.name)
    (destination / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="ascii")
    print("\n".join(sums), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "build/cache")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--stage", type=Path, help="Keep staging directory at a new path for inspection."
    )
    options = parser.parse_args()
    runtime, packages = fetch(options.cache, options.offline)
    with tempfile.TemporaryDirectory(prefix="ella-") as temp:
        stage = options.stage.resolve() if options.stage else Path(temp)
        if options.stage:
            stage.mkdir()
        app = assemble(stage, runtime, packages)
        package(stage, app, options.out)


if __name__ == "__main__":
    main()
