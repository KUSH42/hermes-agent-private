# CMD-T2 evidence: phase scenes and production handoffs

**Date:** 2026-10-24
**Revision:** working tree on `97f70f9249f` (`dev`)
**Environment:** Linux 6.8.0-147-generic, Python 3.11.13, Textual 8.2.8.
`systemd-run --user` with `CPUQuota=100%`, `MemoryMax=4G`, `MemorySwapMax=0`,
`Nice=19`, `IOSchedulingClass=idle`, and `HERMES_TEST_WORKERS=0`.

## Results

| Check | Command | Result |
| --- | --- | --- |
| Baseline | Spec command plus `-rs --junitxml`, at `97f70f9249f` before the change; `baseline.xml` | 154 passed, 0 skipped |
| Single tests | `scripts/run_tests.sh tests/tui/test_demo_chrome_motion.py::<name> -q`, once per new test | 3 passed |
| Mutations | One host rule broken per run, matching single test, file restored with `cmp` | 5 of 5 failed as expected (see below) |
| Targeted set, run 2 | Spec command plus `-rs --junitxml`; `run2.xml` | 1 failed, 156 passed: a race in the new glitch test (see below) |
| Glitch test after fix | Single test, 1 verification run and 2 repeat runs | 3 passed |
| Targeted set, run 3 | Same command, approved by the user; `final.xml` | 157 passed, 0 skipped (154 existing, 3 new) |
| Lint | `ruff check --select=F841,F821,F811,F401` on both changed files | No findings |

Run 2 failure: `assert calls == ["glitch_idle", "glitch"] and nameplate._state
== demo._NPState.GLITCH` saw `ACTIVE_IDLE`. The call list matched, so
`glitch()` ran. The glitch lasts a few frames; under the full-run load it
ended before the assertion read the state. The spy now records the state on
return from the production method.

Mutations (each must fail): no turn-end overlay/placeholder restore; no STREAM
retirement when leaving Streaming; no automatic Idle; glitch action ignores
the scene; retired panes leave their presentation open.

## CMD-2-AC1 observations

Recorded with `observe_scenes.py`; output in `observe_scenes.txt`. The demo
copies no glyph: every value below is production widget output.

| Scene | Host state | Title rule | Spinner overlay | Status bar | Clock work |
| --- | --- | --- | --- | --- | --- |
| Idle (start) | `IDLE`, not running, no run | not sampled; nameplate state `IDLE` | not sampled | not sampled | nameplate only |
| Reasoning | `REASONING`, running | `▶ ● thinking` | `⠧` (production frame) | `● thinking`, pulse handle | pulse + 4 status cadences |
| Tool | `TOOL_EXEC`, running, label `demo_tool` | `▶ ● thinking` | `⠼ demo_tool` | `● tools` | pulse + 4 status cadences |
| Streaming | `STREAMING`, running, streaming, new run | sampled after automatic Idle: `● ● thinking` | hidden by `tick_spinner` | pulse stopped, streaming shimmer started (test) | STREAM projection, shimmer |
| Error | `ERROR`, not running, run retired | `--error` class on nameplate | hidden | `⚠ Demo error: synthetic failure` | none |
| Idle | `IDLE`, error cleared | `● Hermes Agent` | hidden | model and context | nameplate only |

Hook calls in the test: `on_error_set` once with the synthetic error text,
then `on_error_clear` once. Outside Streaming and its finish Idle, `r`, `b`,
`a`, `s`, and `g` admit no arrival and keep the generation. Effect, parameter,
preset, mode, arrival, typewriter, and policy controls are disabled; reduced
motion, loop, and colors stay enabled. A direct Reasoning to Idle turn end
hides the overlay and restores the placeholder, as
`HermesApp.watch_agent_running` does.

Glitch: `n` calls `glitch_idle()` in Idle and `glitch()` in Reasoning; both
return in state `GLITCH`. Tool shows the action disabled. With
`nameplate_glitch: false` in the preview profile, the action stays disabled
in Idle.

## CMD-2-AC2 observations

From `observe_scenes.txt` (`decrypt`, typewriter 5 clusters/s, manual clock):

| Step | Generation | Observation |
| --- | --- | --- |
| Select Streaming | 1 | Run starts; after 1 s: 17 pending, `buf` `'r'` |
| Select Tool | 1 | Run retired; no new run |
| Select Streaming | 2 | One new run; old `_pacer._on_reveal("old")` leaves `buf` `''` |
| Reveal finished | 2 | Automatic Idle after 3.7 s; pane `settling`; not running |
| Finite finish | 2 | Pane `complete`; `buf` `'replacement source'` |
| Loop hold ends | 3 | SDE restart; scene returns to Streaming |
| Continuous (`shimmer`) | 4 | Automatic Idle keeps `previewing`; generation stays 4; sampled spans differ between t+10 s and t+10.5 s |

## Deviations and findings

- **Production screen added to the host.** `HermesApp` uses `_HermesScreen`
  (`frame_screen.py`). Its layout refresh calls `app._sync_frame_status()` and
  `AnimationClock.visibility_changed()`. The CHROME host used Textual's
  default `Screen`. A decoration subscription created before layout (the
  nameplate's) then stays `eligible=False` until another owner calls
  `visibility_changed()`. In CMD-T1 the startup STREAM run's projection
  launches made that call. With no run in the start Idle scene, the nameplate
  morph stopped at frame 0. CHROME mode now returns `_HermesScreen` from
  `get_default_screen` and binds `HermesApp._sync_frame_status`. The CMD-1
  dependency map does not list this owner; the map needs an update.
- **CHROME starts in Idle.** The spec names no start scene. Idle matches the
  scene table: no arrival run. STREAM panes stay empty until the user selects
  Streaming. This changes CMD-T1's startup measurement ("Idle, STREAM
  receiving: 2 subscriptions"); that row of the CMD-T1 evidence is stale.
- **Title keeps `● thinking` after a fast turn end.** `transition_to_idle`
  defers the morph until 5.0 s after `transition_to_active`
  (`nameplate.py:143`, `:344-350`). In Error, `_on_error_set` stops the
  nameplate timer during that hold, so the title shows `● thinking` until the
  error clears. `mark_error()`, the only entry to the nameplate error flash,
  has no production caller. Production observation; no demo change.
- **Glitch readiness reads private nameplate state.** `_glitch_ready` reads
  `_glitch_enabled` and `_state` to show the action disabled; it assigns no
  widget state. The nameplate has no public readiness query.
- **No turn hooks fire.** The host fires only the error hooks that the spec
  names. No `on_turn_*` consumer is constructed in the preview.
