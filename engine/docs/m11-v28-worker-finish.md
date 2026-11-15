# V28 source-bound worker finish

The retained V27 audits show amounts, summary and export repeatedly running the
same passing check on unchanged source until the existing three-call limit
stopped each attempt. Other attempts continued reading or diffing after a pass.
The completion branch was available and bound the exact changed paths and check
IDs, but the model kept choosing tools.

V28 lets the conductor supply the task's existing required check IDs to the
worker. Once those checks and every check already requested by that worker pass
on the current source, and required inspection, creation and tool-use gates are
satisfied, the next generation schema contains only the existing completion
action. A provider that returns another tool action is rejected before dispatch.
The worker must still declare the exact changed paths and requested checks.

Only complete, successful broker receipts with matching command IDs and integer
exit code zero count. Failed, rejected, malformed or truncated receipts do not
activate the finish step. A check's source hash must match the current source;
editing the source requires fresh checks. A failed optional lint check prevents
forced completion until it also passes. Sessions without configured required
checks retain their existing general worker behavior.

The worker completion is a claim. The conductor still freezes and verifies the
result and performs protected integration verification before publication.
Regressions cover independent frozen-source and integration failures after a
successful worker check. Turn, read, token, model and security limits are intact.

V27's four reviewer-unavailable failures occurred at the later review-repair
stage with the reviewer explicitly disabled. They were not rejections of
successfully completed worker tasks. That existing stage has not been bypassed
or converted to success. Remaining implementation failures need their own
evidence; this change does not insert benchmark implementations into prompts.

Validation and the single local diagnostic are retained in the V28 checkpoint.
M11 remains open until representative acceptance and the comparison matrix pass.
