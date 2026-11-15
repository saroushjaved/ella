"""Bounded UTF-8 newline-delimited JSON-RPC; stdout contains protocol only."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import BinaryIO

MAX_INPUT_BYTES = 256 * 1024
MAX_OUTPUT_BYTES = 512 * 1024
MAX_NODES = 8192
MAX_DEPTH = 24


class MessageError(ValueError):
    pass


def encode(value: dict) -> bytes:
    data = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('utf-8')
    if len(data) > MAX_OUTPUT_BYTES:
        raise MessageError('response_too_large')
    return data + b'\n'


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MessageError('duplicate_key')
        result[key] = value
    return result


def decode(data: bytes) -> dict:
    if len(data) > MAX_INPUT_BYTES or not data.endswith(b'\n'):
        raise MessageError('invalid_frame')
    try:
        value = json.loads(data.decode('utf-8'), object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(MessageError('nonfinite_json')))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise MessageError('invalid_json') from exc
    pending = [(value, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise MessageError('json_bounds')
        if isinstance(item, dict):
            if any(not key or len(key) > 128 for key in item):
                raise MessageError('invalid_key')
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, str):
            if len(item) > 64 * 1024 or any(0xD800 <= ord(char) <= 0xDFFF for char in item):
                raise MessageError('invalid_string')
    if type(value) is not dict:
        raise MessageError('object_required')
    return value


def error(identifier, code: int, message: str) -> dict:
    return {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': code, 'message': message}}


def serve(reader: BinaryIO, writer: BinaryIO, handler: Callable[[dict], dict | None]) -> None:
    while True:
        data = reader.readline(MAX_INPUT_BYTES + 1)
        if not data:
            return
        if len(data) > MAX_INPUT_BYTES or not data.endswith(b'\n'):
            writer.write(encode(error(None, -32700, 'invalid_frame')))
            writer.flush()
            # A missing delimiter or oversized frame cannot safely be resynchronized.
            return
        try:
            message = decode(data)
        except MessageError:
            response = error(None, -32700, 'invalid_json')
        else:
            response = handler(message)
        if response is not None:
            try:
                data = encode(response)
            except (MessageError, ValueError, UnicodeError):
                data = encode(error(response.get('id'), -32603, 'response_too_large'))
            writer.write(data)
            writer.flush()
