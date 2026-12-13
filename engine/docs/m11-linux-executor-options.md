# Linux execution backend recommendation — 2026-10-26

Status: researched proposal. No VM, container engine, Windows feature, network or
production source was changed. The approved architecture is retained pending the
implementation decision. This recommendation concerns generated-code verification;
the Windows conductor, Git/persistence, CLI/MCP and local model can remain on Windows.

## Recommendation

Use a dedicated Ubuntu 24.04 LTS VM on Hyper-V with Docker Engine inside it. Keep
the VM ready while LocalForge works and create a fresh constrained container for
each verification batch. This combines a separately managed guest kernel with
repeatable, disposable test environments. It removes the Windows guest executable
signing dependency for Linux checks; it does not promise maintenance-free execution.

This is an engineering recommendation based on this project's isolation needs and
the observed PC, not a measured performance comparison. Ubuntu 24.04 is documented
by both [Microsoft's Hyper-V support matrix](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/supported-ubuntu-virtual-machines-on-hyper-v)
and [Docker Engine's supported Ubuntu releases](https://docs.docker.com/engine/install/ubuntu/).

Proposed initial allocation: four vCPUs, 8 GiB RAM and an 80 GiB dynamically allocated
virtual disk on D:. These are starting budgets to validate, not benchmark findings.
No GPU passthrough is needed for Python verification; the qualified model keeps its
existing Windows/GPU setup. Windows feature enablement needs administrator rights
and a restart. An explicitly started/stopped VM avoids consuming RAM when unused.

## Observed host

[Read-only inventory](../logs/m11-executor-options-host-20261026.json): Windows 11 Pro,
build 26200; Ryzen 9 7900X, 12 physical cores/24 logical processors; approximately
63.1 GiB RAM, with about 38.2 GiB available at observation. D: has approximately
1.12 TB free; C: has approximately 50.6 GB free. Keep VM/image data on D:.

Firmware virtualization is enabled and a hypervisor is already present. Full
Hyper-V and its PowerShell management feature are reported disabled; Windows
Sandbox is enabled. WSL reports it is not installed. No Docker/Podman/VirtualBox/
VMware/QEMU command or checked installed binary was found. This is an inventory,
not proof that no custom installation exists elsewhere.

WMI reported SLAT support as false while the hypervisor is present; do not treat
this observation as a completed Hyper-V hardware preflight. Validate the actual
Hyper-V prerequisites before enabling features or creating a guest.

## Options compared

| Option | Strengths | Tradeoff for LocalForge | Assessment |
| --- | --- | --- | --- |
| Dedicated Ubuntu Hyper-V VM + Docker Engine | Explicit VM boundary; dedicated storage and management; repeatable containers; no Desktop subscription dependency | More initial provisioning and VM maintenance; needs a new Linux verifier adapter | Recommended for this project's controlled execution |
| Docker Desktop, Linux containers | Simplest familiar GUI/CLI setup; managed Linux runtime; common ecosystem | Host integration and daemon access need deliberate restriction; Hyper-V mode uses a privileged host service | Good convenience-first alternative |
| Podman with a Hyper-V machine | Managed Linux VM; rootless connection by default; Docker-style CLI/API | Windows-specific provider/admin setup and data placement still need qualification | Good alternative if managed VM convenience is preferred |
| Hand-managed Ubuntu VM without containers | Full VM isolation, checkpoint/reset capability | Reusing a guest risks state contamination; resetting a whole VM for every check adds lifecycle work | Useful as an outer boundary; add containers for job cleanup |
| Dedicated Windows VM | Preserves Windows-specific test behavior | Must deliberately configure and maintain its app-trust policy; adds Windows guest provisioning | Reserve for a future Windows-specific test profile |

Docker documents its [WSL 2 integration and stronger-isolation alternatives](https://docs.docker.com/desktop/features/wsl/).
Its current [Windows installer documentation](https://docs.docker.com/desktop/setup/install/windows-install/)
distinguishes per-user WSL installation from all-user Hyper-V installation and the
latter's privileged system service. This is not a claim that Desktop is inherently
unsafe: the VM/host integration model is simply more than this dedicated executor
needs. No Desktop CVE is being used as an unpatched-current-version comparison.

[Podman's Windows documentation](https://github.com/podman-container-tools/podman/blob/main/docs/tutorials/podman-for-windows.md)
describes WSL/Hyper-V providers and rootless default operation. Its
[installation prerequisites](https://podman-desktop.io/docs/installation/windows-install)
require administrator privileges to enable Hyper-V and create that machine.

## Execution arrangement

1. Windows runs the conductor, existing worktrees/state, CLI/MCP and local inference.
2. A dedicated Linux VM runs the trusted executor manager and container engine.
3. Only a frozen Git-free source snapshot and a fixed check request enter each job.
4. The job runs in a fresh Linux container. The trusted manager captures exit status
   and bounded output outside the untrusted workload's writable storage.
5. The host validates IDs/nonces, source/image/policy bindings and output hashes.
6. The complete container process tree and job storage are removed. VM reset from a
   known-good baseline is a recovery action, not a substitute for per-job cleanup.

The VM will not receive a shared Windows home, project worktree, `.git`, state DB,
model directory or credentials. Copy snapshots through the controlled management
transport rather than mounting C: or D: into the guest. Authenticate and pin the
management endpoint on an isolated host/guest channel; do not expose an unauthenticated
Docker TCP API. A constrained SSH command/stdio protocol is one feasible transport;
its credentials and VM management must be unavailable to test containers.

Use rootless Docker with systemd/cgroup-v2 resource control if it passes preflight.
[Docker's rootless documentation](https://docs.docker.com/engine/security/rootless/)
explains the unprivileged daemon and container model, and its
[resource-control guidance](https://docs.docker.com/engine/security/rootless/tips/)
documents prerequisites and limitations. Do not silently run without required limits.

Container policy: non-root workload, no network/host networking/published ports,
no privileged mode, no engine socket, no extra devices, dropped capabilities,
no-new-privileges, default seccomp, read-only runtime and guest-local writable work/
temp space. Enforce memory, CPU, process count, wall time and output bounds. CPU
units must be mapped explicitly from the current Windows percentage policy, not
silently treated as equivalent. [Docker run reference](https://docs.docker.com/engine/containers/run/)
documents the relevant controls. These controls need live adversarial testing.

## Actual migration scope

This is more than changing a launch command. The existing C# runner uses Windows
process tokens, Job Objects and Windows paths. Existing offline images contain
Windows PE/PYD files. They cannot serve as Linux execution images.

Preserve the logical fixed `python`/`ruff` check descriptors, conductor workflow,
source/preimage checks, request/result binding, output limits and owner fencing.
Add or adapt:

- A versioned backend setting and executor identity with platform/VM/image pins.
- Linux image recipes for the approved Python/test/lint/FastAPI dependencies,
  immutable image digests and offline preloaded runtime operation.
- Backend-specific staging and a Linux VM/container adapter, replacing the Windows
  runner dependency on that path. The same result validation must remain meaningful.
- VM/container ownership records and narrowly scoped cancellation/restart recovery.
  No global container prune or stopping arbitrary user VMs.
- Runtime/preflight and benchmark operational qualification for the new backend.
  Update Windows-specific assumptions in recovery and operational evidence validation.
- Tests for portable path handling, line endings, permission/executable bits, imports,
  case sensitivity and native Python wheels. Linux success does not prove Windows-only
  behavior; that needs a separately supported profile if required later.

Relevant existing components include `sandbox/protocol.py`, `sandbox/staging.py`,
`verification/engine.py`, `conductor/runtime.py`, `conductor/recovery.py`,
`conductor/recovery_records.py`, `benchmarks/preflight.py` and `benchmarks/operations.py`.
Retain original Windows artifacts; do not relabel them as Linux qualification.

## Proposed implementation order

1. Prepare the architecture amendment and reproducible provisioning scripts.
2. Enable the required Hyper-V feature after hardware preflight; restart at an
   agreed time. Provision a dedicated Ubuntu VM and store its data on D:.
3. Install a pinned engine and build/preload Linux dependency images. This initial
   trusted provisioning needs downloads; ordinary generated-code jobs remain offline.
4. Implement and test the backend, trusted management transport and recovery records.
5. Prove a fixed smoke check, host isolation, offline operation, process/resource
   limits, bounded output, tamper rejection, cancellation and restart recovery.
6. Build/inspect a fresh package and collect source-bound regression/operational evidence.
7. Run one complete expense-project trial. Investigate its actual quality failures
   before expanding the matrix; the VM migration alone does not fix model repair quality.

Expected user involvement is Windows administrator consent and an agreed restart
window during initial provisioning. Daily VM/container lifecycle should be automated
by LocalForge. No signing-service enrollment, purchase or identity documents are
part of this Linux execution design.

## Architecture deviation record

ARCHITECTURE DEVIATION PROPOSED

- Existing decision: run generated-code checks in fresh Windows Sandbox guests using
  the fixed hash-pinned Windows runner and offline Windows runtime images.
- Problem discovered: fresh guests enforce Application Control against the unsigned
  runner and runtime assets. The user requested exploration of a VM/container alternative.
- Evidence: v24 native blocker evidence and runtime-signature audit; current host
  inventory; the official platform documentation linked in this proposal.
- Proposed change: dedicated Ubuntu Hyper-V VM with fresh constrained Docker Engine
  containers, replacing the verification backend while keeping Windows orchestration
  and inference. Preserve the original isolation, binding, limit and recovery intent.
- Files/components affected: execution configuration/identity, staging/protocol,
  new Linux backend/manager, runtime wiring, recovery, native preflight and benchmark
  qualification, Linux image builders, tests and operational/security documentation.
- Migration/rework cost: one-time Windows feature/restart and guest provisioning,
  Windows-specific runner/backend replacement, new Linux images and complete new
  backend qualification. No defensible time estimate before the implementation spike.
- Can implementation continue without this change? Model-only investigation can;
  current native representative testing remains blocked. The Linux backend is not yet
  installed, implemented or qualified by this proposal.
