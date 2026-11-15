# ELLA roadmap

## 1. Repository consolidation — complete in this migration

- Preserve the existing ELLA Git history and root application layout.
- Import LocalForge under `engine/` with locks, tests, scripts, docs, and compatibility entry points.
- Establish shared instructions, status, CI, and a root check command.
- Preserve the old Handler directory as read-only migration evidence.

## 2. ELLA-to-engine runtime integration — next

- Specify a minimal versioned local protocol and threat model.
- Add an engine lifecycle adapter with health, capability, request, progress, cancellation, and result contracts.
- Add a desktop service/client and a narrow UI execution surface.
- Prove end-to-end behavior using a fake engine before enabling real execution.

## 3. General assistant coordination and memory

- Define intent routing and confirmation policy across knowledge and execution.
- Add user-visible task history, provenance, and recoverable state.
- Design memory promotion/retention separately from raw library indexing and engine logs.

## 4. Voice, additional tools, and proactive workflows

- Add voice only after lifecycle, privacy, cancellation, and audit behavior are stable.
- Expand tools through least-privilege capability contracts.
- Require explicit policies for scheduled or proactive actions.

Engine M11/release acceptance remains in progress. Repository movement does not transfer qualification to the changed location/build or resolve repair limitations.
