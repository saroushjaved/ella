"""Install a locally built manager wheel over pinned administrative SSH.

Keep the original wheel/identity, preserve pinned dependencies and the immutable
container image, and verify the guest's installed manager against local source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from localforge.linux_executor import manager
from localforge.linux_executor.contracts import LinuxConnection, LinuxIdentity
from localforge.linux_executor.transport import ssh_argv
from localforge.serialization import canonical_json_bytes


def update(assets: Path, wheel: Path):
    if wheel.name != 'localforge-0.1.0.dev0-py3-none-any.whl':
        raise ValueError('unexpected package filename')
    data = wheel.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    root = assets / 'build/linux-vm'
    original = LinuxIdentity.model_validate_json((root / 'runtime/identity.json').read_bytes())
    connection = LinuxConnection.model_validate_json((root / 'connection.json').read_bytes())
    connection = connection.model_copy(update={'identity_file': str(root / 'credentials/admin')})
    argv = [*ssh_argv(connection)[:-1], 'lfadmin@' + connection.host]
    destination = '/opt/localforge/bootstrap/upgrades/' + digest
    command = 'sudo -n install -d -m 0755 ' + destination + '; sudo -n tee ' + destination + '/' + wheel.name + ' >/dev/null'
    subprocess.run([*argv, command], input=data, check=True, capture_output=True, timeout=60)
    # All substitutions are derived SHA256 hex or the fixed package filename.
    code = f'''
import hashlib,json,subprocess
from pathlib import Path
p=Path({destination + '/' + wheel.name!r})
assert hashlib.sha256(p.read_bytes()).hexdigest()=={digest!r}
identity=Path('/etc/localforge/identity.json')
saved=identity.with_name('identity.pre-{digest}.json')
with saved.open('xb') as f:f.write(identity.read_bytes())
subprocess.run(['/opt/localforge/venv/bin/pip','install','--no-index','--no-deps',
    '--force-reinstall',str(p)],check=True,capture_output=True,timeout=60)
from localforge.linux_executor import manager
document=json.loads(identity.read_bytes())
document['manager_sha256']=hashlib.sha256(Path(manager.__file__).read_bytes()).hexdigest()
document['wheel_sha256']={digest!r}
identity.write_text(json.dumps(document,sort_keys=True,separators=(',',':'))+'\\n')
subprocess.run(['chmod','-R','a+rX,go-w','/opt/localforge','/etc/localforge'],check=True)
print(json.dumps(document))
'''
    # Python source is trusted and quoted as a single POSIX shell argument.
    import shlex
    response = subprocess.run([*argv, 'sudo -n /opt/localforge/venv/bin/python -c ' + shlex.quote(code)],
        check=True, capture_output=True, timeout=120)
    updated = LinuxIdentity.model_validate_json(response.stdout)
    expected = original.model_copy(update={'manager_sha256': hashlib.sha256(Path(manager.__file__).read_bytes()).hexdigest(),
                                           'wheel_sha256': digest})
    if updated != expected:
        raise ValueError('installed guest identity differs from the expected package and VM')
    previous = root / ('identity-before-' + digest + '.json')
    with previous.open('xb') as output:
        output.write(canonical_json_bytes(original))
    (root / 'runtime/identity.json').write_bytes(canonical_json_bytes(updated))
    print(json.dumps({'status': 'updated_unqualified', 'identity': updated.model_dump(mode='json')}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheel', required=True, type=Path)
    args = parser.parse_args()
    update(Path(__file__).resolve().parents[1], args.wheel.resolve())
