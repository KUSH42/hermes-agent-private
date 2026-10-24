# EAF-1-T1 interim report

**Date:** 2026-10-18 (batches started 2026-10-18T14:01:30Z)
**Owner:** [EAF-1-T1](../../2026-10-17-esc-abort-live-follow-spec.md#implementation-order)
**State:** interim. The 80×24 Esc batch is complete. The no-Esc control is incomplete: 7 of 20 runs at 80×24, 0 of 20 at 160×48.

## Result

The caller of the flip is `TranscriptWindowController._scroll_navigation`. In the one flip run, it
replayed a `forward` direction that `scroll_changed` queued about 23 s before Esc, during the 14 s
wheel rejoin. When that replay ran, the pane was `pinned` at the live edge. `load_page` then wrote
`anchored` (`window.py:1601`). No writer restored `pinned` in that run.

Two facts are not yet measured:

1. Why the queued direction waited 23 s. The likely cause is that the first `load_page` call did not
   return until Esc ended the stream. The probe recorded only entry into `load_page` in this batch.
   The exit record (`load_page_done`) was added at 2026-10-18T14:33:27Z, so only runs that started
   after that time have it.
2. Whether a flip happens without Esc. 6 valid control runs at 80×24 show no flip. The bound in the
   spec needs 20 valid runs at that size.

## Tested code and environment

- Revision: `e47bc43c877` plus 55 changed working-tree entries (`environment.json`). `window.py`
  equals `b87d5f20f8f`, which another session committed at 14:13Z. The file was last written at
  14:00:59Z, before the batches started. No file under `hermes_cli/` or `cli.py` changed after
  14:01:30Z.
- Line numbers below are at `b87d5f20f8f`.
- Linux, tmux with `TERM=tmux-256color`, xterm on Xvfb, Python 3.11.13, Textual 8.2.8. Size 80×24,
  `hermes` skin, normal motion, effect `none`, `--seconds 60`.

Commands (from the repository root; `V=~/.hermes/ste-t8-verification`;
`H=specs/stream-effects-verification/live_terminal/live_terminal_matrix.py`; `C` holds the
shared arguments):

```bash
C="--skin hermes --motion normal --effect none --pairs 10 --seconds 60"
venv/bin/python $H --out $V/eaf1t1-esc --size 80x24 $C
venv/bin/python $H --out $V/eaf1t1-noesc-80 --size 80x24 $C --no-esc
venv/bin/python $H --out $V/eaf1t1-noesc-160 --size 160x48 $C --no-esc
```

## Probe and harness changes

- **Hook failure cause.** The first `_queue_scroll` hook read `module.HistoryWindow`. The window
  module defines no such name; the class is `TranscriptWindowController`. The `AttributeError` ended
  the `_install_late` thread, so every hook still waiting was lost, `CharacterPacer` included. The
  120 s limit was not the cause.
- **Probe** (`probe/sitecustomize.py`):
  - It hooks `_queue_scroll` and `load_page` once the class exists. The window module has no time
    limit.
  - It records the direction, `_follows_reader()`, the panel view (`scroll_y`, state, token,
    `at_live_edge`, `authored_scroll`) and the stack for each call. Runs after 14:33:27Z also
    record `load_page_done`.
  - A hook that fails is recorded in `hooks` and no longer stops the thread.
- **Harness** (`live_terminal_matrix.py`):
  - `--no-esc` samples the state at 38 s and sends no Esc.
  - Each run records `esc_t` (the sample time in no-Esc runs), `prompt_t`, the start time `t0` of
    each rejoin, and the server's request events.
  - `follow_window` lists each `pinned` → `anchored` record from `esc_t` to the idle dump.
  - `abort_kept_live_follow` fails on any such record; no-Esc runs check `no_esc_kept_live_follow`.
- **Verification of the check.** A seeded `pinned` → `anchored` record makes the check fail. The
  real Esc batch confirms it: pair 7 fails `abort_kept_live_follow` because of its flip record.

## Esc batch, 80×24 (`eaf1t1-esc`)

All 20 runs installed every hook. No run had an error.

| Measure | Result |
|---|---|
| Runs with a `pinned` → `anchored` record after Esc | 1 of 20 (`pair7/effect`) |
| Step 1 rate on the earlier tree, for comparison | 7 of 32 |
| Failed `abort_kept_live_follow` | 1 (the flip run) |
| Failed `flush_turn_completed`, `copy_matches_source` | 1 each (the flip run; the pane stayed `anchored`) |

The rate fell from 22% to 5%. The tree differs from Step 1, so the cause of the change is unknown.

### Event sequence in `pair7/effect`

Times are seconds relative to `esc_t`.

| t (s) | Record | Pane state | Detail |
|---|---|---|---|
| −24.10 | state change | `pinned` → `anchored` | Harness wheel-up at 14 s (expected) |
| −22.82 | `queue` from `_refill_near_edge` (`:1868`) | `anchored` | `forward`; `_scroll_navigation` starts and calls `load_page` at once |
| −22.67, −22.66 | `queue` from `scroll_changed` (`:1842`) | `anchored` | Wheel-down with the token set, `at_live_edge` false. This sets `_scroll_direction`; no new task starts, because the first one is still running |
| about −22.6 | (rejoin) | → `pinned` | The harness rejoin succeeds |
| −22.6 to 0 | none | `pinned` | No `queue`, no `load_page`, no user `scroll_y` change |
| +0.17 | server `client disconnected` | `pinned` | Esc ended the stream |
| +0.897 | `load_page("forward")` from `_scroll_navigation` (`:1908`) | `pinned` | `scroll_y` 507 of 507, token not set, `follows_reader` true, `at_live_edge` true; no `queue` record of its own |
| +0.897 | state change, writer `load_page` (`:1601`) | `pinned` → `anchored` | |
| +0.93 to +1.1 | `scroll_y` decreases, no user token | `anchored` | The viewport moves up from 507 to 298 |
| +1.52 | harness `rejoin()` | `anchored` | The wheel fails after 5.07 s, then the Space resume fails after 15.09 s (finding 7) |
| to the idle dump | none | `anchored` | Nothing restored `pinned` |

Inference: the `load_page` at +0.897 s is the loop in `_scroll_navigation` taking the direction
queued at −22.66 s. Only `_queue_scroll` writes `_scroll_direction`, and no `queue` record exists
after −22.66 s. The exit time of the −22.82 s `load_page` call is not recorded.

This fits facts 1 to 3 in the spec's Step 2 text. The pane queued the load while `anchored`, during
user wheel movement. The rejoin then restored `pinned`. The queued load ran after that, when
no user movement was in progress.

## No-Esc control (`eaf1t1-noesc-80`, `eaf1t1-noesc-160`)

| Measure | 80×24 so far | 160×48 |
|---|---|---|
| Finished runs | 7 | 0 |
| Valid runs: `agent_running` and `pinned` at 38 s | 6 | — |
| Runs with a flip record | 0 | — |
| Errors | `pair4` failed twice and counts as no run. Attempt 1: Hermes crashed (probe-caused `LRUCache` `KeyError`), so the 21 s `tmux resize-window` found no session. Attempt 2: a stale `probe-state.json` in the reused directory. Cause and repair: [batch B spec, EAFB-1](../../2026-10-18-eaf1-verification-batch-b-spec.md#eafb-1--probe-crash-and-stale-retry-directory) | — |

`pair2/effect` was `anchored` at 38 s, because its 14 s rejoin failed. A pane that is not `pinned`
cannot show the flip, so this report does not count that run.

**Correction to the decision rule.** The TUI does not interrupt on the 40 s Enter. The pane shows
`Queued — Ctrl+Enter or Ctrl+S to send now`, and the server logs no request 3. All 6 finished runs
fail `second_turn_started`. The `busy_input_mode: interrupt` setting is read by `cli.py`; the TUI
path did not apply it here. As a result, the whole no-Esc window from 38 s to the idle dump has no
interrupt, and the `flips_before_prompt` limit in Open decisions item 5 is not needed.

Prediction to check: if the wait behind the first `load_page` lasts until the stream ends, the
control does not flip, because its stream runs until after the idle dump.

**Precondition rate.** The flip needs a `forward` `load_page` call in progress during the 14 s
rejoin. That call occurs in 1 of 20 Esc runs (`pair7/effect`, the flip run) and in 0 of 8 finished
control runs. The other runs record no `load_page` at all. One control run (`noesc-80/pair1/control`)
queued a `('sequence', 31)` jump from `_refill_near_edge` at −19.04 s; it recorded no `load_page`
and ended `pinned`. Consequence: a control run without the precondition cannot flip whether Esc
matters or not. At a rate near 1 in 20, 20 valid control runs give about one run that tests the
question. A clean control result therefore does not show that Esc is needed. Counts come from
`idle_b.samples.scroll` in each run; script `~/.hermes/ste-t8-verification/eaf1_load_page.py OUT_DIR`.

## Open items

1. Finish the no-Esc control: 20 valid runs at each size.
2. Confirm the wait behind `load_page` from `load_page_done` records in a flip run. The Esc batch
   has no such records. A new Esc batch is needed for this.
3. Decide again on Open decisions item 5, because the rule rests on the Enter being an interrupt.
   Recommended: count every flip from 38 s to the idle dump.
4. The spec text says the Enter defines a second turn in the control. In the TUI, the second turn
   does not start in the window. T2 must state what ends the AC1 window in a control run.
5. Decide how T2 gets enough runs with the precondition (a `forward` `load_page` in progress during
   the rejoin). Options: count only runs that have it, or make the harness produce it on purpose.
   The rare natural rate makes both batches weak evidence for the Esc question.

## Evidence locations

- Run directories: `~/.hermes/ste-t8-verification/eaf1t1-esc`, `eaf1t1-noesc-80`,
  `eaf1t1-noesc-160`. Each run has `result.json` and `probe-samples.json.gz`. These are not copied
  into the repo.
- Analysis script: `~/.hermes/ste-t8-verification/eaf1_analyze.py OUT_DIR [--stacks]`.
