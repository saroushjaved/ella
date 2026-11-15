"""Diagnostic repair guidance must match the conductor's repair-only contract."""
import asyncio

import pytest

from localforge.errors import ActionValidationError
from localforge.models import CancellationToken
from tests.m5.conftest import action_json, worker_fixture
from tests.m11.test_repair_diagnosis import repair_reviewer

__all__ = ['worker_fixture']


def test_repair_guidance_schema_requests_only_the_verdict_consumed_by_conductor(worker_fixture):
    reviewer, provider = repair_reviewer(worker_fixture, action_json('review', verdict='repair',
        reasoning='The failed check requires a bounded production correction.',
        findings=[{'severity': 'high', 'description': 'Correct the failing return value.',
            'affected_paths': ['src/app.py']}], confidence=1.0, recommended_repair_scope=['src/app.py']))
    outcome = asyncio.run(reviewer.review(worker_summary='Repair needed', verification=None,
        cancel=CancellationToken()))
    schema = provider.requests[0].response_schema
    assert schema['properties']['verdict'] == {'type': 'string', 'const': 'repair'}
    assert len(outcome.review.findings) >= schema['properties']['findings']['minItems'] == 1
    assert outcome.review.verdict.value == 'repair'


def test_provider_cannot_bypass_diagnostic_verdict_constraint(worker_fixture):
    reviewer, _ = repair_reviewer(worker_fixture, action_json('review', verdict='pass',
        reasoning='There are no findings.', findings=[], confidence=1.0, recommended_repair_scope=[]))
    with pytest.raises(ActionValidationError, match='repair guidance'):
        asyncio.run(reviewer.review(worker_summary='Repair needed', verification=None,
            cancel=CancellationToken()))


def test_repair_verdict_still_requires_an_actionable_finding(worker_fixture):
    reviewer, _ = repair_reviewer(worker_fixture, action_json('review', verdict='repair',
        reasoning='There is still a defect.', findings=[], confidence=1.0,
        recommended_repair_scope=['src/app.py']))
    with pytest.raises(ActionValidationError, match='actionable finding'):
        asyncio.run(reviewer.review(worker_summary='Repair needed', verification=None,
            cancel=CancellationToken()))
