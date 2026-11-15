"""Existing create targets produce actionable feedback without weakening patch atomicity."""

from __future__ import annotations

from pathlib import Path

import pytest

from localforge.errors import ExistingPatchTargetError
from localforge.tools import patches as patch_module
from localforge.tools.executor import ToolExecutor
from localforge.tools.workspace import scan_workspace
from tests.m4.test_tool_executor import _execute, _setup


def test_existing_create_target_rejects_entire_patch_before_mutation(tmp_path: Path, monkeypatch):
    _, workspace, executor, session = _setup(tmp_path)
    before = {path.relative_to(workspace).as_posix(): path.read_bytes()
              for path in workspace.rglob('*') if path.is_file()}
    before_hash = session.current_source_hash
    replacements = []
    original_replace = patch_module.os.replace

    def replace(*args, **kwargs):
        replacements.append(args)
        return original_replace(*args, **kwargs)

    monkeypatch.setattr(patch_module.os, 'replace', replace)
    result = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': before_hash,
        'edits': [
            {'operation': 'create', 'path': 'src/aaa-new/nested.py', 'content': 'NEW = True\n'},
            {'operation': 'create', 'path': 'src/app.py', 'content': 'PRIVATE_REPLACEMENT'},
        ],
    })

    assert not result.ok and result.error_class == 'patch_rejected'
    assert result.stderr == ToolExecutor._safe_error_message(ExistingPatchTargetError('ignored'))
    assert 'read_file' in result.stderr and 'update' in result.stderr and 'preimage_sha256' in result.stderr
    assert str(workspace) not in result.stderr and 'PRIVATE_REPLACEMENT' not in result.stderr
    assert replacements == []
    assert session.current_source_hash == scan_workspace(workspace).source_hash == before_hash
    assert {path.relative_to(workspace).as_posix(): path.read_bytes()
            for path in workspace.rglob('*') if path.is_file()} == before
    assert not (workspace / 'src/aaa-new').exists()
    assert not list(workspace.rglob('*.localforge-*'))


def test_existing_target_feedback_can_be_followed_with_bound_update(tmp_path: Path):
    _, workspace, executor, session = _setup(tmp_path)
    rejected = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': session.current_source_hash,
        'edits': [{'operation': 'create', 'path': 'src/app.py', 'content': 'VALUE = 2\n'}],
    })
    assert not rejected.ok
    read = _execute(executor, session, 'read_file', {'path': 'src/app.py'})
    assert read.ok
    updated = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': session.current_source_hash,
        'edits': [{'operation': 'update', 'path': 'src/app.py',
                   'preimage_sha256': read.value['sha256'], 'content': 'VALUE = 2\n'}],
    })
    assert updated.ok and updated.value['updated_paths'] == ['src/app.py']
    assert (workspace / 'src/app.py').read_bytes() == b'VALUE = 2\n'


@pytest.mark.parametrize('private_detail', [
    r'C:\Users\private-owner\private-project\secret.py',
    'token=PRIVATE_SENTINEL source=PRIVATE_CONTENT',
])
def test_existing_target_feedback_does_not_expose_raw_exception(private_detail):
    error = ExistingPatchTargetError(private_detail)
    message = ToolExecutor._safe_error_message(error)
    assert ToolExecutor._error_class(error) == 'patch_rejected'
    assert private_detail not in message and 'PRIVATE_' not in message
    assert message == ToolExecutor._safe_error_message(ExistingPatchTargetError('different'))


def test_existing_target_does_not_override_stale_source_or_scope_rejection(tmp_path: Path):
    _, _, executor, session = _setup(tmp_path)
    stale = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': '0' * 64,
        'edits': [{'operation': 'create', 'path': 'src/app.py', 'content': 'VALUE = 2\n'}],
    })
    outside = _execute(executor, session, 'apply_patch', {
        'expected_source_hash': session.current_source_hash,
        'edits': [{'operation': 'create', 'path': 'tests/test_app.py', 'content': 'PRIVATE\n'}],
    })
    assert stale.error_class == 'stale_source'
    assert outside.error_class == 'patch_rejected'
    assert 'absent path' not in stale.stderr and 'absent path' not in outside.stderr
