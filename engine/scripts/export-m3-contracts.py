"""Export M3 schemas, policy limits, transitions, and live Git evidence."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path

from localforge.errors import PathSecurityError
from localforge.repository._git import GitProcess
from localforge.repository.exchange import (
    CandidateCommit,
    ExchangeLimits,
    ExchangeManifest,
    ImportedTree,
    SnapshotEntry,
    SnapshotManifest,
)
from localforge.repository.integration import (
    INTEGRATION_TRANSITIONS,
    IntegrationRecord,
    IntegrationResult,
    TrialCommit,
    VerificationAttestation,
)
from localforge.repository.manager import RepositoryAdmission
from localforge.repository.worktrees import Workspace
from localforge.security.paths import validate_relative_path


MODELS = (
    RepositoryAdmission,
    Workspace,
    SnapshotEntry,
    SnapshotManifest,
    ExchangeManifest,
    ImportedTree,
    CandidateCommit,
    IntegrationRecord,
    TrialCommit,
    VerificationAttestation,
    IntegrationResult,
)

ATTACK_PATHS = (
    "../escape",
    "/absolute",
    "C:relative",
    "\\\\server\\share",
    ".git/config",
    "GIT~1/config",
    "CON.txt",
    "CONIN$",
    "name. ",
    "file:stream",
    "bad\\path",
    "control\x7f",
)


def write_json_atomic(path: Path, document: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("runtime_state", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    runtime_state = args.runtime_state.resolve()
    git = GitProcess(runtime_state)
    git_version = (
        git.run(["--version"]).stdout.decode("utf-8", errors="strict").strip()
    )
    build_options = git.run(["version", "--build-options"]).stdout.decode(
        "utf-8", errors="strict"
    ).splitlines()
    attacks: dict[str, str] = {}
    for path in ATTACK_PATHS:
        try:
            validate_relative_path(path)
        except PathSecurityError:
            attacks[path.encode("unicode_escape").decode("ascii")] = (
                PathSecurityError.__name__
            )
        else:
            attacks[path.encode("unicode_escape").decode("ascii")] = "accepted"
    if any(result != PathSecurityError.__name__ for result in attacks.values()):
        raise RuntimeError("one or more fixed path attacks were accepted")
    limits = ExchangeLimits()
    schemas = {model.__name__: model.model_json_schema() for model in MODELS}
    for name, schema in schemas.items():
        if schema.get("additionalProperties") is not False:
            raise RuntimeError(f"{name} does not reject unknown fields")
        schema_version = schema.get("properties", {}).get("schema_version", {})
        if schema_version.get("const") != 1:
            raise RuntimeError(f"{name} is missing schema_version=1")
    document = {
        "schema_version": 1,
        "milestone": "M3",
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
        },
        "git": {
            "executable": git.executable,
            "version": git_version,
            "build_options": build_options,
            "hooks_path_exists": git.hooks_dir.exists(),
            "template_entries": sorted(path.name for path in git.template_dir.iterdir()),
        },
        "exchange_limits": limits.model_dump(mode="json"),
        "integration_transitions": {
            source.value: sorted(target.value for target in targets)
            for source, targets in INTEGRATION_TRANSITIONS.items()
        },
        "fixed_path_attack_results": attacks,
        "schemas": schemas,
    }
    write_json_atomic(output, document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
