# Linux executor on Windows

The approved Ubuntu VM and Docker migration now has a live-qualified execution
backend. Windows still owns orchestration, repositories, state and inference.
This does not complete M11's representative benchmark or release gates.

## Qualified installation, 2026-10-26

- Hyper-V VM: `LocalForge-Ubuntu-Executor`, ID
  `55bb758d-380f-416a-9245-8494931a4495`.
- Four CPUs, 8 GiB static RAM, 80 GiB dynamic VHDX under `build/linux-vm`.
- Ubuntu 24.04 LTS generic cloud image, release `20261017`. The pinned signed
  SHA256SUMS fingerprint and disk provenance are in
  `build/linux-vm/image-provenance.json`.
- Docker Engine 29.9.2, rootless account `lfexec` (UID 1001), cgroup v2/systemd.
- Check image: `sha256:7d6ea7481aa729c6252e3648ece5af53dc617fbe0ee8aee5bd78ea43abdf0875`.
- Private management address `192.168.241.2`; authenticated SSH, pinned host key,
  explicit client key, no agent, forwarding, implicit configuration or TOFU.
- Initial Internet provisioning adapter and NoCloud seed disk are detached.
  Generated checks use a new offline container with a read-only source mount,
  no engine socket or credentials, bounded tmpfs, dropped capabilities,
  no-new-privileges, default seccomp and fixed resource limits.

The manager and identity are root-owned in the VM. The executor key permits only
the fixed manager entry point. The separately protected administrator key is
reserved for installation and qualification. Never add it to runtime config.

## Evidence and scope

The v25 run is retained at `build/linux-vm/qualification-live7`. The v26
benchmark-adapter cohort uses `build/linux-vm/q26-2`. Its immutable
probe record and the published `build/linux-vm/qualification.json` bind the
current host implementation, installed manager/wheel, VM and image identities,
and the hashes of retained artifacts. The published record also includes full
host regression evidence and package/source agreement.

Live probes passed syntax, pytest, Ruff, isolation and denied host/outbound
network access; actual memory allocation denial, process cap and CPU throttling;
stdout/stderr truncation and descendant timeout cleanup; corrupted source,
policy, manager identity and forged-result nonce rejection; cancellation; and
new-owner, idempotent recovery of an active owned container. Recovery exercises
owner release/reacquisition and a fresh adapter; durable conductor restart
semantics are covered separately by the full regression. It is not a host
power-loss or VM power-loss experiment.

The deliberate memory-overallocation probe retains Docker's environment-error
classification, and separately verifies its bounded JSON observations. It does
not turn an OOM result into a production check pass. Small guest clock lag is
handled by waiting at most five seconds before execution; request/result time
validation stays strict and the host transport still owns the total deadline.

V25 host regression passed 1,005 tests with the existing physical-symlink privilege
skip. V26 adds Linux benchmark routing, raw operational-evidence validation and
request-bound startup metrics. Its final counts and hashes are recorded in
`logs/m11-checkpoint-2026-10-26.json`; older counts keep their original cohort.

V26 passes 1,045 regression tests with one known skip, all three fixed dependency
probes and 94 operational regression tests. The [first local diagnostic](m11-v26-linux-diagnostic.md)
integrated one of five tasks; overall acceptance failed. The model and all
workload containers drained, and no supervisor/cloud calls occurred.

## Configuration

Use [linux-executor.toml](linux-executor.toml) for a new Linux-backed conductor
state root. Existing Windows-backed project snapshots retain their historical
runtime identity; do not reuse them as Linux qualification or rewrite their pins.

```powershell
.\.venv\Scripts\python.exe -m localforge config validate docs/linux-executor.toml
```

The production runtime fails closed if current qualification, the VM, image,
manager, SSH executable or host-key pins do not match. It never executes project
code on Windows as a fallback. Source changes invalidate qualification.

The benchmark harness now selects Linux verification and independently validates
Linux operational evidence. It requires both current executor qualification and
a source/settings/VM-bound `build/linux-vm/benchmark-qualification.json` pointer.
Every trial then checks the exact protected dependency fixture inside the pinned
image before seeding a project or loading the model. All three benchmark import
sets must have passed; reusing one project's fixture for another is rejected.
Windows evidence cannot attest Linux operations. Missing, modified or stale
evidence keeps `linux_benchmark_qualification_pending` closed.

`qualify_linux_benchmarks.py` collects fresh fixed probes and validates request,
result, ownership and lifecycle artifacts plus conductor recovery regression.
Pass the selected configuration and per-trial timeout when qualifying: changing
either invalidates the operational pointer. For example, after executor sealing:

```powershell
.\.venv\Scripts\python.exe scripts/qualify_linux_benchmarks.py --root build/m26op1 --probe-root build/linux-vm/q26-2 --config docs/linux-executor.toml --timeout-seconds 900
```

The collector uses no model or cloud calls and runs no representative task. A
one-trial local diagnostic after qualification does not complete the comparison
matrix or establish representative acceptance. M11 and release stay open until
those separate gates pass. Old benchmark results remain unchanged.

For Linux, `sandbox_cold_start_ms` sums each fresh container's Docker
creation-to-start interval within a verification batch. The trusted manager
retains the measurement with its run, request and VM identities; the host checks
that binding before reporting it. It measures container startup on the already
running VM, not VM boot time. Earlier Windows timing describes its own backend.

## Reproducible tooling

The setup sequence uses `prepare_linux_vm.py`, `prepare_linux_seed.py`,
`provision_localforge_hyperv.ps1` and `collect_linux_vm.py`. First-time Hyper-V
feature enablement requires administrator consent and a coordinated restart.
Provisioning never reboots automatically or replaces existing VM resources.

QEMU's converted VHDX requires clearing its NTFS sparse attribute; virtual disk
bytes are checked unchanged. The automatic dynamic-MAC internal-switch path
failed on this host. Creating a private switch and adding the management host
port with an explicit LocalForge MAC succeeded, without resetting existing NICs.
The provisioning helper supports resuming only that recorded, verified switch.

`update_linux_manager.py` installs a new locally built wheel through pinned
administrative SSH and preserves the old wheel/identity. Dependencies and the
check image remain pinned. Re-run `qualify_linux_executor.py` in a fresh root,
then `seal_linux_qualification.py` after regression and package checks. Retain
failed roots; never relabel their results.

SSH private keys and the seed template have restricted Windows ACLs. Public
identity, image metadata and logs contain no private keys. Do not print seed or
credential files when collecting diagnostics.
