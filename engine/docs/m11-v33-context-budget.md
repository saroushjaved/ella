# V33 source-aware repair context

ARCHITECTURE DEVIATION PROPOSED

- Existing decision: M4 uses a model-independent one-byte-per-token upper estimate.
- Problem discovered: the 944-byte storage implementation cannot fit beside
  mandatory metadata/failure evidence at this estimate, despite substantial room
  in the actual qualified local model input budget. Reviewers received no code.
- Evidence: V32 reviewer audits; m33-source-review-replay3 includes amounts and
  gives an actionable finding. m33-storage-review-replay2 fails source admission.
- Proposed change: optional provider-neutral asynchronous payload token counter
  in ContextProvider, supplied by the qualified runtime's existing tokenizer.
  Count the worker policy and context together. Keep the actual 2,816-token input,
  1,024 output and 4,096 total caps; retain byte counting as the default/fallback.
- Files/components affected: context/provider.py, conductor/service.py and
  runtime.py, agents/prompts.py; focused tests and qualification evidence.
- Migration/rework cost: optional internal callback; existing callers unchanged.
- Can implementation continue without this change? Safe rejection is possible,
  but meaningful source review for these failed tasks cannot proceed reliably.

This is a deterministic accounting correction within the user's authorized
completion work, with no increased model or security limits or external service.
Native admission still fails closed on unavailable/malformed counting and the
existing provider boundary revalidates the exact final request before inference.

The final design counts role-specific policy plus payload, reserving 512 input
tokens for a worker's next bounded tool exchange and 160 for reviewer evidence.
These reservations are inside the unchanged 2,816-token cap. Review-repair must
include existing scoped Python source; it fails explicitly if that source and
failure evidence cannot fit. Context selection falls back to existing write
scope only when explicit relevant paths/symbols are absent. An identical task
description is deduplicated against its already-rendered contract objective.

Repair reviewer generation now requires at least one finding, with an independent
guard against empty repair verdicts. Workers generate a bounded diagnosis before
repair patch arguments; this metadata is not dispatched to the tool broker and
grants no authority. A replay of the unchanged failing worker request with a
brief diagnosis changed the invalid float method, whereas merely pinning failure
evidence did not. Native reviewer replay admitted storage plus tests/evidence at
2,049 charged tokens and produced a nonempty finding.
