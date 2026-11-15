# M43 fresh expense outcome

The fresh cohort stopped after expense CLI failed acceptance on 2026-11-01.
Four tasks integrated on their first attempts. CLI used all three attempts;
the project used95 local calls, seven attempts and2095.21s, with eighteen
verification failures, one integration rejection, complete measurements and
zero cloud calls. No later project or comparison started. Finalizer status is
not_qualified; comparison status is stopped. Model promotion remains withheld.

CLI attempt1 repeated the same baseline-file read three times. Attempt2 repaired
the contract, then regressed behavior while removing lint findings. Attempt3
eventually restored working command behavior, but also restored source already
known to fail lint. Its last task.cli check passed and the next worker response
declared completion, claiming all checks passed. The response schema offered
completion even though the current source had a known failed finish receipt.
Final integration correctly ran all checks: syntax, pytest and every task check
passed; Ruff failed on unused parser variables. The candidate was rejected.

The finish logic disabled forced finish when a finish check failed, but left
the ordinary completion branch available. This is a demonstrated worker
admission gap; final verification still enforced safety. It warrants a fresh
controller repair rather than another unchanged-source trial or a quota reset.

Evidence:

- logs/m11-v43-failed-clean-result-20261101.json.
- logs/m11-v43-failed-clean-state-20261101.sqlite3 (consistent SQLite backup).
- logs/m11-v43-failed-clean-diagnosis-20261101.json, SHA256
  9e4eff34f692ab233040f878609549fc21cfdd1828aef2ca093463731f67306c.
- The original trial remains at build/m43candidate1/expense_cli/w1-s1-r1-a0/r001.
- Actual stdout uses the sealed start template's historical v42 prefix:
  logs/m11-v42-local-20261101T164010031Z.log. Candidate identity binds M43 source.
- logs/m11-v43-final-audit-20261101.json confirms health and empty containers.

Worker34500, finalizer20744, comparison30344 and the model exited. The VM remains
running. All sealed M43 source, package, tests, note and helper artifacts remain
unchanged. M44 independently repairs finish admission and must qualify its own
source before any new model project.
