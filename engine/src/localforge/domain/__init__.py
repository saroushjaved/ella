"""Versioned, I/O-free LocalForge domain contracts."""

from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus
from localforge.domain.execution import ContextBundle, VerificationResult
from localforge.domain.project import Project, ProjectStatus
from localforge.domain.supervisor import EscalationPacket, SupervisorDecision
from localforge.domain.task import Task, TaskStatus

__all__ = [
    "Attempt",
    "AttemptKind",
    "AttemptStatus",
    "ContextBundle",
    "EscalationPacket",
    "Project",
    "ProjectStatus",
    "SupervisorDecision",
    "Task",
    "TaskStatus",
    "VerificationResult",
]
