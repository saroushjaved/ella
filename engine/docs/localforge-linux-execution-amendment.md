# Approved Linux execution amendment — 2026-10-26

The user explicitly selected the dedicated Ubuntu Linux VM on Hyper-V with Docker
Engine and instructed: “Start the migration now.” This amendment supersedes the
Windows-Sandbox-only execution choice in sections 4, 5 and 20 of the original
approved plan. The original file and its historical SHA-256 remain unchanged so
older qualification records remain auditable.

The exact `ARCHITECTURE DEVIATION PROPOSED` record, inspected evidence, alternatives
and migration scope are retained in [the researched proposal](m11-linux-executor-options.md).
The user approval above accepts that proposed change. M11 remains in progress.

## Approved target

- Windows keeps orchestration, state/Git, CLI/MCP and the qualified local GPU model.
- A dedicated Ubuntu 24.04 LTS Hyper-V VM hosts Docker Engine. Initial allocation:
  four vCPUs, 8 GiB RAM, 80 GiB dynamically allocated disk under workspace `build/linux-vm` on D:.
- Each verification batch uses a new constrained Linux container, pinned dependency
  image, frozen Git-free snapshot and fixed trusted check descriptors.
- Workload networking, host mounts, engine sockets, host credentials, privileged
  mode and device passthrough are prohibited. The management transport is trusted,
  authenticated and distinct from workload networking.
- Keep source/image/policy/operation/session bindings, resource/output limits,
  host-owned result evidence and narrowly owned cancellation/recovery.
- The old backend/evidence stays available for historical validation. Do not
  silently fall back from an unavailable Linux backend to host execution.

## Execution sequence and boundaries

Provisioning scripts may download vendor OS/runtime dependencies and enable the
required Hyper-V feature. Validate artifacts before use. Record each installed
version and image hash. Feature enablement uses `-NoRestart`; the user's restart
time must be coordinated before rebooting this shared PC.

Build Linux-specific contracts, image recipes, transport/executor and recovery
evidence. Qualify fixed smoke, isolation, denied network/host access, resource
limits, output tamper/truncation, cancellation and crash recovery before running
generated benchmark code. Earlier Windows evidence cannot attest the new backend.

No Windows app-control/antivirus relaxation, signing-service enrollment, cloud
model opt-in, M9 smoke repetition, unrestricted worker shell or unrelated cleanup
is authorized by this amendment.

This is a staged migration. The Linux backend passed live qualification on
2026-10-26; see [the installation and evidence record](setup-linux-executor.md).
The v26 cohort adds Linux benchmark prerequisite/operational adapters and their
independent source/settings-bound gate. Representative quality comparisons and
release acceptance remain separate, so M11 and the release gate stay open.
