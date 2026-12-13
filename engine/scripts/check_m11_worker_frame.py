"""Count saved failing-check frames with the pinned tokenizer, without inference."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from localforge.agents.prompts import _WORKER_POLICY, worker_tool_guide
from localforge.conductor.recovery_records import read_record
from localforge.conductor.runtime import LocalAuditRecord, LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.models.protocol import CancellationToken, ModelMessage
from localforge.tools import ToolRegistry


async def check(root: Path, audit_root: Path, state_root: Path):
    factory = LocalRuntimeFactory(root)
    results = []
    try:
        await factory.ready(state_root)
        for path in sorted(audit_root.glob('worker-*.json')):
            record = read_record(path, 'local_model_audit', LocalAuditRecord,
                                 state_root=audit_root.parent)
            for exchange in record.exchanges:
                request = exchange.request
                if exchange.error_class != 'WorkerLimitError' or len(request.messages) < 4:
                    continue
                result = json.loads(request.messages[-1].content.split('\n', 1)[1])
                if result['tool_result'].get('value', {}).get('status') != 'fail':
                    continue
                old_count = await factory.count_input_tokens(request.messages[:2] + request.messages[-2:])
                messages = (ModelMessage(role=request.messages[0].role,
                    content=_WORKER_POLICY + '\n' + worker_tool_guide(ToolRegistry())), *request.messages[1:])
                updated = request.model_copy(update={'messages': messages})
                bounded = await bound_local_request(updated, 2816, factory.count_input_tokens,
                                                    CancellationToken())
                assert bounded.request.messages[-1] == request.messages[-1]
                assert bounded.request.messages[1] == request.messages[1]
                assert bounded.request.source_hash == request.source_hash
                assert bounded.request.context_hash == request.context_hash
                assert bounded.request.response_schema == request.response_schema
                assert bounded.request.max_output_tokens == 1024
                results.append({'audit': path.name, 'original_mandatory_tokens': old_count,
                    'updated_tokens': bounded.request.estimated_input_tokens,
                    'input_cap': 2816, 'output_cap': 1024,
                    'system_bytes': len(messages[0].content.encode()),
                    'source_context_preserved': True, 'latest_failure_result_preserved': True,
                    'omitted_history_pairs': len(bounded.omitted_history_hashes),
                    'original_request_sha256': exchange.request_hash,
                    'guide_sha256': hashlib.sha256(messages[0].content.encode()).hexdigest()})
        if not results:
            raise ValueError('no saved failing-check admission frame found')
        print(json.dumps({'inference_calls': 0, 'cloud_calls': 0, 'frames': results}, indent=2))
    finally:
        await factory.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-root', type=Path, required=True)
    parser.add_argument('--state-root', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    audit_root, state_root = args.audit_root.resolve(), args.state_root.resolve()
    if not audit_root.is_relative_to(root / 'build') or not state_root.is_relative_to(root / 'build'):
        parser.error('diagnostic inputs and state must be under workspace/build')
    asyncio.run(check(root, audit_root, state_root))


if __name__ == '__main__':
    main()
