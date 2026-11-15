"""Known failing profile checks cannot fall back to an unchecked completion claim."""
import asyncio

import pytest

from localforge.errors import ActionValidationError
from localforge.models import CancellationToken
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker
from tests.m11.test_finish_profile_checks import setup
from tests.m11.test_worker_finish import check, complete, finish_only

__all__ = ['worker_fixture']


def offers_completion(request):
    return any(branch['properties']['action']['const'] == 'complete'
               for branch in request.response_schema['anyOf'])


def test_failed_finish_check_cannot_be_bypassed_by_completion_claim(worker_fixture, monkeypatch):
    calls = setup(worker_fixture, monkeypatch, [True, False])
    provider, worker = _worker(worker_fixture, [check(), check('ruff'),
        complete(checks=('pytest', 'ruff'))], required_check_ids=('pytest',),
        finish_check_ids=('ruff',))
    with pytest.raises(ActionValidationError, match='current-source finish checks'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert not offers_completion(provider.requests[-1])
    assert worker.audit_records[-1].tool_request is None
    assert [request.check.command_id for request in calls] == ['pytest', 'ruff']


def test_failed_finish_check_keeps_repair_open_until_a_passing_receipt(worker_fixture, monkeypatch):
    setup(worker_fixture, monkeypatch, [True, False, True])
    provider, worker = _worker(worker_fixture, [check(), check('ruff'), check('ruff'),
        complete(checks=('pytest', 'ruff'))], required_check_ids=('pytest',),
        finish_check_ids=('ruff',))
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    repair_schema = provider.requests[2].response_schema
    assert not offers_completion(provider.requests[2])
    assert {'apply_patch', 'read_file', 'run_check'}.issubset({
        branch['properties'].get('name', {}).get('const')
        for branch in repair_schema['anyOf']})
    assert finish_only(provider.requests[-1])
    assert result.completion.requested_check_ids == ('pytest', 'ruff')
