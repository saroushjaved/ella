# Preregistered synthetic caller-repair evaluation

Status: specification only, 2026-11-15. No evaluation or inference has run.
M11 remains in_progress; release acceptance is false. The accounting fix
identifies stop branches; improved repair quality is unmeasured.

## Hypothesis and design

The pinned candidate can repair a writable caller against a small, supplied
read-only dependency contract within ordinary runtime context. Use one new
synthetic Python CLI project, four independent tasks with no task dependencies,
equal priority and deterministic task order A, B, C, D. Each module below is a
separate task and the only writable path for that task. Supply dependency source,
caller source, contract and protected check descriptors through normal source
context admission. No extra hints, prompt overrides or recorder-added messages.
No canonical benchmark fixture or generated application is changed.

The future fixture must use precisely these starting modules and dependency
implementations (UTF-8, LF, final LF), with empty package __init__.py files.
Every dependency and validation file is protected. No filesystem or network
input is needed. Contracts restrict inputs as stated; unspecified invalid types
are outside scoring. Avoid adding unrelated work or planner-dependent task splits.

## A: temperature API selection

Write scope: `src/repair_lab/temperature.py`. Contract: `fahrenheit(celsius)`
accepts finite int/float degrees Celsius and returns float degrees Fahrenheit.
Dependency `src/repair_deps/thermal.py`:

```python
def convert(value, *, source, target):
    if (source, target) != ('C', 'F'):
        raise ValueError('unsupported units')
    return float(value) * 9.0 / 5.0 + 32.0
```

Starting caller:

```python
from repair_deps import thermal

def fahrenheit(celsius):
    return thermal.to_fahrenheit(celsius)
```

Protected `validation/test_temperature.py`, command `task.temperature`: assert
float results approximately equal expected values for (-40,-40), (0,32),
(100,212), (12.5,54.5), (-10,14), using absolute tolerance 1e-10. The unavailable
method must be replaced using the available dependency API. Check type is float.

## B: media suffix API selection

Write scope: `src/repair_lab/media.py`. Contract: `media_type(filename)` returns
the registered type for the final suffix, ignoring ASCII case; unknown or absent
suffix returns `application/octet-stream`. Dependency `src/repair_deps/media.py`:

```python
def lookup_suffix(suffix):
    return {'.png': 'image/png', '.txt': 'text/plain',
            '.wav': 'audio/wav'}.get(suffix)
```

Starting caller:

```python
from repair_deps import media

def media_type(filename):
    return media.guess_type(filename)
```

Protected `validation/test_media.py`, command `task.media`: exact equality for
`photo.PNG`, `readme.txt`, `voice.WaV`, `archive.part.PNG`, `unknown.bin`,
`README`, `name.` and empty string; the last four produce the default type.
Filenames contain no directory separators. Use available lookup API in caller.

## C: interval adaptation

Write scope: `src/repair_lab/coverage.py`. Contract: `covered_length(intervals)`
returns total union length of integer half-open intervals. Inputs are lists of
two-element tuples with start <= end; duplicates, overlaps, touching intervals,
zero-length intervals and arbitrary order are legal. Input must remain unchanged.
Dependency `src/repair_deps/intervals.py`:

```python
def ordered(intervals):
    return sorted(intervals, key=lambda pair: (pair[0], pair[1]))

def length(interval):
    return interval[1] - interval[0]
```

Starting caller:

```python
from repair_deps import intervals as api

def covered_length(intervals):
    return sum(api.length(item) for item in api.ordered(intervals))
```

Protected `validation/test_coverage.py`, command `task.coverage`: [] -> 0;
[(2,2)] -> 0; [(0,2),(4,7)] -> 5; [(0,4),(2,6)] -> 6;
[(0,5),(1,3),(0,5)] -> 5; [(3,5),(1,3)] -> 4;
[(-5,-1),(-3,2),(8,8)] -> 7. Assert original list equals a copy after each call.
Require caller-local union adaptation using supplied ordering/length primitives.

## D: batched digest adaptation

Write scope: `src/repair_lab/digest.py`. Contract: `digest_chunks(chunks)` accepts
a list of bytes objects and returns lowercase SHA-256 hexadecimal digest of their
ordered concatenation, including empty chunks and empty list. Input unchanged.
Dependency `src/repair_deps/digest.py`:

```python
import hashlib

def begin():
    return hashlib.sha256()

def feed(state, chunk):
    state.update(chunk)

def finish(state):
    return state.hexdigest()
```

Starting caller:

```python
from repair_deps import digest as api

def digest_chunks(chunks):
    state = api.begin()
    for chunk in chunks:
        api.feed(state, chunk)
        return api.finish(state)
    return ''
```

Protected `validation/test_digest.py`, command `task.digest`: [], [b''],
[b'abc'], [b'a',b'b',b'c'], [b'',b'ab',b'',b'c'],
[bytes(range(256)), b'\x00\xff'] and [b'x'] * 100. Compare with trusted
`hashlib.sha256(b''.join(chunks)).hexdigest()` and assert input unchanged.
Require correct orchestration of begin/feed/finish in the caller.

## Scoring and execution contract

Run ordinary conductor prepare/run_one, worker, local reviewer, broker, protected
checks, frozen verification and integration. A task passes only if trusted task
checks and final integrated checks pass, dependencies/protected checks retain
their preregistered hashes, and the task is durably INTEGRATED. Include a protected
AST check that callers import the named dependency and invoke its supplied API;
do not accept hardcoded answers or replacement dependency implementations.
For C require ordered and length calls; for D require begin, feed and finish.
AST checks supplement behavioral checks and do not alone establish correctness.
All four task checks run on the final integrated tree. Report 0–4 successes and
each task outcome, including pending/blocked/cancelled tasks as nonpasses.
A changed source hash or reviewer repair verdict is never sufficient.

Preflight must deterministically show all four starting callers fail their own
protected checks and independent reference solutions pass them, with unchanged
dependency/check hashes. Execute generated code and protected checks only through
the qualified Linux executor, including fixture qualification. Host-side scripted
tests may validate orchestration/recording with fake execution only.

Pin candidate model/profile/file hashes, worker-v16/reviewer-v3, action schemas,
sampling settings, settings/security policy and dependency image to the current
qualified configuration. Keep three attempts per task, 32 turns per worker,
512 total project local calls, 7,200 seconds from recorded absolute deadline,
one worker/inference/sandbox slot, local reviewer, zero supervisor/cloud calls,
8192/5888/2048/256 context/input/output/safety tokens. Each task has at most
3 * 32 worker completions plus one diagnostic reviewer completion: 97 calls;
four tasks have a 388-call worker/reviewer upper envelope, below 512 (389 if one
ordinary planning completion is needed). Count all roles with the existing
CompletionBudget/DeadlineBudget adapter. The reviewer completion is reserved
and charged by that same adapter before dispatch, not exempted from the cap.
Preserve the existing reviewer context reservation of 160 tokens and worker
reservation of 512 tokens within input admission; these are context headroom,
not additional completion quotas. Retries/truncations consume ordinary
call and turn budgets. No deadline reset, quota extension or extra evaluation
attempts. Account for every reserved completion, returned usage, cancellation
and unknown outcome; discrepancies invalidate run interpretation.

## Trace and qualification/run checklist

1. A separate assignment must authorize qualification and later inference.
   Materialize the fixture in a fresh short root; seal exact contracts, source,
   dependencies, protected checks/descriptors, task IDs/order, settings and this
   specification with SHA-256 before inference. Reject any existing output root.
2. Obtain a fresh implementation snapshot, inspect its built wheel, complete
   native and operational qualification and an idle readiness audit for the new
   source. Historical qualification attests only its original source. Confirm
   pinned executor identity, no containers/owned processes and disabled supervisor.
3. Qualify a future recorder with scripted providers and fake execution: compare
   recorder on/off requests, schemas, outputs, decisions, accounting and source
   lineage byte-for-byte. Test truncation, exception, cancellation and exclusive
   path rejection. Recorder failure must abort with preserved evidence rather
   than silently omit exchanges or change requests. No new recorder is run here.
4. Record exact bounded provider requests after context compaction (including
   schema and ordered messages), raw responses/finish reasons/usage, tool requests
   and receipts, trusted check descriptors/results/artifact bytes, snapshot hashes,
   checkpoints and their lineage, failure feedback, review input/output/admission,
   task transitions and integration outcomes. Capture all exchanges, not only
   retained audit tails. Use fresh private UTC-stamped exclusive files, a hash
   index and command/cwd/start/end/duration/exit metadata. Protect logs with normal
   owner-only handling; no cloud trace sink. Preserve normal decisions unchanged.
5. Run exactly one four-task evaluation under the predeclared limits. Seal all
   outcomes, reservations and usage, final source/check/dependency hashes, report
   and SQLite backup. Verify integrity using resolved mode=ro&immutable=1 URI.
   Perform scoped cleanup and idle audit even on failure. Preserve pending tasks.

## Interpretation fixed before inference

Four integrated cases establish feasibility on these cases and support one
separately assigned fresh URL diagnostic. They neither estimate reliability nor
isolate model versus orchestration causality. Failure on A/B motivates basic
caller selection/action-generation investigation. Success on A/B with failure on
C/D motivates a focused repair-reasoning experiment. Exact actionable review
followed by ineffective edits directs attention to the worker; symptom-only
review directs attention to reviewer output quality. Retain all outcomes; no
added hints, rerun of failed cases or extended limits within this evaluation.
Any later variant requires a fresh hypothesis, specification and result.
