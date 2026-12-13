"""Fixed resource probe. Execute only inside the constrained Linux container."""

import json
import subprocess
import sys
from pathlib import Path

root = Path('/sys/fs/cgroup')
memory = int((root / 'memory.max').read_text())
pids = int((root / 'pids.max').read_text())
quota, period = map(int, (root / 'cpu.max').read_text().split())
assert memory == 512 * 1024**2
assert pids == 32
assert quota / period == 2
allocation = subprocess.run([sys.executable, '-c', 'data = bytearray(1024**3)'],
                            capture_output=True, timeout=20, check=False)
assert allocation.returncode != 0, 'memory limit was not enforced'
children = []
limited = False
try:
    for _ in range(40):
        try:
            children.append(subprocess.Popen([sys.executable, '-c',
                                              'import time; time.sleep(30)']))
        except OSError:
            limited = True
            break
    assert limited, 'process limit was not enforced'
finally:
    for child in children:
        child.kill()
    for child in children:
        child.wait(timeout=10)


def cpu_statistics():
    return dict(line.split() for line in (root / 'cpu.stat').read_text().splitlines())


before = int(cpu_statistics()['nr_throttled'])
busy = [subprocess.Popen([sys.executable, '-c',
                         'import time\nend=time.monotonic()+3\nwhile time.monotonic()<end: pass'])
        for _ in range(4)]
for child in busy:
    assert child.wait(timeout=15) == 0
after = int(cpu_statistics()['nr_throttled'])
assert after > before, 'CPU quota was not observed'
print(json.dumps({'memory_max': memory, 'pids_max': pids, 'cpu_units': quota / period,
                  'memory_allocation_denied': True, 'process_creation_denied': limited,
                  'spawned_before_denial': len(children), 'cpu_throttled_periods': after - before}))
