# Unified progress

## Current state — 2026-11-15

Repository consolidation is implemented on `codex/consolidate-ella-engine` from ELLA commit `983a8e7f35ed57c23bcbcacfc78d17b3e9c248a0`.

- The existing Qt/QML application and Git history remain at the repository root.
- Handler source, tests, scripts, documentation, and dependency locks are under `engine/` as package `localforge`.
- Root instructions, architecture, roadmap, CI coverage, and `scripts/check.ps1` define one development workflow.
- The old `D:\003-Work\007-Agentic_Handler` directory remains intact as historical evidence and backup.
- Runtime integration between ELLA and the engine is not implemented.

Detailed engine history remains in `engine/progress.md` and `engine/implementation.md`. At migration time M11 is still `in_progress`, release acceptance is false, and source identity `4af7a64f84acb6de42a911c660bddfc675983a745915419945cab08c594fd81c` requires fresh native/operational qualification. Historical qualification remains attributed to the original source identities. Caller-local repair quality, profile promotion, and an eligible nine-trial cohort remain unresolved.

## Next step

Write and review the desktop-to-engine protocol/threat-model decision record, then implement a fake-engine vertical slice with lifecycle, health, bounded request, progress, cancellation, and result handling. Do not begin voice or proactive execution before this boundary is proven.
