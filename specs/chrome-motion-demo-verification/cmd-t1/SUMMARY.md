# CMD-T1 evidence: isolated CHROME host

**Date:** 2026-10-24
**Revision:** working tree on `f7f9cfb7431` (`dev`)
**Environment:** Linux 6.8.0-147-generic, Python 3.11.13, Textual 8.2.8.
`systemd-run --user` with `CPUQuota=100%`, `MemoryMax=4G`, `MemorySwapMax=0`,
`Nice=19`, `IOSchedulingClass=idle`, and `HERMES_TEST_WORKERS=0`.

## Results

| Check | Command | Result |
| --- | --- | --- |
| Baseline | Recorded at `6bf89e14ccc`; later commits change only documents | 148 passed, 0 skipped ([repair report](../../chrome-demo-verification/preexisting-repair.md)) |
| Single tests | `scripts/run_tests.sh tests/tui/test_demo_chrome_motion.py::<name> -q`, once per test | 3 passed; the CSS comparison test (3 cases) passed in its file run |
| Targeted set | Spec command plus `-rs --junitxml`; JUnit output in `final.xml` (the console log `final.log` is git-ignored) | 154 passed, 0 skipped (148 existing, 6 new) |
| Lint | `ruff check --select=F841,F821,F811,F401` on both changed files | No findings |

## CMD-1-AC1 observations

`--chrome` mounts a production `AssistantNameplate` (hidden, region area 0),
an auto-title `TitledRule` linked to it, an `Input` at `#input-area`, a
`Static` at `#spinner-overlay`, and a `StatusBar`. The app owns one
`AnimationClock`, one `MotionService`, `AgentLifecycleHooks`, `ThemeManager`,
`ThemeService`, and `SpinnerService`. `ThemeService._refresh_branding` sets
the spinner frames. The guard fixture refuses `HermesApp`, `ArchiveWriter`,
`TranscriptStore`, and `resolve_runtime_provider`. It requires that `cli` and
`run_agent` stay unimported, because importing `run_agent` loads the
repository `.env`.

Clock subscriptions with effect `none`, measured with a headless mount:

| State | Subscriptions | Owners | Active channels |
| --- | --- | --- | --- |
| Idle, STREAM receiving | 2 | nameplate, effect pane | `CURSOR`, `SHIMMER` |
| `agent_running`, STREAM complete | 6 | nameplate, status bar pulse, four status cadences (owner: app) | `PULSE`, `SHIMMER` |
| After quit | 0 | none | none |

The nameplate, status pulse, and four status cadences are clock handles,
not Textual timers. `pause` is shown disabled through `check_action`.
Scale inputs are disabled; `commit("scale", ...)` leaves scale 1 and shows
"CHROME preview uses real time." A 0.5 s wall step advances the clock 0.5 s.
Ordinary mode still pauses, keeps scale enabled, and mounts no CHROME widget.
The parser has no pause or scale option; an unknown option such as `--pause`
exits with status 2.

## CMD-1-AC2 observations

The PTY test launches the script with `HERMES_HOME` at a synthetic external
profile that holds a sentinel setting and a sentinel credential.
`TMPDIR` points at a test-owned directory. While the app runs, one
`hermes-chrome-demo-*` profile exists with only the preview settings.
`ctrl+q` exits with status 0. Afterward, the external file hashes are
unchanged, the temporary directory is empty, and the PTY output has no
sentinel. In process, `get_hermes_home`, `get_config_path`, `get_env_path`,
and `read_raw_config` resolve the temporary profile. `HERMES_SKIN` is cleared
during the run and restored after it. An existing context-local home override
raises `RuntimeError`.

## Deviations and findings

- The STREAM base constructs the clock and `MotionService` before the CHROME
  host constructs `ThemeManager`. The dependency map lists the theme first.
  No owner reads the theme during that construction.
- Textual runs the subclass `on_unmount` before the base handler. So
  `hooks.shutdown()` runs before the base disposes the clock, not last.
- During shutdown, Textual removes the screen before `App.on_unmount` stops
  the frame timer. One CHROME smoke run raised `NoMatches` for `#status` from
  a late frame. The CHROME `step` returns when `is_running` is false.
  Ordinary STREAM mode has the same late-frame path and is unchanged.
  Its exposure is unverified.
- Stopping status handles at turn end does not hide the spinner overlay or
  restore the placeholder. `HermesApp.watch_agent_running` does that in
  production (`app.py:1810-1817`). CMD-T2 scene actions own this step.
- The host CSS repeats the `hermes.tcss` arrangement for `#input-row`,
  `#spinner-overlay`, and `AssistantNameplate`. Loading `hermes.tcss` would
  restyle the demo sidebar. `test_cmd_chrome_arrangement_matches_production_css` compares the copies.
