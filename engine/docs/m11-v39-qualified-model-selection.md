# Approved explicit model/profile selection

The user approved "Allow qualified model/profile change" on2026-11-01. Exact
scope is in `m11-model-profile-change-proposal.md` and
`logs/m11-m39-profile-authorization-20261101.json`. Original plan is unchanged.
The proposed deviation is now authorized qualification work; promotion remains
conditional on all stated gates. No additional cloud inference is authorized.

M39 introduces a closed registry containing the old baseline and the exact
approved9B artifact/resource profile. Runtime settings select an actual model
identity, not an ignored endpoint label. The8K launch is tied to the verified9B
artifact and23 GPU layers, with one slot and the existing512MiB free-VRAM gate.
Native reasoning text is bounded, type-checked, non-executable response metadata;
only the structured content field is parsed as a worker action.

The default remains the old7B profile. Normal9B loading requires validated raw
qualification evidence, including native operations and at least30 successful
canonical tasks with three repetitions of each representative project. A
constructor-only qualification opt-in is available to the trusted qualification
script; it does not change artifact, resource, scope, budget or verification
checks. Generated repositories and model tools cannot opt into it.

Files: `models/profiles.py`, `models/llama.py`,
`models/openai_compatible.py`, `conductor/runtime.py`, `conductor/server.py`,
`benchmarks/harness.py`, profile tests and qualification scripts. Existing
workers, tool authority, task contracts, local retry/turn limits, protected
fixtures and the V36 UNKNOWN reservation stay unchanged. No generated code runs
on the host. The9B configuration explicitly disables and budgets out supervision.
