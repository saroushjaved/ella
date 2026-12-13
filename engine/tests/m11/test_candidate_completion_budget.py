"""The approved qualification cap survives resume and blocks before inference."""
import asyncio
import json

import pytest

from localforge.errors import WorkerLimitError
from localforge.models import CancellationToken
from scripts.qualify_m39_candidate import CappedProvider, CompletionBudget
from tests.m5.test_provider import _request


def test_budget_resumes_conservatively_and_blocks_before_provider(tmp_path):
    identity = {'model_profile':'a'*64}
    budget = CompletionBudget(tmp_path,identity)
    budget.activate('expense_cli/r001')
    budget.reserve(_request())
    resumed = CompletionBudget(tmp_path,identity)
    resumed.activate('expense_cli/r001')
    assert resumed.count==1
    # A retained high ordinal is conservative even if earlier records are lost.
    (resumed.directory/'call-0511.json').write_text(json.dumps({'ordinal':511,'identity':identity}))
    resumed.activate('expense_cli/r001')
    resumed.reserve(_request())
    assert resumed.count==512

    class Provider:
        provider='fixture'
        model='local-model'
        calls=0

        async def complete(self,*args,**kwargs):
            self.calls+=1
            raise AssertionError('must not be called')

    provider=Provider()
    with pytest.raises(WorkerLimitError,match='cap reached'):
        asyncio.run(CappedProvider(provider,resumed).complete(_request(),cancel=CancellationToken()))
    assert provider.calls==0


def test_budget_refuses_changed_profile_identity_on_resume(tmp_path):
    budget=CompletionBudget(tmp_path,{'profile':'old'})
    budget.activate('expense_cli/r001')
    budget.reserve(_request())
    with pytest.raises(ValueError,match='identity_mismatch'):
        CompletionBudget(tmp_path,{'profile':'new'}).activate('expense_cli/r001')
