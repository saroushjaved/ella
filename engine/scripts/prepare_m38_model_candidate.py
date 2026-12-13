"""Download one isolated, hash-pinned evaluation artifact; never change defaults."""
import hashlib
import json
import time
import urllib.request
from pathlib import Path

ROOT = Path('build/m38-model-candidate')
REVISION = 'e87f176479d0855a907a41277aca2f8ee7a09523'
NAME = 'Qwen3.5-4B-Q4_K_M.gguf'
SHA256 = '00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4'
SIZE = 2740937888


def main():
    ROOT.mkdir(exist_ok=True)
    target = ROOT / NAME
    assert not target.exists()
    url = f'https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/{REVISION}/{NAME}'
    digest = hashlib.sha256()
    count = 0
    last = time.monotonic()
    with urllib.request.urlopen(url,timeout=30) as response, target.open('xb') as output:
        while data := response.read(4*1024*1024):
            count += len(data)
            if count > SIZE:
                raise ValueError('candidate exceeds pinned byte length')
            output.write(data)
            digest.update(data)
            if time.monotonic()-last > 20:
                print(json.dumps({'downloaded':count,'expected':SIZE}),flush=True)
                last = time.monotonic()
    if count != SIZE or digest.hexdigest() != SHA256:
        raise ValueError('candidate size or digest does not match the selected immutable artifact')
    evidence = {'repository':'unsloth/Qwen3.5-4B-GGUF','revision':REVISION,
        'file':NAME,'bytes':count,'sha256':digest.hexdigest(),'status':'verified_evaluation_only',
        'production_model_changed':False,'cloud_calls':0}
    (ROOT/'artifact.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps(evidence),flush=True)


if __name__=='__main__':
    main()
