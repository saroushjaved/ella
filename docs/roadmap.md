# ELLA roadmap

The owner accepted Phases 0–11 as complete. Phase 12 began with the [local Qwen personal-assistant check](phase-12-local-qwen.md). [Scenarios 2–8](phase-12-scenarios-2-8.md) have been exercised with local inputs. Live LocalForge execution remains blocked. The [future enhancements](personal-assistant-roadmap.md#future-enhancements) are outside the current scope.

The [personal assistant roadmap](personal-assistant-roadmap.md) and [status dashboard](implementation-status.md) describe the current implementation. The numbered sections below preserve the earlier consolidation and engine milestones.

## 1. Repository consolidation — complete in this migration

- Preserve the existing ELLA Git history and root application layout.
- Import LocalForge under `engine/` with locks, tests, scripts, docs, and compatibility entry points.
- Establish shared instructions, status, CI, and a root check command.
- Preserve the old Handler directory as read-only migration evidence.

## 2. ELLA-to-engine runtime integration — fake slice complete

- [x] Specify a minimal versioned local protocol and threat model.
- [x] Add fake lifecycle, health, capability, request, progress, cancellation, and result contracts.
- [x] Add a desktop service/client and narrow simulation UI.
- [x] Prove the round trip with deterministic fake-engine scenarios.
- [x] Add a real adapter that maps the same interface to authenticated LocalForge conductor status, run/resume, cancellation, and durable progress for one preconfigured project.
- [x] Add in-product, validated existing-project configuration and owned conductor lifecycle setup without expanding the protocol to arbitrary paths or commands.
- [x] Add safe authenticated discovery of projects already present in a selected state root, avoiding manual UUID entry and without reading SQLite from the desktop process.
- [x] Bind the run confirmation screen to a fresh project status/version snapshot and reject authorization when that durable version changes.
- [x] Add a model-free desktop-to-real-conductor fixture with a seeded runnable project to exercise snapshot refresh and stale-version rejection across the actual Qt/Python process boundary.
- [x] Add bounded idle status watching so the panel proactively clears a displayed authorization when the selected project version changes before the user presses Run.

## 3. General assistant coordination and memory

- [x] Define the assistant trust boundary, persistence schema, memory approval rule, and execution-draft confirmation policy.
- [x] Add the bounded assistant protocol, deterministic fake endpoint, and Qt lifecycle service.
- [x] Add explicitly configured local and cloud provider adapters without silent fallback.
- [x] Add deterministic grounded retrieval, validated citations, and the dedicated Assistant page.
- [x] Add reviewable memory suggestions, approved-memory retrieval, and user controls.
- [x] Add deterministic intent routing and guarded execution-draft handoff.
- [x] Add user-visible task history, provenance, and recoverable state.
- [x] Design memory promotion/retention separately from raw library indexing and engine logs.

## 4. Voice, additional tools, and proactive workflows

- Add voice only after lifecycle, privacy, cancellation, and audit behavior are stable.
- Expand tools through least-privilege capability contracts.
- Require explicit policies for scheduled or proactive actions.

Engine M11/release acceptance remains in progress. Repository movement does not transfer qualification to the changed location/build or resolve repair limitations.

## Personal assistant implementation

Use the [master implementation milestones](personal-assistant-roadmap.md) for current work. Earlier scope and qualification records above remain historical.
