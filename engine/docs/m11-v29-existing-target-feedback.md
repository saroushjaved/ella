# V29 existing-target feedback

Resumed on 2026-10-28 Asia/Karachi. The workspace already contained an
unfinished change in `errors.py`, `tools/patches.py`, `tools/executor.py` and
`tests/m11/test_existing_target_feedback.py`. Its implementation hash is
`ba5e3824d445a86548b39f33241f329ffbaa97b7a7020f3ec7f65495251e60bb`,
different from the qualified V28 checkpoint. V28 evidence remains unchanged.

The retained V28 storage audit `worker-86da255d6d0b4d36a4a1232c540bdaac.json`
shows repeated create operations for `src/expense/storage.py` after that file
already existed. The replacement text was `pip install sqlalchemy`; it was
never executed. The broker returned only its generic patch-policy rejection.
This is distinct from granting dependency installation or shell access.

The existing change introduces a typed existing-target rejection and constant,
sanitized feedback instructing the worker to read the file and use an update
with its exact preimage hash. It retains whole-patch prevalidation, scope and
source checks, atomicity, and the existing retry limits. It supplies no task
implementation or new dependency. The V28 finish step is unchanged.

Amounts already received explicit unchanged-patch feedback and repeated the
same replacement anyway. Storage repair also repeated equivalent reads. Those
observations do not establish a missing feedback mechanism, and this change
does not claim to solve them or demonstrate representative acceptance.

Focused validation passed 42 tests in 2.26 seconds (exit 0), covering the new
feedback, no-op rejection, worker finish and tool execution. Evidence:
`logs/m11-v29-focused-approved-20261028.xml`. The first sandboxed invocation
could not access pytest's temporary directory; its failed setup evidence is
retained separately at `logs/m11-v29-focused-20261028.xml`.

Full regression passed 1,083 tests with one known symlink privilege skip in
524.71 seconds (exit 0). It ran with:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=logs/m11-v29-full-20261028.xml *> logs/m11-v29-full-20261028.log
```

All commands run from `D:\003-Work\007-Agentic_Handler`. Offline uv wheel build
and isolated package inspection passed. Artifact hashes and suite metadata are
in `logs/m11-v29-host-validation-20261028.json`. Wheel SHA256:
`6fb3013a1a8797f45242cac0c9180dfe326952cbdaec35c6bec8b1c2aa62ef17`.

The initial VM update failed during pinned SSH transfer (SSH exit255), before
installation. Administrator inventory on resume found the identity-bound VM
switched off. `scripts/resume_linux_vm_v29.ps1` started that existing VM after
checking its GUID and name, without changing network or VM configuration.
Evidence: `logs/m11-v29-vm-resume-20261028.json`. The first immediate connection
was still too early during boot; a pinned SSH readiness probe then passed.
Installation succeeded in `logs/m11-v29-linux-update-ready-20261028.log`.

Fresh execution probes passed in `build/linux-vm/q29-1`, including isolation,
resource limits, output bounds, tamper rejection, cancellation and recovery.
`logs/m11-v29-execution-seal-20261028.json` binds 1,083 passes, one known skip
and all 108 packaged modules matching source to the installed wheel and VM.
Operational qualification and any separate local diagnostic are recorded in
the current checkpoint once complete. M11 remains in progress.
