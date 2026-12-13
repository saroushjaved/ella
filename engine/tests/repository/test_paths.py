from __future__ import annotations

import hashlib
import os
import subprocess
import unicodedata
from pathlib import Path

import pytest

from localforge.errors import PathSecurityError
from localforge.security import paths as path_security
from localforge.security.paths import (
    canonical_windows_key,
    copy_verified_regular_file,
    inspect_directory,
    inspect_regular_file,
    path_is_within_scope,
    validate_path_set,
    validate_relative_path,
)


@pytest.mark.parametrize(
    "path",
    [
        "../secret.txt",
        "src/../secret.txt",
        "./src/main.py",
        "src//main.py",
        "/absolute.txt",
        "//server/share.txt",
        r"C:\absolute.txt",
        r"src\main.py",
        "src/data:stream",
        ".git/config",
        "src/.GIT/index",
        "git~1/config",
        ".git~12/config",
        "CON",
        "con.txt",
        "src/COM1.log",
        "src/LPT¹.txt",
        "src/trailing.",
        "src/trailing ",
        "src/question?.txt",
        "src/control\x01.txt",
        unicodedata.normalize("NFD", "café.txt"),
    ],
)
def test_relative_path_rejects_windows_alias_and_escape_forms(path: str) -> None:
    with pytest.raises(PathSecurityError):
        validate_relative_path(path)


@pytest.mark.parametrize(
    "path",
    [
        "src/main.py",
        "docs/architecture.v1.md",
        "café/data.json",
        "nested/COM10.txt",
        "nested/git~name.txt",
    ],
)
def test_relative_path_accepts_canonical_portable_paths(path: str) -> None:
    assert validate_relative_path(path) == path


@pytest.mark.parametrize(
    "paths",
    [
        ("src/Main.py", "src/main.py"),
        ("Docs/README.md", "docs/readme.MD"),
        ("café.txt", "CAFÉ.TXT"),
        ("same.txt", "same.txt"),
    ],
)
def test_path_set_rejects_case_insensitive_and_duplicate_collisions(
    paths: tuple[str, str],
) -> None:
    with pytest.raises(PathSecurityError, match="collision"):
        validate_path_set(paths)


def test_path_set_rejects_file_ancestor_among_sibling_names() -> None:
    with pytest.raises(PathSecurityError, match="ancestor"):
        validate_path_set(("a", "a.b", "a/c"))


def test_windows_key_is_componentwise_normalized_and_casefolded() -> None:
    assert canonical_windows_key("Src/Café.TXT") == "src/café.txt"


@pytest.mark.parametrize(
    "path,scopes,expected",
    [
        ("src", ("src",), True),
        ("src/localforge/main.py", ("src",), True),
        ("SRC/LocalForge/main.py", ("src",), True),
        ("src2/main.py", ("src",), False),
        ("docs/main.py", ("src", "tests"), False),
        ("tests/test_main.py", ("src", "tests"), True),
    ],
)
def test_scope_checks_use_complete_path_components(
    path: str, scopes: tuple[str, ...], expected: bool
) -> None:
    assert path_is_within_scope(path, scopes) is expected


def test_copy_preserves_competitor_when_exclusive_destination_open_loses_race(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_root = tmp_path / "source"
    source_root.mkdir()
    source = source_root / "result.txt"
    payload = b"validated worker result\n"
    source.write_bytes(payload)
    destination = tmp_path / "staging" / "result.txt"
    competitor = b"competitor owns this path\n"
    original_open = Path.open

    def race_destination_open(
        path: Path,
        mode: str = "r",
        *args: object,
        **kwargs: object,
    ):
        if path == destination and mode == "xb":
            with original_open(path, "xb") as stream:
                stream.write(competitor)
            raise FileExistsError("simulated exclusive-create race")
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", race_destination_open)

    with pytest.raises(FileExistsError, match="exclusive-create race"):
        copy_verified_regular_file(
            source,
            destination,
            expected_size=len(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            trusted_root=source_root,
        )

    assert destination.read_bytes() == competitor


@pytest.mark.skipif(os.name != "nt", reason="exercises Windows directory handles")
def test_failed_final_path_verification_closes_all_pinned_ancestor_handles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trusted_root = tmp_path / "trusted"
    source_directory = trusted_root / "nested"
    source_directory.mkdir(parents=True)
    source = source_directory / "result.txt"
    payload = b"worker result\n"
    source.write_bytes(payload)
    destination = tmp_path / "staging" / "result.txt"
    original_verify = path_security._verify_open_handle_path

    def fail_nested_directory(path: Path, *args: object, **kwargs: object) -> None:
        if path == source_directory:
            raise PathSecurityError("forced final-path verification failure")
        original_verify(path, *args, **kwargs)

    monkeypatch.setattr(path_security, "_verify_open_handle_path", fail_nested_directory)

    with pytest.raises(PathSecurityError, match="forced final-path"):
        copy_verified_regular_file(
            source,
            destination,
            expected_size=len(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            trusted_root=trusted_root,
        )

    renamed = trusted_root / "renamed"
    source_directory.rename(renamed)
    assert (renamed / "result.txt").read_bytes() == payload


@pytest.mark.skipif(os.name != "nt", reason="exercises Windows alternate streams")
def test_actual_windows_alternate_data_stream_is_rejected(tmp_path: Path) -> None:
    trusted_root = tmp_path / "trusted"
    trusted_root.mkdir()
    source = trusted_root / "result.txt"
    source.write_bytes(b"visible data\n")
    stream_path = str(source) + ":untrusted"
    try:
        with open(stream_path, "wb") as stream:
            stream.write(b"hidden data\n")
    except OSError as exc:
        pytest.skip(f"alternate data streams are unavailable: {exc}")

    with pytest.raises(PathSecurityError, match="alternate data stream"):
        inspect_regular_file(source, trusted_root=trusted_root)


@pytest.mark.skipif(os.name != "nt", reason="exercises Windows directory junctions")
def test_actual_windows_directory_junction_is_rejected_and_removed_safely(
    tmp_path: Path,
) -> None:
    trusted_root = tmp_path / "trusted"
    trusted_root.mkdir()
    target = tmp_path / "junction-target"
    target.mkdir()
    marker = target / "must-survive.txt"
    marker.write_bytes(b"target data\n")
    junction = trusted_root / "untrusted-junction"
    command_processor = (
        Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
    )
    created = subprocess.run(
        [str(command_processor), "/d", "/c", "mklink", "/J", str(junction), str(target)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if created.returncode != 0:
        pytest.skip(
            "directory junction creation is unavailable: "
            + created.stderr.decode(errors="replace").strip()
        )

    try:
        with pytest.raises(PathSecurityError, match="reparse"):
            inspect_directory(junction, trusted_root=trusted_root)
    finally:
        os.rmdir(junction)

    assert marker.read_bytes() == b"target data\n"
    assert not junction.exists()
