"""Conductor-owned inspection of manifest-pinned test imports."""

from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath

from localforge.errors import ActionValidationError
from localforge.repository.exchange import SnapshotManifest
from localforge.security.paths import (
    path_is_within_scope,
    read_verified_regular_file,
    validate_relative_path,
)
from localforge.tools.workspace import workspace_path


def required_import_creates(
    source: SnapshotManifest, required_paths: tuple[str, ...],
    write_scope: tuple[str, ...],
) -> dict[str, frozenset[str]]:
    """Find writable import targets to create or restore after deletion.

    Existing exact targets remain tracked across cumulative repair attempts.
    Namespace packages and out-of-scope modules grant no creation authority.
    """

    entries = source.entries
    known_paths = {entry.path for entry in entries}
    by_path = {entry.path: entry for entry in entries}
    source_root = Path(source.root_path)
    required: dict[str, frozenset[str]] = {}
    for path in sorted(required_paths):
        name = PurePosixPath(path).name
        if not (name.startswith('test_') or name.endswith('_test.py')) or not name.endswith('.py'):
            continue
        entry = by_path[path]
        content, _, _ = read_verified_regular_file(
            workspace_path(source_root, path), trusted_root=source_root,
            max_bytes=entry.byte_length, expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
        )
        try:
            tree = ast.parse(content.decode('utf-8'), filename=path)
        except (SyntaxError, UnicodeError) as exc:
            raise ActionValidationError('required inspection test cannot be parsed') from exc
        required_targets: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                modules = (alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = (node.module,)
            else:
                continue
            for module in modules:
                stem = module.replace('.', '/')
                existing = next((candidate for candidate in
                    (stem + '/__init__.py', stem + '.py') if candidate in known_paths), None)
                if existing is not None:
                    if path_is_within_scope(existing, write_scope):
                        required_targets.add(existing)
                    continue
                if any(item.startswith(stem + '/') for item in known_paths):
                    continue
                for candidate in (stem + '.py', stem + '/__init__.py'):
                    candidate = validate_relative_path(candidate)
                    if path_is_within_scope(candidate, write_scope):
                        required_targets.add(candidate)
                        break
        required[path] = frozenset(required_targets)
    return required
