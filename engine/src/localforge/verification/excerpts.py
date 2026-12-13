"""Bounded display of untrusted diagnostics; never command or policy authority."""

from __future__ import annotations

import re

_DIAGNOSTIC = re.compile(
    r'^(?:[^\r\n]*:\d+:\d+:\s|[ \t]*[A-Z]+\d{3,4}\b|[ \t]*E[ \t]+'
    r'|[^\r\n]*\b[A-Za-z_]\w*(?:Error|Exception):)', re.MULTILINE)
_ASSERTION = re.compile(r'^>[ \t]+assert\b[^\r\n]*', re.MULTILINE)
_PYTEST_ERROR = re.compile(r'^[ \t]*E[ \t]+[^\r\n]+', re.MULTILINE)


def diagnostic_excerpt(value: str, limit: int) -> str:
    """Keep a failing assertion with its error, then diagnostics or output tail.

    Selection affects display only. Full output hashes and artifacts stay intact;
    recognized text has exactly the same untrusted status as all other output.
    """
    if limit < 1:
        raise ValueError('diagnostic excerpt byte limit must be positive')
    encoded = value.encode('utf-8')
    if len(encoded) <= limit:
        return value
    assertion, error = _ASSERTION.search(value), _PYTEST_ERROR.search(value)
    if assertion is not None and error is not None:
        # A chained exception can precede the assertion by hundreds of bytes.
        # Keep the demonstrated input/expectation beside the observed failure,
        # including when this excerpt is compacted again for a later attempt.
        failure = error.group().strip().encode('utf-8')[:max(1, limit // 2)]
        statement = assertion.group().strip().encode('utf-8')[:max(0, limit - len(failure) - 1)]
        return (statement.decode('utf-8', errors='ignore') + '\n' +
                failure.decode('utf-8', errors='ignore')).encode('utf-8')[:limit].decode('utf-8', errors='ignore')
    match = _DIAGNOSTIC.search(value)
    if match is not None:
        return value[match.start():].encode('utf-8')[:limit].decode('utf-8', errors='ignore')
    return encoded[-limit:].decode('utf-8', errors='ignore')
