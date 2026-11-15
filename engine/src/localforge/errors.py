"""Typed LocalForge failures shared across milestone boundaries."""


class LocalForgeError(Exception):
    """Base class for expected LocalForge failures."""


class ConfigurationError(LocalForgeError):
    """A configuration document could not be loaded or validated."""


class SerializationError(LocalForgeError):
    """A versioned document could not be serialized or decoded safely."""


class UnsupportedSchemaVersionError(SerializationError):
    """A document declares a schema version this build does not understand."""


class InvalidTransitionError(LocalForgeError):
    """A requested domain state transition is not allowed."""


class PersistenceError(LocalForgeError):
    """Durable LocalForge state could not be read or written safely."""


class ConcurrentUpdateError(PersistenceError):
    """A versioned write lost an optimistic-concurrency race."""


class BudgetExceededError(PersistenceError):
    """A budget reservation would exceed a configured hard cap."""


class SupervisorError(LocalForgeError):
    """A bounded cloud-supervisor operation failed safely."""


class SupervisorPolicyError(SupervisorError):
    """A supervisor call was forbidden by project or escalation policy."""


class SupervisorProtocolError(SupervisorError):
    """A supervisor response did not satisfy its strict contract."""


class UnknownBillingOutcomeError(SupervisorError):
    """A sent request has an unresolved provider or billing outcome."""


class OwnerAlreadyRunningError(LocalForgeError):
    """Another conductor owns the same LocalForge state root."""


class RepositoryError(LocalForgeError):
    """A repository operation failed without a safe state transition."""


class RepositoryAdmissionError(RepositoryError):
    """A target repository does not satisfy LocalForge admission policy."""


class GitCommandError(RepositoryError):
    """A bounded, noninteractive Git subprocess failed."""


class PathSecurityError(RepositoryError):
    """An untrusted path or filesystem object violates LocalForge policy."""


class ExchangeValidationError(RepositoryError):
    """An exchange manifest or staged result failed validation."""


class IntegrationConflictError(RepositoryError):
    """A candidate could not be applied to the current integration tree."""


class IntegrationVerificationError(RepositoryError):
    """An integration trial lacks matching successful verification evidence."""


class RepositoryDivergedError(RepositoryError):
    """The authoritative integration ref no longer matches durable state."""


class ContextError(LocalForgeError):
    """A bounded context bundle could not be built safely."""


class ContextSourceError(ContextError):
    """Context source provenance or physical content is stale or invalid."""


class ContextBudgetError(ContextError):
    """Required context metadata cannot fit within the declared budget."""


class ToolError(LocalForgeError):
    """A typed worker tool request could not be completed safely."""


class ToolPolicyError(ToolError):
    """A tool request violates its registered schema or policy."""


class StaleSourceError(ToolError):
    """A tool request is not bound to the current workspace content."""


class PatchApplyError(ToolError):
    """A structured patch could not be applied as one safe operation."""


class ExistingPatchTargetError(PatchApplyError):
    """A create operation targets a path that is already present."""


class SelfImportPatchError(PatchApplyError):
    """A new Python module copied a contract that imports the module itself."""


class UnchangedPatchError(PatchApplyError):
    """A whole patch replaces files with their existing bytes."""


class InferenceError(LocalForgeError):
    """A local inference request failed at a provider or protocol boundary."""


class ProviderProtocolError(InferenceError):
    """A provider returned a malformed or inconsistent response."""


class ProviderTimeoutError(InferenceError):
    """A bounded provider operation exceeded its deadline."""


class InferenceCancelledError(InferenceError):
    """A cancellation fence stopped an inference operation."""


class ProviderHealthError(InferenceError):
    """The configured inference provider is not healthy enough to accept work."""


class ActionValidationError(InferenceError):
    """Untrusted model output is not one approved structured action."""


class WorkerLimitError(InferenceError):
    """A worker, reviewer, or planner exceeded a deterministic local limit."""

    def __init__(self, message: str, *, reason: str | None = None) -> None:
        if reason is not None and reason not in ('repeated_failed_tool', 'repeated_observation'):
            raise ValueError('unsupported worker limit reason')
        super().__init__(message)
        self.reason = reason


class WorkerOutputLimitError(WorkerLimitError):
    """A partial local response hit its output cap before an action was complete."""


class SandboxError(LocalForgeError):
    """A generated-code isolation operation failed closed."""


class SandboxUnavailableError(SandboxError):
    """The required Windows Sandbox runtime or pinned guest image is unavailable."""


class SandboxProtocolError(SandboxError):
    """A Sandbox request or mailbox result is malformed or inconsistent."""


class SandboxTimeoutError(SandboxError):
    """A Sandbox batch exceeded its conductor-owned deadline."""


class SandboxCancelledError(SandboxError):
    """A Sandbox batch was cancelled and its owned instance was torn down."""


class VerificationError(LocalForgeError):
    """Protected verification evidence could not be produced or accepted."""
