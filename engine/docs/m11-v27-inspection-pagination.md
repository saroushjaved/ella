# V27 required source inspection

The retained V26 storage repair exposed an inspection gap. The inherited file
was 1,091 bytes, but the required read returned its first 1,024 bytes and marked
the result truncated. The worker then unlocked mutation. The repair subsequently
deleted and replaced working functional code while addressing an import-order
failure. This establishes the incomplete inspection, not a causal claim that
reading the final 67 bytes would have produced a successful repair.

Evidence and hashes are retained in
[the diagnosis record](../logs/m11-v27-diagnosis-20261026.json). The original
worker audit, generated files and V26 qualification remain unchanged.

## Change

`read_file` now supports a UTF-8 byte cursor within the selected line range.
It returns the next cursor, selected byte length and the full file hash. Every
page still verifies the complete source before returning bounded text. A cursor
inside a multibyte character or outside the selection is rejected.

Required inspection stays active until contiguous pages cover the complete
baseline file. The worker checks each receipt's path, full-file hash, length and
cursor. A partial read cannot enable edits, checks or completion. The generation
schema specifies the next allowed cursor, and the worker independently rejects
a provider that skips or replays a page. Missing-module creation begins only
after required inspection finishes.

Per-read inspection remains 1,024 bytes. Existing turn, input/output token,
model, write-scope and sandbox limits remain in place. A large file can exhaust
the existing turn limit and fail closed. Full inspection does not guarantee that
all earlier pages survive later model-history compaction or that the model will
implement the contract correctly.

## Other retained V26 findings

- Amount repairs repeatedly submitted unchanged code after an AttributeError.
- Summary attempts repeatedly copied the acceptance test into the production
  module; the existing self-import guard rejected those patches.
- Three terminal attempts recorded `local reviewer unavailable` because the
  diagnostic explicitly disabled the reviewer. They made no reviewer calls.
- The storage repair had inherited the previous implementation and received
  import-order failure evidence; its later rewrite changed the row shape.

These remain quality observations. No protected implementation was inserted into
trusted prompts, no limits were raised, and no cloud calls were authorized.

## Validation and continuation

Focused regression passed 144 tests, including contiguous pagination, long lines,
UTF-8 boundaries, CRLF text, empty files, provider bypass, corrupt receipts and
unchanged turn limits. The offline wheel and isolated package inspection passed.

Full regression, current execution/operational evidence and the fresh diagnostic
outcome are recorded in [the current checkpoint](../logs/m11-checkpoint-2026-10-26.json).
The final V27 execution probe root is `build/linux-vm/q27-2`; its results are sealed
only after full regression. M11 remains open pending representative acceptance
and the comparison matrix.

The initial full run passed 1,058 tests but failed the existing 3,000-byte prompt
budget. Shorter policy wording retained pagination semantics and the original
budget. The final full run passed 1,059 tests with one known symlink-privilege
skip. The earlier `q27-1` evidence and failed regression logs remain retained;
the final wheel and `q27-2` evidence bind the revised source.
