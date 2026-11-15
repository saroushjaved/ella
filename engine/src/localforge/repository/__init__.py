"""Conductor-owned Git repository and exchange services."""

from localforge.repository.exchange import (
    CandidateBuilder,
    CandidateCommit,
    ExchangeLimits,
    ExchangeManifest,
    ExchangeValidator,
    ImportedTree,
    SnapshotEntry,
    SnapshotManifest,
    build_exchange_manifest,
)
from localforge.repository.manager import RepositoryAdmission, RepositoryManager
from localforge.repository.integration import (
    IntegrationPublisher,
    IntegrationRecord,
    IntegrationResult,
    IntegrationState,
    IntegrationStore,
    TrialCommit,
    VerificationAttestation,
    VerificationStatus,
)
from localforge.repository.worktrees import Workspace, WorktreeManager

__all__ = [
    "ExchangeLimits",
    "ExchangeManifest",
    "ExchangeValidator",
    "ImportedTree",
    "IntegrationPublisher",
    "IntegrationRecord",
    "IntegrationResult",
    "IntegrationState",
    "IntegrationStore",
    "RepositoryAdmission",
    "RepositoryManager",
    "SnapshotEntry",
    "SnapshotManifest",
    "Workspace",
    "WorktreeManager",
    "TrialCommit",
    "VerificationAttestation",
    "VerificationStatus",
    "build_exchange_manifest",
    "CandidateBuilder",
    "CandidateCommit",
]
