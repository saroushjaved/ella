"""Exercise the prepared FastAPI image through the existing sealed M6 verifier.

The extra trusted fixture executes only in Windows Sandbox. This does not admit
the image into the production runtime or modify the previous M6 qualification.
"""

from __future__ import annotations

import m6_live_smoke

_original_fixture = m6_live_smoke._create_fixture

_API_TEST = '''from importlib.metadata import version

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel


class Payload(BaseModel):
    number: int


app = FastAPI()


@app.post('/double')
def double(payload: Payload):
    return {'value': payload.number * 2}


def test_offline_fastapi_pydantic_httpx_stack():
    assert version('fastapi') == '0.143.0'
    assert version('httpx') == '0.28.1'
    assert version('pydantic') == '2.14.0'
    with TestClient(app) as client:
        response = client.post('/double', json={'number': 21})
        assert response.status_code == 200
        assert response.json() == {'value': 42}
        assert client.post('/double', json={'number': 'invalid'}).status_code == 422
'''


def fixture(root, *, security=False, resource=False):
    names = _original_fixture(root, security=security, resource=resource)
    if security:
        # The older fixed security fixture has an extra blank after imports.
        # Normalize only that trusted fixture so the current protected Ruff
        # check can validate the new image along with its isolation assertions.
        path = root / 'test_security.py'
        text = path.read_text(encoding='utf-8').replace('from pathlib import Path\n\n\n',
                                                       'from pathlib import Path\n\n', 1)
        path.write_text(text, encoding='utf-8', newline='\n')
    (root / 'test_fastapi_guest.py').write_text(_API_TEST, encoding='utf-8', newline='\n')
    return (*names, 'test_fastapi_guest.py')


def main():
    m6_live_smoke._create_fixture = fixture
    return m6_live_smoke.main()


if __name__ == '__main__':
    raise SystemExit(main())
