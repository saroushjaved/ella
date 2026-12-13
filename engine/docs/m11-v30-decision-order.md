# V30 decision order and reducer lifetime

Two defects were reproduced with six failing regressions before changing source.

The local HTTP transport recursively sorted JSON keys. The pinned llama.cpp
server preserves JSON schema property order when building its generation
grammar (`common/json-schema.cpp:145` and `json-schema-to-grammar.cpp:708`).
Sorting forced `arguments` before the tool `name`, and patch `content` before
`operation`, `path` and `preimage_sha256`. Thus the model generated replacement
code before selecting the tool or target. V29's retained responses exhibit
that exact ordering. The transport now preserves the declared schema order.
Canonical evidence hashes still use their existing canonical encoding.

A regression captures actual serialized HTTP bytes after bounded-request
admission and provider mapping. It verifies tool selection precedes arguments,
patch operation/target/preimage precede content, and the schema's validation
contract is identical. This fixes a demonstrated generation constraint; the
live diagnostic separately measures whether model task quality improves.

The conductor reducer previously waited forever for another queued operation.
Dropping a completed job could leave a task/conductor cycle, producing the V29
pending-task warning. It now drains the queued synchronous state transitions
and returns. Queue exhaustion and task return have no intervening await, so a
later caller safely starts another batch on the owner event loop. Regressions
cover FIFO order, rejected transitions, cancellation, subsequent batches,
garbage collection and control-job success/failure/shutdown before DB close.

Source changes are limited to `conductor/service.py` and
`models/openai_compatible.py`. Focused validation passed 49 tests in 4.44s.
Red evidence: `logs/m11-v30-red-20261029.{log,xml}` (six failures).
Green evidence: `logs/m11-v30-focused-20261029.{log,xml}`.
Full regression passed 1,089 tests with one known symlink-privilege skip in
507.83 seconds. All 108 packaged modules match source. Fresh execution probes
in `build/linux-vm/q30-1` passed. Source SHA256:
`6616e214b5a2fd17a7ae3723f0ae1a1ddc45e68807e3dfff78b821719164551a`.
Wheel SHA256: `8734346f0d099954442c4bc3332cc31e68f8608f20076d3a177506c2558c3cac`.
Operational qualification and diagnostic results are retained separately in the
V30 checkpoint once complete. M11 remains in progress. No task implementation,
fixture, model pin or limit is changed.
