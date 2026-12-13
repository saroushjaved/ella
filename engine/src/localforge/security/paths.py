"""Fail-closed Windows path and filesystem-object validation."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Iterable, Iterator

from localforge.errors import ExchangeValidationError, PathSecurityError

MAX_RELATIVE_PATH_CHARS = 4096
MAX_COMPONENT_CHARS = 255
_INVALID_WINDOWS_CHARACTERS = frozenset('<>"|?*')
_RESERVED_DEVICE = re.compile(
    r"^(?:con|prn|aux|nul|conin\$|conout\$|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?$",
    re.IGNORECASE,
)
_GIT_ALIAS = re.compile(r"^\.?git~[0-9]+(?:\..*)?$", re.IGNORECASE)
_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True, slots=True)
class FileIdentity:
    device: int
    inode: int
    mode: int
    size: int
    modified_ns: int
    links: int
    attributes: int


def validate_relative_path(value: str) -> str:
    """Return one canonical Git/exchange path or reject every Windows alias form."""

    if not isinstance(value, str):
        raise PathSecurityError("path must be text")
    if not value or len(value) > MAX_RELATIVE_PATH_CHARS:
        raise PathSecurityError("path length is outside policy")
    if "\x00" in value or "\\" in value or ":" in value:
        raise PathSecurityError("path contains NUL, backslash, drive, or stream syntax")
    if value.startswith("/") or value.startswith("//"):
        raise PathSecurityError("absolute, rooted, UNC, and device paths are forbidden")
    if str(PurePosixPath(value)) != value:
        raise PathSecurityError("path must use canonical POSIX spelling")

    components = value.split("/")
    if any(component in {"", ".", ".."} for component in components):
        raise PathSecurityError("empty, dot, and traversal components are forbidden")
    for component in components:
        utf16_units = len(component.encode("utf-16-le")) // 2
        if utf16_units > MAX_COMPONENT_CHARS:
            raise PathSecurityError("path component exceeds 255 characters")
        if unicodedata.normalize("NFC", component) != component:
            raise PathSecurityError("path components must use NFC Unicode normalization")
        if component.endswith((".", " ")):
            raise PathSecurityError("trailing dots and spaces are forbidden")
        if any(ord(character) < 32 or ord(character) == 127 for character in component):
            raise PathSecurityError("control characters are forbidden in paths")
        if any(character in _INVALID_WINDOWS_CHARACTERS for character in component):
            raise PathSecurityError("path contains a Windows-invalid character")
        folded = component.casefold()
        if folded == ".git" or _GIT_ALIAS.fullmatch(component):
            raise PathSecurityError("Git metadata components and aliases are forbidden")
        if _RESERVED_DEVICE.fullmatch(component):
            raise PathSecurityError("reserved Windows device name is forbidden")
    return value


def canonical_windows_key(value: str) -> str:
    validated = validate_relative_path(value)
    return "/".join(
        unicodedata.normalize("NFC", component).casefold()
        for component in validated.split("/")
    )


def validate_path_set(
    paths: Iterable[str], *, allow_ancestors: bool = False
) -> tuple[str, ...]:
    validated: list[str] = []
    keys: dict[str, str] = {}
    for value in paths:
        path = validate_relative_path(value)
        key = canonical_windows_key(path)
        previous = keys.get(key)
        if previous is not None:
            raise PathSecurityError(
                f"case-insensitive or Unicode path collision: {previous!r} and {path!r}"
            )
        keys[key] = path
        validated.append(path)
    if not allow_ancestors:
        for key, path in keys.items():
            parts = key.split("/")
            for length in range(1, len(parts)):
                parent = "/".join(parts[:length])
                if parent in keys:
                    raise PathSecurityError(
                        f"file path is also an ancestor of another file: {keys[parent]!r}"
                    )
    return tuple(validated)


def path_is_within_scope(path: str, scopes: Iterable[str]) -> bool:
    path_key = canonical_windows_key(path)
    for scope in scopes:
        scope_key = canonical_windows_key(scope)
        if path_key == scope_key or path_key.startswith(scope_key + "/"):
            return True
    return False


def _identity(details: os.stat_result) -> FileIdentity:
    return FileIdentity(
        device=int(details.st_dev),
        inode=int(details.st_ino),
        mode=int(details.st_mode),
        size=int(details.st_size),
        modified_ns=int(details.st_mtime_ns),
        links=int(details.st_nlink),
        attributes=int(getattr(details, "st_file_attributes", 0)),
    )


def _reject_reparse(details: os.stat_result, path: Path) -> None:
    if int(getattr(details, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE:
        raise PathSecurityError(f"reparse points and junctions are forbidden: {path}")


def _absolute_without_resolution(path: Path) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _require_lexical_containment(path: Path, trusted_root: Path) -> tuple[Path, Path]:
    absolute_path = _absolute_without_resolution(path)
    absolute_root = _absolute_without_resolution(trusted_root)
    try:
        common = Path(os.path.commonpath((absolute_path, absolute_root)))
    except ValueError as exc:
        raise PathSecurityError("path and trusted root are on different volumes") from exc
    if os.path.normcase(str(common)) != os.path.normcase(str(absolute_root)):
        raise PathSecurityError(f"path escapes its trusted root: {path}")
    return absolute_path, absolute_root


def _assert_safe_ancestor_chain(path: Path, trusted_root: Path) -> None:
    absolute_path, absolute_root = _require_lexical_containment(path, trusted_root)
    try:
        relative = absolute_path.relative_to(absolute_root)
    except ValueError as exc:
        raise PathSecurityError(f"path escapes its trusted root: {path}") from exc
    current = absolute_root
    try:
        root_details = current.lstat()
    except OSError as exc:
        raise PathSecurityError(f"could not inspect trusted root {current}: {exc}") from exc
    _reject_reparse(root_details, current)
    if not stat.S_ISDIR(root_details.st_mode):
        raise PathSecurityError(f"trusted root is not a directory: {current}")
    for component in relative.parts:
        current /= component
        try:
            details = current.lstat()
        except OSError as exc:
            raise PathSecurityError(f"could not inspect ancestor {current}: {exc}") from exc
        _reject_reparse(details, current)
        if not stat.S_ISDIR(details.st_mode):
            raise PathSecurityError(f"path ancestor is not a directory: {current}")


def _assert_no_named_streams(path: Path) -> None:
    if os.name != "nt":
        return

    import ctypes
    from ctypes import wintypes

    class StreamData(ctypes.Structure):
        _fields_ = [
            ("stream_size", ctypes.c_longlong),
            ("stream_name", wintypes.WCHAR * (260 + 36)),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    find_first = kernel32.FindFirstStreamW
    find_first.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(StreamData), wintypes.DWORD]
    find_first.restype = wintypes.HANDLE
    find_next = kernel32.FindNextStreamW
    find_next.argtypes = [wintypes.HANDLE, ctypes.POINTER(StreamData)]
    find_next.restype = wintypes.BOOL
    find_close = kernel32.FindClose
    find_close.argtypes = [wintypes.HANDLE]
    find_close.restype = wintypes.BOOL

    data = StreamData()
    handle = find_first(str(path), 0, ctypes.byref(data), 0)
    invalid = wintypes.HANDLE(-1).value
    if handle == invalid:
        error = ctypes.get_last_error()
        if error in {2, 3, 38}:
            return
        raise PathSecurityError(f"could not enumerate data streams for {path}: winerror {error}")
    try:
        while True:
            if data.stream_name != "::$DATA":
                raise PathSecurityError(f"alternate data stream is forbidden: {path}")
            if not find_next(handle, ctypes.byref(data)):
                error = ctypes.get_last_error()
                if error == 38:
                    break
                raise PathSecurityError(
                    f"could not enumerate data streams for {path}: winerror {error}"
                )
    finally:
        find_close(handle)


def inspect_directory(path: Path, *, trusted_root: Path | None = None) -> FileIdentity:
    if trusted_root is not None:
        _assert_safe_ancestor_chain(path, trusted_root)
    try:
        details = path.lstat()
    except OSError as exc:
        raise PathSecurityError(f"could not inspect directory {path}: {exc}") from exc
    _reject_reparse(details, path)
    if not stat.S_ISDIR(details.st_mode):
        raise PathSecurityError(f"expected a regular directory: {path}")
    _assert_no_named_streams(path)
    return _identity(details)


def inspect_regular_file(
    path: Path,
    *,
    trusted_root: Path | None = None,
    require_single_link: bool = True,
) -> FileIdentity:
    if trusted_root is not None:
        _assert_safe_ancestor_chain(path.parent, trusted_root)
        _require_lexical_containment(path, trusted_root)
    try:
        details = path.lstat()
    except OSError as exc:
        raise PathSecurityError(f"could not inspect file {path}: {exc}") from exc
    _reject_reparse(details, path)
    if not stat.S_ISREG(details.st_mode):
        raise PathSecurityError(f"symlinks and nonregular files are forbidden: {path}")
    if require_single_link and details.st_nlink != 1:
        raise PathSecurityError(f"hardlinked files are forbidden: {path}")
    _assert_no_named_streams(path)
    return _identity(details)


def _normalize_windows_final_path(value: str) -> str:
    if value.startswith("\\\\?\\UNC\\"):
        return "\\\\" + value[8:]
    if value.startswith("\\\\?\\"):
        return value[4:]
    return value


def _verify_open_handle_path(
    path: Path,
    trusted_root: Path | None,
    *,
    windows_handle: int | None = None,
    descriptor: int | None = None,
) -> None:
    expected = _absolute_without_resolution(path)
    if trusted_root is not None:
        _require_lexical_containment(expected, trusted_root)
    if os.name == "nt":
        assert windows_handle is not None
        import ctypes
        from ctypes import wintypes

        get_final_path = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        get_final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        get_final_path.restype = wintypes.DWORD
        required = get_final_path(windows_handle, None, 0, 0)
        if required == 0:
            raise PathSecurityError(
                f"could not resolve frozen file handle: winerror {ctypes.get_last_error()}"
            )
        buffer = ctypes.create_unicode_buffer(required + 1)
        written = get_final_path(windows_handle, buffer, len(buffer), 0)
        if written == 0 or written >= len(buffer):
            raise PathSecurityError(
                f"could not resolve frozen file handle: winerror {ctypes.get_last_error()}"
            )
        observed = Path(_normalize_windows_final_path(buffer.value))
    else:
        assert descriptor is not None
        descriptor_path = Path(f"/proc/self/fd/{descriptor}")
        observed = Path(os.path.realpath(descriptor_path if descriptor_path.exists() else path))
        expected = Path(os.path.realpath(expected))
    if os.path.normcase(str(observed)) != os.path.normcase(str(expected)):
        raise PathSecurityError(f"opened file resolved through an alias or reparse point: {path}")


@contextlib.contextmanager
def _pin_ancestor_directories(path: Path, trusted_root: Path | None) -> Iterator[None]:
    if trusted_root is None:
        yield
        return
    absolute_path, absolute_root = _require_lexical_containment(path, trusted_root)
    try:
        relative = absolute_path.relative_to(absolute_root)
    except ValueError as exc:
        raise PathSecurityError(f"path escapes its trusted root: {path}") from exc
    directories = [absolute_root]
    current = absolute_root
    for component in relative.parts:
        current /= component
        directories.append(current)

    if os.name != "nt":
        descriptors: list[int] = []
        try:
            for directory in directories:
                descriptor = os.open(
                    directory,
                    os.O_RDONLY
                    | getattr(os, "O_DIRECTORY", 0)
                    | getattr(os, "O_NOFOLLOW", 0),
                )
                details = os.fstat(descriptor)
                if not stat.S_ISDIR(details.st_mode):
                    os.close(descriptor)
                    raise PathSecurityError(f"path ancestor is not a directory: {directory}")
                descriptors.append(descriptor)
            yield
        finally:
            for descriptor in reversed(descriptors):
                os.close(descriptor)
        return

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    get_info = kernel32.GetFileInformationByHandle

    class FileInformation(ctypes.Structure):
        _fields_ = [
            ("attributes", wintypes.DWORD),
            ("creation_time_low", wintypes.DWORD),
            ("creation_time_high", wintypes.DWORD),
            ("access_time_low", wintypes.DWORD),
            ("access_time_high", wintypes.DWORD),
            ("write_time_low", wintypes.DWORD),
            ("write_time_high", wintypes.DWORD),
            ("volume_serial", wintypes.DWORD),
            ("size_high", wintypes.DWORD),
            ("size_low", wintypes.DWORD),
            ("links", wintypes.DWORD),
            ("index_high", wintypes.DWORD),
            ("index_low", wintypes.DWORD),
        ]

    get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(FileInformation)]
    get_info.restype = wintypes.BOOL
    handles: list[int] = []
    invalid = wintypes.HANDLE(-1).value
    try:
        for directory in directories:
            handle = create_file(
                str(directory),
                0x00000080,
                0x00000001,
                None,
                3,
                0x02000000 | 0x00200000,
                None,
            )
            if handle == invalid:
                raise PathSecurityError(
                    f"could not pin path ancestor {directory}: winerror {ctypes.get_last_error()}"
                )
            handles.append(handle)
            information = FileInformation()
            if not get_info(handle, ctypes.byref(information)):
                raise PathSecurityError(
                    f"could not inspect pinned ancestor {directory}: winerror {ctypes.get_last_error()}"
                )
            if information.attributes & _REPARSE_ATTRIBUTE:
                raise PathSecurityError(f"reparse path ancestor is forbidden: {directory}")
            if not information.attributes & 0x10:
                raise PathSecurityError(f"path ancestor is not a directory: {directory}")
            _verify_open_handle_path(directory, trusted_root, windows_handle=handle)
        yield
    finally:
        for handle in reversed(handles):
            close_handle(handle)


@contextlib.contextmanager
def _open_readonly_no_follow(
    path: Path, *, trusted_root: Path | None = None
) -> Iterator[BinaryIO]:
    if trusted_root is not None:
        _assert_safe_ancestor_chain(path.parent, trusted_root)
    with _pin_ancestor_directories(path.parent, trusted_root):
        if os.name != "nt":
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            _verify_open_handle_path(
                path, trusted_root, descriptor=descriptor
            )
            with os.fdopen(descriptor, "rb", closefd=True) as stream:
                yield stream
            return

        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL

        handle = create_file(
            str(path),
            0x80000000,
            0x00000001,
            None,
            3,
            0x00200000 | 0x08000000,
            None,
        )
        invalid = wintypes.HANDLE(-1).value
        if handle == invalid:
            error = ctypes.get_last_error()
            raise PathSecurityError(f"could not open frozen file {path}: winerror {error}")
        try:
            _verify_open_handle_path(path, trusted_root, windows_handle=handle)
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            close_handle(handle)
            raise
        with os.fdopen(descriptor, "rb", closefd=True) as stream:
            yield stream
            _verify_open_handle_path(
                path,
                trusted_root,
                windows_handle=msvcrt.get_osfhandle(stream.fileno()),
            )


def copy_verified_regular_file(
    source: Path,
    destination: Path,
    *,
    expected_size: int,
    expected_sha256: str,
    trusted_root: Path | None = None,
    destination_root: Path | None = None,
) -> FileIdentity:
    """Copy one frozen file while binding validation to its open OS handle."""

    before = inspect_regular_file(source, trusted_root=trusted_root)
    if before.size != expected_size:
        raise ExchangeValidationError(f"file length does not match manifest: {source}")
    if destination_root is None:
        destination.parent.mkdir(parents=True, exist_ok=True)
    else:
        absolute_parent, absolute_root = _require_lexical_containment(
            destination.parent, destination_root
        )
        inspect_directory(absolute_root, trusted_root=absolute_root)
        relative_parent = absolute_parent.relative_to(absolute_root)
        current = absolute_root
        for component in relative_parent.parts:
            current /= component
            try:
                current.mkdir()
            except FileExistsError:
                pass
            inspect_directory(current, trusted_root=absolute_root)
    digest = hashlib.sha256()
    copied = 0
    owned_destination: FileIdentity | None = None
    try:
        with _open_readonly_no_follow(source, trusted_root=trusted_root) as input_stream:
            opened_details = os.fstat(input_stream.fileno())
            _reject_reparse(opened_details, source)
            opened = _identity(opened_details)
            if (opened.device, opened.inode, opened.size, opened.links) != (
                before.device,
                before.inode,
                before.size,
                before.links,
            ):
                raise ExchangeValidationError(f"file changed while it was opened: {source}")
            if not stat.S_ISREG(opened_details.st_mode) or opened.links != 1:
                raise PathSecurityError(f"source is not one unlinked regular file: {source}")
            with _pin_ancestor_directories(destination.parent, destination_root):
                with destination.open("xb") as output_stream:
                    owned_destination = _identity(os.fstat(output_stream.fileno()))
                    while chunk := input_stream.read(1024 * 1024):
                        copied += len(chunk)
                        if copied > expected_size:
                            raise ExchangeValidationError(
                                f"file grew beyond its declared size: {source}"
                            )
                        digest.update(chunk)
                        output_stream.write(chunk)
                    output_stream.flush()
                    os.fsync(output_stream.fileno())
            after_open = _identity(os.fstat(input_stream.fileno()))
            if after_open != opened:
                raise ExchangeValidationError(f"file changed while it was copied: {source}")
        after_path = inspect_regular_file(source, trusted_root=trusted_root)
        if after_path != before:
            raise ExchangeValidationError(f"file identity changed during import: {source}")
        if copied != expected_size or digest.hexdigest() != expected_sha256:
            raise ExchangeValidationError(f"file hash does not match manifest: {source}")
        destination_identity = inspect_regular_file(
            destination, trusted_root=destination_root
        )
        if owned_destination is None or (
            destination_identity.device,
            destination_identity.inode,
            destination_identity.size,
            destination_identity.links,
        ) != (
            owned_destination.device,
            owned_destination.inode,
            copied,
            1,
        ):
            raise ExchangeValidationError(
                f"staged destination identity changed during import: {destination}"
            )
        return before
    except BaseException:
        if owned_destination is not None:
            try:
                current = _identity(destination.lstat())
                if (current.device, current.inode) == (
                    owned_destination.device,
                    owned_destination.inode,
                ):
                    destination.unlink()
            except OSError:
                pass
        raise


def read_verified_regular_file(
    path: Path,
    *,
    trusted_root: Path | None = None,
    max_bytes: int | None = None,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
) -> tuple[bytes, FileIdentity, str]:
    """Read one regular file through a pinned, no-follow handle.

    The returned identity and digest describe the same open file.  A caller may
    bind the read to a manifest with ``expected_size`` and ``expected_sha256``.
    Both the open handle and the path are rechecked after the read so a path swap
    or in-place write fails closed.
    """

    if max_bytes is not None and max_bytes < 0:
        raise ValueError("max_bytes must be nonnegative")
    before = inspect_regular_file(path, trusted_root=trusted_root)
    if expected_size is not None and before.size != expected_size:
        raise ExchangeValidationError(f"file length does not match manifest: {path}")
    if max_bytes is not None and before.size > max_bytes:
        raise PathSecurityError(f"file exceeds the read limit: {path}")

    digest = hashlib.sha256()
    chunks: list[bytes] = []
    read_size = 0
    with _open_readonly_no_follow(path, trusted_root=trusted_root) as stream:
        opened_details = os.fstat(stream.fileno())
        _reject_reparse(opened_details, path)
        opened = _identity(opened_details)
        if (opened.device, opened.inode, opened.size, opened.links) != (
            before.device,
            before.inode,
            before.size,
            before.links,
        ):
            raise ExchangeValidationError(f"file changed while it was opened: {path}")
        if not stat.S_ISREG(opened_details.st_mode) or opened.links != 1:
            raise PathSecurityError(f"source is not one unlinked regular file: {path}")
        while chunk := stream.read(1024 * 1024):
            read_size += len(chunk)
            if max_bytes is not None and read_size > max_bytes:
                raise PathSecurityError(f"file exceeds the read limit: {path}")
            digest.update(chunk)
            chunks.append(chunk)
        if _identity(os.fstat(stream.fileno())) != opened:
            raise ExchangeValidationError(f"file changed while it was read: {path}")

    if inspect_regular_file(path, trusted_root=trusted_root) != before:
        raise ExchangeValidationError(f"file identity changed during read: {path}")
    observed_hash = digest.hexdigest()
    if expected_size is not None and read_size != expected_size:
        raise ExchangeValidationError(f"file length does not match manifest: {path}")
    if expected_sha256 is not None and observed_hash != expected_sha256:
        raise ExchangeValidationError(f"file hash does not match manifest: {path}")
    return b"".join(chunks), opened, observed_hash
