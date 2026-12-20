"""Repository admission and the high-level M3 repository facade."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from uuid import UUID

from pydantic import Field

from localforge.domain._base import AbsolutePath, GitObjectId, GitRef, SchemaModel
from localforge.errors import GitCommandError, RepositoryAdmissionError, RepositoryError
from localforge.repository._git import AdmittedRepository, GitProcess, runtime_name
from localforge.security.paths import inspect_directory, inspect_regular_file


class RepositoryAdmission(SchemaModel):
    repository_path: AbsolutePath
    initial_sha: GitObjectId
    integration_ref: GitRef
    integration_tip: GitObjectId
    object_format: str = Field(pattern=r"^(?:sha1|sha256)$")


class RepositoryManager:
    """Own all Git access for one admitted repository."""

    def __init__(
        self,
        repository_root: Path,
        state_root: Path,
        *,
        git_executable: str = "git",
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.repository_root = repository_root.resolve()
        self.state_root = state_root.resolve()
        if self.repository_root == self.state_root or self.repository_root in self.state_root.parents or self.state_root in self.repository_root.parents:
            raise RepositoryAdmissionError("repository and LocalForge state roots must be disjoint")
        self.git = GitProcess(self.state_root, executable=git_executable)
        executable_path = Path(self.git.executable)
        if (
            executable_path == self.repository_root
            or self.repository_root in executable_path.parents
            or executable_path == self.state_root
            or self.state_root in executable_path.parents
        ):
            raise RepositoryAdmissionError(
                "Git executable must not come from the repository or LocalForge state root"
            )
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.repository: AdmittedRepository | None = None

    def require_admitted(self) -> AdmittedRepository:
        if self.repository is None:
            raise RepositoryAdmissionError("repository has not been admitted")
        return self.repository

    def _timestamp(self) -> str:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise RepositoryAdmissionError("repository clock must return an aware datetime")
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S +0000")

    def admit(
        self,
        *,
        create_repo: bool,
        integration_ref: str,
        expected_initial_sha: str | None = None,
        expected_integration_tip: str | None = None,
        reviewed_head: str | None = None,
        _recovery_ready_trial_sha: str | None = None,
    ) -> RepositoryAdmission:
        self._validate_integration_ref(integration_ref)
        if reviewed_head is not None and (create_repo or expected_initial_sha is not None):
            raise RepositoryAdmissionError("a reviewed HEAD is for a new project in an existing repository")
        if (expected_initial_sha is None) != (expected_integration_tip is None):
            raise RepositoryAdmissionError(
                "resumed admission requires both persisted initial and integration SHAs"
            )
        if _recovery_ready_trial_sha is not None and expected_integration_tip is None:
            raise RepositoryAdmissionError("recovery trial requires persisted resume state")
        if not self.repository_root.exists():
            raise RepositoryAdmissionError("repository path does not exist")
        inspect_directory(self.repository_root)
        entries = tuple(self.repository_root.iterdir())
        if not entries:
            if not create_repo:
                raise RepositoryAdmissionError(
                    "empty directory requires explicit create_repo authorization"
                )
            self._initialize_empty_repository()
        elif create_repo and not (self.repository_root / ".git").exists():
            raise RepositoryAdmissionError("refusing to initialize a nonempty directory")

        repository = self._inspect_repository(integration_ref)
        self._require_clean(repository)
        if reviewed_head is not None and repository.initial_sha != reviewed_head:
            raise RepositoryAdmissionError("repository HEAD differs from the reviewed commit")
        if expected_initial_sha is not None and repository.initial_sha != expected_initial_sha:
            raise RepositoryAdmissionError("repository HEAD differs from the persisted initial SHA")
        self._ensure_ref_unchecked_out(repository, integration_ref)
        existing = self._read_ref(repository, integration_ref)
        if existing is None:
            if expected_integration_tip is not None:
                raise RepositoryAdmissionError("persisted integration ref is missing")
            self._update_ref(
                repository,
                integration_ref,
                repository.initial_sha,
                repository.zero_oid,
                message="localforge: initialize integration ref",
            )
            integration_tip = repository.initial_sha
        elif expected_integration_tip is not None:
            if existing != expected_integration_tip and existing != _recovery_ready_trial_sha:
                raise RepositoryAdmissionError(
                    "integration ref differs from the persisted integration tip"
                )
            # Keep the durable tip until the READY publication is reconciled.
            integration_tip = expected_integration_tip
        elif (
            self.repository is not None
            and self.repository.integration_ref == integration_ref
            and existing == repository.initial_sha
        ):
            integration_tip = existing
        else:
            raise RepositoryAdmissionError(
                "pre-existing integration ref requires persisted resume state"
            )
        repository = replace(repository, integration_tip=integration_tip)
        self.repository = repository
        return RepositoryAdmission(
            repository_path=str(repository.root),
            initial_sha=repository.initial_sha,
            integration_ref=repository.integration_ref,
            integration_tip=repository.integration_tip,
            object_format=repository.object_format,
        )

    def admit_for_recovery(
        self, *, integration_ref: str, expected_initial_sha: str,
        expected_integration_tip: str, ready_trial_shas: tuple[str, ...] = (),
    ) -> RepositoryAdmission:
        """Admit only a persisted tip or one uniquely evidenced READY trial.

        Recovery supplies trials from durable intents bound to the persisted
        old tip. Any competing intents remain ambiguous and fail closed.
        """

        if len(ready_trial_shas) > 1:
            raise RepositoryAdmissionError("multiple READY trials make recovery ambiguous")
        return self.admit(
            create_repo=False, integration_ref=integration_ref,
            expected_initial_sha=expected_initial_sha,
            expected_integration_tip=expected_integration_tip,
            _recovery_ready_trial_sha=ready_trial_shas[0] if ready_trial_shas else None,
        )

    def _initialize_empty_repository(self) -> None:
        self.git.run(
            [
                "init",
                "--quiet",
                "--initial-branch=main",
                f"--template={self.git.template_dir}",
                str(self.repository_root),
            ]
        )
        provisional = self._inspect_repository(
            "refs/localforge/bootstrap", require_head=False
        )
        empty_tree = self.plumbing(
            provisional, ["mktree"], input_bytes=b""
        ).stdout.decode("ascii").strip()
        commit = self.plumbing(
            provisional,
            ["commit-tree", empty_tree],
            input_bytes=b"LocalForge initial repository\n",
            environment=self._identity_environment(),
        ).stdout.decode("ascii").strip()
        self._update_ref(
            provisional,
            "refs/heads/main",
            commit,
            provisional.zero_oid,
            message="localforge: create initial commit",
        )
        self.git.run(
            ["symbolic-ref", "HEAD", "refs/heads/main"],
            git_dir=provisional.common_dir,
        )

    def _inspect_repository(
        self, integration_ref: str, *, require_head: bool = True
    ) -> AdmittedRepository:
        try:
            top = self.git.run(
                ["-C", str(self.repository_root), "rev-parse", "--show-toplevel"]
            ).stdout.decode("utf-8").strip()
            if Path(top).resolve() != self.repository_root:
                raise RepositoryAdmissionError("target must be the repository worktree root")
            bare = self.git.run(
                ["-C", str(self.repository_root), "rev-parse", "--is-bare-repository"]
            ).stdout.decode("ascii").strip()
            if bare != "false":
                raise RepositoryAdmissionError("bare repositories are not admitted")
            if require_head:
                head = self.git.run(
                    ["-C", str(self.repository_root), "rev-parse", "--verify", "HEAD^{commit}"]
                ).stdout.decode("ascii").strip()
            else:
                head = ""
            git_dir = Path(
                self.git.run(
                    ["-C", str(self.repository_root), "rev-parse", "--absolute-git-dir"]
                ).stdout.decode("utf-8").strip()
            ).resolve()
            common_dir = Path(
                self.git.run(
                    [
                        "-C",
                        str(self.repository_root),
                        "rev-parse",
                        "--path-format=absolute",
                        "--git-common-dir",
                    ]
                ).stdout.decode("utf-8").strip()
            ).resolve()
            object_dir = Path(
                self.git.run(
                    [
                        "-C",
                        str(self.repository_root),
                        "rev-parse",
                        "--path-format=absolute",
                        "--git-path",
                        "objects",
                    ]
                ).stdout.decode("utf-8").strip()
            ).resolve()
            index_path = Path(
                self.git.run(
                    [
                        "-C",
                        str(self.repository_root),
                        "rev-parse",
                        "--path-format=absolute",
                        "--git-path",
                        "index",
                    ]
                ).stdout.decode("utf-8").strip()
            ).resolve()
            object_format = self.git.run(
                ["-C", str(self.repository_root), "rev-parse", "--show-object-format"]
            ).stdout.decode("ascii").strip()
        except GitCommandError as exc:
            raise RepositoryAdmissionError(
                "target is not an existing repository with an initial commit"
            ) from exc
        if object_format not in {"sha1", "sha256"}:
            raise RepositoryAdmissionError(f"unsupported Git object format: {object_format}")
        inspect_directory(git_dir)
        inspect_directory(common_dir)
        inspect_directory(object_dir)
        scratch = self._prepare_scratch(object_format, object_dir)
        return AdmittedRepository(
            root=self.repository_root,
            git_dir=git_dir,
            common_dir=common_dir,
            object_dir=object_dir,
            index_path=index_path,
            scratch_git_dir=scratch,
            initial_sha=head,
            integration_ref=integration_ref,
            integration_tip=head,
            object_format=object_format,
        )

    def _prepare_scratch(self, object_format: str, object_dir: Path) -> Path:
        scratch = self.state_root / "git-runtime" / runtime_name(self.repository_root)
        marker = scratch / "localforge-runtime.json"
        created = not scratch.exists()
        if created:
            arguments = [
                "init",
                "--quiet",
                "--bare",
                f"--object-format={object_format}",
                f"--template={self.git.template_dir}",
                str(scratch),
            ]
            self.git.run(arguments)
        inspect_directory(scratch)
        expected = {
            "schema_version": 1,
            "repository_root": str(self.repository_root),
            "object_format": object_format,
        }
        if not created and not marker.exists():
            raise RepositoryAdmissionError("refusing an unmarked Git runtime directory")
        if marker.exists():
            try:
                if json.loads(marker.read_text(encoding="utf-8")) != expected:
                    raise RepositoryAdmissionError("trusted Git runtime marker does not match")
            except (OSError, ValueError) as exc:
                raise RepositoryAdmissionError("trusted Git runtime marker is invalid") from exc
        else:
            temporary = marker.with_suffix(".tmp")
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(expected, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, marker)
        config = scratch / "config"
        repository_version = 1 if object_format == "sha256" else 0
        config_text = f"[core]\n\trepositoryformatversion = {repository_version}\n\tbare = true\n"
        if object_format == "sha256":
            config_text += "[extensions]\n\tobjectFormat = sha256\n"
        inspect_regular_file(config, trusted_root=scratch)
        if created:
            with config.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write(config_text)
                stream.flush()
                os.fsync(stream.fileno())
        elif config.read_text(encoding="utf-8") != config_text:
            raise RepositoryAdmissionError("trusted Git runtime configuration changed")
        forbidden = (
            scratch / "shallow",
            scratch / "info" / "grafts",
            scratch / "packed-refs",
            scratch / "refs" / "replace",
            scratch / "objects" / "info" / "alternates",
        )
        if any(path.exists() for path in forbidden):
            raise RepositoryAdmissionError("trusted Git runtime contains forbidden metadata")
        original_alternates = object_dir / "info" / "alternates"
        if original_alternates.exists():
            raise RepositoryAdmissionError("repository object alternates are not admitted")
        return scratch

    def _require_clean(self, repository: AdmittedRepository) -> None:
        for relative in (
            "MERGE_HEAD",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
            "BISECT_LOG",
            "rebase-apply",
            "rebase-merge",
            "sequencer",
        ):
            if (repository.git_dir / relative).exists() or (repository.common_dir / relative).exists():
                raise RepositoryAdmissionError("repository has an in-progress Git operation")
        if (repository.index_path.parent / f"{repository.index_path.name}.lock").exists():
            raise RepositoryAdmissionError("repository index is locked")
        index_before = (
            inspect_regular_file(repository.index_path)
            if repository.index_path.exists()
            else None
        )
        for pass_number in range(2):
            self._require_clean_pass(repository, pass_number=pass_number)
        index_after = (
            inspect_regular_file(repository.index_path)
            if repository.index_path.exists()
            else None
        )
        if index_after != index_before:
            raise RepositoryAdmissionError("repository index changed during admission")
        observed_head = self.git.run(
            ["-C", str(repository.root), "rev-parse", "--verify", "HEAD^{commit}"]
        ).stdout.decode("ascii").strip()
        if observed_head != repository.initial_sha:
            raise RepositoryAdmissionError("repository HEAD changed during admission")

    def _require_clean_pass(
        self, repository: AdmittedRepository, *, pass_number: int
    ) -> None:
        head_tree = self.plumbing(
            repository,
            ["rev-parse", "--verify", f"{repository.initial_sha}^{{tree}}"],
        ).stdout.decode("ascii").strip()
        if repository.index_path.exists():
            try:
                index_tree = self.plumbing(
                    repository,
                    ["write-tree"],
                    index_file=repository.index_path,
                ).stdout.decode("ascii").strip()
            except GitCommandError as exc:
                raise RepositoryAdmissionError("repository index is conflicted or invalid") from exc
        else:
            index_tree = self.plumbing(
                repository, ["mktree"], input_bytes=b""
            ).stdout.decode("ascii").strip()
        if index_tree != head_tree:
            raise RepositoryAdmissionError("repository has staged or unstaged changes")
        flags = (
            self.plumbing(
                repository,
                ["ls-files", "-v", "-z"],
                index_file=repository.index_path,
            ).stdout
            if repository.index_path.exists()
            else b""
        )
        for record in flags.split(b"\0"):
            if record and not record.startswith(b"H "):
                raise RepositoryAdmissionError(
                    "repository index contains assume-unchanged, skip-worktree, or sparse entries"
                )

        admission_index = (
            self.state_root
            / "admission-indexes"
            / f"{runtime_name(repository.root)}-{pass_number}.index"
        )
        admission_index.parent.mkdir(parents=True, exist_ok=True)
        if admission_index.exists():
            admission_index.unlink()
        self.plumbing(
            repository,
            ["read-tree", repository.initial_sha],
            index_file=admission_index,
        )
        tracked = self.plumbing(
            repository,
            ["update-index", "--refresh", "--really-refresh"],
            work_tree=repository.root,
            index_file=admission_index,
            check=False,
        )
        if tracked.returncode == 1:
            raise RepositoryAdmissionError("repository has staged or unstaged changes")
        if tracked.returncode != 0:
            raise GitCommandError("Git could not compare the worktree with its initial commit")
        untracked = self.plumbing(
            repository,
            ["ls-files", "--others", "--exclude-standard", "-z"],
            work_tree=repository.root,
            index_file=admission_index,
        )
        if untracked.stdout:
            raise RepositoryAdmissionError("repository contains untracked files")

    def plumbing(
        self,
        repository: AdmittedRepository,
        arguments: list[str],
        *,
        work_tree: Path | None = None,
        index_file: Path | None = None,
        input_bytes: bytes | None = None,
        check: bool = True,
        environment: dict[str, str] | None = None,
    ):
        return self.git.run(
            arguments,
            git_dir=repository.scratch_git_dir,
            work_tree=work_tree,
            object_dir=repository.object_dir,
            index_file=index_file,
            input_bytes=input_bytes,
            check=check,
            environment=environment,
        )

    def create_attempt_workspace(
        self,
        *,
        operation_id: UUID,
        project_id: UUID,
        task_id: UUID,
        attempt_id: UUID,
        base_sha: str,
    ):
        from localforge.repository.worktrees import WorktreeManager

        return WorktreeManager(self, clock=self._clock).create(
            operation_id=operation_id,
            project_id=project_id,
            task_id=task_id,
            attempt_id=attempt_id,
            base_sha=base_sha,
        )

    def export_snapshot(self, workspace):
        from localforge.repository.exchange import ExchangeValidator

        return ExchangeValidator(self, clock=self._clock).export_snapshot(workspace)

    def import_changes(
        self,
        exchange,
        *,
        source,
        write_scope,
        allowed_exchange_roots=None,
    ):
        from localforge.repository.exchange import ExchangeValidator

        return ExchangeValidator(
            self,
            clock=self._clock,
            allowed_exchange_roots=allowed_exchange_roots,
        ).import_changes(exchange, source=source, write_scope=write_scope)

    def create_candidate(
        self,
        imported,
        *,
        operation_id: UUID,
        task_base_sha: str,
    ):
        from localforge.repository.exchange import CandidateBuilder

        return CandidateBuilder(self).create(
            imported,
            operation_id=operation_id,
            task_base_sha=task_base_sha,
        )

    def integrate(
        self,
        candidate,
        *,
        database,
        verifier,
        integration_id: UUID,
        operation_id: UUID,
        clock=None,
        fault_hook=None,
    ):
        from localforge.repository.integration import IntegrationPublisher

        return IntegrationPublisher(
            self,
            database,
            verifier=verifier,
            clock=clock or self._clock,
            fault_hook=fault_hook,
        ).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=operation_id,
        )

    def read_ref(self, ref: str) -> str | None:
        return self._read_ref(self.require_admitted(), ref)

    def _read_ref(self, repository: AdmittedRepository, ref: str) -> str | None:
        symbolic = self.git.run(
            ["symbolic-ref", "-q", ref],
            git_dir=repository.common_dir,
            check=False,
        )
        if symbolic.returncode == 0:
            raise RepositoryAdmissionError("authoritative refs must be direct refs")
        if symbolic.returncode not in {1, 128}:
            raise GitCommandError("could not determine whether authoritative ref is symbolic")
        result = self.git.run(
            ["rev-parse", "--verify", ref],
            git_dir=repository.common_dir,
            check=False,
        )
        if result.returncode == 1 or result.returncode == 128:
            return None
        if result.returncode != 0:
            raise GitCommandError("could not read authoritative Git ref")
        raw = result.stdout.decode("ascii").strip()
        commit = self.git.run(
            ["rev-parse", "--verify", f"{ref}^{{commit}}"],
            git_dir=repository.common_dir,
        ).stdout.decode("ascii").strip()
        if raw != commit:
            raise RepositoryAdmissionError("authoritative ref must point directly to a commit")
        return raw

    def ensure_ref_unchecked_out(self, ref: str) -> None:
        self._ensure_ref_unchecked_out(self.require_admitted(), ref)

    def _ensure_ref_unchecked_out(
        self, repository: AdmittedRepository, ref: str
    ) -> None:
        result = self.git.run(
            ["worktree", "list", "--porcelain", "-z"],
            git_dir=repository.common_dir,
        )
        branches = {
            field[7:].decode("utf-8", errors="strict")
            for field in result.stdout.split(b"\0")
            if field.startswith(b"branch ")
        }
        if ref in branches:
            raise RepositoryAdmissionError("authoritative ref must remain unchecked out")

    def _update_ref(
        self,
        repository: AdmittedRepository,
        ref: str,
        new_sha: str,
        old_sha: str,
        *,
        message: str,
    ) -> None:
        self.git.run(
            ["update-ref", "--no-deref", "-m", message, ref, new_sha, old_sha],
            git_dir=repository.common_dir,
        )

    def update_ref(
        self,
        ref: str,
        new_sha: str,
        expected_old_sha: str,
        *,
        message: str,
    ) -> None:
        self.ensure_ref_unchecked_out(ref)
        self._update_ref(
            self.require_admitted(),
            ref,
            new_sha,
            expected_old_sha,
            message=message,
        )

    def _identity_environment(self) -> dict[str, str]:
        timestamp = self._timestamp()
        return {
            "GIT_AUTHOR_NAME": "LocalForge",
            "GIT_AUTHOR_EMAIL": "localforge@localhost",
            "GIT_COMMITTER_NAME": "LocalForge",
            "GIT_COMMITTER_EMAIL": "localforge@localhost",
            "GIT_AUTHOR_DATE": timestamp,
            "GIT_COMMITTER_DATE": timestamp,
        }

    @staticmethod
    def identity_environment_at(value: datetime) -> dict[str, str]:
        if value.tzinfo is None or value.utcoffset() is None:
            raise RepositoryError("Git identity timestamp must be timezone-aware")
        timestamp = value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S +0000")
        return {
            "GIT_AUTHOR_NAME": "LocalForge",
            "GIT_AUTHOR_EMAIL": "localforge@localhost",
            "GIT_COMMITTER_NAME": "LocalForge",
            "GIT_COMMITTER_EMAIL": "localforge@localhost",
            "GIT_AUTHOR_DATE": timestamp,
            "GIT_COMMITTER_DATE": timestamp,
        }

    def _validate_integration_ref(self, value: str) -> None:
        from localforge.domain._base import validate_ref

        try:
            validate_ref(value)
        except ValueError as exc:
            raise RepositoryAdmissionError("integration ref has invalid spelling") from exc
        if not value.startswith("refs/localforge/"):
            raise RepositoryAdmissionError("integration ref must be private to LocalForge")
        checked = self.git.run(["check-ref-format", value], check=False)
        if checked.returncode != 0:
            raise RepositoryAdmissionError("integration ref is not accepted by Git")
