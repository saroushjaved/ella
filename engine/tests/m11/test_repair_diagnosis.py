"""A repair review must retain the failing case and generate valid path choices."""
import asyncio
from uuid import uuid4

import pytest

from localforge.agents import Reviewer
from localforge.context.bundle import build_context_bundle
from localforge.conductor.feedback import compact_check
from localforge.domain.execution import PreviousAttemptItem
from localforge.errors import ActionValidationError
from localforge.models import CancellationToken, ScriptedInferenceProvider, ScriptedResponse
from localforge.verification.excerpts import diagnostic_excerpt
from tests.m5.conftest import action_json, worker_fixture

__all__ = ['worker_fixture']


def repair_reviewer(fixture, response):
    base = fixture['context']
    context = build_context_bundle(source_revision=base.source_revision,
        selection_policy_version=base.selection_policy_version, task_contract=base.task_contract,
        instruction_items=base.instruction_items, file_items=base.file_items,
        diff_items=base.diff_items, test_items=base.test_items,
        previous_attempt_items=(PreviousAttemptItem(attempt_id=uuid4(), summary='prior check failed',
            failure_fingerprint='a' * 64, priority=10, token_estimate=0),),
        token_budget=10000, estimated_tokens=1000, omitted_item_hashes=())
    provider = ScriptedInferenceProvider([ScriptedResponse(response)])
    reviewer = Reviewer(provider=provider, tool_session=fixture['session'], context=context,
        provider_name=provider.provider, model=provider.model, max_input_tokens=100000)
    return reviewer, provider


def test_repair_review_generates_scoped_paths_and_bounded_diagnosis(worker_fixture):
    reviewer, provider = repair_reviewer(worker_fixture, action_json('review', verdict='repair',
        reasoning='The observed result differs from the assertion; fix the production return value.',
        findings=[{'severity':'high', 'description':'Fix the production return value.',
            'affected_paths':['src/app.py']}], confidence=1.0, recommended_repair_scope=['src/app.py']))
    outcome = asyncio.run(reviewer.review(worker_summary='Prior attempt failed', verification=None,
        cancel=CancellationToken()))
    schema = provider.requests[0].response_schema
    assert schema['properties']['recommended_repair_scope']['items']['enum'] == list(worker_fixture['session'].write_scope)
    paths = schema['$defs']['ReviewFinding']['properties']['affected_paths']['items']['enum']
    assert 'src/app.py' in paths and 'tests/test_app.py' in paths
    assert 'src/app.py:25' not in paths and 'outside.py' not in paths
    assert schema['properties']['reasoning']['maxLength'] == 512
    assert 'reasoning' in schema['required']
    assert list(schema['properties']).index('reasoning') < list(schema['properties']).index('verdict')
    assert outcome.exchange.action.reasoning
    assert 'reasoning' not in type(outcome.review).model_fields


@pytest.mark.parametrize('path,scope', [('src/app.py:25', ['src/app.py']), ('src/app.py', ['protected'])])
def test_provider_cannot_bypass_review_path_validation(worker_fixture, path, scope):
    reviewer, _ = repair_reviewer(worker_fixture, action_json('review', verdict='repair',
        findings=[{'severity':'high', 'description':'A finding.', 'affected_paths':[path]}],
        confidence=1.0, recommended_repair_scope=scope))
    with pytest.raises(ActionValidationError):
        asyncio.run(reviewer.review(worker_summary='Prior attempt failed', verification=None,
            cancel=CancellationToken()))


def test_chained_exception_keeps_failing_assertion_through_feedback_compaction():
    output = ('E               ValueError\n\nsrc/app.py:7: ValueError\n' +
        'During handling of the above exception, another exception occurred:\n' * 8 +
        ">       assert convert('12.34') == 1234\n" + 'verbose footer\n' * 200)
    value = {'command_id':'pytest', 'status':'fail', 'stdout_excerpt':output}
    feedback = compact_check(value, observed_source_hash='b' * 64)
    compacted = diagnostic_excerpt(feedback['output_excerpt'], 120)
    assert "assert convert('12.34') == 1234" in compacted and 'E               ValueError' in compacted
    assert len(compacted.encode()) <= 120 and feedback['output_omitted']
    assert feedback['observed_source_hash'] == 'b' * 64 and feedback['output_is_untrusted']
    assert value['stdout_excerpt'] == output


@pytest.mark.parametrize('limit', [1, 2, 16, 80, 120, 320, 512])
def test_assertion_excerpt_retains_utf8_byte_limit(limit):
    output = '>       assert value == ' + '\u20ac' * 80 + '\nE       AssertionError: ' + '\u20ac' * 400
    result = diagnostic_excerpt(output, limit)
    assert len(result.encode('utf-8')) <= limit
    assert result.encode().decode('utf-8') == result
