"""Host-side adapter with durable ownership and independently validated results."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import tarfile
import threading
from datetime import UTC, datetime

from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    read_record,
    write_sandbox_ownership,
)
from localforge.errors import (
    LocalForgeError,
    SandboxCancelledError,
    SandboxProtocolError,
)
from localforge.linux_executor.contracts import (
    LinuxConnection,
    LinuxIdentity,
    load_identity,
)
from localforge.linux_executor.transport import SSHTransport
from localforge.sandbox.protocol import (
    SandboxResult,
    parse_mailbox_json,
    validate_sandbox_result,
)
from localforge.security import read_verified_regular_file
from localforge.serialization import canonical_json_bytes


class LinuxDockerSandbox:
    def __init__(self, *, prepared, identity: LinuxIdentity, connection: LinuxConnection,
                 transport=None):
        self.prepared, self.identity = prepared, identity
        self.transport = transport or SSHTransport(connection)
        self.cold_start_ms = None
        self._ownership_lock = threading.RLock()

    def _header(self, action: str) -> dict:
        policy, _, _ = read_verified_regular_file(self.prepared.input_root / 'policy.json',
            trusted_root=self.prepared.run_root, max_bytes=4 * 1024**2)
        return {'action': action, 'request': self.prepared.request.model_dump(mode='json'),
                'policy': json.loads(policy)}

    def _validate_prepared(self, request) -> None:
        if request != self.prepared.request:
            raise SandboxProtocolError('Linux adapter received a different staged request')
        for path in (self.prepared.input_root / 'runtime/identity.json',
                     self.prepared.run_root / 'backend.json'):
            if load_identity(path) != self.identity:
                raise SandboxProtocolError('staged Linux executor identity changed')
        if request.runner_sha256 != self.identity.manager_sha256:
            raise SandboxProtocolError('staged manager identity changed')

    def _archive(self):
        request = self.prepared.request
        archive_path = self.prepared.run_root / 'source.tar'
        with archive_path.open('xb') as output, tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as archive:
            for entry in request.source_entries:
                data, _, _ = read_verified_regular_file(self.prepared.input_root / 'source' / entry.path,
                    trusted_root=self.prepared.input_root / 'source',
                    max_bytes=entry.byte_length, expected_size=entry.byte_length, expected_sha256=entry.sha256)
                member = tarfile.TarInfo('source/' + entry.path)
                member.size, member.mode, member.mtime = len(data), int(entry.mode[-3:], 8), 0
                archive.addfile(member, io.BytesIO(data))
        return archive_path

    def stop_recovered_owned(self) -> None:
        with self._ownership_lock:
            self._stop_recovered_owned()

    def _stop_recovered_owned(self) -> None:
        request = self.prepared.request
        self._validate_prepared(request)
        record = read_record(self.prepared.run_root / 'ownership.json', 'sandbox_ownership',
            SandboxOwnershipRecord, state_root=self.prepared.run_root.parent.parent)
        if (record.run_id != request.run_id or record.request_hash != request.request_hash
            or record.session_id != request.session_id or record.attempt_id != request.attempt_id):
            raise SandboxProtocolError('Linux stop ownership does not bind the request')
        if record.state == 'stopped':
            return
        raw = self.transport.call(self._header('stop'), timeout=60, output_limit=65536)
        reply = json.loads(raw)
        if reply != {'stopped': True, 'request_hash': request.request_hash, 'vm_id': str(self.identity.vm_id)}:
            raise SandboxProtocolError('Linux manager did not attest owned container disappearance')
        write_sandbox_ownership(self.prepared.run_root,
            record.model_copy(update={'state': 'stopped', 'stopped_at': datetime.now(UTC)}),
            replace_started=True)

    def _run_blocking(self, request):
        self._validate_prepared(request)
        health = self.transport.call({'action': 'health'}, timeout=30, output_limit=65536)
        if LinuxIdentity.model_validate_json(health) != self.identity:
            raise SandboxProtocolError('management endpoint has a different executor identity')
        archive = self._archive()
        record = SandboxOwnershipRecord(run_id=request.run_id, session_id=request.session_id,
            attempt_id=request.attempt_id, request_hash=request.request_hash,
            state='start_reserved', created_at=datetime.now(UTC))
        write_sandbox_ownership(self.prepared.run_root, record)
        try:
            remaining = (request.expires_at - datetime.now(UTC)).total_seconds()
            if remaining <= 30:
                raise SandboxProtocolError('Linux request expired before dispatch')
            data = self.transport.call(self._header('run'), archive=archive,
                timeout=remaining, output_limit=request.limits.max_result_bytes)
            result = parse_mailbox_json(data, SandboxResult)
            validate_sandbox_result(request, result, observed_at=datetime.now(UTC))
            metrics_raw = self.transport.call(self._header('metrics'), timeout=30, output_limit=65536)
            metrics = json.loads(metrics_raw)
            if (set(metrics) != {'run_id', 'request_hash', 'vm_id', 'cold_start_ms'}
                or metrics['run_id'] != str(request.run_id) or metrics['request_hash'] != request.request_hash
                or metrics['vm_id'] != str(self.identity.vm_id) or type(metrics['cold_start_ms']) is not int
                or not 0 <= metrics['cold_start_ms'] <= request.limits.wall_time_seconds * 1000):
                raise SandboxProtocolError('Linux startup metrics do not bind the completed request')
            self.cold_start_ms = metrics['cold_start_ms']
            (self.prepared.output_root / 'metrics.json').write_bytes(metrics_raw)
            path = self.prepared.output_root / 'result.json'
            with path.open('xb') as output:
                output.write(canonical_json_bytes(result))
            # Keep the byte digest local; guest result hashes bind evidence but
            # never replace host checks or cleanup acknowledgement.
            (self.prepared.output_root / 'result.sha256').write_text(
                hashlib.sha256(canonical_json_bytes(result)).hexdigest() + '\n', encoding='ascii')
            return result
        finally:
            self.stop_recovered_owned()

    async def run(self, request, *, cancel):
        cancel.raise_if_cancelled()
        work = asyncio.create_task(asyncio.to_thread(self._run_blocking, request))
        canceled = asyncio.create_task(cancel.wait())
        try:
            done, _ = await asyncio.wait({work, canceled}, return_when=asyncio.FIRST_COMPLETED)
            if canceled in done:
                # The reservation may still be in preparation. Wait until it is
                # published or preparation fails, then send a bound tombstone.
                await self._cancel_and_drain(work)
                raise SandboxCancelledError(canceled.result())
            return work.result()
        except asyncio.CancelledError as exc:
            await self._cancel_and_drain(work)
            raise SandboxCancelledError('Linux verification task canceled') from exc
        finally:
            canceled.cancel()
            try:
                await canceled
            except asyncio.CancelledError:
                pass

    async def _cancel_and_drain(self, work):
        while not work.done() and not (self.prepared.run_root / 'ownership.json').exists():
            await asyncio.sleep(.05)
        if (self.prepared.run_root / 'ownership.json').exists():
            await asyncio.to_thread(self.stop_recovered_owned)
        try:
            await asyncio.wait_for(asyncio.shield(work), timeout=70)
        except (OSError, ValueError, LocalForgeError, TimeoutError):
            if not work.done():
                raise SandboxProtocolError('Linux verification did not drain after cancellation')

