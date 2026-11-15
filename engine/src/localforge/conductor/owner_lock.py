"""OS-level exclusive ownership for one LocalForge state root."""

from __future__ import annotations

import errno
import getpass
import hashlib
import json
import os
import socket
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from uuid import uuid4

from localforge.errors import OwnerAlreadyRunningError, PersistenceError

_registry_guard = threading.Lock()
_held_roots: set[str] = set()


@dataclass(frozen=True, slots=True)
class CurrentUserPipeEndpoint:
    """Reserved M10 endpoint identity; this milestone creates no pipe server."""

    name: str
    security_scope: str = "current_user"
    requires_explicit_acl: bool = True


def _canonical_root(path: Path) -> tuple[Path, str]:
    resolved = path.resolve()
    return resolved, os.path.normcase(str(resolved))


def _pipe_endpoint(root_key: str) -> CurrentUserPipeEndpoint:
    identity = f"{os.environ.get('USERDOMAIN', '')}\\{getpass.getuser()}".casefold()
    user_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    root_hash = hashlib.sha256(root_key.encode("utf-8")).hexdigest()[:24]
    return CurrentUserPipeEndpoint(name=rf"\\.\pipe\localforge-{user_hash}-{root_hash}")


class StateRootOwner:
    """Hold a nonblocking byte-range lock until conductor shutdown."""

    def __init__(self, state_root: Path) -> None:
        self.state_root, self._root_key = _canonical_root(state_root)
        self.lock_path = self.state_root / ".owner.lock"
        self.diagnostic_path = self.state_root / "owner.json"
        self.pipe_endpoint = _pipe_endpoint(self._root_key)
        self.owner_token = uuid4()
        self._acquired_at: str | None = None
        self._stream = None
        self._held = False

    @property
    def held(self) -> bool:
        return self._held

    def acquire(self) -> "StateRootOwner":
        if self._held:
            raise RuntimeError("owner lock is already held by this object")
        self.state_root.mkdir(parents=True, exist_ok=True)
        with _registry_guard:
            if self._root_key in _held_roots:
                raise OwnerAlreadyRunningError(self._conflict_message())
            _held_roots.add(self._root_key)
        try:
            self._stream = self.lock_path.open("a+b")
            self._ensure_lock_byte()
            try:
                self._lock_nonblocking()
            except OSError as exc:
                if exc.errno in {errno.EACCES, errno.EAGAIN}:
                    raise OwnerAlreadyRunningError(self._conflict_message()) from exc
                raise
            self._acquired_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self._write_diagnostic(released_at=None)
            self._held = True
            return self
        except BaseException as exc:
            if self._stream is not None:
                self._stream.close()
                self._stream = None
            self._held = False
            self._acquired_at = None
            with _registry_guard:
                _held_roots.discard(self._root_key)
            if isinstance(exc, OwnerAlreadyRunningError):
                raise
            if isinstance(exc, OSError):
                raise PersistenceError(f"could not establish owner lock at {self.state_root}: {exc}") from exc
            raise

    def _ensure_lock_byte(self) -> None:
        assert self._stream is not None
        self._stream.seek(0, os.SEEK_END)
        if self._stream.tell() == 0:
            self._stream.write(b"\0")
            self._stream.flush()
            os.fsync(self._stream.fileno())
        self._stream.seek(0)

    def _lock_nonblocking(self) -> None:
        assert self._stream is not None
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(self._stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(self._stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(self) -> None:
        assert self._stream is not None
        self._stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(self._stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(self._stream.fileno(), fcntl.LOCK_UN)

    def _conflict_message(self) -> str:
        detail = ""
        try:
            raw = self.diagnostic_path.read_text(encoding="utf-8")
            if len(raw) <= 16_384:
                document = json.loads(raw)
                detail = f"; diagnostic owner pid={document.get('pid')} host={document.get('host')}"
        except (OSError, ValueError):
            pass
        return f"state root is already owned: {self.state_root}{detail}"

    def _write_diagnostic(self, *, released_at: str | None) -> None:
        document = {
            "schema_version": 1,
            "owner_token": str(self.owner_token),
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "user": getpass.getuser(),
            "state_root": str(self.state_root),
            "acquired_at": self._acquired_at,
            "released_at": released_at,
            "pipe_endpoint": self.pipe_endpoint.name,
            "pipe_security_scope": self.pipe_endpoint.security_scope,
            "pipe_requires_explicit_acl": self.pipe_endpoint.requires_explicit_acl,
        }
        temporary = self.diagnostic_path.with_name(
            f"{self.diagnostic_path.name}.{self.owner_token}.tmp"
        )
        temporary.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, self.diagnostic_path)

    def release(self) -> None:
        if not self._held:
            return
        try:
            released = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self._write_diagnostic(released_at=released)
            self._unlock()
        finally:
            assert self._stream is not None
            self._stream.close()
            self._stream = None
            self._held = False
            self._acquired_at = None
            with _registry_guard:
                _held_roots.discard(self._root_key)

    def __enter__(self) -> "StateRootOwner":
        return self.acquire()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.release()
