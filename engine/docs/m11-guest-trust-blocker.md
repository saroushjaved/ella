# M11 guest executable trust prerequisite

The 2026-10-23 v19 live trial could load its local model, but Windows Application
Control prevented the qualified guest runner from starting. This blocks native
benchmark verification independently of the Python repair changes.

## Observed evidence

| Item | Observation |
| --- | --- |
| Runner | `build/guest-runner/LocalForge.GuestRunner.exe` |
| Qualified raw SHA-256 | `534a8997a9d2b6668e6f397613108d190f29d54613ed03ea343d7d87c25cfcc4` |
| Signature and download metadata | `NotSigned`; no `Zone.Identifier` stream |
| Host policy registry value | `VerifiedAndReputablePolicyState=0` |
| Fresh disposable guest registry value | `VerifiedAndReputablePolicyState=1`; guest build `10.0.26100.0` |
| Signing identity | No code-signing certificate with a private key in the current user's personal certificate store |
| Live result | 0 integrated, 4 blocked, 1 pending; project paused; 9 attempts, 5 guest invocations, no verified result |
| Guest launch diagnostic | `An Application Control policy has blocked this file` |

Microsoft documents value 0 as off and 1 as enforcement. This guest reports a
different setting from its host. The guest's CiTool enumeration returned
`OperationResult=-2147009597`; its empty policy array must be treated as unavailable
enumeration, not evidence that no policy is active.
[Microsoft mode reference](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/test-your-app-with-smart-app-control).

The standard benchmark CLI reported guest exit code 1 without stderr. A separate
trusted fixed-fixture probe caught the executable launch refusal before the
runner process started. Its exit code 91 belongs to the diagnostic wrapper, not
to a runner check. At most 240 bytes of error data were retrieved as numeric CLI
exit data; no writable host mapping was opened after failure. A second policy
inspection used a fresh guest with zero host mappings. Both guests stopped.

## Retained records

- [Live result](../logs/m11-v19-live-final-evidence-20261023.json)
- [Live log](../logs/m11-v19-live-20261023.log)
- [Runner trust metadata](../logs/m11-v19-runner-trust-20261023.json)
- [Sealed trust and teardown evidence](../logs/m11-v19-guest-trust-evidence-20261023.json)
- [Fixed-fixture diagnostic log](../logs/m11-v19-guest-diagnostic-20261023.log)
- [Read-only guest policy report](../build/m11-v19-guest-policy-20261023/guest-policy.json)
- [Read-only guest ownership](../build/m11-v19-guest-policy-20261023/diagnostic-ownership.json)

## Requirement before another live benchmark

The user confirmed this is a personal PC and that no signing certificate is
available. Signing is therefore not an available immediate remedy.

An approved signing or guest trust configuration must permit the fixed runner
and its runtime tools. Microsoft describes valid signing as the supported way
for developers to make their binaries trusted by Smart App Control; it does not
provide individual app exceptions. A candidate signature changes executable
bytes, so it needs a new asset hash and full native qualification before use.
[Microsoft Smart App Control FAQ](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions).

No host or guest security policy, signature, runtime pin, or isolation setting was
changed during diagnosis. Removing download metadata cannot help this runner
because it has no such stream. A guest configuration change is a separate trust
decision; no untested registry or policy change is included in the implementation.

The documented `.wsb` configuration options contain no Smart App Control switch.
The host setting is already off, so a host toggle is not an established remedy
for this guest-specific condition. A supported guest-only trust configuration
has not been established. The next native run remains blocked rather than
repeating model trials against the same failed launch prerequisite.
[Microsoft Sandbox configuration reference](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file).

After resolving executable trust, first qualify the fixed guest checks,
isolation, limits and tamper rejection, then run a fresh source-pinned M11 trial.
Retain the v19 result as unsuccessful infrastructure evidence. It does not measure
the quality effect of the repair changes, and it cannot satisfy the release gate.
