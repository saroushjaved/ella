# Completed response accounting and evidence binding

ARCHITECTURE DEVIATION PROPOSED

- Existing decision: adapters parse the decision before settling verified usage;
  any decision error marks the entire call UNKNOWN and discards the receipt.
- Problem discovered: malformed advice and unknown provider usage are distinct.
  A complete, verified response can be rejected without losing its response ID
  or token usage. The subscription governor otherwise fences the whole project
  despite the transport having returned a completed, measured response.
- Evidence: `CodexSubscriptionSupervisor.decide` and `OpenAISupervisor.decide`
  wrap transport and decision validation in one UNKNOWN handler. The existing
  wrong-packet/invalid-field tests explicitly expect UNKNOWN. A fresh loopback
  roundtrip with the pinned CLI successfully returns a complete usage receipt;
  it makes no cloud request and uses no subscription credentials.
- Proposed change: validate and settle complete usage before decision parsing.
  Reject malformed/misbound advice as before, without authorizing a repair.
  Preserve no-replay behavior, budgets, and UNKNOWN for missing/malformed usage,
  transport failure, failed settlement and envelope overruns. Bind known packet
  identity/source fields in the response schema without trusting model output.
- Files/components affected: both supervisor adapters, strict schema builder,
  and offline accounting/decision regression tests.
- Migration/rework cost: no persistence migration or changed billing states.
- Can implementation continue without this change? Yes, but valid receipts can
  be discarded and cause avoidable project-wide recovery fences.

This does not reconstruct or reconcile the V36 pilot. That call has no retained
verified receipt; its existing UNKNOWN state and reservation remain unchanged.
The single-pilot authorization is used; no new cloud request is authorized here.

Investigation also reproduced repeated local reads in retained V36 repair
frames. Three read-only comparisons tried removing completed reads, compacting
read receipts, and narrowing to the required patch phase. The first two merely
redirected reads. The last produced unchanged/invalid patches. None is promoted
to worker code. Generated candidate code was never executed on the host.
Evidence: `build/m38-read-progress{1,2,3}` and matching log files.

Implemented: both adapters validate a measured `SupervisorReceipt`, settle its
usage once, then parse and bind the decision. Subscription rejection gets its
own content-free event; it cannot become authorization. Both schemas constrain
packet ID and source revision to the supplied evidence. Subscription parsing
also preserves the cache-write usage field emitted by the actual pinned CLI.

Validation: red regression reproduced eight failures. Focused supervisor,
operational escalation and guided-repair tests passed123/18.22s. Full regression
passed1163 with one known Windows symlink-privilege skip/529.09s. Scoped Ruff,
offline wheel and isolated inspection passed. All110 packaged modules match.
Fresh q38-1 Linux probes passed; all three native prerequisites and94 operational
tests passed/134.20s. Final Linux audit passed with no containers; final model
and qualified-CLI inventories were empty after evaluation cleanup. Immutable
seal: `logs/m11-v38-qualification-20261101.json`. Production source SHA256 is
`76b3a08221b8f4f145c7ea01f631ee588cca218a3a2b2b2331fe8e940f63f166`.

An isolated Qwen3.5-4B Q4_K_M evaluation artifact was downloaded and hash-verified
without changing the production model. Its six retained-frame responses with
thinking disabled produced changed, parseable patches in the forced-edit phase,
but semantic inspection still found logic errors. This is not model
qualification or release acceptance. The bounded-thinking comparison produced
two unchanged patches; fresh regeneration still had semantic/operation errors.
None is promoted. No generated candidate code has executed on the host.

The user subsequently approved the separate9B/8K profile qualification and
conditional promotion proposal. Exact authorization is retained at
`logs/m11-m39-profile-authorization-20261101.json`. This V38 source remains a
qualified receipt/accounting fix; M39 evaluation is a separate cohort.
