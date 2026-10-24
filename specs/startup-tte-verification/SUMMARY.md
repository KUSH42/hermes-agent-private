# Startup TTE verification

STT-3-AC3 passes after the [2026-10-17 repair](repair-2026-10-17/SUMMARY.md).
The sections below preserve the original 2026-10-16 evidence, including its
failed terminal checks; the repair report owns current acceptance.
The full repository suite is not run: project instructions prohibit the full
TUI suite and require the bounded owner set instead.

## Environment and revision

Evidence date: 2026-10-16. Base revision: `dd5d6df1f25`, branch `dev`, with
this implementation diff. Python 3.11.13, Textual 8.2.8, Linux
6.8.0-146-generic x86_64, tmux 3.4. Local TTE is 0.14.2. A scratch
`uv pip install --target /tmp/hermes-stt-tte-0140 terminaltexteffects==0.14.0`
provides the locked-version gate without changing the repository environment.
No dependency or lockfile changes occur.

## Automated checks

The STT-3-T3 table in the spec owns the regression file list. Run that list
with `scripts/run_tests.sh`; add `tests/tui/test_startup_tte_timing.py` for
final verification. No tests skip or xfail in these runs.

| Check | Result | Local raw evidence |
| --- | --- | --- |
| Baseline regression set | 724 passed, 37 failed, 2 warnings, 52.64 s | `baseline.log` |
| Final regression set plus new module | 741 passed, 37 failed, 2 warnings, 52.56 s | `regression.log` |
| Failure ID comparison | No new or removed failure IDs | `failure-comparison.json` |
| Locked TTE 0.14.0 acceptance module | 17 passed, 6.92 s | `locked-acceptance.log` |
| Locked bundled-skin budget test | Passed, 5.48 s | `locked-acceptance.log` |
| Individual resolver, playback completion, budget checks | 3 passed | `focused.log` |
| Individual logo frame-cap/cache check | 1 passed | `logo-focused.log` |
| Whitespace check | `git diff --check` passes | Command output |
| Shared skill links | `agents-links check` passes | Command output |

The new module has 15 test functions and 17 cases. The override warning test
also checks an invalid string and an equal numeric string. An initial
collection error used the wrong test-helper import. An initial logo cache
assertion failed because the skin mock supplied no plain logo assets. Both
test setup defects are fixed; the locked gate and final regression include
the corrections.

The raw logs stay local; full captures reside in `/tmp/hermes-stt-captures`.
`redraw-evidence.json` retains the matched ANSI sequence and capture index. The compact result files and this
summary preserve the outcome. The following pre-existing failures remain:

- `tests/cli/test_startup_text_effect.py::test_show_banner_with_startup_effect_disabled_prints_hero_statically`
- `tests/cli/test_startup_text_effect.py::test_show_banner_with_startup_effect_non_tui_multiline_hero_skips_effect`
- `tests/cli/test_startup_text_effect.py::test_show_banner_with_startup_effect_non_tui_success`
- `tests/cli/test_startup_text_effect.py::test_show_banner_with_startup_effect_tui_updates_startup_widget`
- `tests/tui/test_perf_and_io.py::TestPRF15RgbCacheClear::test_rgb_cached_cleared_on_skin_reload`
- `tests/tui/test_perf_and_io.py::TestPRF3NoiseGridClear::test_noise_grid_cache_cleared_on_resize`
- `tests/tui/test_perf_and_io.py::TestPRF4SineTableBound::test_sine_table_lru_returns_same_object`
- `tests/tui/test_perf_and_io.py::TestPRF4SineTableBound::test_sine_table_period_capped_at_2048`
- `tests/tui/test_perf_and_io.py::TestPRF7ComplexityMemo::test_analyze_complexity_mtime_memo_hit`
- `tests/tui/test_startup_geo_cache.py::TestGeoCacheIntegration::test_cache_hit_uses_cached_position`
- `tests/tui/test_startup_geo_cache.py::TestGeoCacheIntegration::test_gc_thread_started_after_write`
- `tests/tui/test_startup_tte_config.py::TestConfigResolution::test_default_max_wall_s_is_30s`
- `tests/tui/test_startup_tte_config.py::TestConfigResolution::test_max_wall_s_clamped_to_range`
- `tests/tui/test_startup_tte_config.py::TestTteMissingDiagnostics::test_iter_frames_logs_info_when_tte_missing`
- `tests/tui/test_startup_tte_config.py::TestTteMissingDiagnostics::test_iter_frames_logs_only_once_per_process`
- `tests/tui/test_startup_tte_pipeline.py::test_output_panel_width_event_lifecycle`
- `tests/tui/test_startup_tte_pipeline.py::test_play_tte_uses_splice_for_preflight_and_post_static`
- `tests/tui/test_startup_tte_pipeline.py::test_producer_breaks_when_app_not_running`
- `tests/tui/test_startup_tte_pipeline.py::test_show_banner_with_startup_effect_clears_banner_cache_before_play`
- `tests/tui/test_startup_tte_pipeline.py::test_skip_queues_final_static_frame`
- `tests/tui/test_startup_tte_pipeline.py::test_width_timeout_logs_warning_and_uses_terminal_fallback`
- `tests/tui/test_tte_cache.py::TestGC::test_gc_age`
- `tests/tui/test_tte_cache.py::TestGC::test_gc_max_files`
- `tests/tui/test_tte_cache.py::TestGC::test_gc_orphan_tmp`
- `tests/tui/test_tte_cache.py::TestLoadSave::test_load_corrupt_deleted`
- `tests/tui/test_tte_cache.py::TestLoadSave::test_load_version_mismatch_deleted`
- `tests/tui/test_tte_cache.py::TestLoadSave::test_save_atomic`
- `tests/tui/test_tte_cache.py::TestLoadSave::test_save_no_cache_env_enabled`
- `tests/tui/test_tte_runner.py::TestRunEffectSkinGradient::test_effect_specific_params_are_applied`
- `tests/tui/test_tte_runner.py::TestRunEffectSkinGradient::test_skin_failure_does_not_crash`
- `tests/tui/test_tte_runner.py::TestRunEffectSkinGradient::test_unknown_params_are_ignored_with_warning`
- `tests/tui/test_tte_settle_direction.py::TestHeroAnsiWithStopsDirection::test_horizontal_cols_uniform_color`
- `tests/tui/test_tte_settle_direction.py::TestHeroAnsiWithStopsDirection::test_horizontal_single_char_line`
- `tests/tui/test_tte_settle_direction.py::TestHeroAnsiWithStopsDirection::test_vertical_rows_uniform_color`
- `tests/tui/test_tte_settle_direction.py::TestHeroAnsiWithStopsDirection::test_vertical_single_row`
- `tests/tui/test_tte_settle_direction.py::TestPostFadeRamp::test_t0_all_chars_bg_color`
- `tests/tui/test_tte_settle_direction.py::TestPostFadeRamp::test_t_half_mid_lerp`

## Real terminal check: failed

Launch `hermes chat --provider custom --model synthetic-model` in a dedicated
tmux server at 140 columns by 45 rows, with `TERM=xterm-256color`,
`COLORTERM=truecolor`, `HERMES_CLIPBOARD=0`, a scratch `HERMES_HOME`, and a
scratch `XDG_CACHE_HOME`. This dispatch reaches `cli.main` and
`HermesCLI.run`, which constructs the Textual `HermesApp`; no Ink flag is used.
The config enables hero and logo startup, selects the Hermes skin, disables
reduced motion, and points the synthetic provider at loopback port 9. No user
message or provider request is required for this check.

Remove the scratch cache before the first start. Capture with
`tmux capture-pane -e -p` every 0.1 s. The 14 s capture window includes app
startup and at least 8 s after the banner mounts. Stop only this probe's tmux
server between starts. Check the new `agent.log` section for each start.
The final pair runs after pytest exits, without concurrent pytest load.

| Start | Frames shown | Elapsed | Reported fps | Stop reason | White redraw captures |
| --- | --- | --- | --- | --- | --- |
| uncached attempt | 336 | 7.25 s | 60 | max_wall_s | 1 |
| cached attempt | 331 | 7.20 s | 60 | max_wall_s | 0 |

The first producer accepts 311 frames, then hits `max_wall_s`; the second
accepts 306 frames and hits the same limit. Both add 25 post-fade frames.
The second start is an attempted cache check, **not a cache hit**: the first
cut run has no saved frames. Both runs violate the required completion and
5.5–6.5 s interval. The second start has no white redraw capture. An earlier
pair also fails: 7.13 s and 6.80 s, both `max_wall_s`.

The live performance cause remains unverified. The producer's seven-second
budget includes startup work before frame production; unit tick counts alone
do not prove real-time completion. D-1 requires a revised spec before a rate
change. Keep STT-3-AC3 failed; do not relax its thresholds or claim cached
live acceptance. Next action: measure producer/composition cost and revise
the timing decision with user approval, or remove that cost without changing
the approved timing contract.

## Scope and recovery

M-3 and D-10 in `docs/motion-concept.md` receive the factual STT-1-T2
corrections; the existing approved v0.5 amendment is retained. `AGENTS.md`
has an unrelated pre-existing edit and is excluded from the implementation
commit. The seven known skin overruns, logo cache prefix gap, reduced-motion
bypass, and producer retirement remain outside this spec.

Existing silent catches remain unchanged in `cli.py`, including optional
imports, banner fallbacks, and teardown paths. `_tte_cache.py` also retains
its existing best-effort deletion catches; `tte_runner.py` retains its existing
fallback handling. The new invalid-rate catch explains its warning fallback.

Recovery follows the spec: revert the implementation to restore old startup
cache keys. No durable user data changes. Development cache cleanup removes
only the `tte`, `banner_geo`, and `banner_data` caches; new startup keys already
exclude old frame entries.


## Maintenance

The spec, handover workstream, catalog entries, TUI skill, and project memory
index mirrors record this result. Archival is skipped because live acceptance
remains open. Feedback and user/reference memories are skipped: this task adds
no lasting user correction, preference, or external pointer. The project memory
records the live timing gap. No push runs.
