# Proposed local model/profile qualification

ARCHITECTURE DEVIATION PROPOSED

- Existing decision: pinned Qwen2.5-Coder-7B Q4_K_M, one decoding slot, 4096
  context, 2816 input, 1024 output and256 safety margin. M8 explicitly defers
  "Qwen3 promotion"; `LlamaServerProfile` rejects other context sizes.
- Problem discovered: representative projects remain unsuccessful. Retained
  local repairs repeat reads, unchanged implementations or incorrect patches.
  Read-only phase/receipt compaction changes did not correct this. An isolated
  Qwen3.5-4B comparison at the same limits produced changed code but still had
  logic errors, including with a bounded256-token thinking phase. A fresh
  regeneration comparison improved some code but still failed semantic review.
- Evidence: V35/V36 immutable trials; `build/m38-read-progress{1,2,3}`;
  `build/m38-candidate-{replay1,thinking1,regeneration1}`. No candidate code ran
  on the host, and none is promoted. V38 separately fixes measured-response
  accounting but does not establish project acceptance.
- Proposed change: qualify a separate Qwen3.5-9B Q4_K_M local profile. Start
  with23 GPU layers and the remainder on CPU, one worker/slot, 8192 context,
  5888 input, 2048 output and256 safety margin; a512-token thinking budget stays
  within the output cap. Actual post-load free VRAM must remain at least512MiB.
  Keep the existing llama.cpp binary, trusted checks, offline Linux isolation,
  scopes, contracts, local attempt/turn limits and original model evidence.
- Files/components affected: explicit model/profile selection and validation,
  local adapter reasoning-metadata handling, bounded context accounting,
  runtime wiring, qualification scripts/tests and documentation. Default pins
  change only after measured qualification passes.
- Migration/rework cost: retain the existing baseline and support a separately
  pinned profile. Preserve old projects/evidence rather than relabelling trials.
- Can implementation continue without this change? Controller fixes can; the
  current model/profile has not produced representative release acceptance.

Candidate pin, not downloaded or selected:

- Repository: `unsloth/Qwen3.5-9B-GGUF`.
- Immutable revision: `3885219b6810b007914f3a7950a8d1b469d598a5`.
- File: `Qwen3.5-9B-Q4_K_M.gguf`, 5680522464 bytes (5.68GB decimal).
- SHA256: `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8`.
- Artifact metadata: `logs/m11-proposed-9b-artifact-20261101.json`.
- Upstream model: https://huggingface.co/Qwen/Qwen3.5-9B

Qualification starts with six retained-frame inference calls. Generated actions
must then run through the ordinary broker/conductor and frozen verification in
fresh isolated trials, never through hand-supplied benchmark implementations.
Begin with one expense CLI project, a900-second deadline and at most512 local
completions. Stop on resource/transport failures; preserve evidence. If that
passes, complete regression, packaging, Linux isolation/lifecycle, at least30
end-to-end qualification tasks and representative reproducibility before
promotion. Then finish the local release comparisons. This is a candidate to
measure, not a promise of better correctness.

This proposal authorizes no cloud inference. The V36 UNKNOWN reservation and
no-resend fence remain intact; no existing call is settled or released. Any
additional subscription-supervisor trial needs separate explicit authorization.

Status: pending explicit approval for the changed model/profile constraints.
