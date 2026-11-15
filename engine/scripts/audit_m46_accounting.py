"""Read-only post-change audit; historical seals attest the old source only."""
import difflib,hashlib,json,pathlib,runpy,sqlite3,sys,zipfile
from localforge.benchmarks.harness import implementation_hash
root=pathlib.Path.cwd()
v=runpy.run_path('logs/m11-v46-url2-verify-20261105T213328Z.py')
for name,expected in v['PINS'].items(): v['hash_path'](name,expected)
counts={}
for name in v['SEALS']:
    record=json.loads((root/name).read_bytes())
    assert record['implementation_sha256']==v['SOURCE']
    counts[name]=len(record['artifact_sha256'])
    for path,expected in record['artifact_sha256'].items(): v['hash_path'](path,expected)
assert not v['errors'], v['errors']
with sqlite3.connect((root/v['DB']).resolve().as_uri()+'?mode=ro&immutable=1',uri=True) as db:
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
changes={}
with zipfile.ZipFile(root/v['WHEEL']) as wheel:
    for path in sorted((root/'src/localforge').rglob('*.py')):
        name=path.relative_to(root/'src').as_posix()
        old=wheel.read(name);new=path.read_bytes()
        if old!=new:
            changes[name]=''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),fromfile='qualified/'+name,tofile='current/'+name))
assert set(changes)=={'localforge/errors.py','localforge/agents/worker.py','localforge/conductor/service.py'},changes.keys()
record=dict(implementation_sha256=implementation_hash(),historical_source=v['SOURCE'],artifact_counts=counts,integrity='ok',historical_pins=v['PINS'],production_diffs=changes)
with pathlib.Path(sys.argv[1]).open('x',encoding='utf-8') as f:json.dump(record,f,indent=2)
print(json.dumps(record,indent=2))
