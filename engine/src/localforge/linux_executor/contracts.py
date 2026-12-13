"""Versioned identity and immutable input contracts for the Linux backend."""

from __future__ import annotations

import hashlib
import ipaddress
import json
from pathlib import Path
from typing import Literal

from pydantic import UUID4, Field, field_validator

from localforge.domain._base import SchemaModel, Sha256, ShortText
from localforge.errors import LocalForgeError, SandboxUnavailableError
from localforge.security import read_verified_regular_file
from localforge.serialization import canonical_json_bytes


class LinuxIdentity(SchemaModel):
    backend: Literal['linux-docker-v1'] = 'linux-docker-v1'
    vm_id: UUID4
    image_id: str = Field(pattern=r'^sha256:[0-9a-f]{64}$')
    manager_sha256: Sha256
    wheel_sha256: Sha256
    docker_version: ShortText
    vm_cpus: Literal[4] = 4
    rootless_uid: Literal[1001] = 1001


class LinuxConnection(SchemaModel):
    host: str = '192.168.241.2'
    user: Literal['lfexec'] = 'lfexec'
    port: Literal[22] = 22
    ssh_path: str = Field(min_length=1, max_length=4096)
    ssh_sha256: Sha256
    identity_file: str = Field(min_length=1, max_length=4096)
    known_hosts_file: str = Field(min_length=1, max_length=4096)
    known_hosts_sha256: Sha256

    @field_validator('host')
    @classmethod
    def private_ipv4(cls, value: str) -> str:
        address = ipaddress.IPv4Address(value)
        if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
            raise ValueError('management endpoint must be a private, unicast VM address')
        return str(address)

    @field_validator('ssh_path', 'identity_file', 'known_hosts_file')
    @classmethod
    def absolute_file(cls, value: str) -> str:
        if '\x00' in value or not Path(value).is_absolute():
            raise ValueError('connection artifacts must have absolute paths')
        return value


def load_identity(path: Path) -> LinuxIdentity:
    data, _, _ = read_verified_regular_file(path, max_bytes=64 * 1024)
    return LinuxIdentity.model_validate_json(data)


def require_qualification(root: Path, identity: LinuxIdentity) -> None:
    """Production opt-in stays closed until live evidence matches current code."""
    from localforge.benchmarks.harness import implementation_hash

    try:
        data, _, _ = read_verified_regular_file(root / 'qualification.json',
                                              trusted_root=root, max_bytes=1024 * 1024)
        record = json.loads(data)
        required = {'smoke', 'isolation', 'network', 'resources', 'output',
                    'tamper', 'cancellation', 'recovery'}
        if (record.get('backend') != identity.backend or record.get('live') is not True
            or record.get('identity_sha256') != hashlib.sha256(canonical_json_bytes(identity)).hexdigest()
            or record.get('implementation_sha256') != implementation_hash()
            or set(record.get('checks', {})) != required
            or any(value is not True for value in record['checks'].values())
            or not record.get('artifact_sha256')):
            raise ValueError('qualification binding failed')
        for name, digest in record['artifact_sha256'].items():
            artifact = root / name
            if not isinstance(name, str) or not artifact.resolve().is_relative_to(root.resolve()):
                raise ValueError('qualification artifact escapes its root')
            read_verified_regular_file(artifact, trusted_root=root,
                                       max_bytes=64 * 1024**2, expected_sha256=digest)
    except (OSError, ValueError, KeyError, TypeError, LocalForgeError) as exc:
        raise SandboxUnavailableError('Linux backend lacks current live qualification') from exc


def require_benchmark_qualification(root: Path, *, executor_sha256, settings_sha256) -> None:
    """A benchmark also needs independently validated, settings-bound operations."""
    from localforge.benchmarks.operations import operational_qualification

    try:
        data, _, _ = read_verified_regular_file(root / 'benchmark-qualification.json',
            trusted_root=root, max_bytes=65536)
        pointer = json.loads(data)
        identity = load_identity(root / 'runtime/identity.json')
        identity_hash = hashlib.sha256(canonical_json_bytes(identity)).hexdigest()
        path = Path(pointer['path'])
        if (not path.is_absolute() or not path.resolve().is_relative_to(root.parent.resolve())
            or pointer['identity_sha256'] != identity_hash):
            raise ValueError('benchmark qualification points outside owned assets or to a different VM')
        data, _, _ = read_verified_regular_file(path, trusted_root=root.parent,
            max_bytes=65536, expected_sha256=pointer['sha256'])
        if json.loads(data)['identity_sha256'] != identity_hash:
            raise ValueError('operational identity changed')
        result = operational_qualification(path, executor_sha256=executor_sha256,
            settings_sha256=settings_sha256, execution_backend='linux_docker')
        if not result['passed']:
            raise ValueError('operational evidence failed validation')
    except (OSError, ValueError, KeyError, TypeError, LocalForgeError) as exc:
        raise SandboxUnavailableError('Linux benchmark lacks current operational qualification') from exc
