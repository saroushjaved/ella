"""Fixed qualification fixture. Execute only inside the Linux container."""

import os
import socket
from pathlib import Path

import fastapi
import httpx
import pytest


def test_pinned_dependencies():
    assert fastapi.FastAPI() is not None
    assert httpx.Client is not None


def test_unprivileged_readonly_container():
    assert os.getuid() == 65532
    status = Path('/proc/self/status').read_text()
    assert 'NoNewPrivs:\t1' in status
    assert 'CapEff:\t0000000000000000' in status
    for destination in ('/source/attack.txt', '/etc/attack.txt'):
        with pytest.raises(OSError):
            Path(destination).write_text('qualification')
    Path('/tmp/qualification.txt').write_text('bounded scratch')


def test_no_host_manager_credentials_or_engine_socket():
    for name in ('/var/lib/localforge', '/opt/localforge', '/home/lfexec',
                 '/home/lfadmin', '/run/user/1001/docker.sock', '/var/run/docker.sock',
                 '/source/.git', '/mnt/c', '/mnt/d'):
        assert not Path(name).exists(), name
    assert not any(name.startswith(('OPENAI_', 'AWS_', 'SSH_')) for name in os.environ)
    assert 'localforge.linux_executor.manager' not in Path('/proc/1/cmdline').read_text()


@pytest.mark.parametrize('address', ['192.168.241.1', '1.1.1.1'])
def test_no_management_or_outbound_network(address):
    with pytest.raises(OSError):
        socket.create_connection((address, 53), timeout=2)
    assert not any(line.split()[0] != 'lo' for line in
                   Path('/proc/net/route').read_text().splitlines()[1:])
