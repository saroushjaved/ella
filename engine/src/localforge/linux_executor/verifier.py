"""Linux specialization of the existing verification/result artifact pipeline."""

from __future__ import annotations

import hashlib
from pathlib import Path

from localforge.linux_executor.backend import LinuxDockerSandbox
from localforge.linux_executor.contracts import LinuxConnection, load_identity
from localforge.linux_executor.staging import prepare_linux_run
from localforge.repository.exchange import SnapshotEntry
from localforge.security import read_verified_regular_file
from localforge.serialization import canonical_json_bytes
from localforge.tools.workspace import source_tree_hash
from localforge.verification.engine import Verifier


class LinuxVerifier(Verifier):
    def __init__(self, *, state_root: Path, assets_root: Path, limits=None, backend_factory=None):
        root = assets_root / 'build/linux-vm'
        self.identity = load_identity(root / 'runtime/identity.json')
        data, _, _ = read_verified_regular_file(root / 'connection.json', trusted_root=root, max_bytes=65536)
        self.connection = LinuxConnection.model_validate_json(data)
        encoded = canonical_json_bytes(self.identity)
        entry = SnapshotEntry(path='identity.json', sha256=hashlib.sha256(encoded).hexdigest(), byte_length=len(encoded))
        self.environment_hash = source_tree_hash((entry,))
        # The manager lives in the installed package, not in a mutable project.
        from localforge.linux_executor import manager
        super().__init__(state_root=state_root, runtime_root=root / 'runtime',
            environment_entries=(entry,), runner_path=Path(manager.__file__),
            expected_runner_sha256=self.identity.manager_sha256, limits=limits,
            backend_factory=backend_factory or (lambda prepared: LinuxDockerSandbox(prepared=prepared,
                identity=self.identity, connection=self.connection)), prepare_run=prepare_linux_run)
