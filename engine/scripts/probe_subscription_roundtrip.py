"""Exercise the pinned CLI's complete response against loopback, without cloud auth."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from localforge.supervisor._codex_process import run
from localforge.supervisor.codex_subscription import CodexExecTransport
from localforge.supervisor.openai_responses import _strict_decision_schema


def main():
    root = Path('build/m38-subscription-roundtrip2').resolve()
    root.mkdir(exist_ok=False)
    decision = {'schema_version':1,'decision_id':str(uuid4()),'packet_id':str(uuid4()),
        'source_revision':'a'*40,'decision_kind':'require_human','diagnosis':'Synthetic loopback response.',
        'allowed_task_ids':[],'allowed_acceptance_changes':[],'proposed_replan_operations':[],
        'confidence':0.9,'safety_flags':[]}
    output = json.dumps(decision)
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers['Content-Length']))
            captured.append(json.loads(raw))
            item = {'id':'msg_offline','type':'message','role':'assistant','status':'completed',
                'content':[{'type':'output_text','text':output,'annotations':[]}]}
            events = [
                {'type':'response.created','response':{'id':'resp_offline','object':'response','status':'in_progress','output':[]}},
                {'type':'response.output_item.added','output_index':0,'item':{**item,'content':[],'status':'in_progress'}},
                {'type':'response.content_part.added','item_id':'msg_offline','output_index':0,'content_index':0,
                    'part':{'type':'output_text','text':'','annotations':[]}},
                {'type':'response.output_text.delta','item_id':'msg_offline','output_index':0,'content_index':0,'delta':output},
                {'type':'response.output_text.done','item_id':'msg_offline','output_index':0,'content_index':0,'text':output},
                {'type':'response.content_part.done','item_id':'msg_offline','output_index':0,'content_index':0,'part':item['content'][0]},
                {'type':'response.output_item.done','output_index':0,'item':item},
                {'type':'response.completed','response':{'id':'resp_offline','object':'response','status':'completed',
                    'output':[item],'usage':{'input_tokens':1000,'output_tokens':100,'total_tokens':1100,
                        'input_tokens_details':{'cached_tokens':0}}}},
            ]
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.end_headers()
            for event in events:
                self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode())
                self.wfile.flush()

        def log_message(self,*args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    binary = Path('.tools/codex-0.156.1/package/vendor/x86_64-pc-windows-msvc/bin/codex.exe').resolve()
    schema = root/'schema.json'
    schema.write_text(json.dumps(_strict_decision_schema()),encoding='utf-8')
    output_path = root/'decision.json'
    command = [str(binary),'--no-daemon','exec',*CodexExecTransport._profile_arguments(root)]
    for setting in ('model_provider="offline_probe"','model_providers.offline_probe.name="Offline loopback"',
        f'model_providers.offline_probe.base_url="http://127.0.0.1:{server.server_port}/v1"',
        'model_providers.offline_probe.wire_api="responses"',
        'model_providers.offline_probe.requires_openai_auth=false',
        'model_providers.offline_probe.request_max_retries=0','model_providers.offline_probe.stream_max_retries=0'):
        command.extend(('-c',setting))
    command.extend(('--model','gpt-6-astra','--cd',str(root),'--output-schema',str(schema),
        '--output-last-message',str(output_path),'--json','-'))
    env = {k:v for k,v in CodexExecTransport._environment().items()
        if not k.upper().startswith('CODEX') and not k.upper().endswith('_PROXY')}
    env['CODEX_HOME'] = str(root/'isolated-home')
    (root/'isolated-home').mkdir()
    try:
        result = run(command,input_text='Return the synthetic decision from the loopback fixture.',
            cwd=root,env=env,timeout_seconds=30)
    finally:
        server.shutdown()
        server.server_close()
    (root/'stdout.log').write_text(result.stdout,encoding='utf-8')
    (root/'stderr.log').write_text(result.stderr,encoding='utf-8')
    (root/'requests.json').write_text(json.dumps(captured,indent=2),encoding='utf-8')
    evidence = {'returncode':result.returncode,'loopback_requests':len(captured),'cloud_calls':0,
        'parse_success':False,'error':None}
    try:
        parsed = CodexExecTransport._parse_events(result.stdout,output_path.read_text(encoding='utf-8'))
        evidence.update(parse_success=True,usage=parsed.usage.model_dump(mode='json'))
    except Exception as exc:
        evidence['error']=str(exc)
    (root/'result.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps(evidence))


if __name__=='__main__':
    main()
