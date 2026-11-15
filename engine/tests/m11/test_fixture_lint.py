"""Protected import ordering must survive creation of task source modules."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from localforge.benchmarks.catalog import load_project

RUFF = Path(__file__).resolve().parents[2] / 'build/m6-runtime/ruff/ruff.exe'


@pytest.mark.skipif(not RUFF.is_file(), reason='pinned benchmark Ruff is not prepared')
@pytest.mark.parametrize('name', ['expense_cli', 'url_shortener', 'job_service'])
def test_protected_import_order_is_stable_when_source_modules_appear(tmp_path: Path, name: str) -> None:
    project = load_project(name)
    for relative, content in project.initial_files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')

    config = tmp_path / '.ruff.toml'
    configuration = ['--config', str(config)] if config.is_file() else ['--isolated']

    def check_contracts():
        return subprocess.run(
            [str(RUFF), 'check', '--no-cache', '--select', 'I', *configuration, 'validation', 'tests'],
            cwd=tmp_path, capture_output=True, text=True, timeout=20,
        )

    before = check_contracts()
    assert before.returncode == 0, before.stdout + before.stderr
    for task in project.plan.tasks:
        for relative in task.write_scope:
            if relative.startswith('src/') and relative.endswith('.py'):
                path = tmp_path / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('# Trusted empty placeholder; no benchmark implementation.\n')
    after = check_contracts()
    assert after.returncode == 0, after.stdout + after.stderr
