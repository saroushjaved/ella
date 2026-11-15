"""Download one isolated, hash-pinned evaluation artifact; never change defaults."""
import hashlib
import json
import time
import urllib.request
from pathlib import Path

ROOT = Path('build/m39-model-candidate')
REVISION = '3885219b6810b007914f3a7950a8d1b469d598a5'
NAME = 'Qwen3.5-9B-Q4_K_M.gguf'
SHA256 = '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8'
SIZE = 5680522464


def main():
    ROOT.mkdir(exist_ok=True)
    target = ROOT / NAME
    assert not target.exists()
    url = f'https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/{REVISION}/{NAME}'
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
    evidence = {'repository':'unsloth/Qwen3.5-9B-GGUF','revision':REVISION,
        'file':NAME,'bytes':count,'sha256':digest.hexdigest(),'status':'verified_evaluation_only',
        'production_model_changed':False,'cloud_calls':0}
    (ROOT/'artifact.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps(evidence),flush=True)


if __name__=='__main__':
    main()
