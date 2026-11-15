# V32 generation and repair reliability

V31 storage repair repeatedly copied an obsolete optional file preimage into
read_file even though each request was already source-bound. Generation now
omits that redundant preimage (or emits null). The broker continues to verify
the whole file against the current manifest before returning any excerpt, and
still rejects incorrect explicit preimages from direct or bypassing callers.
Path, source, handle/race and pagination controls are unchanged. Policy v13
removes the contradictory instruction to copy that optional hash between pages.

Read-only inference replays investigated the other demonstrated failure:
numeric-token degeneration. No tool was dispatched and no generated code was
executed. Canonical audit serialization sorts schema properties, so the first
replay was not faithful to the live generation order and is not promotion
evidence. A second replay restored the live declaration order for the exact
saved tool/patch schemas before admission through the pinned tokenizer.

Both V30 and V31 failing amount requests reproduced the numeric loop with
repeat_penalty=1.0, exhausting the unchanged 1,024-token output cap. With
repeat_penalty=1.05 and repeat_last_n=256 both returned parseable, nonrepeating
actions in 195–196 tokens. A 1.1 comparison also stopped the loops. The smaller
1.05 setting was selected for the local provider. Model weights/revision,
binary, temperature zero, context/output/turn/retry caps and security pins stay
unchanged. This is a source-bound decoding change, not a correctness claim:
the emitted functions still contain mistakes that protected checks must reject
and the worker must repair.

Evidence: `build/m32-replay2/results.json` and
`logs/m11-v32-replay2-20261029.log`; first replay retained in m32-replay1.
Replay code performs JSON/action/AST parsing only. Focused61 tests passed in
2.44s; policy tests also passed. New tests verify generation avoids stale-hash
copying while the broker's explicit guard remains effective, and the local
wire retains schema, temperature and token caps with the decoding controls.
Full qualification and separately measured diagnostic results are required.
