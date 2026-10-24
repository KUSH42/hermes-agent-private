# Output Pane — EAF-1 Verification Batch B Spec

**Status:** APPROVED
**Implementation:** complete <!-- EAFB-1 to EAFB-3 harness and probe changes are in 18acc35e297; EAFB-T3 is closed as superseded by EAF-1-T4 (Decisions item 4) -->
**Acceptance:** partial <!-- EAFB-1 and EAFB-3-AC2 passed; EAFB-3-AC1 has its fields from EAF-1-T4 but no decision-table row (EAF-1 Decisions item 5) -->
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `cdf9b4d1647` plus uncommitted changes under `hermes_cli/`, `cli.py`, `live_terminal_matrix.py` and `probe/sitecustomize.py`; the Hermes tree record (Shared commands) identifies the tested Hermes tree
**Concept owners:** none. This spec changes only the STE-T8 verification harness and its probe, not TUI behavior. The pane rules under test belong to the [EAF-1 spec](2026-10-17-esc-abort-live-follow-spec.md) and the SL-1 table that it cites.
**Addresses:** EAF-1-T1 open items 1, 2, 4 and 5 in the [T1 interim report](stream-effects-verification/eaf1-evidence/t1-report.md#open-items), and EAF-1 Decisions item 5
**Test file:** none (harness code; verification is a real tmux run)
**Estimated tests:** 0

---

## Summary

The EAF-1-T1 batches cannot answer whether Esc causes the `pinned` → `anchored` flip. Three facts
block that answer. The flip precondition, a `forward` `load_page` in progress during the 14 s
rejoin, occurs in about 1 of 20 runs. The control has no natural turn end in the run window. And
the probe can crash Hermes. This spec repairs the probe and harness, measures the wait behind
`load_page`, and runs an A/B batch in which the harness creates the precondition in every run.

## Scope and owners

- In scope: `specs/stream-effects-verification/live_terminal/live_terminal_matrix.py`,
  `specs/stream-effects-verification/live_terminal/probe/sitecustomize.py`, the new
  `specs/stream-effects-verification/live_terminal/eafb_classify.py`, the batch commands, and the
  batch report.
- Out of scope: any change under `hermes_cli/` or `cli.py`. The mechanism and the fix stay with
  EAF-1-T2 and EAF-1-T3. All EAFB batches must run on one Hermes tree. The report records the output of `T`
  (Shared commands) before and after each harness command in this spec. If two records differ,
  every criterion measured by a batch between them fails.
- EAF-1-T1 open item 1 (20 valid no-Esc runs at each size, EAF-1-T1(b)) closes through the two
  EAFB-3 no-Esc batches that EAF-1-T4 runs: their counted runs meet T1(b), with `agent_running` true at 38 s and a
  second turn. The natural batches `eaf1t1-noesc-80` and `eaf1t1-noesc-160` report only the
  natural precondition rate.
- This spec is a child of EAF-1-T1. EAF-1-T1 is complete only when EAF-1-T4 reports (Decisions item 4). The EAF-1 spec
  owns the AC1 window, the flip definition and the Decisions item 5 record. This spec cites them and
  does not restate them.

## Shared commands

Every command runs from the repository root. `$C` holds `--pairs 10`; a later `--pairs` wins,
because `argparse` keeps the last value.

```bash
V=~/.hermes/ste-t8-verification
H=specs/stream-effects-verification/live_terminal/live_terminal_matrix.py
K=specs/stream-effects-verification/live_terminal/eafb_classify.py
C="--skin hermes --motion normal --effect none --pairs 10 --seconds 60"
F="--force-forward --turn2-seconds 34"
T() { git ls-files -co --exclude-standard -- . ':!specs' ':!tests' ':!docs' ':!.handoff' \
      ':(exclude,glob)*.md' |
      sort | xargs -d '\n' sha256sum | sha256sum; }
```

`T` is the Hermes tree record. It hashes the content of every tracked and untracked file outside
`specs/`, `tests/`, `docs/`, `.handoff/` and top-level Markdown files: 2,752 files on 2026-10-18.
Markdown below the top level stays in, because Hermes reads files such as
`hermes_cli/skins/hermes/DESIGN.md` at runtime. That set holds
`cli.py`, `hermes_cli/` and the modules that `cli.py` imports, such as `run_agent.py`, `agent/`
and `tools/`. A commit or a staged change does not change `T`; a content change does.

## Run classification

`venv/bin/python $K OUT` reads each `runs/*/pair*/*/result.json` under `OUT` and prints one line
per run with the fields below. It owns these rules; EAFB-2 and EAFB-3 cite them. Probe records come
from `idle_b.samples.scroll` in the run's `probe-samples.json.gz`, the source of `follow_window`.
All times use `CLOCK_MONOTONIC`: the probe's `_mono()`, the harness `time.monotonic()` and the
server log share it on Linux. Times are printed relative to `esc_t`.

- **Error:** the `result.json` has an `error` key. The classifier prints `error: <text>` and the
  crash field, reads no sample file, and excludes the run from every count.
- **Crash:** a `pane-*.txt` capture that contains `LRUCache size=`. The classifier also scans
  `runs/*/pair*/failed/*/`, because a retry moves a crashed first attempt there, and lists those
  runs separately. They are in no count.
- **Direct dumps:** `result["probe_direct_dumps"]`.
- **Rejoin end:** `t0 + wheel_s + (space_resume_s or 0)` from `result["scroll"]`.
- **Precondition:** a `forward` `load_page` record that starts before the rejoin end, and no
  `load_page_done` for it before the rejoin end. A `load_page_done` pairs with the earliest open
  `load_page`, as in `~/.hermes/ste-t8-verification/eaf1_load_page.py`.
- **Forced load:** the `load_page` record with `forced: true` (EAFB-3 Fix step 1).
- **Replay queued:** the last `queue` record after the forced load's entry and before its
  `load_page_done` has direction `forward`. If the forced load has no `load_page_done`, the
  interval ends at `follow_window.end`.
- **Load times:** for each load with the precondition and for the forced load, the entry time and
  the `load_page_done` time, or `open at idle_b` when no `load_page_done` exists. `open at idle_b`
  is a measured value: the load did not return before the idle dump.
- **Disconnect:** the time of the first `client disconnected` line in `result["server_events"]`
  after `stream request 2`, and whether each `load_page_done` above falls within 1 s after it.
- **Valid at 38 s:** `agent_running` true and `scroll_state` `pinned`, from the first element of
  each pair in `result["abort"]` in an Esc run, or from `result["no_esc_sample"]` in a no-Esc run.
- **Esc ended request 2** (Esc runs only): the disconnect line comes before any `segments complete`
  or `limit reached` line that follows `stream request 2`.
- **Second turn:** `second_turn_started` in `result["assertions"]`.
- **Second turn ended:** a `segments complete` line after `stream request 3` in
  `result["server_events"]`, with a timestamp before `follow_window.end`. The server log
  timestamp is `CLOCK_MONOTONIC`. In this spec, "the end of the second turn" means that line.
  `flush_turn_completed` is printed but excludes no run, because a flip can make it fail (T1 report, `pair7/effect`).
- **Flips:** `len(follow_window.flips)`. `follow_window` is the harness measure of the EAF-1 AC1
  window. It ends at the idle dump, so it covers the whole AC1 window only when the second turn
  ended before that dump. For each flip, the restoring writer is the stack of the
  first `anchored` → `pinned` state record after it.

---

## EAFB-1 — Probe crash and stale retry directory

### Problem

The `pair4` run in `eaf1t1-noesc-80` failed twice.

1. Attempt 1: Hermes ended at about 17 s with an unhandled `KeyError` from Textual's
   `LRUCache.set`. The pane capture shows `<LRUCache size=17 maxsize=16 ...>` and a key
   `(Size(width=79, height=119), Size(width=80, height=24), ...)`. That cache is
   `Widget._box_model_cache` (`textual/widget.py:470`, written at `:1878`). The tmux session ended
   with Hermes, so the 21 s `tmux resize-window` returned 1. `tmux()` (`live_terminal_matrix.py:71`)
   dropped stderr, so the error named only the resize. `diag1/.../pair2/control/pane-24s.txt`
   shows the same crash (`size=17 maxsize=16`).
2. Attempt 2: the retry reused `pair4/control`. `state()` (`live_terminal_matrix.py:294`) waits for
   a `seq` above the value in the old `probe-state.json`. The new Hermes process counts from 1.
   It wrote `seq` 1 at server clock 9529.10, within the 3 s limit, and the harness rejected it.
   `server.log` holds both attempts, because the server appends to it.

Cause of attempt 1 (inference, not reproduced): `_dump` (`sitecustomize.py:60`) is a signal
handler. Textual runs on the main thread (`cli.py:17846`), so the handler runs between two
bytecodes of the Textual loop. `_dump` reads `panel.region`. When the compositor map is invalid,
`Widget.region` → `Compositor.find_widget` → `full_map` runs a full arrange. That arrange
re-entered an arrange in progress and broke the cache's linked list. The `state()` polls in the
14 s rejoin are the densest signal period, and both crashes fall between 14 s and 29 s.

### Fix

- Harness (done in the working tree): `run_one` moves an existing run directory to
  `pairN/failed/<name>-<k>` before it starts, outside the `runs/*/pair*/*/result.json` glob.
  `tmux()` raises `RuntimeError` with the tmux exit code and stderr.
- Harness (not applied yet): the default `timeout` of `state()` becomes 10 s, the value that
  `rejoin()` already uses in its Space phase. Reason: after the probe change, a dump waits for the
  next event-loop iteration, and the harness comment at `live_terminal_matrix.py:364-365` states
  that the return to the live edge can block the UI thread for seconds. With the 3 s default, such
  a block raises `probe state dump did not arrive within 3 s` and costs the run.
- Probe: `_dump` becomes a scheduler. It calls `loop.call_soon_threadsafe(_write_dump, signum)` on
  `app._loop`, the same path as `_resume_follow` (`sitecustomize.py:288`). If no app loop exists,
  it calls `_write_dump(signum)` at once, because no panel exists to read. `_write_dump` holds the
  current body of `_dump`, including the `seq` increment, and adds `via_loop` to the payload: true
  when the loop callback called it, false otherwise.
- Harness (not applied yet): `run_one` sets `result["probe_direct_dumps"] = 0` when it builds
  `result`. `state()` and `full_dump()` add 1 to `result["probe_direct_dumps"]`
  for each dump with `via_loop` false. The prompt is visible before the first dump, so the app loop
  exists and the expected count is 0.
- Apply the probe change only when no batch is running. Each Hermes launch loads the probe, so a
  change during a batch mixes two probe versions in one batch.

### Acceptance criteria

- **EAFB-1-AC1.** Precondition: the probe and harness changes are applied. Action:
  `venv/bin/python $H --out $V/eafb1-noesc --size 80x24 $C --no-esc`. Result:
  `probe_direct_dumps` is 0 in every `result.json`, no run has a crash (Run classification), and
  `$V/eafb1-noesc/errors.jsonl` is absent or empty. A crash makes the run raise, so the run goes
  to `errors.jsonl`. Failure: any of these, including an
  `errors.jsonl` entry `probe state dump did not arrive`. The `via_loop` check shows that the fix
  is active in every dump; the crash count alone cannot, because the crash shows in 2 of 119 runs
  under `$V` on 2026-10-18. This criterion passes or fails on this 20-run batch alone. EAFB-T4
  reports any crash in the EAFB-2 and EAFB-3 batches, and the classification excludes those runs.
  Verification: `venv/bin/python $K $V/eafb1-noesc` and `test ! -s $V/eafb1-noesc/errors.jsonl`; real tmux, 80×24, xterm on Xvfb.
- **EAFB-1-AC2.** Precondition: `$V/eafb1-retry` does not exist. Setup: create
  `$V/eafb1-retry/runs/80x24_hermes_normal_none/pair1/control/probe-state.json` with content
  `{"seq": 5}`. Action: `venv/bin/python $H --out $V/eafb1-retry --size 80x24 $C --pairs 1 --no-esc`.
  Result: the seeded directory is under `pair1/failed/`, and `pair1/control/result.json` exists.
  Failure: an `errors.jsonl` entry `probe state dump did not arrive`.
  Verification: `ls` of `pair1/failed/` and `pair1/control/`.

---

## EAFB-2 — Measure the wait behind `load_page`

### Problem

In the flip run, the queued `forward` direction ran 23 s after it was queued. The Esc batch has no
`load_page_done` record, so the report cannot show whether the first `load_page` call returned
only when the stream ended (T1 report, open item 2).

### Fix

Rerun the Esc batch after EAFB-1, with no further harness change:

```bash
venv/bin/python $H --out $V/eafb2-esc --size 80x24 $C
```

### Acceptance criteria

- **EAFB-2-AC1.** Precondition: EAFB-T1 complete and the output of `T` recorded. Action: the command above,
  then `venv/bin/python $K $V/eafb2-esc`. Result: for each run with the precondition (Run
  classification), the report gives the load times and the disconnect fields. Failure: the
  classifier finds a `load_page_done` with no open `load_page` in a run with the precondition. If
  no run has the precondition, the result is `deferred`, and the EAFB-3 Esc batches give the same
  fields for the forced load. Verification: the batch report; real tmux, 80×24.

---

## EAFB-3 — A/B batch with the precondition forced

### Problem

At a natural precondition rate near 1 in 20, a clean control does not show that Esc is needed.
In a no-Esc run, request 2 streams for 120 s, so no turn ends in the window. The 40 s Enter only
queues, and `second_turn_started` fails in every control run (T1 report).

### Fix

1. Probe: read the signal number from `STE_FORCE_SIGNAL`. On that signal, schedule one callback
   on `app._loop` with `call_soon_threadsafe`. If `app._loop` is `None`, append
   `{"t": _mono(), "kind": "force", "skipped": "no loop"}` to `_samples["scroll"]` and stop. The callback
   reads `panel.history_window`, as `_dump` does (`sitecustomize.py:80`). If it is `None`, append
   the same record with `skipped: "no window"` and stop. Otherwise append
   `{"t": _mono(), "kind": "force", "view": _panel_view(panel), "started_task": ...}`, where
   `started_task` is true when `window._navigation_task` is `None` or done before the call. Then
   arm a one-shot flag and call `window._queue_scroll("forward")`. The flag expires 1 s after the
   `force` record, so a later `forward` load from another caller is never marked as forced. The probe's `load_page` hook (`sitecustomize.py:184`) checks
   the flag on entry of a `forward` call. If the flag is armed, the hook clears it, adds
   `forced: true` to that `load_page` record, and schedules
   `loop.call_soon(window._queue_scroll, "forward")`. That second call runs while the first
   `load_page` waits. It sets `_scroll_direction`, and the running `_scroll_navigation`
   (`window.py:1901-1908`) replays it when `load_page` returns. Two calls in one callback do not
   work: the task starts only after the callback returns, so `_scroll_navigation` takes the
   direction once. This copies the `pair7/effect` sequence: a queue from `_refill_near_edge`
   (`window.py:1868` at `b87d5f20f8f`), then a queue from `scroll_changed` (`window.py:1842`)
   0.15 s later (T1 report, flip run table).
2. Harness: add `FORCE_SIGNAL = signal.SIGRTMIN + 2` next to `RESUME_SIGNAL`
   (`live_terminal_matrix.py:40`) and pass it as `STE_FORCE_SIGNAL` next to `STE_RESUME_SIGNAL`
   (`:265`). Flag `--force-forward`: in `scroll()`, send `FORCE_SIGNAL` after the `after_up` read
   and before `rejoin()`, only when `after_up` is `anchored`. Record `force_t` in
   `result["scroll"]`: the send time, or `null` when no signal is sent.
3. Harness flag `--turn2-seconds S`: set request 2 in the server plan to `S` seconds. With
   `S = 34`, request 2 starts about 11.4 s after the first Enter (`server.log` in
   `eaf1t1-noesc-80/.../pair4/control`) and ends at about 45 s. The agent then still runs at the
   38 s sample, the 40 s Enter queues, and the queued prompt starts request 3 when request 2 ends.
   The control then has a second turn, and the AC1 window ends at its end, as in an Esc run.
   Correct the comment at `live_terminal_matrix.py:441`: the 40 s Enter queues the prompt, it does
   not interrupt the turn (T1 report, open item 4).
4. Smoke: run `venv/bin/python $H --out $V/eafb3-smoke --size 80x24 $C $F --pairs 1`. Stop and
   ask the user before the batches when neither run has a forced load with the precondition. The
   report names the cause for each run: no signal (`force_t` is `null`), a `skipped` force record,
   no `forced: true` record, or a forced load without the precondition.
5. Run four batches of 10 pairs (20 runs each), two at each size:

```bash
venv/bin/python $H --out $V/eafb3-esc --size 80x24 $C $F
venv/bin/python $H --out $V/eafb3-noesc --size 80x24 $C $F --no-esc
venv/bin/python $H --out $V/eafb3-esc-160 --size 160x48 $C $F
venv/bin/python $H --out $V/eafb3-noesc-160 --size 160x48 $C $F --no-esc
```

### Decision table

A run counts when all of these hold (Run classification): the probe recorded a `force` sample
without `skipped`; the forced load has the precondition; a replay was queued; the run is valid at
38 s; its second turn started and ended; it has no crash; and, in an Esc run, Esc ended request 2. The table
uses the first 20 counted runs of each batch, in pair order with `control` before `effect`. Counts
are per size. Flips follow the Run classification "Flips" rule. Each size gets one row.
If the two sizes reach different rows, or one size has no result, EAFB-3 has no result; the
report gives both sizes and asks the user.

| Esc runs that flip | No-Esc runs that flip | Result for EAF-1-T2 |
|---|---|---|
| at least 15 of 20 | 0 of 20 | Esc is needed: the stream end by Esc releases the queued load. |
| at least 15 of 20 | at least 15 of 20 | Any turn end releases it. No EAF-1 rewrite follows, because Step 2 does not depend on Esc (EAF-1 Decisions item 5). |
| fewer than 15 of 20 | any | The forced sequence does not reproduce the flip; EAF-1-T2 returns to the natural batches. |
| at least 15 of 20 | 1 to 14 of 20 | No result; report the stacks and ask the user. |

### Acceptance criteria

- **EAFB-3-AC1.** Precondition: EAFB-T1 complete, the smoke passed, and the output of `T`
  recorded. Action:
  the four commands. Result: the report fills one decision-table row per
  size, with run counts, excluded runs and their reasons, the restoring writer for each flip, and
  the load times and disconnect fields of the forced load in each counted Esc run.
  If a batch has fewer than 20 counted runs, rerun its command with `--pairs 15` after `$C $F`,
  on the same `--out`; the ledger skips finished pairs (`live_terminal_matrix.py:662-671`).
  Failure: fewer than 20 counted runs after 15 pairs (30 runs); the report then gives the
  exclusion reasons and asks the user. Verification: `venv/bin/python $K` on each batch and the
  batch report; real tmux, 80×24 and 160×48, xterm on Xvfb.
- **EAFB-3-AC2.** Precondition: the four EAFB-3 batches. Action: `venv/bin/python $K` on each
  batch. Result: in each batch, the second turn starts and ends in at least 90% of the runs
  without an error, counted before any other exclusion. The AC1 window then ends at a defined
  second turn in both arms. Failure: less than 90% in a batch; that size then has no result, and
  the report asks the user whether to change `--turn2-seconds`. Verification: the "Second turn"
  and "Second turn ended" columns of the classifier.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAFB-T1 | EAFB-1-AC1, EAFB-1-AC2 | The running `eaf1t1-noesc-160` batch has ended | Harness half, probe half, and `eafb_classify.py`. | complete | The AC2 seeded run, then the AC1 batch. | `18acc35e297`; both criteria pass (evidence table). |
| EAFB-T2 | EAFB-2-AC1 | EAFB-T1 | No code change; one batch. | complete | `venv/bin/python $K $V/eafb2-esc`. | Batch ran; no run has the precondition, so the result is `deferred` to the EAFB-3 Esc batches. |
| EAFB-T3 | EAFB-3-AC1, EAFB-3-AC2 | EAFB-T1 | `FORCE_SIGNAL`, the `load_page` hook change, `--force-forward`, `--turn2-seconds`. | complete | The EAFB-3 smoke (Fix step 4), then the four batches. | Code in `18acc35e297`. The smoke failed: Hermes exits about 0.2 s after the force signal in some runs (EAFB-3-AC1 row). Closed as superseded by EAF-1-T4 (Decisions item 4); the four batches did not run, and EAFB-3-AC1 and EAFB-3-AC2 are not met. |
| EAFB-T4 | EAF-1-T1 | EAFB-T2, EAFB-T3 | Write the batch report and update the EAF-1-T1 row. | complete | Every criterion above has a result in the evidence table. | The [EAF-1-T4 report](stream-effects-verification/eaf1-evidence/t4-report.md) is the batch report; the EAF-1-T1 row is complete (2026-10-19). |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAFB-1-AC1 | pass | `18acc35e297` harness; `T` = `62b88c2d…65cf` before and after | Real tmux, xterm on Xvfb, 80×24 | `venv/bin/python $H --out $V/eafb1-noesc --size 80x24 $C --no-esc`, then `$K`; 2026-10-18T16:31:45Z to 16:59:39Z | `$V/eafb1-noesc.classify.txt`: 20 runs, 0 errors, 0 crashes, `direct_dumps_total` 0; no `errors.jsonl`. | A first batch on `T` = `fa63c8b1…4d18` also passed; it is archived in `$V/eafb-tree-fa63c8b1/` and not counted. |
| EAFB-1-AC2 | pass | Same as EAFB-1-AC1 | Same | Seeded `eafb1-retry` run; 2026-10-18T16:28:57Z to 16:31:44Z | `pair1/failed/control-1/probe-state.json` holds `{"seq": 5}`; `pair1/control/result.json` exists; no `errors.jsonl`. | None. |
| EAFB-2-AC1 | deferred | Same as EAFB-1-AC1 | Same | `eafb2-esc` batch, then `$K`; 2026-10-18T16:59:42Z to 17:25:06Z | `$V/eafb2-esc.classify.txt`: 20 runs, 0 errors, `natural_precondition` 0, `unpaired_done` 0, second turn 20/20. The archived batch on `fa63c8b1` had 1 precondition run (`pair5/effect`): load done +1.09 s, disconnect +0.44 s; not counted, because `T` changed during that batch. | EAF-1-T4 measured the same fields for the forced load on the fixed tree: at 80×24, 12 of 20 counted Esc runs have the load done within 1 s after the disconnect; at 160×48, 0 of 20 ([EAF-1-T4 report](stream-effects-verification/eaf1-evidence/t4-report.md)). |
| EAFB-3-AC1 | unverified | Smoke on `T` = `62b88c2d…65cf` | Same | Smoke `eafb3-smoke`, 2026-10-18T17:25:09Z; 3 diagnostic runs (8 pairs) with a stack watchdog in a temporary probe copy | Smoke: both control attempts failed with `probe state dump did not arrive within 10 s`; the effect run did not start. Cause: Hermes exits cleanly about 0.2 s after the force signal (`tui.log`: `Stopping active agent because the CLI is shutting down`; no traceback; the main loop is idle in `select`). The diagnostic runs failed 7 of 27 attempts the same way. The four batches did not run. | Not met: EAFB-T3 is closed (Decisions item 4). EAF-1 Step 3 names the cause: a cancel during a Textual remove. EAF-1-T4 ran the four batches on the fixed tree: counts, exclusion reasons and forced-load fields are in the [EAF-1-T4 report](stream-effects-verification/eaf1-evidence/t4-report.md); no run flips, so no restoring writer exists. The decision table is not evaluated on the fixed tree (EAF-1 Decisions item 5). |
| EAFB-3-AC2 | pass | EAF-1-T4 batches: detached worktree at `39830ab1002`; `T` = `250d5ece…b7aa` throughout | Real tmux, xterm on Xvfb, 80×24 and 160×48 | `venv/bin/python $K` on `$V/eaf1t4-*`; 2026-10-19 | Second turn started and ended in 30 of 30 runs in each batch ([EAF-1-T4 report](stream-effects-verification/eaf1-evidence/t4-report.md)). | None. |

## Rollout and recovery

Not applicable. The change affects only verification files; no deployment or durable data
changes. Run directories stay under `~/.hermes/ste-t8-verification` and are not copied into the repo.

## Change control

The template rules apply. This spec changes only verification files, so a change to a required
behavior here returns only this spec to `DRAFT`, not the EAF-1 spec.

## Decisions

1. Decided 2026-10-18 by the user: the forced sequence in EAFB-3 is the EAF-1-T1 answer to the Esc
   question. The sequence is synthetic: it calls `_queue_scroll` directly, not through a wheel
   event. It tests the replay mechanism. It does not explain why a natural wheel-up queues a load
   in only 1 of 20 runs; that question stays with EAF-1-T2.
2. Decided 2026-10-18 by the user: EAF-1 Decisions item 5 is closed. Both arms use the EAF-1
   AC1 window, to the end of the second turn. `--turn2-seconds` gives the control that second turn.
3. Decided 2026-10-18 by the user: the Hermes exit after the force signal is a Hermes finding,
   owned by EAF-1-T2 (EAF-1 Decisions item 6). This spec does not change `hermes_cli/` and
   does not count the exit as a batch error. EAFB-T3 stays blocked until the fix lands. Then
   EAFB-1, EAFB-2 and the four EAFB-3 batches run again on one frozen tree. The EAFB-1 and EAFB-2
   results on `62b88c2d…65cf` stay recorded but are superseded by that rerun.
4. Decided 2026-10-18 by the user (EAF-1 Decisions item 8): EAFB-T3 is closed as
   superseded by EAF-1-T4. EAF-1-T3 lands Step 2 and Step 3 together, so no tree with Step 3
   only exists for the Esc-versus-control answer. This replaces the rerun in item 3.

## Open decisions

None.
