"""Replay failed reviews with verified path choices and explicit diagnosis guidance."""
import argparse
import asyncio
import json
import re
import hashlib
from pathlib import Path

from localforge.agents.prompts import reviewer_system_prompt
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.models import CancellationToken
from localforge.models.protocol import ModelRequest, parse_review_action, review_action_schema
from localforge.security import read_verified_regular_file

GUIDANCE = (
    '\nFor a failed implementation, explain the concrete defect in the current code '
    'and one corrective change supported by failure evidence. Use exact repository '
    'paths without line suffixes. Choose recommended_repair_scope from the declared '
    'write_scope. Preserve protected acceptance tests.')


async def main(args):
    args.root.mkdir(exist_ok=False)
    shared = LocalRuntimeFactory(Path(__file__).resolve().parents[1], execution_backend='linux_docker')
    records = []
    try:
        await shared.ready(args.root)
        for path in args.audits:
            exchange = json.loads(path.read_bytes())['document']['exchanges'][0]
            old = ModelRequest.model_validate_json(json.dumps(exchange['request']))
            payload = old.messages[1].content.split('\n', 1)[1].split(
                '\nUNTRUSTED WORKER/VERIFICATION EVIDENCE\n', 1)[0]
            context = json.loads(payload)
            if args.assertion_evidence:
                for item in context['previous_attempt_items']:
                    prefix, raw = item['summary'].split('\n', 1)
                    prior = json.loads(raw)
                    historical = prior.get('historical_check')
                    owner_id = historical['attempt_id'] if historical else item['attempt_id']
                    old_check = (historical or prior).get('check')
                    if not old_check:
                        continue
                    project = path.parent.parent
                    record = json.loads((project / 'repair-feedback' /
                        (owner_id.replace('-', '') + '.json')).read_bytes())['document']['check']
                    for key in ('stderr_artifact_sha256', 'stdout_artifact_sha256'):
                        digest = record.get(key)
                        if not digest or digest == hashlib.sha256(b'').hexdigest():
                            continue
                        data, _, _ = read_verified_regular_file(project / 'artifacts' / digest[:2] / digest,
                            trusted_root=project / 'artifacts', max_bytes=8 * 1024**2, expected_sha256=digest)
                        full = data.decode('utf-8', errors='replace')
                        assertion = re.search(r'^>\s+assert\b[^\r\n]*', full, re.MULTILINE)
                        error = re.search(r'^\s*E\s+[^\r\n]+', full, re.MULTILINE)
                        if assertion and error:
                            old_check['output_excerpt'] = (assertion.group().strip() + '\n' +
                                error.group().strip()).encode()[:120].decode(errors='ignore')
                            item['summary'] = prefix + '\n' + json.dumps(prior, separators=(',', ':'))
                        break
            policy = next(i for i in context['instruction_items']
                if i['source'] == 'localforge:trusted-task-policy')
            scope = json.loads(policy['content'].split('\n')[-1])['write_scope']
            schema = review_action_schema()
            schema['properties']['findings']['minItems'] = 1
            schema['required'] = [*schema.get('required', ()), 'findings']
            schema['properties']['recommended_repair_scope']['items']['enum'] = scope
            schema['$defs']['ReviewFinding']['properties']['affected_paths']['items']['enum'] = sorted(
                set(scope) | {i['path'] for i in context['file_items']})
            if args.diagnosis:
                schema['properties'] = {'reasoning': {'type': 'string', 'minLength': 1, 'maxLength': 512},
                    **schema['properties']}
                schema['required'] = [*schema['required'], 'reasoning']
            system = old.messages[0].model_copy(update={'content': reviewer_system_prompt() + GUIDANCE + (
                '\nBefore the verdict, summarize the failing assertion, the concrete cause in the source, '
                'and the corrective change in brief reasoning.' if args.diagnosis else '')})
            user = old.messages[1].model_copy(update={'content':
                old.messages[1].content.split('\n', 1)[0] + '\n' + json.dumps(context, separators=(',', ':')) +
                '\nUNTRUSTED WORKER/VERIFICATION EVIDENCE\n' + old.messages[1].content.split(
                    '\nUNTRUSTED WORKER/VERIFICATION EVIDENCE\n', 1)[1]})
            request = old.model_copy(update={'messages': (system, user), 'response_schema': schema,
                'context_hash': hashlib.sha256(user.content.encode()).hexdigest()})
            bounded = await bound_local_request(request, 2816, shared.count_input_tokens, CancellationToken())
            response = await shared.server.provider().complete(bounded.request, cancel=CancellationToken())
            document = json.loads(response.content)
            document.pop('reasoning', None)
            action = parse_review_action(json.dumps(document))
            records.append({'audit': str(path), 'request': bounded.request.model_dump(mode='json'),
                'response': response.model_dump(mode='json'), 'scope_valid': set(action.recommended_repair_scope) <= set(scope)})
            (args.root / 'results.json').write_text(json.dumps(records, indent=2))
            print(path.name, response.content, flush=True)
    finally:
        await shared.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--assertion-evidence', action='store_true')
    parser.add_argument('--diagnosis', action='store_true')
    parser.add_argument('audits', type=Path, nargs='+')
    asyncio.run(main(parser.parse_args()))
