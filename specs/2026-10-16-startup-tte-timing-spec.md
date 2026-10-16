# Startup Banner — TTE Timing and Completion Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `de77d08cbdf`
**Concept owners:** `docs/motion-concept.md` v0.4: BANNER row of "Layer owners", M-3, D-10, FM-M-3
**Addresses:** Hermes `vhstape` startup effect stops before completion; cached startup playback runs about 4 times too fast
**Test file:** `tests/tui/test_startup_tte_timing.py`
**Estimated tests:** 14

---

## Summary

The startup banner generates TerminalTextEffects (TTE) frames at one rate and
plays them at another. TTE sleeps inside its own iterator to hold 15 frames
per second (fps), but the banner plays the frames at 60 fps. The 7-second
producer limit then allows about 105 frames. The Hermes `vhstape` effect needs
693 frames, so the banner stops it during the glitch phase. The cache then
stores the cut run. This spec makes one value own the startup frame rate,
makes a cut run visible in the log, stops caching runs that the wall-clock
limit cut, and shortens the Hermes effect so it completes inside its limits.

## Scope and owners

In scope: the startup hero and logo producers and the playback timer in the
repository-root `cli.py`, the startup frame cache version in
`hermes_cli/tui/_tte_cache.py`, one comment in `hermes_cli/tui/tte_runner.py`,
and the `x-hermes.startup_tte` block in `hermes_cli/skins/hermes/DESIGN.md`.

Out of scope:

- `TTEWidget`, `IOService.play_effects_async`, and the effect preview. These
  callers use `iter_frames` or `run_effect` with their own pacing.
  `specs/2026-10-16-stream-effects-tte-spec.md` owns their stop rules.
- The reduced-motion bypass in the startup resolver (`docs/motion-concept.md`
  D-6).
- Startup effect parameters of the 10 other bundled skins. STT-3 measures
  them and records them as known overruns; see Open decisions D-2.

Concept fit. `docs/motion-concept.md` M-3 states that off-loop producers
"pace their own frames" and sets no rule for them. D-10 records the playback
interval at `display.startup_text_effect.fps`. This spec adds a BANNER-layer
rule: the startup producers generate at the playback rate, and the startup
resolver owns that rate. The rule applies only to the BANNER layer, so this
spec needs no new concept. Recommended concept amendment, for user approval:
add one sentence to M-3 or D-10 that names
`_get_startup_text_effect_config` as the owner of the startup generation and
playback rate. This spec does not edit the concept.

### Evidence collected before drafting

These facts were checked at `de77d08cbdf` with terminaltexteffects 0.14.2 and
Textual `MAX_FPS` = 60.

| Fact | Source |
| --- | --- |
| TTE sleeps between ticks when `frame_rate > 0`. It does not drop ticks. | `terminaltexteffects/engine/base_effect.py:79-80`, `engine/terminal.py:1207-1215` |
| `iter_frames` sets `frame_rate` to 15 when `_frame_rate` is absent or 0. | `hermes_cli/tui/tte_runner.py:168-201` |
| Playback runs at `min(MAX_FPS, cfg.fps)`; the config default `fps` is 60. | `cli.py:6051`, `cli.py:6812`, `cli.py:591` |
| The Hermes skin limits the run to 7.0 s and 360 frames and sets no `fps`. | `hermes_cli/skins/hermes/DESIGN.md:41-45` |
| `vhstape` defaults `total_glitch_time` to 600 ticks. | `terminaltexteffects/effects/effect_vhstape.py:131-136` |
| The Hermes hero (15 lines) produces 693 ticks with defaults; 693 − 600 = 93 ticks follow the glitch phase. | Probe: unthrottled count, `frame_rate = 0`, markup-stripped hero |
| The last uncached run saved 95 frames; cached runs replay 93 frames. | `~/.hermes/logs/agent.log`, 2026-10-16 08:18:45 to 08:24:52 local time |
| The cache key excludes `_frame_rate`. | `hermes_cli/tui/_tte_cache.py:70` |
| 10 other bundled skins set no `fps` or `_frame_rate`; `matrix` sets both to 90. | `x-hermes.startup_tte` in each `hermes_cli/skins/*/DESIGN.md` |

Unthrottled tick counts per bundled skin, from the same probe with
`random.seed(0)`. The counts are estimates: the probe strips markup with a
regular expression instead of the startup sanitizer, and some effects use
random timing.

| Skin | Effect | Ticks | `max_frames` |
| --- | --- | --- | --- |
| ares | laseretch | 808 | 360 |
| catppuccin | bubbles | 768 | 360 |
| charizard | burn | 379 | 360 |
| hermes | vhstape | 693 | 360 |
| matrix | matrix | 5,649 | 700 |
| mono | print | 508 | 360 |
| poseidon | waves | 509 | 360 |
| sisyphus | crumble | 380 | 360 |
| slate | binarypath | 603 | 360 |
| solarized-dark | spotlights | 586 | 360 |
| tokyo-night | decrypt | 985 | 360 |

---

## STT-1 — The startup resolver owns one frame rate

### Problem

Two values set the startup timing, and they disagree. The playback timer
uses `DISPLAY_FPS = min(_tc.MAX_FPS, max(1, cfg.fps))` (`cli.py:6051`) in
`app.set_interval(1.0 / DISPLAY_FPS, _tick)` (`cli.py:6812`). The producers
call `iter_frames(..., params=cfg.params)` at `cli.py:6344` and `cli.py:6904`
(hero) and at `cli.py:6293` and `cli.py:6932` (logo). Without `_frame_rate`
in the params, `iter_frames` sets the TTE rate to 15 (`tte_runner.py:198-201`).

```python
# cli.py:6051
DISPLAY_FPS = min(_tc.MAX_FPS, max(1, cfg.fps))
# tte_runner.py:198-201
if _tc_fr <= 0:
    _tc_fr = 15
    _log.warning("tte_runner.iter_frames: frame_rate=0; flooring to 15 fps")
tc.frame_rate = _tc_fr
```

Results:

- 10 of 11 bundled skins generate at 15 fps and play at 60 fps. A cached run
  plays 4 times faster than the effect runs during generation.
- The `matrix` skin generates at 90 fps and plays at 60 fps, because
  `MAX_FPS` clamps only the playback value.
- The logo producer generates at its own rate, but playback shows logo frame
  *i* with hero frame *i* (`cli.py:6359-6361`). The logo therefore plays at
  the hero playback rate.
- The comment at `tte_runner.py:195-197` states that `_frame_rate > 0`
  "causes TTE to skip identical ticks". TTE sleeps instead; it skips nothing.

### Fix

1. In `_get_startup_text_effect_config` (`cli.py:5259`), compute the
   effective rate after the existing clamp:
   `fps = min(textual.constants.MAX_FPS, clamped_fps)`. Return this value as
   `_StartupTteConfig.fps`.
2. In the same resolver, write `params["_frame_rate"] = fps` into the
   returned params. If the incoming params hold a `_frame_rate` that is not
   equal to `fps`, log one WARNING per call:
   `"startup_tte: _frame_rate=%r ignored; startup rate is fps=%d"`.
3. In `_play_tte_in_output_panel`, replace `cli.py:6051` with
   `DISPLAY_FPS = cfg.fps`. The resolver owns the clamp.
4. At both logo call sites (`cli.py:6293`, `cli.py:6932`), pass
   `params={**logo_cfg.params, "_frame_rate": hero_fps}`. `hero_fps` is
   `cfg.fps` of the hero config in the same function. At `cli.py:6932`, if
   the hero config is `None`, use `logo_cfg.params` unchanged; the logo does
   not play without the hero.
5. Remove `_frame_rate: 90` and `_frame_rate: 60` from
   `hermes_cli/skins/matrix/DESIGN.md` (lines 47 and 76). After step 2 these
   keys have no effect, and two values for one fact must not remain.
6. Replace the comment at `tte_runner.py:195-197` with: "`frame_rate > 0`
   makes TTE sleep between ticks in `Terminal.enforce_framerate`. It paces
   producers that have no consumer clock and drops no ticks." This is a
   comment-only change; the 15 fps fallback stays for other callers.
7. Change `_TTE_CACHE_FORMAT_VER` from 2 to 3 (`_tte_cache.py:25`). The
   current entries hold runs that the 15 fps rate and the wall-clock limit
   cut. Their keys do not change after steps 1 to 5, so without the version
   change they replay the cut runs.

### Behavior table

| Resolved `fps` input | `params._frame_rate` input | Returned `fps` | Returned `params._frame_rate` | Warning |
| --- | --- | --- | --- | --- |
| absent (config default 60) | absent | 60 | 60 | none |
| 30 | absent | 30 | 30 | none |
| 240 | absent | 60 | 60 | none |
| 90 (`matrix` before step 5) | 90 | 60 | 60 | one, `_frame_rate=90 ignored` |
| 30 | 30 | 30 | 30 | none |

### Acceptance criteria

- **STT-1-AC1.** Precondition: `display.startup_text_effect.enabled` is
  true, and the active skin is `hermes`. Action: call
  `_get_startup_text_effect_config` on a `HermesCLI` stub. Result: `fps` is
  60 and `params["_frame_rate"]` is 60. Fails if the values differ.
  Verification: unit test, pytest, `tests/tui/test_startup_tte_timing.py`.
- **STT-1-AC2.** Precondition: as AC1, with `iter_frames` patched to record
  its params and `app.set_interval` patched to record its interval. Action:
  call `_play_tte_in_output_panel`. Result: every recorded hero and logo
  `_frame_rate` equals 60, and the interval equals `1 / 60`. Fails on any
  other value. Verification: unit test, same file.
- **STT-1-AC3.** Precondition: a cache file with `"v": 2`. Action:
  `load_tte_frames` for its key. Result: `None`. Verification: unit test.

### Tests (6)

- `test_stt1_resolver_rate_equals_playback_rate` — AC1. The generation and
  playback rates come from one value, so a cached run plays at the speed the
  effect was authored for.
- `test_stt1_resolver_clamps_rate_to_textual_max_fps` — `fps: 240` returns 60
  for both fields. Textual cannot display faster than `MAX_FPS`; a higher
  generation rate plays in slow motion.
- `test_stt1_resolver_overrides_conflicting_frame_rate_with_warning` — the
  `matrix`-style input from the behavior table returns 60 and logs one
  warning. A silent override hides a skin value with no effect.
- `test_stt1_playback_interval_and_producers_share_rate` — AC2 for the hero
  producer and the timer.
- `test_stt1_logo_producers_use_hero_rate` — AC2 for both logo call sites.
  Logo frame *i* plays with hero frame *i*, so a different logo rate changes
  the logo speed.
- `test_stt1_cache_rejects_pre_alignment_entries` — AC3. Old entries hold cut
  runs and must not replay.

Existing assertions that change with this issue:
`tests/tui/test_startup_tte_config.py:174` (expects `fps == 240`),
`tests/tui/test_per_skin_startup_tte.py:227`, and
`tests/tui/test_startup_prelaunch.py:372` (exact `params` equality). Update
these assertions to the new returned values in the same change.

---

## STT-2 — A cut run is logged and not cached when the wall clock cut it

### Problem

The hero producer stops at `i >= MAX_FRAMES or (time.monotonic() -
_pre_start) >= MAX_WALL_S` (`cli.py:6352`) and logs nothing. The `finally`
block (`cli.py:6440-6455`) then saves the frames to the cache. The logo
producer has the same pattern (`cli.py:6304-6319`). The wall-clock limit
counts from `_pre_start` (`cli.py:6160`), so the number of saved frames
depends on machine load: 95 frames in the last uncached run, 93 in the
cached entry. A cached cut run repeats on every later start. No log line
reports how long playback took.

### Fix

1. In `_produce`, record a stop reason in a local variable with one of these
   values: `"exhausted"`, `"max_frames"`, `"max_wall_s"`, `"skip"`,
   `"app_stopped"`, `"error"`. Set it at each exit of the loop at
   `cli.py:6345-6356`, and set `"exhausted"` when the generator ends.
2. If the reason is `"max_frames"` or `"max_wall_s"`, log one WARNING:
   `"TTE: effect=%s stopped by %s after %d frames before completion"`. Both
   reasons mean that the generator yielded one more frame, so the effect did
   not complete.
3. Add `stop_reason != "max_wall_s"` to the write-back condition at
   `cli.py:6440-6445`. A run that `max_frames` cut is deterministic and stays
   cacheable.
4. Apply steps 1 to 3 to `_produce_logo` (`cli.py:6296-6315`) with the same
   values and the log prefix `"Logo TTE:"`.
5. When playback ends in `_tick` (`cli.py:6787-6791`), log one INFO line:
   `"TTE: playback done frames=%d elapsed=%.2fs fps=%d stop=%s"`. `elapsed`
   is monotonic time from the first `set_frame` call to the last.

### Behavior table

| Stop reason | WARNING | Cache write-back |
| --- | --- | --- |
| `exhausted` | no | yes, if the existing conditions hold |
| `max_frames` | yes | yes, if the existing conditions hold |
| `max_wall_s` | yes | no |
| `skip`, `app_stopped`, `error` | no | no (existing behavior) |

### Acceptance criteria

- **STT-2-AC1.** Precondition: `iter_frames` patched to yield 400 frames
  with no delay, `max_frames` 360. Action: `_play_tte_in_output_panel`.
  Result: one WARNING with `stopped by max_frames after 360 frames`, and
  `save_tte_frames` receives 360 frames. Verification: unit test.
- **STT-2-AC2.** Precondition: a patched generator that advances a patched
  monotonic clock past `max_wall_s` at frame 50. Action: as AC1. Result: one
  WARNING with `stopped by max_wall_s`, and `save_tte_frames` is not called.
  Verification: unit test.
- **STT-2-AC3.** Precondition: as AC1 with 20 frames. Action: as AC1.
  Result: no WARNING; the INFO line reports `frames=` equal to 20 plus the
  post-fade frames and `stop=exhausted`. Verification: unit test.

### Tests (6)

- `test_stt2_max_frames_cut_warns_and_caches` — AC1. A frame-count cut is
  deterministic, so its cache entry matches every later run.
- `test_stt2_wall_clock_cut_warns_and_skips_cache` — AC2. A wall-clock cut
  depends on load and must not become the permanent cached run.
- `test_stt2_exhausted_run_caches_without_warning` — AC3, write-back part.
- `test_stt2_logo_wall_clock_cut_skips_cache` — AC2 for `_produce_logo`.
- `test_stt2_logo_max_frames_cut_warns` — AC1 for `_produce_logo`.
- `test_stt2_playback_done_logs_frames_and_elapsed` — AC3, INFO part. The
  line is the evidence source for the STT-3 live check.

---

## STT-3 — The Hermes startup effect completes inside its limits

### Problem

`hermes_cli/skins/hermes/DESIGN.md:41-45` sets `vhstape` with
`max_wall_s: 7.0` and `max_frames: 360`. With the `vhstape` default
`total_glitch_time` of 600, the Hermes hero produces 693 ticks. At 60 fps,
that is 11.6 s and 333 frames over `max_frames`. Without a check, a skin can
ship an effect that never completes. The 10 other bundled skins also exceed
their limits (see the evidence table).

### Fix

1. Add `total_glitch_time: 240` under `x-hermes.startup_tte.params` in
   `hermes_cli/skins/hermes/DESIGN.md`. Expected result: 240 + 93 = 333
   ticks. That is 5.55 s at 60 fps and 27 frames under `max_frames`.
   Playback then adds `round(60 * 0.42)` = 25 post-fade frames
   (`cli.py:6055-6060`) for about 5.97 s in total.
2. Add a test that checks each bundled skin's startup effect against its
   limits. Resolve the effect, params, limits, and rate through
   `_get_startup_text_effect_config` with the skin active. Build the hero
   text with `_sanitize_startup_hero_text` and `_pad_tte_input_uniform_width`
   (`cli.py:262`, `cli.py:276`). Patch `Terminal.enforce_framerate` to a
   no-op, call `random.seed(0)`, and count frames from `iter_frames`. Stop
   counting at `budget + 1`, where
   `budget = min(max_frames, floor(0.85 * max_wall_s * fps))`. The 0.85
   factor leaves 15% of the wall-clock limit for startup work before the
   first frame. For Hermes, `budget = min(360, 357) = 357`.
3. In the test module, define `_KNOWN_STARTUP_OVERRUN` as a frozenset of the
   10 other bundled skin names. Assert that the set of skins over budget is
   exactly this set. A fixed skin then fails the test until its name leaves
   the set, and a new overrun fails at once.

### Acceptance criteria

- **STT-3-AC1.** Precondition: the Hermes skin with the fix. Action: the
  check from Fix step 2. Result: at most 357 frames and an exhausted
  generator. Verification: unit test.
- **STT-3-AC2.** Precondition: all 11 bundled skins. Action: as AC1 for
  each. Result: the over-budget set equals `_KNOWN_STARTUP_OVERRUN`.
  Verification: unit test.
- **STT-3-AC3.** Precondition: a scratch `HERMES_HOME` with the Hermes skin,
  `display.startup_text_effect.enabled: true`, and
  `~/.cache/hermes/{tte,banner_geo,banner_data}` removed. Action: start
  `hermes` in tmux twice: the first start fills the cache, the second start
  uses it. Result: in both runs the log has no `stopped by` WARNING. The
  `playback done` line reports `elapsed` from 5.5 s to 6.5 s and
  `stop=exhausted`. Captures with `tmux capture-pane` every 0.5 s show the
  white `█` redraw frames before the settled banner. Fails on a `stopped by`
  WARNING, an `elapsed` outside the range, or a missing redraw phase.
  Verification: real terminal check in tmux. Record terminal type, size, and
  OS. Store the evidence in `specs/startup-tte-verification/SUMMARY.md`.

### Tests (2)

- `test_stt3_hermes_startup_effect_completes_within_budget` — AC1. A skin
  effect that the producer cuts never shows its final redraw.
- `test_stt3_bundled_skin_overruns_match_known_set` — AC2. The test blocks
  new overruns and forces removal of fixed skins from the known set.

---

## Implementation order

STT-1 changes the rate that STT-3's budget uses, so STT-1 lands first.
STT-2 is independent of STT-1 in code, but STT-3-AC3 reads its log line.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STT-1-T1 | STT-1-AC1 to AC3 | None | Resolver rate, playback rate, logo params, `matrix` skin keys, comment, cache version | pending | `scripts/run_tests.sh tests/tui/test_startup_tte_timing.py -k stt1`; 6 pass | Not run; implement after approval. |
| STT-2-T1 | STT-2-AC1 to AC3 | None | Stop reason, WARNING, write-back guard, INFO line in both producers and `_tick` | pending | `scripts/run_tests.sh tests/tui/test_startup_tte_timing.py -k stt2`; 6 pass | Not run; implement after approval. |
| STT-3-T1 | STT-3-AC1, AC2 | STT-1-T1 | Hermes `total_glitch_time`, budget test, known-overrun set | pending | `scripts/run_tests.sh tests/tui/test_startup_tte_timing.py -k stt3`; 2 pass | Not run; implement after approval. |
| STT-3-T2 | STT-3-AC3 | STT-1-T1, STT-2-T1, STT-3-T1 | Live tmux check, no code | pending | Procedure in STT-3-AC3; both runs within range | Not run; needs the implemented change. |
| STT-T4 | All | STT-1-T1, STT-2-T1, STT-3-T1 | Targeted regression set, no code | pending | `scripts/run_tests.sh` on `test_tte_runner.py`, `test_per_skin_startup_tte.py`, `test_startup_tte_pipeline.py`, `test_startup_tte_config.py`, `test_startup_prelaunch.py`, `test_tte_cache.py`, `test_tte_banner_race.py`, `test_logo_tte.py`, `test_invariants.py`; no failure that is new against a baseline run | Not run; record the baseline first. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STT-1-AC1 | unverified | Not run | Not recorded | STT-1-T1 | No evidence yet. | Implement STT-1. |
| STT-1-AC2 | unverified | Not run | Not recorded | STT-1-T1 | No evidence yet. | Implement STT-1. |
| STT-1-AC3 | unverified | Not run | Not recorded | STT-1-T1 | No evidence yet. | Implement STT-1. |
| STT-2-AC1 | unverified | Not run | Not recorded | STT-2-T1 | No evidence yet. | Implement STT-2. |
| STT-2-AC2 | unverified | Not run | Not recorded | STT-2-T1 | No evidence yet. | Implement STT-2. |
| STT-2-AC3 | unverified | Not run | Not recorded | STT-2-T1 | No evidence yet. | Implement STT-2. |
| STT-3-AC1 | unverified | Not run | Not recorded | STT-3-T1 | No evidence yet. | Implement STT-3. |
| STT-3-AC2 | unverified | Not run | Not recorded | STT-3-T1 | No evidence yet. | Implement STT-3. |
| STT-3-AC3 | unverified | Not run | Not recorded | STT-3-T2 | No evidence yet. | Run the tmux check after STT-3-T1. |

## Rollout and recovery

STT-1 step 7 makes every existing startup frame cache entry unreadable. The
first start after the change regenerates the frames, which costs up to
`max_wall_s` of producer time once per skin and terminal width. The old
files stay on disk until `gc_tte_cache` removes them. No user data changes.
Recovery: revert the change; version 2 files that remain on disk become
readable again. After the change lands, remove
`~/.cache/hermes/{tte,banner_geo,banner_data}` on development machines, as
the startup cache procedure requires.

## Open decisions

- **D-1. Rate value.** This spec keeps the config default of 60 fps and
  binds generation to it. At 60 fps the producer must build each frame in
  16.7 ms or less, or live playback waits for frames. The per-frame cost
  with banner splicing is not measured. Alternative: set `fps: 30` in the
  Hermes skin. The budget is then `min(360, floor(0.85 * 7.0 * 30))` = 178
  ticks; `total_glitch_time: 80` gives about 173 ticks (5.77 s), and the
  frame cost limit is 33 ms. Recommendation: keep 60 fps and
  read the STT-2 INFO line in STT-3-AC3; if `elapsed` exceeds 6.5 s on a
  cache miss, change to 30 fps.
- **D-2. Other bundled skins.** The 10 other skins exceed their limits.
  Recommendation: tune each skin in a follow-up spec, one skin per task, and
  remove its name from `_KNOWN_STARTUP_OVERRUN` in the same change.
  Alternative: add all 10 skins to STT-3 in this spec.
- **D-3. `total_glitch_time` value.** 240 keeps 27 frames of margin under
  `max_frames`. A higher value lengthens the glitch phase; 265 is the
  largest value that fits the 357-frame budget with no margin.
  Recommendation: 240.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status`
back to `DRAFT`. Name the changed issue IDs and mark their evidence
unverified. Reassess `Implementation` against the revised requirements.
Derive `Acceptance` from the [criterion results](#verification-evidence).
Editorial fixes preserve approval and valid evidence. Review and explicit
implementation authorization are required before implementing the revised
behavior.

---

## Test file layout

```python
# tests/tui/test_startup_tte_timing.py

class TestStt1StartupRate: ...      # 6 tests
class TestStt2CutRuns: ...          # 6 tests
class TestStt3EffectFitsLimits: ... # 2 tests
# Total: 14 tests
```

Drive `_play_tte_in_output_panel` with the patterns in
`tests/tui/test_startup_tte_pipeline.py`: patch
`hermes_cli.tui.tte_runner.iter_frames`, and use a fake app that records
`set_interval` and `call_from_thread`. The STT-3 tests patch
`terminaltexteffects.engine.terminal.Terminal.enforce_framerate`, so they
need no wall-clock sleep.
