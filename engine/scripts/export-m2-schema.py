"""Export the live M2 SQLite schema and persistence configuration as JSON."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from localforge.persistence.migrations import SCHEMA_VERSION
from localforge.persistence.sqlite import SQLiteStore


def write_json_atomic(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def quoted_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("state_root", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    state_root = args.state_root.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    database = SQLiteStore(state_root)
    try:
        tables = database.fetch_all(
            """
            SELECT name, sql FROM sqlite_master
            WHERE type='table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        )
        indexes = database.fetch_all(
            """
            SELECT name, tbl_name, sql FROM sqlite_master
            WHERE type='index' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        )
        table_documents: list[dict[str, object]] = []
        for table in tables:
            name = str(table["name"])
            quoted = quoted_identifier(name)
            columns = [
                dict(row) for row in database.fetch_all(f"PRAGMA table_info({quoted})")
            ]
            foreign_keys = [
                dict(row)
                for row in database.fetch_all(f"PRAGMA foreign_key_list({quoted})")
            ]
            table_documents.append(
                {
                    "name": name,
                    "sql": table["sql"],
                    "columns": columns,
                    "foreign_keys": foreign_keys,
                }
            )
        integrity = database.fetch_one("PRAGMA integrity_check")
        sqlite_version = database.fetch_one("SELECT sqlite_version() AS version")
        migration_versions = [
            int(row["version"])
            for row in database.fetch_all(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ]
        document: dict[str, object] = {
            "schema_version": SCHEMA_VERSION,
            "sqlite_version": sqlite_version["version"] if sqlite_version else None,
            "pragmas": database.pragma_snapshot(),
            "integrity_check": integrity[0] if integrity else None,
            "migration_versions": migration_versions,
            "tables": table_documents,
            "indexes": [dict(row) for row in indexes],
        }
    finally:
        database.close()

    database_path = state_root / "localforge.sqlite3"
    document["database_artifact"] = {
        "path": str(database_path.relative_to(output.parent)),
        "bytes": database_path.stat().st_size,
        "sha256": sha256_file(database_path),
    }
    write_json_atomic(output, document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
