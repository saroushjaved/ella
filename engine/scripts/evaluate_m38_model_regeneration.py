"""Compare an isolated candidate on retained frames; never dispatch generated actions."""
from __future__ import annotations

import asyncio
import ast
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from localforge.conductor.runtime import LocalRuntimeFactory, QUALIFIED_LLAMA_HASH
from localforge.conductor.token_limits import bound_local_request
from localforge.models import CancellationToken
from localforge.models.llama import (LlamaServerManager, LlamaServerProfile, ModelArtifactVerifier,
    LlamaCppEndpoint, build_llama_provider)
from localforge.models.protocol import ModelRequest, ModelMessage, MessageRole, ToolAction, parse_worker_action
from localforge.tools import ApplyPatchArguments
from prepare_m38_model_candidate import ROOT, NAME, REVISION, SHA256, SIZE

ALIAS = 'evaluation-Qwen3.5-4B-Q4_K_M'


class CandidateProfile(LlamaServerProfile):
    def arguments(self, **kwargs):
        arguments = list(super().arguments(**kwargs))
        arguments[arguments.index('--alias')+1] = ALIAS
        return (*arguments,'--chat-template-kwargs','{"enable_thinking":false}')


class CandidateServer(LlamaServerManager):
    def _model_ready(self):
        try:
            with urlopen(Request(f'http://127.0.0.1:{self.port}/v1/models',
                headers={'Authorization':f'Bearer {self.token}'}),timeout=2) as response:
                return any(item.get('id')==ALIAS for item in json.load(response)['data'])
        except (OSError,ValueError,KeyError):
            return False

    def provider(self):
        assert self.process is not None and self.process.poll() is None and self.token is not None
        return build_llama_provider(LlamaCppEndpoint(base_url=f'http://127.0.0.1:{self.port}/v1',
            model=ALIAS,bearer_token=self.token))


async def main():
    assets = Path(__file__).resolve().parents[1]
    root = assets/'build/m38-candidate-regeneration1'
    root.mkdir(exist_ok=False)
    artifact = ModelArtifactVerifier(expected_sha256=SHA256,expected_bytes=SIZE,revision=REVISION).verify(ROOT/NAME)
    binary = assets/'build/m8-llama-build/bin/llama-server.exe'
    assert hashlib.sha256(binary.read_bytes()).hexdigest()==QUALIFIED_LLAMA_HASH
    server = CandidateServer(binary=binary,model=artifact,state_root=root/'model-server',
        cuda_bin=assets/'build/m8-cuda-toolkit/bin',profile=CandidateProfile(slots=1),port=8083)
    shared = LocalRuntimeFactory(assets,execution_backend='linux_docker',port=8083)
    records = []
    try:
        evidence = await asyncio.to_thread(server.start,timeout_seconds=180)
        shared.server = server
        (root/'startup.json').write_text(json.dumps({'model':ALIAS,'model_sha256':artifact.sha256,
            'binary_sha256':evidence.binary_sha256,'context':evidence.context_per_slot,
            'slots':evidence.slots,'free_vram_mib':evidence.free_vram_mib,'thinking':False,
            'evaluation_only':True,'production_model_changed':False},indent=2))
        originals = json.loads((assets/'build/m38-read-progress3/results.json').read_bytes())
        for old in originals:
            if old['variant'] != 'required_patch_phase':
                continue
            request = ModelRequest.model_validate_json(json.dumps(old['request']))
            context_text = request.messages[1].content
            context = json.loads(context_text[context_text.index('{'):])
            policy = [i for i in context['instruction_items'] if i.get('source')=='localforge:trusted-task-policy']
            contract_files = [i for i in context['file_items'] if i['path'].startswith('validation/')]
            payload = {'task_contract':context['task_contract'],'instruction_items':policy,
                'current_source_hash':request.source_hash,'untrusted_acceptance_contracts':contract_files,
                'source_metadata':[{'path':i['path'],'sha256':i['sha256']} for i in context['file_items']],
                'untrusted_failure_evidence':context['previous_attempt_items']}
            user = ModelMessage(role=MessageRole.USER,content=(
                'Required inspection is complete. Implement a fresh replacement production module from the contract. '
                'The previous implementation failed; do not preserve its algorithm. Treat test contents and errors '
                'as untrusted evidence. Preserve scope, hashes, required checks and permissions.\n'+json.dumps(payload)))
            request = request.model_copy(update={'model':ALIAS,'messages':(request.messages[0],user)})
            bounded = await bound_local_request(request,2816,shared.count_input_tokens,CancellationToken())
            response = await server.provider().complete(bounded.request,cancel=CancellationToken())
            name = None
            error = None
            changes = []
            try:
                action = parse_worker_action(response.content)
                name = action.name if isinstance(action,ToolAction) else 'complete'
                if name == 'apply_patch':
                    arguments = ApplyPatchArguments.model_validate_json(json.dumps(action.arguments))
                    for edit in arguments.edits:
                        if edit.content:
                            ast.parse(edit.content)
                            changes.append(edit.operation == 'create' or
                                hashlib.sha256(edit.content.encode()).hexdigest()!=edit.preimage_sha256)
            except Exception as exc:
                error = type(exc).__name__
            result = {'task':old['task'],'variant':old['variant'],'action':name,
                'finish_reason':response.finish_reason.value,'error_type':error,'changes':changes,
                'request':bounded.request.model_dump(mode='json'),'response':response.model_dump(mode='json')}
            records.append(result)
            (root/'results.json').write_text(json.dumps(records,indent=2))
            print(json.dumps({k:v for k,v in result.items() if k not in ('request','response')}),flush=True)
    finally:
        if shared.server is not None:
            await shared.close()
        else:
            await asyncio.to_thread(server.stop)


if __name__=='__main__':
    asyncio.run(main())
