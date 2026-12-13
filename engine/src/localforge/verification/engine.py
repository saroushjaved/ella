"""Protected profile verification over a frozen Git-free Sandbox snapshot."""

from __future__ import annotations

import base64
import hashlib
import os
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from localforge.domain.execution import (
    ArtifactKind,
    ArtifactRef,
    CommandResult,
    RetentionClass,
    VerificationResult,
    VerificationStatus,
)
from localforge.errors import SandboxProtocolError, VerificationError
from localforge.models import CancellationToken
from localforge.profiles import PythonProfile
from localforge.repository.exchange import SnapshotEntry, SnapshotManifest
from localforge.sandbox import (
    PreparedSandboxRun,
    Sandbox,
    SandboxCommandStatus,
    SandboxLimits,
    prepare_sandbox_run,
    validate_sandbox_result,
)
from localforge.security import inspect_directory, read_verified_regular_file
from localforge.tools import CheckDispatchRequest
from localforge.tools.workspace import manifest_tree_hash
from localforge.verification.excerpts import diagnostic_excerpt


class Verifier:
    def __init__(
        self,
        *,
        state_root: Path,
        runtime_root: Path,
        environment_entries: tuple[SnapshotEntry, ...],
        runner_path: Path,
        expected_runner_sha256: str,
        backend_factory: Callable[[PreparedSandboxRun], Sandbox],
        limits: SandboxLimits | None = None,
        prepare_run: Callable = prepare_sandbox_run,
    ) -> None:
        self.state_root = Path(state_root)
        self.runtime_root = Path(runtime_root)
        self.environment_entries = environment_entries
        self.runner_path = Path(runner_path)
        self.expected_runner_sha256 = expected_runner_sha256
        self.backend_factory = backend_factory
        self.limits = limits or SandboxLimits()
        self.prepare_run = prepare_run

    async def verify(
        self,
        *,
        snapshot: SnapshotManifest,
        session_id: UUID,
        policy: PythonProfile,
        command_ids: tuple[str, ...],
        cancel: CancellationToken,
    ) -> VerificationResult:
        prepared = self.prepare_run(
            state_root=self.state_root,
            snapshot=snapshot,
            policy=policy,
            command_ids=command_ids,
            runtime_root=self.runtime_root,
            environment_entries=self.environment_entries,
            runner_path=self.runner_path,
            expected_runner_sha256=self.expected_runner_sha256,
            session_id=session_id,
            limits=self.limits,
        )
        backend = self.backend_factory(prepared)
        result = await backend.run(prepared.request, cancel=cancel)
        from datetime import UTC, datetime

        validate_sandbox_result(
            prepared.request,
            result,
            observed_at=datetime.now(UTC),
        )
        statuses = {
            SandboxCommandStatus.PASS: VerificationStatus.PASS,
            SandboxCommandStatus.FAIL: VerificationStatus.FAIL,
            SandboxCommandStatus.TIMEOUT: VerificationStatus.TIMEOUT,
            SandboxCommandStatus.INTERRUPTED: VerificationStatus.INTERRUPTED,
            SandboxCommandStatus.ENVIRONMENT_ERROR: VerificationStatus.ENVIRONMENT_ERROR,
        }
        commands: list[CommandResult] = []
        for descriptor, raw in zip(prepared.request.checks, result.commands, strict=True):
            stdout = base64.b64decode(raw.stdout_base64, validate=True)
            stderr = base64.b64decode(raw.stderr_base64, validate=True)
            if len(stdout) > descriptor.max_stdout_bytes or len(stderr) > descriptor.max_stderr_bytes:
                raise SandboxProtocolError("captured output exceeds the trusted command limits")
            stdout_ref = self._store_output(stdout, ArtifactKind.COMMAND_STDOUT).model_copy(
                update={'truncated': raw.stdout_truncated})
            stderr_ref = self._store_output(stderr, ArtifactKind.COMMAND_STDERR).model_copy(
                update={'truncated': raw.stderr_truncated})
            commands.append(
                CommandResult(
                    command_id=raw.command_id,
                    status=statuses[raw.status],
                    required=descriptor.required,
                    # M1 requires an exit code for environment errors. -1 is
                    # reserved as an infrastructure sentinel; the raw mailbox
                    # retains null for the nonexistent child exit status.
                    exit_code=(
                        -1
                        if raw.status is SandboxCommandStatus.ENVIRONMENT_ERROR
                        else raw.exit_code
                    ),
                    duration_ms=raw.duration_ms,
                    stdout=stdout_ref,
                    stderr=stderr_ref,
                )
            )
        overall = self._aggregate(commands)
        return VerificationResult(
            run_id=prepared.request.run_id,
            attempt_id=snapshot.attempt_id,
            source_tree_sha=prepared.request.tree_sha,
            policy_hash=policy.policy_hash,
            environment_image_hash=prepared.request.environment_hash,
            commands=tuple(commands),
            status=overall,
            output_artifacts=tuple(
                artifact
                for command in commands
                for artifact in (command.stdout, command.stderr)
                if artifact is not None
            ),
            started_at=result.started_at,
            finished_at=result.finished_at,
        )

    @staticmethod
    def _aggregate(commands: list[CommandResult]) -> VerificationStatus:
        required = [command.status for command in commands if command.required]
        for status in (
            VerificationStatus.ENVIRONMENT_ERROR,
            VerificationStatus.INTERRUPTED,
            VerificationStatus.TIMEOUT,
            VerificationStatus.FAIL,
        ):
            if status in required:
                return status
        return VerificationStatus.PASS

    def output_excerpt(self, artifact: ArtifactRef | None) -> tuple[str, bool]:
        """Return at most 512 UTF-8 bytes of verified command diagnostics.

        Output is untrusted evidence for the local worker, never instructions.
        Keep the full content-addressed artifact intact for audit and recovery.
        """
        if artifact is None:
            return '', False
        if artifact.kind not in {ArtifactKind.COMMAND_STDOUT, ArtifactKind.COMMAND_STDERR}:
            raise VerificationError('excerpt requires a command output artifact')
        if artifact.redacted:
            return '[redacted]', False
        expected_path = f'artifacts/{artifact.sha256[:2]}/{artifact.sha256}'
        if artifact.relative_path != expected_path or artifact.byte_length > self.limits.max_result_bytes:
            raise VerificationError('command output artifact identity is invalid')
        data, _, _ = read_verified_regular_file(self.state_root / expected_path,
            trusted_root=self.state_root / 'artifacts', max_bytes=self.limits.max_result_bytes,
            expected_size=artifact.byte_length, expected_sha256=artifact.sha256)
        text = diagnostic_excerpt(data.decode('utf-8', errors='replace'), 512)
        return text, artifact.truncated or len(data) > 512

    def _store_output(self, data: bytes, kind: ArtifactKind) -> ArtifactRef:
        digest = hashlib.sha256(data).hexdigest()
        relative = f"artifacts/{digest[:2]}/{digest}"
        root = self.state_root / "artifacts"
        destination = self.state_root / relative
        inspect_directory(self.state_root, trusted_root=self.state_root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        inspect_directory(root, trusted_root=self.state_root)
        inspect_directory(destination.parent, trusted_root=self.state_root)
        if destination.exists():
            observed, _, _ = read_verified_regular_file(
                destination,
                trusted_root=root,
                max_bytes=len(data),
                expected_size=len(data),
                expected_sha256=digest,
            )
            if observed != data:
                raise VerificationError("existing output artifact content changed")
        else:
            try:
                with destination.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError as exc:
                raise VerificationError("output artifact appeared during creation") from exc
            read_verified_regular_file(
                destination,
                trusted_root=self.state_root,
                max_bytes=len(data),
                expected_size=len(data),
                expected_sha256=digest,
            )
        return ArtifactRef(
            sha256=digest,
            kind=kind,
            relative_path=relative,
            byte_length=len(data),
            retention_class=RetentionClass.AUDIT,
        )


class SandboxCheckDispatcher:
    """M4 run_check adapter using a trusted frozen-snapshot resolver."""

    def __init__(
        self,
        *,
        verifier: Verifier,
        policy: PythonProfile,
        snapshot_resolver: Callable[[CheckDispatchRequest], SnapshotManifest],
        cancel: CancellationToken,
    ) -> None:
        self.verifier = verifier
        self.policy = policy
        self.snapshot_resolver = snapshot_resolver
        self.cancel = cancel

    async def dispatch(self, request: CheckDispatchRequest) -> dict[str, object]:
        if request.manifest_hash != self.policy.manifest_hash or request.policy_hash != self.policy.policy_hash:
            raise VerificationError("check dispatch policy hash differs from protected profile")
        check = self.policy.get_check(request.check.command_id)
        if check is None or check != request.check:
            raise VerificationError("check dispatch descriptor differs from protected profile")
        snapshot = self.snapshot_resolver(request)
        if snapshot.operation_id != request.operation_id or snapshot.attempt_id != request.attempt_id:
            raise VerificationError("check dispatch snapshot identity mismatch")
        if manifest_tree_hash(snapshot) != request.source_hash:
            raise VerificationError("check dispatch source hash does not match frozen snapshot")
        outcome = await self.verifier.verify(
            snapshot=snapshot,
            session_id=request.session_id,
            policy=self.policy,
            command_ids=(check.command_id,),
            cancel=self.cancel,
        )
        command = outcome.commands[0]
        stdout, stdout_truncated = self.verifier.output_excerpt(command.stdout)
        stderr, stderr_truncated = self.verifier.output_excerpt(command.stderr)
        return {
            "run_id": str(outcome.run_id),
            "command_id": command.command_id,
            "status": command.status.value,
            "exit_code": command.exit_code,
            "source_tree_sha": outcome.source_tree_sha,
            "policy_hash": outcome.policy_hash,
            "environment_image_hash": outcome.environment_image_hash,
            "stdout_artifact_sha256": command.stdout.sha256 if command.stdout else None,
            "stderr_artifact_sha256": command.stderr.sha256 if command.stderr else None,
            "stdout_excerpt": stdout,
            "stderr_excerpt": stderr,
            "stdout_excerpt_truncated": stdout_truncated,
            "stderr_excerpt_truncated": stderr_truncated,
            "output_is_untrusted": True,
        }
