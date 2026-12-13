"""One-time deterministic fixture builder. No benchmark implementation is executed."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from localforge.benchmarks.catalog import BenchmarkProject, canonical_id
from localforge.models.protocol import PlanAction, PlanTaskDraft

ROOT = Path(__file__).resolve().parents[1]


def lint_clean_contracts(initial):
    """Keep protected tests compatible with the trial's pinned Ruff check."""
    pinned = ROOT / 'build/m6-runtime/ruff/ruff.exe'
    ruff = str(pinned) if pinned.is_file() else shutil.which('ruff')
    if not ruff:
        raise RuntimeError('Ruff is required to freeze benchmark contracts')
    with TemporaryDirectory(dir=ROOT / 'build') as temporary:
        root = Path(temporary)
        for path, content in initial.items():
            destination = root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding='utf-8')
        subprocess.run([ruff, 'check', '--select', 'I', '--fix', str(root)],
                       check=True, capture_output=True, text=True)
        subprocess.run([ruff, 'check', str(root)], check=True, capture_output=True, text=True)
        return {path: (root / path).read_text(encoding='utf-8')
                for path in initial}


def make(name, profile, objective, tasks, imports=()):
    initial = {'.ruff.toml': '[lint.isort]\nknown-first-party = ["src"]\n',
               'pytest.ini': '[pytest]\ntestpaths = tests\n',
               'tests/test_baseline.py': 'def test_baseline():\n    assert True\n',
               'README.md': objective + '\n\nAcceptance contracts in validation are immutable. '
                            'Implement only the specified task paths. Use the protected task check.\n'}
    drafts = []
    for key, description, dependencies, package, contract in tasks:
        initial[f'validation/test_{key}.py'] = contract
        drafts.append(PlanTaskDraft(key=key, title=key.replace('_', ' '),
            description=f'{description} Read validation/test_{key}.py for the protected contract. '
                        f'Implement src/{package}/{key}.py; optional generated tests belong only in tests/test_{key}.py. '
                        f'Run task.{key}, then complete with exactly the changed paths.',
            dependency_keys=tuple(dependencies),
            write_scope=(f'src/{package}/{key}.py', f'tests/test_{key}.py'),
            required_check_ids=(f'task.{key}',), priority=100 - len(drafts)))
    initial = lint_clean_contracts(initial)
    identities = [canonical_id(name, task.key, initial[f'validation/test_{task.key}.py'])
                  for task in drafts]
    project = BenchmarkProject(benchmark_id=name, objective=objective, profile=profile,
        required_imports=tuple(imports), initial_files=initial,
        plan=PlanAction(summary=objective, tasks=tuple(drafts)), canonical_task_ids=tuple(identities))
    data = (json.dumps(project.model_dump(mode='json'), sort_keys=True, indent=2, ensure_ascii=True) + '\n').encode()
    destination = ROOT / 'src/localforge/benchmarks/projects' / (name + '.json')
    destination.parent.mkdir(parents=True, exist_ok=True)
    mode = 'wb' if '--refreeze-lint' in sys.argv else 'xb'
    with destination.open(mode) as stream:
        stream.write(data)
    print(name, hashlib.sha256(data).hexdigest())


def task(key, description, dependencies, package, assertions, preamble=''):
    contract = f'from src.{package}.{key} import *\n{preamble}\n\ndef test_contract(tmp_path):\n'
    contract += '\n'.join('    ' + line for line in assertions.splitlines()) + '\n'
    return key, description, dependencies, package, contract


def main():
    make('expense_cli', 'python_cli', 'Build a SQLite-backed expense tracker CLI with integer cents, categorized totals and CSV export.', [
        task('amounts', 'Implement money_cents(text) -> int: positive/zero decimal string with at most two decimals; reject negative, invalid and nonfinite input with ValueError.', [], 'expense',
             "assert money_cents('12.34') == 1234\nassert money_cents('0') == 0\nfor value in ('-1', 'NaN', '1.234', 'bad'):\n    with pytest.raises(ValueError):\n        money_cents(value)", 'import pytest'),
        task('storage', 'Implement Ledger(path), add(category, cents, note) -> integer id, rows() -> ordered dictionaries with id/category/cents/note and close(). Use SQLite and parameterized SQL; reject empty category or negative cents.', [], 'expense',
             "ledger = Ledger(tmp_path / 'ledger.db')\nassert ledger.add('food', 1234, \"quote'\") == 1\nassert ledger.rows() == [{'id': 1, 'category': 'food', 'cents': 1234, 'note': \"quote'\"}]\nwith pytest.raises(ValueError):\n    ledger.add('', -1, '')\nledger.close()", 'import pytest'),
        task('summary', 'Implement totals(rows) -> category-to-cents dictionary sorted by category.', [], 'expense',
             "assert totals([{'category': 'food', 'cents': 100}, {'category': 'food', 'cents': 23}, {'category': 'travel', 'cents': 50}]) == {'food': 123, 'travel': 50}\nassert totals([]) == {}"),
        task('export', 'Implement csv_text(rows) -> string using csv.writer, header id,category,cents,note and correct quoting/newlines.', [], 'expense',
             "import csv, io\ntext = csv_text([{'id': 1, 'category': 'food', 'cents': 123, 'note': 'a,b'}])\nassert list(csv.reader(io.StringIO(text))) == [['id', 'category', 'cents', 'note'], ['1', 'food', '123', 'a,b']]"),
        task('cli', 'Implement main(argv=None) -> 0. argparse accepts --db PATH before command: add CATEGORY AMOUNT --note TEXT, list, summary, export. Print JSON for add/list/summary, CSV for export. main can be called with a list of arguments.', ['amounts', 'storage', 'summary', 'export'], 'expense',
             "db = str(tmp_path / 'db.sqlite')\nwith contextlib.redirect_stdout(io.StringIO()) as out:\n    assert main(['--db', db, 'add', 'food', '1.25', '--note', 'meal']) == 0\nwith contextlib.redirect_stdout(io.StringIO()) as out:\n    assert main(['--db', db, 'summary']) == 0\nassert json.loads(out.getvalue()) == {'food': 125}", 'import contextlib\nimport io\nimport json'),
    ])
    make('url_shortener', 'fastapi', 'Build an authenticated SQLite FastAPI URL shortener with safe HTTP redirects, deterministic codes, rate limits and integration/security checks.', [
        task('database', 'Implement connect(path) -> sqlite3.Connection with Row row_factory and table links(id INTEGER PRIMARY KEY, url TEXT, owner TEXT).', [], 'shortener',
             "conn = connect(tmp_path / 'links.db')\nconn.execute('INSERT INTO links(url, owner) VALUES (?, ?)', ('https://example.com', 'owner'))\nconn.commit()\nassert conn.execute('SELECT url FROM links').fetchone()['url'] == 'https://example.com'\nconn.close()"),
        task('auth', 'Implement authorize(provided, expected) -> None, comparing nonempty token strings with hmac.compare_digest; raise ValueError on mismatch.', [], 'shortener',
             "assert authorize('secret-token', 'secret-token') is None\nfor token in ('', 'wrong'):\n    with pytest.raises(ValueError):\n        authorize(token, 'secret-token')", 'import pytest'),
        task('codes', 'Implement encode(number) -> base62 string with alphabet 0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ; zero is 0; reject negatives with ValueError.', [], 'shortener',
             "assert encode(0) == '0'\nassert encode(61) == 'Z'\nassert encode(62) == '10'\nwith pytest.raises(ValueError):\n    encode(-1)", 'import pytest'),
        task('urls', 'Implement validate_url(text) -> original URL, accepting only http/https with a hostname, no userinfo or whitespace/control characters; otherwise ValueError.', [], 'shortener',
             "assert validate_url('https://example.com/a?q=1') == 'https://example.com/a?q=1'\nfor url in ('javascript:alert(1)', 'file:///etc/passwd', 'https://user:pw@example.com', 'https://example.com/\\n'):\n    with pytest.raises(ValueError):\n        validate_url(url)", 'import pytest'),
        task('repository', 'Implement Store(connection), create(url, owner) -> code using codes.encode(row id), resolve(code) -> url or KeyError; list_owner(owner) -> list of dictionaries code/url. Parameterize SQL.', ['database', 'codes'], 'shortener',
             "from src.shortener.database import connect\nstore = Store(connect(tmp_path / 'db'))\ncode = store.create('https://example.com', 'alice')\nassert store.resolve(code) == 'https://example.com'\nassert store.list_owner('alice') == [{'code': code, 'url': 'https://example.com'}]\nassert store.list_owner('bob') == []\nwith pytest.raises(KeyError):\n    store.resolve('not-found')", 'import pytest'),
        task('limits', 'Implement Limiter(max_requests, window_seconds, clock), allow(key) -> bool. Per-key fixed windows; injected clock callable supplies seconds.', [], 'shortener',
             "now = [0.0]\nlimiter = Limiter(2, 10, lambda: now[0])\nassert limiter.allow('a') and limiter.allow('a')\nassert not limiter.allow('a')\nassert limiter.allow('b')\nnow[0] = 10\nassert limiter.allow('a')"),
        task('models', 'Implement Pydantic LinkCreate(url: str) validated by urls.validate_url and LinkOut(code: str, url: str).', ['urls'], 'shortener',
             "assert LinkCreate(url='https://example.com').url == 'https://example.com'\nassert LinkOut(code='1', url='https://example.com').code == '1'\nwith pytest.raises(ValueError):\n    LinkCreate(url='javascript:x')", 'import pytest'),
        task('service', 'Implement Service(store, token), create(provided_token, url) -> code: authorize and validate URL, owner is owner; resolve(code) delegates Store.', ['repository', 'auth', 'urls'], 'shortener',
             "from src.shortener.database import connect\nfrom src.shortener.repository import Store\nservice = Service(Store(connect(tmp_path / 'db')), 'secret-token')\ncode = service.create('secret-token', 'https://example.com')\nassert service.resolve(code) == 'https://example.com'\nwith pytest.raises(ValueError):\n    service.create('wrong', 'https://example.com')", 'import pytest'),
        task('api', 'Implement create_app(db_path, token) -> FastAPI. POST /links with JSON url and Authorization Bearer token returns 201 code/url; GET /{code} redirects 307; GET /links requires bearer, returns list. Invalid URLs 422, missing/wrong auth 401, unknown code 404. SQLite must work across TestClient threads.', ['service', 'models', 'limits'], 'shortener',
             "client = TestClient(create_app(str(tmp_path / 'db'), 'secret-token'))\nassert client.post('/links', json={'url': 'https://example.com'}).status_code == 401\nresult = client.post('/links', json={'url': 'https://example.com'}, headers={'Authorization': 'Bearer secret-token'})\nassert result.status_code == 201\ncode = result.json()['code']\nredirect = client.get('/' + code, follow_redirects=False)\nassert redirect.status_code == 307 and redirect.headers['location'] == 'https://example.com'\nassert client.get('/missing').status_code == 404", 'from fastapi.testclient import TestClient'),
        task('security', 'Implement safe_redirect(url) by validate_url; reject URLs with CR/LF even percent-encoded (%0a/%0d, case insensitive).', ['api', 'urls'], 'shortener',
             "assert safe_redirect('https://example.com/a') == 'https://example.com/a'\nfor value in ('javascript:x', 'https://example.com/%0D%0Aevil'):\n    with pytest.raises(ValueError):\n        safe_redirect(value)\nfrom fastapi.testclient import TestClient\nfrom src.shortener.api import create_app\nclient = TestClient(create_app(str(tmp_path / 'db'), 'secret-token'))\nassert client.post('/links', json={'url': 'javascript:x'}, headers={'Authorization': 'Bearer secret-token'}).status_code == 422", 'import pytest'),
    ], ('fastapi', 'httpx', 'pydantic'))
    service_tasks = [
        task('payloads', 'Implement validate_payload(value) -> same dictionary; require nonempty string kind and dict data, reject other values with ValueError.', [], 'jobs',
             "assert validate_payload({'kind': 'email', 'data': {}}) == {'kind': 'email', 'data': {}}\nfor value in ({}, [], {'kind': '', 'data': {}}):\n    with pytest.raises(ValueError):\n        validate_payload(value)", 'import pytest'),
        task('identifiers', 'Implement job_id(key) -> first 24 hex characters of SHA256 of UTF-8 nonempty key; reject empty keys with ValueError.', [], 'jobs',
             "import hashlib\nassert job_id('key') == hashlib.sha256(b'key').hexdigest()[:24]\nwith pytest.raises(ValueError):\n    job_id('')", 'import pytest'),
        task('states', 'Implement transition(current, target) -> target; only pending->running, running->succeeded/failed, failed->pending. Otherwise ValueError.', [], 'jobs',
             "assert transition('pending', 'running') == 'running'\nassert transition('running', 'succeeded') == 'succeeded'\nwith pytest.raises(ValueError):\n    transition('succeeded', 'pending')", 'import pytest'),
        task('serialization', 'Implement dumps(value) -> canonical JSON string sorted keys, compact separators, no NaN; loads(text) -> JSON value.', [], 'jobs',
             "assert dumps({'b': 2, 'a': 1}) == '{\"a\":1,\"b\":2}'\nassert loads(dumps({'a': 1})) == {'a': 1}\nwith pytest.raises(ValueError):\n    dumps(float('nan'))", 'import pytest'),
        task('auth', 'Implement authenticate(provided, expected) -> bool using constant-time comparison of nonempty string tokens.', [], 'jobs',
             "assert authenticate('secret', 'secret')\nassert not authenticate('', '')\nassert not authenticate('wrong', 'secret')"),
        task('rate_limit', 'Implement RateLimit(limit), allow(key) -> bool; each key permits limit calls, reset() clears counts.', [], 'jobs',
             "limiter = RateLimit(1)\nassert limiter.allow('a') and not limiter.allow('a')\nassert limiter.allow('b')\nlimiter.reset()\nassert limiter.allow('a')"),
        task('retry', 'Implement delay(attempt, base=1, maximum=60) -> min(maximum, base*2**(attempt-1)); attempts start at 1, otherwise ValueError.', [], 'jobs',
             "assert delay(1) == 1 and delay(3) == 4\nassert delay(100) == 60\nwith pytest.raises(ValueError):\n    delay(0)", 'import pytest'),
        task('metrics', 'Implement Metrics(), increment(name, amount=1), snapshot() -> a sorted copy of integer counters. Reject negative amounts.', [], 'jobs',
             "metrics = Metrics()\nmetrics.increment('done'); metrics.increment('done', 2)\nassert metrics.snapshot() == {'done': 3}\nsnap = metrics.snapshot(); snap['done'] = 100\nassert metrics.snapshot()['done'] == 3\nwith pytest.raises(ValueError):\n    metrics.increment('done', -1)", 'import pytest'),
        task('database', 'Implement connect(path) -> SQLite connection with Row factory, jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT,attempts INTEGER) table and foreign keys enabled.', [], 'jobs',
             "conn = connect(tmp_path / 'db')\nassert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1\nassert conn.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 0\nconn.close()"),
        task('store', 'Implement Store(connection), put(id,payload) -> bool (new True, duplicate False), get(id) -> dict id/payload/state/attempts (decoded payload), update(id,state,attempts), pending() -> list dict ordered id. Initial state pending, attempts 0.', ['database', 'serialization'], 'jobs',
             "from src.jobs.database import connect\nstore = Store(connect(tmp_path / 'db'))\nassert store.put('a', {'kind': 'email', 'data': {}})\nassert not store.put('a', {'kind': 'other', 'data': {}})\nassert store.get('a')['state'] == 'pending'\nstore.update('a', 'running', 1)\nassert store.get('a')['attempts'] == 1\nassert store.pending() == []"),
        task('enqueue', 'Implement enqueue(store, key, payload) -> id: validate_payload, job_id, idempotent store.put.', ['store', 'payloads', 'identifiers'], 'jobs',
             "from src.jobs.database import connect\nfrom src.jobs.store import Store\nstore = Store(connect(tmp_path / 'db'))\nid1 = enqueue(store, 'key', {'kind': 'email', 'data': {}})\nassert enqueue(store, 'key', {'kind': 'email', 'data': {}}) == id1\nassert len(store.pending()) == 1"),
        task('handlers', 'Implement Registry(), register(kind, callable), run(payload) -> registered callable(payload["data"]); unknown kind raises KeyError.', ['payloads'], 'jobs',
             "registry = Registry()\nregistry.register('sum', lambda data: sum(data['values']))\nassert registry.run({'kind': 'sum', 'data': {'values': [1, 2]}}) == 3\nwith pytest.raises(KeyError):\n    registry.run({'kind': 'missing', 'data': {}})", 'import pytest'),
        task('worker', 'Implement process_one(store, registry, metrics) -> bool: take first pending job or False, mark running attempts+1, run handler, mark succeeded or failed, increment succeeded/failed counter; return True for processed job.', ['store', 'handlers', 'states', 'metrics'], 'jobs',
             "from src.jobs.database import connect\nfrom src.jobs.store import Store\nfrom src.jobs.handlers import Registry\nfrom src.jobs.metrics import Metrics\nstore = Store(connect(tmp_path / 'db')); registry = Registry(); metrics = Metrics()\nregistry.register('ok', lambda data: 1)\nstore.put('a', {'kind': 'ok', 'data': {}})\nassert process_one(store, registry, metrics)\nassert store.get('a')['state'] == 'succeeded'\nassert metrics.snapshot()['succeeded'] == 1\nassert not process_one(store, registry, metrics)"),
        task('recovery', 'Implement recover_failed(store, id, max_attempts=3) -> bool: failed jobs below cap reset pending via states.transition; otherwise False.', ['store', 'states', 'retry'], 'jobs',
             "from src.jobs.database import connect\nfrom src.jobs.store import Store\nstore = Store(connect(tmp_path / 'db')); store.put('a', {})\nstore.update('a', 'failed', 1)\nassert recover_failed(store, 'a')\nstore.update('a', 'failed', 3)\nassert not recover_failed(store, 'a')"),
        task('service', 'Implement Service(store, token, limiter), submit(provided,key,payload) -> id: reject bad authentication with PermissionError, exhausted limits with ValueError, then enqueue.', ['enqueue', 'auth', 'rate_limit'], 'jobs',
             "from src.jobs.database import connect\nfrom src.jobs.store import Store\nfrom src.jobs.rate_limit import RateLimit\nservice = Service(Store(connect(tmp_path / 'db')), 'secret', RateLimit(1))\nwith pytest.raises(PermissionError):\n    service.submit('wrong', 'key', {'kind': 'ok', 'data': {}})\nassert service.submit('secret', 'key', {'kind': 'ok', 'data': {}})\nwith pytest.raises(ValueError):\n    service.submit('secret', 'key2', {'kind': 'ok', 'data': {}})", 'import pytest'),
        task('health', 'Implement status(store, metrics) -> dictionary pending (count) and counters (metrics snapshot).', ['store', 'metrics'], 'jobs',
             "from src.jobs.database import connect\nfrom src.jobs.store import Store\nfrom src.jobs.metrics import Metrics\nstore = Store(connect(tmp_path / 'db')); metrics = Metrics(); store.put('a', {})\nassert status(store, metrics) == {'pending': 1, 'counters': {}}"),
        task('security', 'Implement safe_key(value) -> original nonempty ASCII key up to 64 chars containing only alphanumerics, dash or underscore; otherwise ValueError.', ['service'], 'jobs',
             "assert safe_key('job-1') == 'job-1'\nfor value in ('../escape', 'x\\n', '', 'x' * 65, \"x'; DROP TABLE jobs;--\"):\n    with pytest.raises(ValueError):\n        safe_key(value)", 'import pytest'),
        task('integration', 'Implement run_batch(store, registry, metrics, maximum=100) -> number processed, calling worker.process_one up to maximum. Reject maximum<0. Exercise persistent processing and failed-job recovery.', ['worker', 'recovery', 'service', 'health', 'security'], 'jobs',
             "from src.jobs.database import connect\nfrom src.jobs.store import Store\nfrom src.jobs.handlers import Registry\nfrom src.jobs.metrics import Metrics\nfrom src.jobs.recovery import recover_failed\nstore = Store(connect(tmp_path / 'db')); registry = Registry(); metrics = Metrics()\nregistry.register('ok', lambda data: data)\nstore.put('a', {'kind': 'ok', 'data': {}}); store.put('b', {'kind': 'missing', 'data': {}})\nassert run_batch(store, registry, metrics) == 2\nassert store.get('a')['state'] == 'succeeded' and store.get('b')['state'] == 'failed'\nassert recover_failed(store, 'b')\nregistry.register('missing', lambda data: data)\nassert run_batch(store, registry, metrics) == 1\nassert metrics.snapshot() == {'succeeded': 2, 'failed': 1}"),
    ]
    make('job_service', 'python_cli', 'Build a multi-module persistent job processing service with idempotency, bounded retries, rate limiting, authentication, metrics and integration/security checks.', service_tasks)


if __name__ == '__main__':
    main()
