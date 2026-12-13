"""Required inspection covers the complete source without enlarging read caps."""

from __future__ import annotations

import asyncio
import hashlib

import pytest

from localforge.errors import ActionValidationError, WorkerLimitError
from localforge.models import CancellationToken
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker
from tests.m11.test_missing_import_guard import _fixture_with_imports
from tests.m11.test_required_inspection import done, read

__all__ = ['worker_fixture']


@pytest.mark.parametrize('content', [
    '# ' + 'a' * 2048 + '\nTAIL = 7\n',
    '# ' + 'a' * 1021 + '\N{EURO SIGN}' + 'b' * 30 + '\n',
    '# comment\r\n' * 150 + 'TAIL = 7\r\n',
    '',
])
def test_required_inspection_reads_all_pages_before_unlocking(worker_fixture, content):
    fixture = _fixture_with_imports(worker_fixture, content)
    raw = (fixture['source'] / 'tests/test_app.py').read_bytes()
    offset, steps = 0, []
    while True:
        steps.append(read(byte_offset=offset))
        offset += len(raw[offset:offset + 1024].decode('utf-8', errors='ignore').encode())
        if offset == len(raw):
            break
    provider, worker = _worker(fixture, [*steps, done()],
        required_read_paths=('tests/test_app.py',), max_turns=12)
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    pages = [turn.tool_result for turn in result.turns[:-1]]
    assert b''.join(page.value['content'].encode() for page in pages) == raw
    assert all(len(page.value['content'].encode()) <= 1024 for page in pages)
    assert all(page.value['sha256'] == hashlib.sha256(raw).hexdigest() for page in pages)
    assert pages[-1].value['next_byte_offset'] is None
    for index, request in enumerate(provider.requests[:-1]):
        branch, = request.response_schema['anyOf']
        assert branch['properties']['name']['const'] == 'read_file'
        args = branch['properties']['arguments']
        assert args['properties']['byte_offset']['const'] == pages[index].value['byte_offset']
    assert len(provider.requests[-1].response_schema['anyOf']) > 1


@pytest.mark.parametrize('bypass', [done(), read(), read(byte_offset=1025), read(byte_offset=True)])
def test_partial_inspection_cannot_unlock_or_skip_bytes(worker_fixture, bypass):
    fixture = _fixture_with_imports(worker_fixture, '# ' + 'x' * 1200 + '\n')
    _, worker = _worker(fixture, [read(), bypass], required_read_paths=('tests/test_app.py',))
    with pytest.raises(ActionValidationError, match='inspect required'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert worker.audit_records[0].tool_result.truncated
    assert worker.audit_records[1].tool_request is None


def test_inspection_pagination_preserves_turn_limit(worker_fixture):
    fixture = _fixture_with_imports(worker_fixture, '# ' + 'x' * 3000 + '\n')
    _, worker = _worker(fixture, [read(), read(byte_offset=1024)],
        required_read_paths=('tests/test_app.py',), max_turns=2)
    with pytest.raises(WorkerLimitError, match='turn limit'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert len(worker.audit_records) == 2
    assert fixture['dispatcher'].requests == []


@pytest.mark.parametrize('mutation', ['cursor', 'hash', 'length', 'clipped'])
def test_inspection_rejects_invalid_page_receipt(worker_fixture, monkeypatch, mutation):
    fixture = _fixture_with_imports(worker_fixture, '# ' + 'x' * 1200 + '\n')
    execute = fixture['executor'].execute

    async def corrupt(request, session):
        result = await execute(request, session)
        value = dict(result.value)
        value.update({'cursor': {'next_byte_offset': 1100}, 'hash': {'sha256': 'f' * 64},
            'length': {'selected_byte_length': 0}, 'clipped': {'content': 'clipped'}}[mutation])
        return result.model_copy(update={'value': value})

    monkeypatch.setattr(fixture['executor'], 'execute', corrupt)
    _, worker = _worker(fixture, [read()], required_read_paths=('tests/test_app.py',))
    with pytest.raises(ActionValidationError, match='inspection receipt'):
        asyncio.run(worker.run(cancel=CancellationToken()))


def test_read_cursor_respects_line_selection_and_utf8_boundary(worker_fixture):
    fixture = _fixture_with_imports(worker_fixture, '# header\nabc\N{EURO SIGN}def\n# footer\n')
    _, worker = _worker(fixture, [read(start_line=2, end_line=2, max_bytes=5),
        read(start_line=2, end_line=2, byte_offset=3, max_bytes=5),
        read(start_line=2, end_line=2, byte_offset=4),
        read(start_line=2, end_line=2, byte_offset=100), done()])
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    a, b, c, d = [turn.tool_result for turn in result.turns[:-1]]
    assert a.value['content'] == 'abc' and a.value['next_byte_offset'] == 3
    assert b.value['content'] == '\N{EURO SIGN}de' and b.value['next_byte_offset'] == 8
    assert not c.ok and c.error_class == 'unsupported_text'
    assert not d.ok and d.error_class == 'invalid_request'
