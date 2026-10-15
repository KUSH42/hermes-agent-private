# SEP-1 pacing evidence

Owner: [SEP-1](../2026-10-16-stream-effects-pacing-spec.md#sep-1--count-all-characters-due-at-a-deadline).
Plan task: STE-T3.

## Environment

- Recorded: 2026-10-15T23:54:53Z
- Base revision: `bd3df504454`; worktree changes `hermes_cli/tui/character_pacer.py`
  and `tests/tui/test_character_pacer.py` only.
- Python 3.11.13, Textual 8.2.8, Linux. Hermetic wrapper `scripts/run_tests.sh`
  (4 xdist workers, `TZ=UTC`, credentials unset).
- Real `AnimationClock` (`FRAME_POLICY.hz = 30`) and `CharacterPacer` share
  one injected monotonic clock. No terminal is involved.

## Fake-clock schedules

| Schedule | Frames | Durations | Rates |
| --- | ---: | --- | --- |
| Regular | 60 | 1/30 s each, 2 s total | 30, 60, 120 cps |
| Irregular | 60 | 20, 40, 40 ms repeated, 2 s total | 30, 60, 120 cps |
| Stall | 5 regular, then 1 | 1.0 s gap, then 1/30 s frames | 60 cps |
| Idle restart | drain, 300 empty frames | 10 s idle, then 1/30 s | 60 cps |

The due-deadline model is `1 + floor(elapsed * cps)`, starting at the feed.
The catch-up horizon at 60 cps is `max(2/30, 2/60) = 1/15` s, so the stall
batch is `1 + floor(60/15) = 5` units.

## Results

| Command | Before fix (`bd3df504454`) | After fix |
| --- | --- | --- |
| `scripts/run_tests.sh tests/tui/test_character_pacer.py tests/tui/test_timer_pacer_lifecycle.py tests/tui/test_frame_scheduler.py -q` | 55 passed, 1 failed: `test_pacer_cadence_steady_under_burst` (602 of 1,000 chars) | 66 passed |
| `scripts/run_tests.sh tests/tui/test_character_pacer.py -q` with the pre-fix pacer and new tests | 8 of 12 cases fail (rate and jitter at 60/120 cps, idle, flush/stop, stall, ANSI) | 12 passed |
| Each new test alone, by node ID | not applicable | all pass |
| Caller tests: `test_failure_counter_reset.py`, `test_overlay_anim_fixes.py`, `test_animation.py`, `test_worker_exception_discipline.py`, `test_animation_carousel_motion_v2.py`, `-k "pacer or Pacer"` | 11 passed, 3 failed | 11 passed, the same 3 failed |
| `scripts/run_tests.sh tests/tui/test_invariants.py -q` | not run | 247 passed |
| `ruff check --select=F841,F821,F811` on both changed files | not run | clean |

The three caller failures exist before and after the fix. They expect
`_tick` to clear the buffer and log an error after three reveal failures.
SEP-1 does not own that behavior; they remain open.

## Limits

These are fake-clock results. Terminal smoothness and CPU cost belong to
SEA-3 and remain unverified. All three production callers (`LiveLineWidget`,
`WriteFileBlock`, `ExecuteCodeBlock`) use only `feed`, `feed_atomic`,
`flush`, and `stop`; no caller changed.
