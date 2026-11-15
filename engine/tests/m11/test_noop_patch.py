"""Unchanged replacements must not masquerade as source repair progress."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from localforge.tools import patches as patch_module
from tests.m4.test_tool_executor import _execute, _setup


@pytest.mark.parametrize('paths', [('src/app.py',), ('src/app.py', 'src/old.py')])
def test_unchanged_patch_is_rejected_before_filesystem_mutation(
    tmp_path: Path, monkeypatch, paths: tuple[str, ...],
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    before_hash = session.current_source_hash
    before = {path: (workspace / path).read_bytes() for path in paths}
    replacements = []
    original_replace = patch_module.os.replace

    def recording_replace(*args, **kwargs):
        replacements.append(args)
        return original_replace(*args, **kwargs)

    monkeypatch.setattr(patch_module.os, 'replace', recording_replace)
    result = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': before_hash,
        'edits': [
            {'operation': 'update', 'path': path,
             'preimage_sha256': hashlib.sha256(content).hexdigest(),
             'content': content.decode('utf-8')}
            for path, content in before.items()
        ],
    })

    assert not result.ok
    assert result.error_class == 'patch_rejected'
    assert 'unchanged' in result.stderr.lower()
    assert str(workspace) not in result.stderr
    assert replacements == []
    assert session.current_source_hash == before_hash
    assert {path: (workspace / path).read_bytes() for path in paths} == before
    assert not list(workspace.rglob('*.localforge-*'))


def test_unchanged_entry_does_not_reject_a_patch_with_real_source_changes(tmp_path: Path) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    before_hash = session.current_source_hash
    old_content = (workspace / 'src/old.py').read_bytes()
    app_content = (workspace / 'src/app.py').read_bytes()
    result = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': before_hash,
        'edits': [
            {'operation': 'update', 'path': 'src/old.py',
             'preimage_sha256': hashlib.sha256(old_content).hexdigest(),
             'content': old_content.decode('utf-8')},
            {'operation': 'update', 'path': 'src/app.py',
             'preimage_sha256': hashlib.sha256(app_content).hexdigest(),
             'content': 'def value():\n    return 2\n'},
        ],
    })

    assert result.ok
    assert session.current_source_hash != before_hash
    assert (workspace / 'src/old.py').read_bytes() == old_content
    assert (workspace / 'src/app.py').read_text() == 'def value():\n    return 2\n'
