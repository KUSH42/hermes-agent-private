# Startup Banner — TTE Timing and Completion Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `8ea7a46a813`
**Concept owners:** `docs/motion-concept.md` v0.5: BANNER row of "Layer owners", M-3, D-10, FM-M-3
**Addresses:** Hermes `vhstape` startup effect stops before completion; cached startup playback runs about 4 times too fast
**Test file:** `tests/tui/test_startup_tte_timing.py`
**Estimated tests:** 15

---

## Summary

The startup banner generates TerminalTextEffects (TTE) frames at one rate and
plays them at another. TTE sleeps inside its own iterator to hold 15 frames
per second (fps), but the banner plays the frames at 60 fps. The 7-second
producer limit then allows about 105 frames. The Hermes `vhstape` effect needs
about 695 frames, so the banner stops it during the glitch phase. The cache
then stores the cut run. This spec makes one function own the startup frame
rate, makes a cut run visible in the log, stops caching runs that the
wall-clock limit cut, and shortens the Hermes effect so it completes inside
its limits.

## Scope and owners

In scope: the startup hero and logo producers, the playback timer, and the
startup resolvers in the repository-root `cli.py`; the cache key in
`hermes_cli/tui/_tte_cache.py`; one comment in `hermes_cli/tui/tte_runner.py`;
the `x-hermes` blocks in `hermes_cli/skins/hermes/DESIGN.md` and
`hermes_cli/skins/matrix/DESIGN.md`; the existing test assertions listed in
STT-1; and the M-3 and D-10 factual corrections in
`docs/motion-concept.md` (STT-1-T2).

Out of scope:

- `TTEWidget`, `IOService.play_effects_async`, and the effect preview. These
  callers use `iter_frames` or `run_effect` with their own pacing.
  `specs/2026-10-16-stream-effects-tte-spec.md` owns their stop rules.
- The reduced-motion bypass in the startup resolvers (`docs/motion-concept.md`
  D-6).
- Startup effect parameters of the 7 other bundled skins that overrun (D-2).

Concept fit. `docs/motion-concept.md` v0.5 M-3 names
`_get_startup_text_effect_config` as the owner of the one BANNER frame rate:
the startup producers generate at it and the playback interval (D-10)
consumes at it. The user approved this amendment on 2026-10-16. STT-1
implements the clause. STT-1-T2 removes the clause's "until STT-1 lands"
wording after the code lands.

### Evidence collected before drafting

These facts were checked at `8ea7a46a813` with terminaltexteffects 0.14.2 and
Textual `MAX_FPS` = 60. The repository venv has 0.14.2, but `pyproject.toml:88`
and `uv.lock` pin 0.14.0, which CI installs (`.github/workflows/tests.yml:44`).
This mismatch predates the spec. The STT-3 gate binds to the locked 0.14.0.
The probe gave equal tick counts on 0.14.0 (scratch install) and 0.14.2 for
every row below; STT-3-T1 records the installed version with its evidence.

| Fact | Source |
| --- | --- |
| TTE sleeps between ticks when `frame_rate > 0`. It does not drop ticks. | `terminaltexteffects/engine/base_effect.py:79-80`, `engine/terminal.py:1207-1215` |
| `iter_frames` sets `frame_rate` to 15 when `_frame_rate` is absent or 0. `run_effect` uses 30. | `hermes_cli/tui/tte_runner.py:168-201`, `tte_runner.py:441-444` |
| `matrix` reads `time.time()` and `thunderstorm` reads `time.monotonic()`. With `frame_rate` 0, their tick counts depend on CPU speed. | `effects/effect_matrix.py:445`, `:519`; `effects/effect_thunderstorm.py:211`, `:267`, `:614` |
| Playback runs at `min(MAX_FPS, max(1, cfg.fps))`. The config default `fps` is 60. | `cli.py:6051`, `cli.py:6812`; owner `hermes_cli/config.py:1139` |
| The Hermes skin limits the hero to 7.0 s and 360 frames and sets no `fps`. Its logo uses `highlight` with the config limits 5.0 s and 300 frames. | `hermes_cli/skins/hermes/DESIGN.md:41-45`, `:73-74`; `hermes_cli/config.py:1142-1148` |
| `vhstape` defaults `total_glitch_time` to 600 ticks. The ticks after the glitch phase vary with the random state. | `effects/effect_vhstape.py:131-136`, `:477`, `:500-516` |
| The last uncached run wrote 95 frames to key `53184aa90fb317`. That entry held 93 frames before 2026-10-16T06:24:52Z. | `~/.hermes/logs/agent.log`, 2026-10-16T06:18:45Z to 2026-10-16T06:24:52Z (logged as CEST, UTC+02:00) |
| The cache key leaves out `_frame_rate` as a consumer-only param. | `hermes_cli/tui/_tte_cache.py:70` |
| `matrix` sets hero `fps: 90` and `_frame_rate: 90`, and logo `fps: 60` and `_frame_rate: 60`. The 10 other bundled skins set neither key. | `hermes_cli/skins/matrix/DESIGN.md:45`, `:47`, `:74`, `:76` |

Tick counts at 60 fps. Method (probe, not committed): for each name in
`BUNDLED_SKIN_NAMES` (`hermes_cli/skin_engine.py:992`), call
`set_active_skin` (`skin_engine.py:813`), resolve the config with
`_get_startup_text_effect_config`, build the hero with
`resolve_banner_hero_assets`, `_sanitize_startup_hero_text`, and
`_pad_tte_input_uniform_width`, set `_frame_rate` to the resolved
`cfg.fps`, patch `Terminal.enforce_framerate` to a no-op, replace the `time`
name in `effect_matrix` and `effect_thunderstorm` with an object whose
`time()` and `monotonic()` both return `frames_yielded / cfg.fps`, and count
frames from `iter_frames` after `random.seed(s)`. The resolver receives a
stub whose config sets `display.startup_text_effect.enabled: true` and no
reduced-motion setting; `HERMES_REDUCED_MOTION` is unset. All bundled skins
resolve to 60 fps after STT-1. STT-3 defines the budget.

| Skin | Effect | Ticks, seeds 0-4 | Budget | Result |
| --- | --- | --- | --- | --- |
| ares | laseretch | 372, 380, 374, 376, 374 | 357 | over |
| catppuccin | bubbles | 351, 412, 392, 357, 370 | 357 | over |
| charizard | burn | 348, 350, 347, 351, 349 | 357 | fits |
| hermes | vhstape | 699, 691, 695, 699, 694 | 357 | over |
| hermes, `total_glitch_time: 230` | vhstape | 317 to 356 (seeds 0-49) | 357 | fits |
| matrix | matrix | 305, 314, 343, 328, 331 | 510 | fits |
| mono | print | 200 for each seed | 357 | fits |
| poseidon | waves | 499 for each seed | 357 | over |
| sisyphus | crumble | 340, 339, 393, 376, 368 | 357 | over |
| slate | binarypath | 637, 617, 607, 618, 601 | 357 | over |
| solarized-dark | spotlights | 587, 581, 585, 583, 583 | 357 | over |
| tokyo-night | decrypt | 718, 702, 690, 670, 754 | 357 | over |

The Hermes logo (`highlight`) yields 129 ticks at 60 fps for seeds 0-4,
under its 300-frame and 5.0 s limits.

---

## STT-1 — The startup resolver owns one frame rate

### Problem

Two values set the startup timing, and they disagree. The playback timer
uses `DISPLAY_FPS = min(_tc.MAX_FPS, max(1, cfg.fps))` (`cli.py:6051`) in
`app.set_interval(1.0 / DISPLAY_FPS, _tick)` (`cli.py:6812`). The producers
call `iter_frames(..., params=cfg.params)` at `cli.py:6344` and `cli.py:6904`
(hero) and at `cli.py:6293` and `cli.py:6932` (logo). Without `_frame_rate`
in the params, `iter_frames` sets the TTE rate to 15 (`tte_runner.py:198-201`).

Results:

- 10 of 11 bundled skins generate at 15 fps and play at 60 fps. A cached run
  plays 4 times faster than the effect runs during generation.
- The `matrix` skin generates at 90 fps and plays at 60 fps, because
  `MAX_FPS` clamps only the playback value.
- Playback shows logo frame *i* with hero frame *i* (`cli.py:6359-6361`), so
  the logo plays at the hero playback rate whatever rate generated it. No
  code reads the logo config's `fps` field.
- The comment at `tte_runner.py:195-197` states that `_frame_rate > 0`
  "causes TTE to skip identical ticks". TTE sleeps instead; it skips nothing.
- The cache key treats `_frame_rate` as consumer-only, but `matrix` and
  `thunderstorm` frames depend on it.

### Fix

1. Add a module-level function in `cli.py` next to `_StartupTteConfig`:
   `_with_startup_rate(cfg: _StartupTteConfig, fps: int, label: str) -> _StartupTteConfig`.
   It returns `replace(cfg, fps=fps, params={**cfg.params, "_frame_rate": fps})`;
   change the import at `cli.py:37` to `from dataclasses import dataclass, replace`.
   If `cfg.params` holds `_frame_rate` and `int(value)` raises or differs
   from `fps`, it logs one WARNING:
   `"startup_tte: %s _frame_rate=%r ignored; startup rate is fps=%d"` with
   `label` and the value. A module-level set
   `_warned_startup_rate_overrides: set[tuple[str, str]]`, keyed by
   `(label, repr(value))`, limits the warning to once per process.
   `_reset_for_tests` (`cli.py:204`) also clears this set.
2. In `_get_startup_text_effect_config` (`cli.py:5259`), move the inline
   clamp at `cli.py:5376` into a local:
   `clamped_fps = int(_clamp(raw_fps, 1, 240, "fps"))`. Set
   `fps = min(textual.constants.MAX_FPS, clamped_fps)`. If
   `clamped_fps > MAX_FPS`, log one WARNING per process through the same
   set, keyed by `("fps", repr(clamped_fps))`:
   `"startup_tte: fps=%d exceeds Textual MAX_FPS=%d; using %d"`. Bind the
   constructed `_StartupTteConfig` (`cli.py:5371-5377`) to a local
   `startup_cfg` and return `_with_startup_rate(startup_cfg, fps, "hero")`.
3. In `_play_tte_in_output_panel`, replace `cli.py:6051` with
   `DISPLAY_FPS = cfg.fps`. The resolver owns the clamp.
4. In `_play_startup_text_effect` (`cli.py:5515`), when
   `logo_tte_cfg` is a `_StartupTteConfig`, replace it with
   `_with_startup_rate(logo_tte_cfg, effect_cfg.fps, "logo")` before the
   call to `_play_tte_in_output_panel`.
5. In `_prelaunch_pre_produce_tte_frames` (`cli.py:6890`), set `cfg = None`
   before the hero `try` block. If `cfg` is `None` after that block, set
   `self._prelaunch_logo_frames = None` and return before the logo block; the
   logo does not play without the hero (`cli.py:5504-5506`). Otherwise
   replace `logo_cfg` with `_with_startup_rate(logo_cfg, cfg.fps, "logo")`
   after the `isinstance` check at `cli.py:6921-6922` and before
   `cli.py:6932`. The stored tuple keeps `dict(logo_cfg.params)` of
   the replaced config, so the match at `cli.py:6708` compares two aligned
   param dicts. The hero match at `cli.py:6646` already compares two
   resolver results.
6. Remove `fps: 90` and `_frame_rate: 90` from the `startup_tte` block and
   `fps: 60` and `_frame_rate: 60` from the `logo_startup_tte` block of
   `hermes_cli/skins/matrix/DESIGN.md`. After steps 1 to 5 these keys have
   no effect, and a skin value with no effect must not remain. After step 4
   a skin's logo `fps` key, the config key
   `display.startup_logo_text_effect.fps` (`hermes_cli/config.py:1147`), and
   the logo resolver's `fps` clamp (`cli.py:5477-5493`) have no effect. This
   spec keeps them, because removing a config key changes the user config
   schema; the D-2 follow-up spec decides their removal.
7. In `hermes_cli/tui/_tte_cache.py:70`, remove `_frame_rate` from
   `_CONSUMER_ONLY_PARAMS`. The resolved rate then enters every startup cache
   key. Old entries were keyed without `_frame_rate`, and every new startup
   key includes it, so no old entry matches a new key. `gc_tte_cache` removes
   the old files by its existing age and count rules.
8. Replace the comment at `tte_runner.py:195-197` with: "`frame_rate > 0`
   makes TTE sleep between ticks in `Terminal.enforce_framerate`; it drops no
   ticks. The 15 fps floor bounds effects that read wall time, such as
   matrix, which emit 100k+ ticks at `frame_rate=0`." This is a
   comment-only change; the 15 fps fallback stays for other callers.

Side effect, intended: the non-TUI path passes `effect_cfg.params` to
`run_effect` (`cli.py:5531-5535`), so it runs at the resolved rate (60 by
default) instead of the 30 fps `run_effect` floor. One rate then applies to
both startup paths. `test_stt1_non_tui_run_effect_uses_startup_rate`
verifies this side effect.

### Behavior table

Inputs are the skin or config `fps` and `params._frame_rate` for the hero.
`MAX_FPS` is 60.

| `fps` input | `_frame_rate` input | Returned `fps` | Returned `params._frame_rate` | WARNING (first call in the process) |
| --- | --- | --- | --- | --- |
| absent (config default 60) | absent | 60 | 60 | none |
| 30 | absent | 30 | 30 | none |
| 240 | absent | 60 | 60 | `fps=240 exceeds Textual MAX_FPS=60` |
| 30 | 90 | 30 | 30 | `hero _frame_rate=90 ignored` |
| 30 | `"30"` | 30 | 30 | none |
| 30 | `"bad"` | 30 | 30 | `hero _frame_rate='bad' ignored` |

The logo config takes the hero's returned `fps` and `_frame_rate` through
`_with_startup_rate`, with the label `logo`.

### Acceptance criteria

STT-1 criteria call private methods. `_get_startup_text_effect_config` and
`_play_startup_text_effect` own the rate decision; the public
`show_banner_with_startup_effect` adds banner and prelaunch state that does
not change the rate.

STT-1 test harness:

- Resolver tests set the skin with `patch.multiple("hermes_cli.skin_engine",
  get_active_skin=..., get_active_skin_name=...)`, as `_patch_skin` does
  (`tests/tui/test_per_skin_startup_tte.py:193-198`). The skin's
  `startup_tte` params supply the `_frame_rate` input, because skin params
  replace config params (`cli.py:5300-5306`). AC1 uses the real `hermes`
  skin through `set_active_skin` and restores the previous skin.
- AC2 and AC3 build the object with `_make_cli_instance`
  (`tests/tui/test_tte_cache.py:375-391`) and bind
  `_play_startup_text_effect`, `_get_startup_text_effect_config`,
  `_get_startup_logo_tte_config`, and `_prelaunch_pre_produce_tte_frames`
  from `HermesCLI` with `__get__`. They set `_use_compact_banner` to return
  `False` and `config` to the precondition config. They wrap
  `mock_app.set_interval` after `_make_cli_instance` so that the wrapper
  records the interval and then calls the draining implementation.

- **STT-1-AC1.** Precondition: config `display.startup_text_effect.enabled`
  true, active skin `hermes`, `textual.constants.MAX_FPS` 60. Action:
  `HermesCLI._get_startup_text_effect_config` on a stub that carries the
  config. Result: `fps` is 60 and `params["_frame_rate"]` is 60. Failure:
  either value differs from 60. Verification: pytest,
  `tests/tui/test_startup_tte_timing.py`; evidence in the STT-1 rows of
  "Verification evidence".
- **STT-1-AC2.** Precondition: as AC1; `display.startup_logo_text_effect`
  enabled with effect `highlight` and `fps` 30; the STT-2 test harness
  (ready events, `cli._hermes_app` patch, `iter_frames` mock by effect name);
  `cli._play_tte_in_output_panel` wrapped to record its `cfg` and `logo_cfg`
  arguments before it runs; a fake app that records the `set_interval`
  interval. Action: `_play_startup_text_effect(tui=True)` with a single
  hero line from a patched `resolve_banner_hero_assets`. Result: the hero
  and logo `iter_frames` calls both carry `params["_frame_rate"]` 60, and
  the interval is `1 / 60`. Failure: any other value, or a logo call
  without `_frame_rate`. Verification: as AC1.
- **STT-1-AC3.** Precondition: as AC2, with `iter_frames` yielding 4 frames
  per call. Action: `_prelaunch_pre_produce_tte_frames(plain_hero)`, then
  `_play_startup_text_effect(tui=True)` on the same object. Result: the third
  item of `_prelaunch_logo_frames` before the second call has `_frame_rate`
  60 and equals `logo_cfg.params` that the wrapper records in the second
  call. Failure: the dicts differ, so the prelaunch frames are discarded at
  `cli.py:6708`. Verification: as AC1.
- **STT-1-AC4.** Precondition: none. Action: `tte_cache_key` with params
  `{"_frame_rate": 15}` and `{"_frame_rate": 30}`, other arguments equal.
  Result: the keys differ. Failure: equal keys. Verification: the renamed
  existing test `test_frame_rate_included`
  (`tests/tui/test_skin_animation_v.py:581`); evidence in the STT-1 rows of
  "Verification evidence".
- **STT-1-AC5.** Precondition: as AC1, a single-line hero from a patched
  `resolve_banner_hero_assets`, `run_effect` patched. Action:
  `_play_startup_text_effect(tui=False)`. Result: `run_effect` receives
  `params["_frame_rate"]` 60. Failure: a missing or different value.
  Verification: as AC1.

### Tests (7)

An autouse fixture in the new module calls `cli._reset_for_tests()` before
each test, so the process-wide warning set does not depend on test order.

- `test_stt1_resolver_rate_equals_playback_rate` — AC1. Generation and
  playback read one value, so a cached run plays at the speed of the live
  effect.
- `test_stt1_resolver_clamps_rate_to_textual_max_fps` — `fps: 240` returns
  60 for both fields and logs one warning across two calls. Textual cannot
  display faster than `MAX_FPS`; a higher generation rate plays in slow
  motion.
- `test_stt1_resolver_overrides_conflicting_frame_rate_with_warning` — the
  `fps: 30, _frame_rate: 90` row returns 30 and logs one warning across two
  calls. A silent override hides a skin value with no effect.
- `test_stt1_playback_interval_and_hero_producer_share_rate` — AC2 for the
  hero `iter_frames` call and the timer interval.
- `test_stt1_logo_producer_uses_hero_rate` — AC2 for the logo `iter_frames`
  call, with the logo `fps` at 30. Logo frame *i* plays with hero frame *i*,
  so a different logo rate changes the logo speed.
- `test_stt1_prelaunch_logo_params_match_play_params` — AC3. A mismatch
  discards the prelaunch logo frames at `cli.py:6708`.
- `test_stt1_non_tui_run_effect_uses_startup_rate` — AC5. Both startup
  paths must run the effect at one rate.

Existing assertions that change with this issue, updated in STT-1-T1:

- `tests/tui/test_startup_tte_config.py:174` expects `fps == 240`; the new
  value is 60.
- `tests/tui/test_per_skin_startup_tte.py:227` expects
  `params == {"b": 2}`; the new value is `{"b": 2, "_frame_rate": 60}`.
- `tests/tui/test_skin_animation_v.py:581` (`test_frame_rate_excluded`)
  expects equal keys; the new assertion is unequal keys, and the test name
  changes to `test_frame_rate_included`. This test verifies STT-1-AC4: a
  rate-dependent effect must not replay frames made at another rate.
- `tests/tui/test_logo_tte.py:710` sets the hero resolver to return `None`,
  and `test_prelaunch_produces_logo_frames` (line 720) expects logo frames.
  STT-1-T1 edits that helper to return
  `_StartupTteConfig(effect_name="print", params={"_frame_rate": 60}, max_wall_s=7.0, max_frames=360, fps=60)`
  for the hero, so the test still checks logo pre-production.
  `test_prelaunch_logo_skipped_when_disabled` (line 744) keeps its
  assertion.
- `tests/cli/test_startup_text_effect.py` has 4 failures before the change
  (`AttributeError` on `_prelaunch_artefacts_pending`, observed 2026-10-16
  at `8ea7a46a813`), including `test_show_banner_with_startup_effect_non_tui_success`
  (assertion at line 55). This spec leaves the file unchanged; STT-3-T3
  counts the 4 tests as baseline failures. STT-1-AC5 checks the non-TUI rate
  instead.

---

## STT-2 — A cut run is logged and not cached when the wall clock cut it

### Problem

The hero producer stops at `i >= MAX_FRAMES or (time.monotonic() -
_pre_start) >= MAX_WALL_S` (`cli.py:6353`) and logs nothing. The `finally`
block (`cli.py:6418-6459`) then schedules the cache write-back
(`cli.py:6441-6455`). The logo producer has the same pattern
(`cli.py:6297-6325`), with its wall clock counted from its own `t0`. The hero
wall clock counts from `_pre_start` (`cli.py:6160`), so the number of saved
frames depends on machine load. A cached cut run repeats on every later
start. No log line reports how long playback took.

### Fix

1. In `_play_tte_in_output_panel`, define a one-element list next to
   `_logo_app_stopped_early` (`cli.py:6276`):
   `_hero_stop_reason: list[str] = ["cache" if _cache_hit else "exhausted"]`.
   No later code resets it to `"exhausted"`. `_produce` overwrites it at
   each exit of the loop at
   `cli.py:6346-6355`:
   - `"app_stopped"` at the `is_running` check;
   - `"skip"` at the `STARTUP_TTE_SKIP` check;
   - `"max_frames"` if `i >= MAX_FRAMES`;
   - else `"max_wall_s"` if the wall-clock condition holds;
   - `"error"` in the `except` block.

   Split the condition at `cli.py:6353` into two checks in this order, so a
   run that hits both limits reports `max_frames`. The prelaunch drain loop
   (`cli.py:6656-6658`) keeps its wall-clock check. If it breaks there, it
   sets `_hero_stop_reason[0] = "max_wall_s"`, and `_produce` keeps that
   value if its generator yields nothing. No unit test covers this branch:
   the drain loop iterates a list and gives a test no per-frame hook to move
   the clock.
2. If the reason is `"max_frames"` or `"max_wall_s"`, `_produce` logs one
   WARNING: `"TTE: effect=%s stopped by %s after %d frames before completion"`
   with the effect name, the reason, and `len(_raw_for_cache)`. A limit cut
   discards a newly yielded frame or a buffered prelaunch frame, so the
   effect did not complete.
3. Add `_hero_stop_reason[0] != "max_wall_s"` to the write-back condition at
   `cli.py:6441-6445`. A run that `max_frames` cut is deterministic for a
   given seed and stays cacheable.
4. Apply steps 1 to 3 to `_produce_logo` with a separate local reason, the
   loop at `cli.py:6297-6309`, the write-back condition at
   `cli.py:6310-6316`, and the log prefix `"Logo TTE:"`. The logo WARNING
   reports `len(_logo_raw_frames)`, which includes the prelaunch frames. Its
   cache-hit path (`cli.py:6283-6288`) sets `"cache"` and logs nothing.
   Out of scope, assigned to the D-2 follow-up spec: the logo write-back saves
   `_logo_raw_ansi` (`cli.py:6309`), which leaves out the prelaunch frames
   drained at `cli.py:6713`, so a cached logo run lacks its first frames.
5. In `_tick`, count the `set_frame` calls in the normal path
   (`cli.py:6794-6802`) and record the monotonic time of the first and last
   call. In the branch where playback ends because all frames were shown and
   the producer is done (`cli.py:6786-6791`), log one INFO line:
   `"TTE: playback done frames=%d elapsed=%.2fs fps=%d stop=%s"`. `frames` is
   the count of those calls, `elapsed` is last minus first call time, `fps`
   is `DISPLAY_FPS`, and `stop` is `_hero_stop_reason[0]`. The skip and
   unmount branches log no INFO line.

### Behavior table

| Stop reason | WARNING | Cache write-back |
| --- | --- | --- |
| `exhausted` | no | yes, if the existing conditions hold |
| `max_frames` | yes | yes, if the existing conditions hold |
| `max_wall_s` | yes | no |
| `skip`, `app_stopped`, `error` | no | no (existing conditions) |
| `cache` | no | no (cache-hit path has no write-back) |

### Acceptance criteria

Test harness for all STT-2 criteria:

- STT-2 criteria call `_play_tte_in_output_panel`, the private method that
  owns the producers and `_tick`; no public entry point exposes the stop
  reason without banner state.
- Build the CLI, app, and hero config with `_make_cli_instance`,
  `_make_mock_app`, and `_make_cfg` from `tests/tui/test_tte_cache.py`
  (`_make_cfg` uses effect `beams` and fps 30).
- Set `cli._hero_ansi_with_stops_at` to a function that returns
  `"\033[0mhero\033[0m"`, as `tests/tui/test_tte_settle_direction.py:321-325`
  does. A `MagicMock` return value makes the post-fade frames fail.
- Copy the autouse fixture `_ready_events` (`test_tte_cache.py:407-415`) into
  the new module, so `STARTUP_BANNER_READY` and `OUTPUT_PANEL_WIDTH_READY`
  are set.
- Enter the patches of `_run_play_tte` (`test_tte_cache.py:425-439`):
  `cli._hermes_app`, `iter_frames`, `load_tte_frames`, `save_tte_frames`,
  and the skin. The test passes its own `save_mock`, which overrides the
  autouse cache fixture (`tests/tui/conftest.py:52-67`). Logo tests call
  `cli._play_tte_in_output_panel(cfg, "hero text", logo_cfg=logo_cfg)`
  directly inside the same patches, with `logo_cfg` effect `highlight`.
- Patch `iter_frames` with a function that returns the hero generator for
  `beams` and the logo generator for `highlight`.
- For a wall-clock cut, patch `cli.time` with an object whose
  `monotonic()` returns the real `time.monotonic()` plus `offset[0]`; its
  other attributes are those of the real `time` module. The fake generator
  adds the jump to `offset[0]` after it yields the trigger frame.
- Inside the patch context, before it exits and before the assertions,
  join the threads named `hermes-tte-producer` and `hermes-logo-tte`, then
  the threads named `hermes-tte-cache-writer` and `hermes-logo-tte-cache`,
  each with a 2.0 s timeout. `_write_logo` imports `save_tte_frames` when
  its thread runs (`cli.py:6319`), so a join after the context exits reaches
  the autouse no-op instead of `save_mock`. The writers start in
  the producers' `finally` blocks, so they can start after
  `_play_tte_in_output_panel` returns.

Verification for each criterion: pytest,
`tests/tui/test_startup_tte_timing.py`; evidence in the STT-2 rows of
"Verification evidence".

- **STT-2-AC1.** Precondition: `iter_frames` yields 400 frames with no
  delay; `max_frames` 360; `max_wall_s` 30.0. Action:
  `_play_tte_in_output_panel`. Result: one WARNING that contains
  `stopped by max_frames after 360 frames`, and `save_mock` receives a list
  of 360 frames. Failure: no WARNING, or a different frame count.
- **STT-2-AC2.** Precondition: `max_wall_s` 30.0, `max_frames` 360; the
  hero generator adds 31.0 s to the clock offset after it yields frame 50.
  Action:
  as AC1. Result: one WARNING that contains `stopped by max_wall_s`, and
  `save_mock` is not called. Failure: no WARNING, or any save call.
- **STT-2-AC3.** Precondition: `iter_frames` yields 20 frames; `max_frames`
  360. Action: as AC1. Result: no `stopped by` WARNING; `save_mock` receives
  20 frames; the `TTE: playback done` INFO line contains `frames=33`
  (20 frames plus `_POST_FADE_FRAMES` = `max(2, round(30 * 0.42))` = 13)
  and `stop=exhausted`. Failure: a WARNING, a missing save, or other INFO
  values.
- **STT-2-AC4.** Precondition: `load_tte_frames` returns 20 frames (cache
  hit). Action: as AC1. Result: the `TTE: playback done` INFO line contains
  `stop=cache`.
  Failure: any other `stop` value or no INFO line.

### Tests (6)

- `test_stt2_max_frames_cut_warns_and_caches` — AC1. A frame-count cut is
  deterministic, so its cache entry matches every later run.
- `test_stt2_wall_clock_cut_warns_and_skips_cache` — AC2. A wall-clock cut
  depends on load and must not become the permanent cached run.
- `test_stt2_exhausted_run_caches_and_logs_playback_done` — AC3. The INFO
  line is the evidence source for the STT-3 live check.
- `test_stt2_cache_hit_reports_cache_stop_reason` — AC4. A cache hit has no
  producer, so its reason must not claim a live completion.
- `test_stt2_logo_wall_clock_cut_skips_cache` — AC2 for `_produce_logo`.
  Logo `max_wall_s` 1.0, logo `max_frames` 300, 50 logo frames; hero
  `max_wall_s` 30.0. The logo generator adds 2.0 s to the clock offset after
  logo frame 10, so only the logo is cut. The assertion is a `stopped by
  max_wall_s` WARNING with the `Logo TTE:` prefix and no `save_mock` call
  whose key starts with `logo-` (`cli.py:6255`).
- `test_stt2_logo_max_frames_cut_warns` — AC1 for `_produce_logo`, with
  logo `max_frames` 100, logo `max_wall_s` 30.0, and 150 logo frames. The
  assertion is a `Logo TTE:` WARNING with `stopped by max_frames` and one
  `save_mock` call whose key starts with `logo-`.

---

## STT-3 — The Hermes startup effect completes inside its limits

### Problem

`hermes_cli/skins/hermes/DESIGN.md:41-45` sets `vhstape` with
`max_wall_s: 7.0` and `max_frames: 360`. With the `vhstape` default
`total_glitch_time` of 600, the Hermes hero produces 691 to 699 ticks. At
60 fps that is about 11.6 s, about 335 frames over `max_frames`. No test
checks a skin effect against its limits, so a skin can ship an effect that
never completes. 7 other bundled skins also exceed their budget (evidence
table).

### Fix

1. Add `total_glitch_time: 230` under `x-hermes.startup_tte.params` in
   `hermes_cli/skins/hermes/DESIGN.md`. Probe result: 317 to 356 ticks for
   seeds 0-49, which is 5.28 s to 5.93 s at 60 fps and at least 1 frame
   under the 357-frame budget. Playback then adds
   `max(2, round(60 * 0.42))` = 25 post-fade frames (`cli.py:6055-6060`), so
   playback shows 342 to 381 frames. The `elapsed` value of STT-2 step 5 is
   (frames − 1) / 60 = 5.68 s to 6.33 s.
2. Define the budget of a skin as
   `budget = min(max_frames, floor(0.85 * max_wall_s * fps))`, with the three
   values from `_get_startup_text_effect_config`. The 0.85 factor leaves 15%
   of the wall-clock limit for startup work before the first frame. For
   Hermes, `budget = min(360, floor(357.0)) = 357`.
3. Add a test helper `_count_startup_ticks(skin_name, seed) -> int` in the
   test module. It applies the probe method in "Evidence collected before
   drafting" for one skin and one seed, and stops counting at `budget + 1`.
   The helper restores the active skin after the call.
4. In the test module, define `_KNOWN_STARTUP_OVERRUN` as
   `frozenset({"ares", "catppuccin", "poseidon", "sisyphus", "slate", "solarized-dark", "tokyo-night"})`.
   A skin is over budget if any seed in 0-4 gives a count above its budget.
   The test asserts that the set of over-budget skins in `BUNDLED_SKIN_NAMES`
   equals `_KNOWN_STARTUP_OVERRUN`. A fixed skin then fails the test until
   its name leaves the set, and a new overrun fails at once.

### Acceptance criteria

STT-3-AC1 and AC2 check the skin parameters through the probe method, not
through the startup entry point. STT-3-AC3 checks the shipped startup path.

- **STT-3-AC1.** Precondition: the Hermes skin with Fix step 1. Action:
  `_count_startup_ticks("hermes", s)` for seeds 0-4. Result: every count is
  from 300 to 357, so the generator ended inside the budget. Failure: a
  count of 358, or a count under 300. The lower bound catches a missing TTE
  package, where `iter_frames` yields nothing. The failure without TTE is
  intended: CI installs `.[all,dev]`, and `all` includes the `fun` extra
  (`pyproject.toml:207`). The STT-3 tests do not use `pytest.importorskip`,
  because a skip hides a missing gate. Verification: pytest,
  `tests/tui/test_startup_tte_timing.py`; evidence in the STT-3 rows of "Verification evidence".
- **STT-3-AC2.** Precondition: all names in `BUNDLED_SKIN_NAMES`. Action: as
  AC1 for each skin. Result: the over-budget set equals
  `_KNOWN_STARTUP_OVERRUN`. Failure: any difference between the sets.
  Verification: as AC1.
- **STT-3-AC3.** Precondition: a scratch `HERMES_HOME` with the Hermes skin
  and `display.startup_text_effect.enabled: true`; `XDG_CACHE_HOME` set to a
  scratch directory, because `tte_cache_dir()` reads it and not
  `HERMES_HOME`;
  the `tte`, `banner_geo`, and `banner_data` directories under the parent of
  `tte_cache_dir()` (`hermes_cli/tui/_tte_cache.py:52-54`) removed; tmux in a
  truecolor terminal. Action: start `hermes` in tmux twice. The first start
  fills the cache; the second start uses it. During each start, run
  `tmux capture-pane -e -p` every 0.1 s for 8 s. Result: the lines that
  each start appends to `$HERMES_HOME/logs/agent.log` include no line that
  contains `TTE: effect=` and `stopped by`. The
  `playback done` line reports `elapsed` from 5.5 s to 6.5 s, with
  `stop=exhausted` in the first start and `stop=cache` in the second start.
  At least one capture per start matches
  `re.search(r"\x1b\[(?:\d+;)*38;2;255;255;255(?:;\d+)*m█", capture)`: an
  SGR (Select Graphic Rendition) sequence whose parameters include white
  truecolor foreground, followed directly by `█` (the `vhstape` redraw
  frame, `effect_vhstape.py:267`). Failure: a `stopped by` WARNING, an `elapsed`
  outside the range, another `stop` value, or no redraw capture.
  Verification: real terminal check in tmux. Record terminal type, size, and
  OS. Store the evidence in `specs/startup-tte-verification/SUMMARY.md`.

### Tests (2)

- `test_stt3_hermes_startup_effect_completes_within_budget` — AC1. A skin
  effect that the producer cuts never shows its final redraw.
- `test_stt3_bundled_skin_overruns_match_known_set` — AC2. The test blocks
  new overruns and forces removal of fixed skins from the known set.

---

## Implementation order

STT-1 changes the rate that the STT-3 budget uses, so STT-1 lands first.
STT-2 is independent of STT-1 in code, but STT-3-AC3 reads its log line.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STT-1-T1 | STT-1-AC1 to AC5 | None | `_with_startup_rate`, resolver clamp, playback rate, logo alignment at two sites, `matrix` skin keys, cache key, comment; the five existing test updates in STT-1 | complete | `scripts/run_tests.sh tests/tui/test_startup_tte_timing.py -k stt1`; 7 pass. `scripts/run_tests.sh tests/tui/test_skin_animation_v.py -k test_frame_rate_included`; 1 pass | See [verification summary](startup-tte-verification/SUMMARY.md). Automated checks pass with no new regression failures. |
| STT-1-T2 | `docs/motion-concept.md` M-3, D-10 | STT-1-T1 | Factual corrections: remove the "until … STT-1 lands" clause from M-3; in D-10, state that playback runs at the rate `_get_startup_text_effect_config` returns, not at `display.startup_text_effect.fps` | complete | `grep -n "STT-1 lands" docs/motion-concept.md` prints nothing; D-10 names the resolver | See [verification summary](startup-tte-verification/SUMMARY.md). Automated checks pass with no new regression failures. |
| STT-2-T1 | STT-2-AC1 to AC4 | None | Stop reasons, WARNING, write-back guard, INFO line in both producers and `_tick` | complete | `scripts/run_tests.sh tests/tui/test_startup_tte_timing.py -k stt2`; 6 pass | See [verification summary](startup-tte-verification/SUMMARY.md). Automated checks pass with no new regression failures. |
| STT-3-T1 | STT-3-AC1, AC2 | STT-1-T1 | Hermes `total_glitch_time`, tick helper, known-overrun set | complete | `scripts/run_tests.sh tests/tui/test_startup_tte_timing.py -k stt3`; 2 pass | See [verification summary](startup-tte-verification/SUMMARY.md). Automated checks pass with no new regression failures. |
| STT-3-T2 | STT-3-AC3 | STT-1-T1, STT-2-T1, STT-3-T1 | Live tmux check, no code | complete | Procedure in STT-3-AC3; both starts within range | See [verification summary](startup-tte-verification/SUMMARY.md). The [2026-10-17 repair](startup-tte-verification/repair-2026-10-17/SUMMARY.md) passes unchanged live acceptance on TTE 0.14.0 and 0.14.2. |
| STT-3-T3 | All criteria | STT-1-T1, STT-2-T1, STT-3-T1 | Targeted regression set, no code | complete | `scripts/run_tests.sh` on `test_tte_runner.py`, `test_per_skin_startup_tte.py`, `test_startup_tte_pipeline.py`, `test_startup_tte_config.py`, `test_startup_prelaunch.py`, `test_tte_cache.py`, `test_tte_banner_race.py`, `test_logo_tte.py`, `test_startup_banner_polish.py`, `test_startup_geo_cache.py`, `test_startup_parallel_tte.py`, `test_tte_settle_direction.py`, `test_perf_and_io.py`, `test_skin_animation_v.py`, `test_bundled_skin_tte_stops.py`, `test_design_md_skin.py`, `test_skin_correctness.py`, `test_invariants.py`, and `tests/cli/test_startup_text_effect.py`; no failure that is new against a baseline run | See [verification summary](startup-tte-verification/SUMMARY.md). Automated checks pass with no new regression failures. |

## Acceptance repair execution — 2026-10-17

The user authorizes fixes for failed acceptance. Preserve STT-3-AC3 and
D-1 unchanged. The existing prepared-compositor integration belongs to the
[composition spec](2026-10-16-startup-banner-composition-spec.md); this repair
first verifies that integration before adding code. Existing unrelated
working-tree changes remain outside this repair commit.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STT-R1 | STT-1, STT-2, STT-3-AC1 and AC2 | Existing integration | Verify the unchanged acceptance module with locked TTE 0.14.0. | complete | `PYTHONPATH=/tmp/hermes-stt-tte-0140:. scripts/run_tests.sh tests/tui/test_startup_tte_timing.py`; all cases pass without skips. | 17 passed, no skips; `/tmp/hermes-stt-repair-acceptance.log`. |
| STT-R2 | STT-3-AC3 | STT-R1 | Repeat an isolated first/second terminal pair against current production code. | complete | Existing runtime harness; both starts meet the original timing, stop, redraw, and cache predicates. | Locked pair passes at 6.38/6.47 s. Local pair fails at 6.80/6.66 s; both exhaust and cache. See repair runtime evidence. |
| STT-R4 | STT-3-AC3; output pane height contract | STT-R2 | Avoid repeated layout for equal-size startup visuals; preserve layout for size changes and Rich text. Retain late startup timer callbacks at the resolved rate. Add mounted height and resize checks. | complete | Baseline/final bounded regression, individual mounted tests, then unchanged terminal pairs. | [Repair evidence](startup-tte-verification/repair-2026-10-17/SUMMARY.md): mounted checks pass; 760 regression passes with the same 37 baseline failure IDs; 17 locked acceptance cases pass; all four final terminal starts pass. |
| STT-R3 | All criteria | STT-R1, STT-R4 | Update acceptance evidence and durable context. | complete | Every criterion retains passing evidence or an explicit failure. | Evidence, skill, and memory mirrors updated; commit excludes pre-existing edits. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STT-1-AC1 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-1-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-1-AC2 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-1-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-1-AC3 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-1-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-1-AC4 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-1-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-1-AC5 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-1-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-2-AC1 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-2-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-2-AC2 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-2-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-2-AC3 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-2-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-2-AC4 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-2-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-3-AC1 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-3-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-3-AC2 | passed | dd5d6df1f25 + implementation diff | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 gate / 0.14.2 terminal | STT-3-T1 | [Verification summary](startup-tte-verification/SUMMARY.md): 17 acceptance cases pass; no new regression failures. | No criterion check skipped. |
| STT-3-AC3 | passed | a9017a15853 + recorded working-tree hashes | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 and 0.14.2; tmux 3.4 | STT-R4; unchanged STT-3-AC3 procedure | [Repair evidence](startup-tte-verification/repair-2026-10-17/SUMMARY.md): locked 6.45/5.93 s; local 6.25/5.81 s. Fresh exhausted; second cached; all white redraw checks pass. | Full repository suite excluded by project TUI policy; composition and launch gates remain separate. |

## Rollout and recovery

STT-1 step 7 changes every startup cache key. The first start after the
change regenerates the frames, which costs up to `max_wall_s` of producer
time once per skin and terminal width. A run that the wall clock cuts is not
cached (STT-2), so a skin in `_KNOWN_STARTUP_OVERRUN` whose run the wall
clock cuts regenerates on every start until the D-2 follow-up tunes it.
The old files stay on disk until `gc_tte_cache` removes them. No user data changes. Recovery: revert the
change; the old keys then match the old files again if `gc_tte_cache` has
not removed them. After the change lands, remove
the `tte`, `banner_geo`, and `banner_data` cache directories on development
machines, as
the startup cache procedure requires (`docs/motion-concept.md` FM-M-3).

## Decisions

The user made these decisions on 2026-10-16.

- **D-1. Rate value: 60 fps.** Generation binds to the config default of
  60 fps. At 60 fps the producer must build each frame in 16.7 ms or less,
  or live playback waits for frames. The per-frame cost with banner splicing
  is not measured; STT-3-AC3 measures `elapsed` on a cache miss. If
  `elapsed` exceeds 6.5 s, the criterion fails, and a change to the rate
  needs a revised spec.
- **D-2. Other bundled skins: follow-up spec.** The 7 skins in
  `_KNOWN_STARTUP_OVERRUN` are tuned in a later spec, one skin per task. Each
  task removes its skin from the set in the same change. This spec assigns
  two more items to that follow-up: the removal of the logo `fps` keys and
  clamp (STT-1 step 6) and the logo cache gap (STT-2 step 4).
- **D-3. `total_glitch_time`: 230.** The probe gives at most 356 ticks for
  seeds 0-49, 1 frame under the budget. A seed outside the tested range can
  exceed the budget by a few frames and still stay under `max_frames` (360).
  The producer cuts the run only at 360 frames or at `max_wall_s`; STT-2
  logs such a cut.

## Open decisions

None.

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

class TestStt1StartupRate: ...      # 7 tests
class TestStt2CutRuns: ...          # 6 tests
class TestStt3EffectFitsLimits: ... # 2 tests
# Total: 15 tests
```

The STT-3 tests patch
`terminaltexteffects.engine.terminal.Terminal.enforce_framerate` and the
`time` name in `effect_matrix` and `effect_thunderstorm`, so they need no
wall-clock sleep. The capped probe with 5 seeds took 9.4 s for 11 skins in
one process, imports included. Each test must stay under the 30 s per-test
limit (`pyproject.toml:249`, `--timeout=30`); STT-3-T1 records the measured
runtime of `test_stt3_bundled_skin_overruns_match_known_set`.


## Review record

This continuation starts after pass 4, which fixed 16 findings (1 HIGH,
9 MEDIUM, 6 LOW). Each pass uses a fresh reviewer. Implementation and
acceptance remain unverified during this review.

| Pass | Findings | Resolution | Spec lines after fixes |
| --- | --- | --- | --- |
| 5 | 0 HIGH, 0 MEDIUM, 1 LOW | Fixed STT-2's truncation explanation: a cut can discard a newly yielded frame or a buffered prelaunch frame. No findings rejected. | 678 |
| 6 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review found no remaining issues. Status is APPROVED; implementation is not started and acceptance is unverified. | 679 |
