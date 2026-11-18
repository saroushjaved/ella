# ADR 0001: Desktop-to-engine boundary

Date: 2026-11-15  
Status: accepted for the fake-engine integration slice

## Decision

ELLA owns a child engine process and exchanges one UTF-8 JSON object per line over private standard-input and standard-output pipes. Protocol version `1` is negotiated by a `hello` request before task controls are enabled. This is the smallest asynchronous transport supported directly by Qt and Python. It creates no listener, inherits current-user process isolation, and gives ELLA unambiguous process ownership and shutdown behavior.

The production adapter implements the same contract in `localforge.integration.real_engine`, bridging only validated status, run/resume, and cancellation requests to LocalForge's authenticated current-user named pipe. It is pinned at startup to one existing state root and project UUID, never accepts paths or project identity from UI messages, and requires explicit confirmation for each run. It does not initialize projects or start a conductor. The fake endpoint never imports the conductor or performs real work.

## Contract

- Each frame is one JSON object plus `\n`, at most 65,536 bytes. Invalid UTF-8/JSON, non-object values, and oversized frames are protocol failures.
- Every message carries `protocol_version: 1` and a bounded `request_id` matching `[A-Za-z0-9-]{1,64}`. Requests are `hello`, `start`, `cancel`, or `shutdown`.
- `hello` returns capabilities `progress`, `cancellation`, and deterministic scenarios. A version mismatch returns terminal failure and closes.
- `start` accepts only a task description (1..4096 characters) and a named simulation scenario. No command, path, environment, code, or arbitrary options cross the boundary.
- Events are ordered `accepted`, zero or more `progress` events with strictly increasing sequence and non-decreasing percent, then exactly one `success`, `failure`, or `cancelled` result.
- `cancel` is idempotent and returns `cancel_ack`. A cancellation race may finish first; clients accept only the first terminal transition.
- Timeout, malformed data, unexpected correlation, EOF, or process failure ends the active task once with a safe failure. The fake exposes timeout, malformed, and disconnect scenarios.
- ELLA owns the child. Shutdown sends `shutdown`, closes stdin, waits briefly, then terminates and finally kills only that child.
- Engine configuration accepts only existing absolute state/assets folders, a UUIDv4 project ID, and an optional existing TOML file bounded to 1 MiB. Conductor launch uses a fixed module/argument vector. ELLA records and may stop only the exact conductor child it starts.
- Read-only project discovery is bounded to 100 safe summaries (ID, status, version, profile, update time). No objective, repository path, plan, event, model content, or artifact crosses this catalog boundary, and interactive selection must match the latest authenticated result.
- Real execution requires a correlated fresh status snapshot and explicit confirmation bound to its project UUID and durable version. The adapter rechecks status immediately before `run`/`resume`; a version mismatch fails closed as `stale_confirmation` without submitting work.

## Security and logging

Private inherited pipes isolate this slice. The child exposes no shell or filesystem operation. Both sides enforce frame and payload bounds. Logs may contain message type, request ID, scenario, progress percent, safe error code, and exit status; task text, raw frames, environment, paths, model content, and backend exception text are redacted. The real adapter must retain LocalForge's pipe DACL and validation.

## Consequences

The protocol is transport-neutral and independently testable. Real execution requires a separate adapter mapping these narrow operations to authorized LocalForge operations and durable status, never raw shell or filesystem controls.
