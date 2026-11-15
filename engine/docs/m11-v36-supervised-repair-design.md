# Bounded supervised repair completion

ARCHITECTURE DEVIATION PROPOSED

- Existing decision: operational escalation records metadata-only advisory
  decisions and always pauses for operator review. Local retry limits stay fixed.
- Problem discovered: no consumer applies a permitted LOCAL_REPAIR decision.
  The approved plan requires conductor validation and application of permitted
  supervisor task changes; supervised recovery measurements cannot recover tasks
  through the current advisory-only path.
- Evidence: conductor/escalation.py always returns operator_review_required;
  conductor/control.py always pauses after escalation. The packet omits code,
  check output and reviewer evidence. Current local diagnostics also demonstrate
  that valid local reviews alone do not reliably repair generated code.
- Proposed change: an explicit, default-zero guided-repair cap (at most one per
  task). With project/settings opt-in and a settled, source-bound, safe
  LOCAL_REPAIR decision, the conductor may authorize one separate supervised
  repair phase. Preserve the existing local ladder and all worker limits.
  Include verified bounded repair evidence only for this explicit mode. Keep
  architectural, scope, acceptance, safety-flagged and uncertain-billing decisions
  advisory and blocked for operator review.
- Files/components affected: supervisor/project settings, attempt kind,
  persistence migration/authorization ledger, scheduler claim fencing,
  escalation evidence/decision consumer, repair context and control loop.
- Migration/rework cost: additive migration and defaulted policy field; old
  projects retain advisory behavior and their existing limits. Claims and
  authorization must commit together and survive interrupted-session recovery.
- Can implementation continue without this change? Local-only measurements can
  continue, but the approved supervised recovery path remains incomplete.

Implementation and mocked validation are authorized completion work. This design
does not authorize cloud calls, source transmission, a new retry phase in an
existing project, model promotion or changes to protected acceptance. A live
pilot requires explicit opt-in to the new mode and existing cloud boundary.

The V35 URL benchmark drained before production edits. Its source is preserved
under build/m36-development and its wheel/qualification artifacts. Hypothetical
text replacement and worker-decoding experiments are not part of this design.

Implemented behavior:

- `max_guided_repairs_per_task` defaults to zero in settings and project policy;
  old databases migrate additively and old projects remain advisory.
- Only a settled, source-bound LOCAL_REPAIR decision for the exact blocked task
  can authorize the optional phase. Scope, checks, acceptance and Git refs remain
  unchanged; flagged, stale, uncertain or architectural decisions stay advisory.
- Authorization, one-attempt claim and task state are fenced in SQLite. A claim
  failure rolls back both records. Interrupted work reuses its saved decision;
  failed supervised work blocks without another local ladder or cloud call.
- Opted-in packets contain verified repair source, relevant protected tests,
  explicit write/check bounds, check output and local review. Existing packet
  limits and redaction apply before transmission.
- Verified check diagnostics can distinguish different failures hidden by the
  same WorkerLimitError wrapper. New run IDs alone never count as distinct.
- The control loop rereads durable readiness after a decision and continues to
  the ordinary worker, frozen verification, conditional integration and final
  project verification. The supervisor never writes project files.

Mocked end-to-end validation reached project success after three local failures
and one guided repair without a manual restart. Focused tests cover interruption,
rollback, competing claims, billing uncertainty, changed artifacts/permissions,
default behavior, migration and source-bound diagnostic eligibility. Full and
live qualification evidence uses the m11-v36 log prefix. Implementation
validation uses mocked supervisors; any separately authorized live trial has its
own journal and result evidence.
