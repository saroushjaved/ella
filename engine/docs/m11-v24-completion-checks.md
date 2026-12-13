# M11 completion check declaration — 2026-10-25

The retained storage repair completed its functional check, then emitted duplicate
check IDs in its completion. The provider schema permitted repetition of approved
IDs; strict `CompletionAction` validation correctly rejected the duplicates. The
v23 replay reproduced this and found no improvement from generic prompt guidance.

V24 derives the completion field from the unique check IDs actually requested
through successful broker dispatches. The worker supplies one canonical array as
a generation constant and independently verifies the returned declaration. A
rejected broker call does not enter the set. A dispatched check remains a request
whether its outcome passes, fails or times out. Repeating a check adds no duplicate.

This declaration records requests across the attempt. It does not assert that the
final source passed, and does not choose or replace the conductor's required
verification. The strict action validator continues to reject duplicate IDs.
No check permissions, protected contracts, model, prompt text or resource cap changed.

Ten new regression cases failed before the fix. The focused worker, completion,
inspection and import suite passes 101 cases after it. Scoped lint/compilation,
offline wheel construction and isolated package inspection pass. Full regression
passes 971 cases with one known Windows symlink privilege skip in 475.71 seconds.
Native operational qualification remains blocked as described below.

A controlled two-call local replay used the same retained request, prompt, model,
2682 input tokens, input cap 2816 and output cap 1024. Only the completion schema
binding changed. The original schema produced a duplicate-ID validation failure;
the bound schema produced a valid completion declaring `task.storage` once, with
the expected changed paths. Raw requests/responses and a
[summary](../build/m24replay1/summary.json) are retained. No generated action or
code was executed. The model stopped after both calls, with zero cloud calls.

This is evidence for the protocol repair, not representative project acceptance.
Repeated unchanged code and self-import proposals remain distinct quality failures.

The first native qualification attempt at `build/m24op1` failed its initial runner
launch with guest exit code 1 and no runner output available through the CLI. Its
ownership record is stopped and its final CLI inventory is empty. The failure root
is retained. A separate fixed-fixture diagnostic captures bounded runner stderr
without a writable host share on failure; its result cannot substitute for the
ordinary operational qualifier.

The diagnostic wrapper could not start the pinned runner: Windows reported
“An Application Control policy has blocked this file.” A separate read-only guest
probe then reported `VerifiedAndReputablePolicyState=1` and the ordinary CLI
refused the runner with exit status `2147946951` / `0x800711C7`, explicitly naming
the same Application Control refusal. The previous passing guest's recorded
registry value was 2. The cause of this environment difference has not been
established. No host or guest security setting was changed.

The pinned runner is unsigned. Read-only inventory found no code-signing
certificates in `CurrentUser/My` or `LocalMachine/My`; no private key was exported
or used. A runner signing path accepted by the guest policy, or restoration of
the previously working launch trust, is needed before native qualification and
representative trials. The existing gate is kept closed. Reusing v23 native
evidence for this source would not satisfy the source binding.

All three owned diagnostic/qualification guests stopped. The complete
[model-free validation](../logs/m11-v24-model-free-validation-20261025.json)
and [native blocker evidence](../logs/m11-v24-native-blocker-evidence-20261025.json)
retain the new source/package/test/replay identities and failed native roots.
