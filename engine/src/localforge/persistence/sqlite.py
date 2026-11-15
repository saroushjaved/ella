"""Low-level SQLite connection, migration, and transaction boundary."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any, Iterator, Sequence

from localforge.errors import PersistenceError
from localforge.persistence.migrations import MIGRATIONS, SCHEMA_VERSION

DEFAULT_BUSY_TIMEOUT_MS = 5_000


def _utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Transaction:
    """One short, serialized `BEGIN IMMEDIATE` write transaction."""

    def __init__(self, store: "SQLiteStore") -> None:
        self._store = store
        self._entered = False
        self._thread_id: int | None = None

    def __enter__(self) -> "Transaction":
        if self._entered:
            raise PersistenceError("transaction object cannot be entered twice")
        self._store._write_lock.acquire()
        try:
            self._store._ensure_open()
            if getattr(self._store._transaction_local, "active", False):
                raise PersistenceError("nested write transactions are forbidden")
            self._store._writer.execute("BEGIN IMMEDIATE")
            self._store._transaction_local.active = True
            self._entered = True
            self._thread_id = threading.get_ident()
            return self
        except sqlite3.Error as exc:
            self._store._write_lock.release()
            raise PersistenceError(f"could not begin SQLite write transaction: {exc}") from exc
        except BaseException:
            self._store._write_lock.release()
            raise

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        if not self._entered:
            return False
        self._ensure_entered()
        try:
            self._store._writer.execute("COMMIT" if exc_type is None else "ROLLBACK")
        except sqlite3.Error as db_error:
            try:
                self._store._writer.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            if exc_type is None:
                raise PersistenceError(f"could not complete transaction: {db_error}") from db_error
        finally:
            self._store._transaction_local.active = False
            self._entered = False
            self._thread_id = None
            self._store._write_lock.release()
        return False

    def _ensure_entered(self) -> None:
        if not self._entered:
            raise PersistenceError("transaction is not active")
        if self._thread_id != threading.get_ident():
            raise PersistenceError("transaction may only be used by its owning thread")

    def belongs_to(self, store: "SQLiteStore") -> bool:
        return (
            self._store is store
            and self._entered
            and self._thread_id == threading.get_ident()
        )

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> sqlite3.Cursor:
        self._ensure_entered()
        try:
            return self._store._writer.execute(sql, parameters)
        except sqlite3.Error as exc:
            raise PersistenceError(f"SQLite write failed: {exc}") from exc

    def executemany(self, sql: str, parameters: Sequence[Sequence[Any]]) -> sqlite3.Cursor:
        self._ensure_entered()
        try:
            return self._store._writer.executemany(sql, parameters)
        except sqlite3.Error as exc:
            raise PersistenceError(f"SQLite batch write failed: {exc}") from exc


class SQLiteStore:
    """One private writer plus independent read-only SQLite connections."""

    def __init__(self, state_root: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        if not 1 <= busy_timeout_ms <= 60_000:
            raise ValueError("busy_timeout_ms must be between 1 and 60000")
        self.state_root = state_root.resolve()
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.database_path = self.state_root / "localforge.sqlite3"
        self.busy_timeout_ms = busy_timeout_ms
        self._write_lock = threading.RLock()
        self._transaction_local = threading.local()
        self._closed = False
        try:
            self._writer = sqlite3.connect(
                self.database_path,
                timeout=busy_timeout_ms / 1000,
                isolation_level=None,
                check_same_thread=False,
            )
            self._writer.row_factory = sqlite3.Row
            self._configure_writer()
            self._migrate()
        except (OSError, sqlite3.Error, PersistenceError) as exc:
            writer = getattr(self, "_writer", None)
            if writer is not None:
                writer.close()
            raise PersistenceError(f"could not open state database {self.database_path}: {exc}") from exc

    def _ensure_open(self) -> None:
        if self._closed:
            raise PersistenceError("SQLiteStore is closed")

    def _configure_writer(self) -> None:
        self._writer.execute("PRAGMA foreign_keys=ON")
        self._writer.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        mode = self._writer.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if str(mode).lower() != "wal":
            raise PersistenceError(f"SQLite refused WAL mode: {mode}")
        self._writer.execute("PRAGMA synchronous=FULL")

    def _migrate(self) -> None:
        current = int(self._writer.execute("PRAGMA user_version").fetchone()[0])
        if current > SCHEMA_VERSION:
            raise PersistenceError(
                f"database schema {current} is newer than supported schema {SCHEMA_VERSION}"
            )
        for version in range(current + 1, SCHEMA_VERSION + 1):
            statements = MIGRATIONS.get(version)
            if statements is None:
                raise PersistenceError(f"missing migration {version}")
            self._writer.execute("BEGIN IMMEDIATE")
            try:
                for statement in statements:
                    self._writer.execute(statement)
                self._writer.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (version, _utc_now_text()),
                )
                self._writer.execute(f"PRAGMA user_version={version}")
                self._writer.execute("COMMIT")
            except BaseException:
                self._writer.execute("ROLLBACK")
                raise

    def transaction(self) -> Transaction:
        self._ensure_open()
        return Transaction(self)

    def require_transaction(self, transaction: Transaction) -> None:
        if not transaction.belongs_to(self):
            raise PersistenceError("transaction is inactive or belongs to another SQLiteStore")

    @contextmanager
    def read_connection(self) -> Iterator[sqlite3.Connection]:
        """Open a query-only connection that can read a committed WAL snapshot."""

        self._ensure_open()
        uri = self.database_path.as_uri() + "?mode=ro"
        try:
            connection = sqlite3.connect(
                uri,
                uri=True,
                timeout=self.busy_timeout_ms / 1000,
                isolation_level=None,
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            connection.execute("PRAGMA query_only=ON")
            yield connection
        except sqlite3.Error as exc:
            raise PersistenceError(f"SQLite read failed: {exc}") from exc
        finally:
            if "connection" in locals():
                connection.close()

    @contextmanager
    def read_transaction(self) -> Iterator[sqlite3.Connection]:
        """Hold one consistent read snapshot across related status queries."""

        with self.read_connection() as connection:
            try:
                connection.execute("BEGIN")
                yield connection
                connection.execute("COMMIT")
            except BaseException:
                try:
                    connection.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def fetch_one(self, sql: str, parameters: Sequence[Any] = ()) -> sqlite3.Row | None:
        with self.read_connection() as connection:
            return connection.execute(sql, parameters).fetchone()

    def fetch_all(self, sql: str, parameters: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self.read_connection() as connection:
            return list(connection.execute(sql, parameters).fetchall())

    def pragma_snapshot(self) -> dict[str, object]:
        with self.read_connection() as connection:
            with self._write_lock:
                synchronous = self._writer.execute("PRAGMA synchronous").fetchone()[0]
            return {
                "foreign_keys": connection.execute("PRAGMA foreign_keys").fetchone()[0],
                "journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
                "query_only": connection.execute("PRAGMA query_only").fetchone()[0],
                "user_version": connection.execute("PRAGMA user_version").fetchone()[0],
                "synchronous": synchronous,
                "busy_timeout": connection.execute("PRAGMA busy_timeout").fetchone()[0],
            }

    def close(self) -> None:
        with self._write_lock:
            if getattr(self._transaction_local, "active", False):
                raise PersistenceError("cannot close SQLiteStore inside an active transaction")
            if not self._closed:
                self._writer.close()
                self._closed = True

    def __enter__(self) -> "SQLiteStore":
        self._ensure_open()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
