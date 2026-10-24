# CHROME motion demo: host and phase scenes

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `d70e3c229a27bf32fd2313358315730871fb3d3e` (CMD-3 cites `34f02847fbb`)
**Concept owners:** [Motion](../docs/motion-concept.md), CHROME owners,
design voice, M-1 through M-5, M-7, and M-9
**Addresses:** CMD-1, CMD-2, CMD-3
**Test file:** `tests/tui/test_demo_chrome_motion.py`
**Estimated tests:** 11 new functions

## Summary

Add an opt-in CHROME mode to the stream-effects demo. Show real nameplate,
spinner, and status animations beside synthetic streaming text. Let users
inspect phase changes and motion suppression without a model connection.

## Scope and owners

This child belongs to the [CHROME index](2026-10-24-chrome-motion-demo-spec.md).
Change `scripts/demo_stream_effects.py` and its tests after approval.
Use its existing app and STREAM adapter, not another presentation library.
Keep `StreamPresentation` and its APPROVED spec unchanged.

The [STREAM demo](2026-10-24-stream-effects-demo-spec.md), SDE-1 through
SDE-3, retains source arrival, reveal, completion, looping, and export.
This child owns CHROME mode and its conditional controls. The
[thinking child](2026-10-24-thinking-motion-demo-spec.md) owns its widget
and retirement. Each child owns its tests and execution tasks.

Use production `AssistantNameplate`, `TitledRule`, `StatusBar`,
`SpinnerService`, `AgentLifecycleHooks`, `MotionService`, and shared clock
APIs. Keep production animation algorithms and defaults with their owners.
Add no copied effect, frame table, phase enum, timing formula, or channel.
Use existing theme resolution; add no skin picker or skin-format change.

This is an observational preview (user decision, 2026-10-24). Show and
report production policy failures; do not repair or conceal them. The
motion concept remains the policy owner. Demo acceptance measures faithful
presentation and reporting, not production policy compliance. Exclude
banners, overlays, tool blocks, provider/session creation,
archive storage, configuration export changes, and production pulse tuning.

## CMD-1 — Mount production CHROME under one host

### Problem

At the source revision, the demo owns only effect panes. Its SDE-1 planned
clock is suitable for shared scheduling, but its virtual-time pause/scale
contract cannot control nameplate deadlines that read `time.monotonic()`
(`widgets/nameplate.py:305–328`). `TitledRule.on_mount`
(`widgets/renderers.py:1046–1064`) reads a hidden app-level nameplate;
mounting an isolated visible nameplate misses the production display path.

### Fix

Add `--chrome` to the existing demo. Without the flag, retain SDE behavior.
With it, mount one hidden production nameplate, a visible auto-title
`TitledRule`, the spinner's production overlay/input-area arrangement, and
one `StatusBar`. Use the same mounted app, `MotionService`, and
`AnimationClock` as the STREAM panes. Do not create a second app policy
service or pre-register channels on behalf of widgets.

Initialize production theme and lifecycle-hook objects before mounting.
Expose the reactive app state that real watchers require: `agent_running`,
`command_running`, `status_phase`, `status_streaming`, and `status_error`.
Use the dependency map below for the demo's fixture state. These fields
describe a synthetic host, not a mock implementation of a production
service. Do not start the agent, IO service, archive, or production CLI.

Use the existing shared frame driver under FRAME_POLICY and tracked timer
cleanup from SDE-1/M-3. Call `SpinnerService.tick_spinner` through its real
status subscription; keep its overlay target and input placeholder behavior.
Use the frame sets selected by production theme resolution. The helix
helper has no production caller at this revision; do not advertise it as
an active spinner style or wire it solely for this preview.

In CHROME mode, use unscaled monotonic time for arrivals, reveal, effects,
and host scenes. Start unpaused at scale one. Disable pause and scale
controls and their bindings, with the visible reason: "CHROME preview uses
real time." Reject startup pause/scale options that request another mode.
Do not freeze only STREAM while CHROME keeps advancing. Keep restart,
burst, effect selection, and export subject to CMD-2 scene eligibility.
Ordinary STREAM mode retains SDE-1's pause and virtual-time controls.

Create a temporary demo profile before importing configuration readers.
Use production defaults and bundled theme data; copy no user profile,
credentials, session, or logs. Set preview-only options in that temporary
profile, including enabled nameplate effects and running pulse. Do not
add these choices to product defaults. Keep the profile alive until app
teardown finishes, then remove it.

### Standalone dependency map

Construct only the owners in this table, in the stated order. The demo owns
inert fixture fields and scheduling glue; production modules own algorithms,
configuration readers, frame sets, and widget initialization.

| Order / owner | Required host contract | Side effects and retirement |
| --- | --- | --- |
| 1. Launcher / `hermes_constants.get_hermes_home` | Parse flags before importing Hermes configuration or widgets. For CHROME, enter a `TemporaryDirectory`, set `HERMES_HOME` to it, and clear inherited `HERMES_SKIN` and `HERMES_DETERMINISTIC` for the preview process. Reject an existing context-local home override. | No user-profile copy or `.env` load. Restore changed environment values in `finally`; remove the directory after all app cleanup. Launcher tests use fresh processes, so imported profile state cannot leak between runs. |
| 2. Configuration / `hermes_cli.config.read_raw_config` | Write preview settings once before Hermes imports. Read using production readers; do not run config migration or installation helpers. `read_raw_config` keys its cache by path, modification time, and size (`config.py:4672–4707`). | Keep settings immutable during a run; put test overrides in the file before launch. A fresh process owns every cache. Cleanup removes only the temporary profile. |
| 3. Theme / `ThemeManager(app)` | Load the bundled `hermes` skin through `load_skin` under the isolated profile. Merge `css_variables` over Textual variables in the demo's `get_css_variables`; let the manager invalidate `_css_variables_cache`. Do not start hot reload. | Production skin resolution mutates process-local active-skin state and refreshes CSS/consumers. The separate preview process owns that state. Theme load failure fails the preview visibly. |
| 4. Hooks, motion, clock | Construct `AgentLifecycleHooks(app)`, `MotionService(app)`, and the SDE-owned clock before children mount. Expose them as `hooks`, `motion`, and `_anim_clock`. Initialize `_reduced_motion` through the SDE policy setup, not another environment reader. | The demo fires the named lifecycle hooks and tracks its driver/timers. Widgets own their subscriptions. Unmount children before stopping retained host handles; finish with `hooks.shutdown()`. |
| 5. Spinner / `SpinnerService(app)` | Construct `_svc_spinner`; provide `_frame_status_handles`, `_cached_input_area`, `_cached_spinner_overlay`, `_spinner_idx`, `_shimmer_tick`, and `_tool_start_time`. Start handles/caches empty, counters/time at zero. Keep `approval_state`, `clarify_state`, `sudo_state`, and `secret_state` at `None`; `spinner_label` holds only the scene label. Mount a Textual `Input` at `#input-area` with `_idle_placeholder`, and `Static` at `#spinner-overlay` in the production overlay arrangement. | Set frame selection through production `ThemeService._refresh_branding` after mount, with a real `ThemeService(app)` and the loaded skin. Missing composer/banner widgets are expected outside preview scope. Call `sync_frame_status` when running state changes and after mount. It owns all four status cadences (`spinner.py:41–62`), not only spinner ticks. Stop every retained status handle on retirement. |
| 6. Status diagnostics / `SpinnerService` | Set `_event_loop_probe`, `_worker_watcher`, `_frame_probe`, `_spinner_perf_alarm`, and `_duration_perf_alarm` to `None`; keep `fps_hud_visible` false. Supply an empty demo-owned `asyncio.Queue` as `_output_queue` for the queue probe. Bind the production `HermesApp._refresh_live_response_metrics` method with `_response_metrics_active=False`; its early return avoids `OutputPanel` access (`app.py:2058–2061`). Importing the class is allowed; constructing it is prohibited. | No diagnostics worker, IO producer, or response-metrics session starts. The actual status callbacks run against inert host state; no no-op replacement service counts as production behavior. |
| 7. Status / `StatusBar.on_mount` | Declare the reactive fields its watches name (`status_bar.py:715–746`), plus `status_cwd` and `status_attachment_count_hidden`. Use demo fixture values: empty strings for text, zero for counts/progress, false for booleans, and one for `session_count`; set `status_model` to `Demo`. `status_phase` starts at `Phase.IDLE`. Provide `_cfg` from the isolated profile and `_animations_enabled=True`. | These are synthetic fixture values, not copied product defaults. Do not install HermesApp's agent/watchers services. Widgets watch demo reactives directly. Nameplate transitions, error hooks, and frame-status synchronization use CMD-2's explicit host actions. |
| 8. Nameplate/title and optional thinking | Construct production widgets with production configuration readers/constructor defaults; enable only the stated preview options. Keep the nameplate hidden and link the visible auto-title rule through normal mounting. TMD owns thinking activation and replacement. | Mount/removal are geometry events under M-9. CMD-2 owns scene-triggered STREAM retirement and automatic Idle preservation. On host retirement, stop demo arrivals and invalidate the STREAM identity before awaiting child removal. Thinking-only removal uses TMD-2's separate identity and preserves the active STREAM run and pending arrivals. Retain real registration state for leak reporting; never erase a production leak to pass acceptance. |
| 9. Screen / `frame_screen._HermesScreen` (`frame_screen.py:26–48`) | Return `_HermesScreen(id="_default")` from `get_default_screen`. Bind the production `HermesApp._sync_frame_status` method to the host; the screen calls it after each layout, together with `AnimationClock.visibility_changed()`. Its suspend and resume handlers also call `visibility_changed()`. | Without these layout notifications, a decoration subscription created before the first layout (the nameplate's) stays ineligible until another owner reports visibility (CMD-T2 evidence). The screen holds no retained work of its own. |

The map resolves CMD-O2 at the design level. CMD-1-AC1 verifies it at runtime;
an unexpected required field is a failed host check, not permission to start
excluded services. Report such a gap before expanding implementation scope.

### Acceptance criteria

CMD-1-AC1: Launch both flag states through the real parser and mounted app.
In CHROME mode, require production widget/service types, the hidden
nameplate's visible title output, one shared clock, and no timer fallback.
Require disabled pause/scale actions with the stated reason. Without the
flag, require the SDE pause/scale behavior. Construction guards must fail on agent,
CLI, provider, or archive construction; production class imports for the
dependency map remain allowed. Record commands, Python/Textual
versions, revision, and subscription counts in this child's evidence table.

CMD-1-AC2: Use a synthetic external profile containing sentinel settings and
a sentinel credential string. Start and quit the demo through its launcher.
Require a separate temporary profile, unchanged external bytes, no sentinel
in demo output/evidence, and removed temporary files. Verify representative
configuration readers resolve that temporary profile. Record the isolated
launch procedure and filesystem assertions here; use no real credential.

### Tests (4)

- `test_cmd_real_widgets_share_one_clock` — prevents a copied preview engine.
- `test_cmd_realtime_mode_preserves_stream_only_pause_controls` — prevents
  partial pause and changed ordinary STREAM behavior.
- `test_cmd_profile_isolation_preserves_external_files` — prevents user writes.
- `test_cmd_chrome_arrangement_matches_production_css` — prevents a misplaced
  spinner or a visible nameplate.

## CMD-2 — Show coordinated phase transitions

### Problem

`SpinnerService.tick_spinner` (`services/spinner.py:65–77`) suppresses its
overlay during streaming. `StatusBar` (`widgets/status_bar.py:757–787`)
switches between running pulse and streaming shimmer. Nameplate phase
watching (`widgets/nameplate.py:838–857`) pauses the reasoning pulse for
tool execution and streaming. Independent animation thumbnails miss these
handoffs and can imply that all motion runs together.

### Fix

Add a scene selector using existing `agent_phase.Phase` values. Apply scene
changes on the event loop. When the user selects a scene away from Streaming
or its finishing/preview state, retire the previous STREAM run and invalidate
its queued callbacks through the SDE owner before applying that scene.
Do not infer scene completion from decorative renderer demand.

Use this table as the demo's scene contract. "Running" means
`agent_running`; `command_running` stays false. Labels are synthetic.
CHROME starts in Idle with no STREAM run; the STREAM panes stay empty until
the user selects Streaming.

| Scene | Host state and source action | Production presentation |
| --- | --- | --- |
| Idle | Phase.IDLE; running/streaming false; no active arrival run; clear error | Nameplate returns to idle; spinner hidden; running pulse stops |
| Reasoning | Phase.REASONING; running true; streaming false; no arrivals | Active nameplate and production spinner/status treatment |
| Tool | Phase.TOOL_EXEC; running true; streaming false; synthetic tool label | Nameplate's existing tool response; production spinner/status treatment |
| Streaming | Phase.STREAMING; running/streaming true; restart the selected SDE input | Spinner hidden; status switches to streaming treatment; nameplate uses its existing response |
| Error | Phase.ERROR; running/streaming false; retire source; set synthetic error | Existing error hooks and static error text; no running spinner |

Set reactive state, call `transition_to_active` or `transition_to_idle` at
the turn boundary, and fire existing error-set/clear hooks when the error
changes. Do not invoke private tick functions or assign widget animation
state. Use the existing hook names and `Phase` values; add no overlay signal.

When the SDE run finishes reveal, return host phase to Idle while preserving
the STREAM identity and its finite-finish or continuous-preview callbacks.
SDE-2 retains control of that work; this automatic Idle is not an explicit
scene selection. An SDE automatic
restart enters Streaming again. Restart and burst are enabled only in the
Streaming scene or its SDE finishing/preview state. Other scenes show the
controls disabled. Apply the same eligibility to every control whose SDE
handler rebuilds or restarts panes: effect/comparison selection, preset/text,
arrival/typewriter settings, and effect parameters. Disable their widgets
and bindings outside Streaming or its finishing/preview state. Selecting
Streaming starts a new run. The finish-created Idle state retains its SDE
finishing/preview identity; manually selecting another scene clears it.
Export stays
available and retains SDE-3's STREAM settings only.

Nameplate startup and configured idle beats remain production behavior.
Add an explicit glitch action that calls `glitch_idle()` in Idle or
`glitch()` in Reasoning. Disable it in other scenes, during a transition,
or when production glitch settings deny it. Do not promise perpetual
stillness while idle beats are enabled;
label them as an optional production effect under motion design-voice drift.
The observational scope includes that drift; it grants no concept exception.

### Acceptance criteria

CMD-2-AC1: Through mounted controls, select Idle, Reasoning, Tool, Streaming,
Error, then Idle. Require the table's state, visible title, spinner handoff,
static error text, and cleared error. In Streaming, verify spinner output
stays absent and status pulse stops. Check restarting controls are disabled
in other scenes and cannot admit arrivals through bindings. Trigger glitch
through its action.
Record observed production output and callback calls here; copying a glyph
into a demo label does not satisfy this criterion.

CMD-2-AC2: With pending reveal, select Tool and then Streaming. Deliver an
old-run callback after replacement. Require no old-run text or paint, one
new run, and SDE canonical promotion/retirement behavior. Complete a finite
run and a continuous run; require an unchanged STREAM generation at automatic
Idle and continued finite finishing or continuous paint under SDE-2's finish
and loop rules. Record generations and sampled output.

### Tests (3)

- `test_cmd_phase_scenes_drive_production_handoffs` — prevents competing
  spinner and streaming indicators.
- `test_cmd_scene_replacement_rejects_old_stream_callbacks` — prevents replay.
- `test_cmd_glitch_action_uses_nameplate_lifecycle` — prevents a copied effect.

## CMD-3 — Verify policy, retirement, and terminal output

### Problem

Motion concept D-2/D-8/D-9 records channel-set accounting and CHROME gate
drift. A demo-local gate or replacement widget can conceal these problems.
Headless checks cannot establish visible motion or terminal cleanup.
The [policy repair index](2026-10-24-chrome-motion-policy-repair-spec.md)
owns proposed production repairs independently of demo acceptance.

### Fix

The [policy report child](2026-10-24-chrome-motion-demo-report-spec.md)
owns the report rows, recorders, compliance rules, row display, and
CMR-1-AC1 (formerly CMD-3-AC1). This section owns the controls, layout,
retirement, failure, and terminal checks. Citations in this section refer
to `34f02847fbb`.

#### Layout and controls

The main column holds, in order: `#scene`, `#scene-note`,
`#chrome-widgets`, `#chrome-time`, `#policy-summary`, `#chrome-failure`,
`#status`, and `#grid`. `#chrome-widgets` holds the nameplate,
`#chrome-rule`, the thinking widget when TMD-1 mounts one, `#input-row`,
and `#status-bar`, in that order. The sidebar starts with a "Motion
policy" section that holds `#in-budget` and the report rows. When the
terminal is narrower than 120 columns, the sidebar is 36 columns wide;
otherwise it keeps the SDE width.

CHROME mode sets `AUTO_FOCUS = None`, so no widget has focus at start or
after a screen resumes. `i` focuses `#input-area` and `u` focuses
`#in-budget`; Escape in either input removes focus, so letter keys reach
the app bindings. `m` toggles `#reduced-motion`. F1 to F5 are non-priority
app bindings that call `select_scene` for Idle, Reasoning, Tool, Streaming,
and Error, also while an input has focus.

Keep the `#reduced-motion` checkbox; it calls
`MotionService.set_reduced_motion`. On submit or blur, `#in-budget` passes
its parsed integer to `MotionService.set_budget` and shows the resulting
`motion._budget` as the effective budget. `set_budget` owns the range; add
no slider or copied bounds. A value that is not an integer shows a notice
and changes nothing. Both controls are in `_SCENE_FREE`.

#### Retirement

Required text, phase/error labels, and STREAM admission remain live while
decoration is denied. Demo-owned work is the frame driver and debounce
timers, STREAM subscriptions and reservations, the `CURSOR` registration,
the recorders, and hooks that the demo registers. Production-owned work is
every other clock handle, `_active` entry, and hook registration.

Read counts read-only. Count clock handles once each, by owner type from
`_metadata[sid].owner()` (`none` when absent) and callback name from
`_sub_names`; `_frame_status_handles` entries are clock handles. Count
hooks by transition and registration name from `_registrations`, with
`_owner_id`; count `_active` by channel. An Idle count is taken when the
nameplate `_timer` is `None` and no idle beat is active, waiting at most 10
seconds; otherwise it is `unverified`. The mount baseline is the count
before any child mounts. The Idle baseline is the first Idle count after
mount.

`p` replaces the preview. It selects Idle, which retires the STREAM run
under CMD-2, and removes the thinking widget through TMD-2 when one
exists. It keeps strong references to the removed widgets, awaits removal
of `#chrome-widgets`, and sets `_cached_input_area` and
`_cached_spinner_overlay` to `None`. If a clock handle or hook registration
still names a removed widget, by identity or by `id()`, `p` reports that
owner and count, shows the failure notice, and mounts no replacement.
After a refused `p`, every key and control except `q` and `ctrl+q` is
disabled until quit: `check_action` returns False for those bindings
without querying removed widgets, every sidebar and main-column control
gets `disabled=True`, and `action_quit` skips its Idle selection.
Otherwise it drops the references, mounts a new container before `#chrome-time`, and calls
`ThemeService._refresh_branding` and `sync_frame_status`.

`h` hides the preview. It does not retire the STREAM run. It retires the
thinking widget through TMD-2 when one exists, then pushes a demo-owned
`ModalScreen` with an opaque `$background` that adds only an `h` binding
to the inherited `Screen` bindings and shows "Preview hidden; press h to
restore". Non-priority app bindings, including F1 to F5, do not run while
it shows; priority bindings (`ctrl+q`, `ctrl+p`) still run, and `ctrl+q`
quits through `action_quit`. Host actions, including the automatic Idle,
query widgets through the app, which resolves on `App.default_screen`
(`textual/app.py:941–956`), so a failure notice shown while hidden
appears after restore. `h` on that screen pops it. After restore,
thinking stays retired until the next Reasoning selection. `_HermesScreen`
suspend and resume call `visibility_changed()` (`frame_screen.py:40–48`);
CMR-1 rule V6 reports eligibility while hidden.

`ChromeMotionDemo.action_quit` selects Idle through the unguarded Idle
path, stops demo-owned work, and then calls `App.action_quit`. At the start
of `ChromeMotionDemo.on_unmount`, after Textual unmounts the children and
before dependency-map row 5 stops `_frame_status_handles`,
`_anim_clock.dispose()`, and `hooks.shutdown()`, the demo takes the quit
snapshot without the wait rule. After the app exits, `main` prints one
stderr line for each snapshot count above the mount baseline: owner type
and callback name for a handle, transition and registration name for a
hook, or channel for `_active`, each with both counts. Restore the input
placeholder and terminal input. Never clear shared sets or stop production
handles to conceal a leak.

#### Failure

A guard wraps each demo-owned host entry point: `frame`, `select_scene`,
`p`, `h`, and the budget commit. `i`, `u`, `m`, and `n` call one production
or Textual method each and stay unguarded. On an exception, the guard
calls `_log.exception`, shows a static `#chrome-failure` notice ("Preview
failed: <exception type>; see log for traceback."), and calls the
unguarded Idle path once. The guard disables no control; CMD-2 eligibility
applies in Idle. The notice stays until the next scene selection by the
user. If the Idle path raises, or a second failure occurs before that
selection, the guard logs it, stops the frame driver, and keeps the
notice; the next user scene selection restarts the driver and clears the
notice. Tests inject a failure by making a demo-owned method raise once;
the demo has no failure-injection option.

### Acceptance criteria

CMD-3-AC4: Mount at 160x48 and 100x30. Require the stated main-column and
`#chrome-widgets` order, sidebar width 36 at 100 columns and the SDE width
at 160, no focused widget at start and after `h` twice, F2 selecting
Reasoning while `#input-area` has focus, `m` toggling reduced motion,
`2` committed in `#in-budget` showing effective budget 2, and a notice
with an unchanged budget for `x`.

CMD-3-AC2: Run these steps in order: Idle baseline; `p`; `h` twice;
resize from 160x48 to 80x24; F3 with one failure injected into
`select_scene`; F2; commit 2 in `#in-budget`; F1 and an Idle count; quit.
Require that no callback from a retired widget paints into its
replacement, that the log holds the exception traceback, that the
`#chrome-failure` notice shows after the injected failure and is absent
after F2, that during `h` the report's V6 result matches the recorded
handle eligibility, that F2 selects Reasoning, that the budget shows 2,
and that demo-owned Idle counts equal the Idle baseline. In a separate
mount, inject one clock handle whose owner is a widget inside
`#chrome-widgets`, then press `p`; require the failure notice, no
replacement container, every control disabled, and a zero exit on `q`. Record
the quit snapshot and the mount baseline; require one stderr line for each
snapshot count above the mount baseline and none otherwise. Record owned
handles, hooks, channels, and the procedure.

CMD-3-AC3: In a real pseudo-terminal (PTY) inside tmux on a dedicated
socket, run the CMD-2 scene sequence with F1 to F5 at 80x24 and 160x48,
and resize between them. Send each key with its own `send-keys` call, and
wait 0.5 seconds after Escape. After the scene matrix, at 160x48, press
F2 and then the case (c) keys `m`, `u`, `1`, Enter, and Escape; then run
the `i` typing and quit steps. Capture the pane with `capture-pane -e`
after each step. The `#input-row` line is the row that a headless mount
at the same size, scene, and flags gives `#input-row`. Require:

- the scene label, the nameplate title, and the status bar's `Demo` model
  label (Idle), phase word (Reasoning, Tool), or error text (Error) appear
  untruncated;
- in Reasoning and Tool, the `#input-row` line shows one spinner overlay,
  and in Tool it contains `demo_tool` once;
- in Streaming, Idle, and Error, the `#input-row` line shows no spinner
  frame, and in Idle it shows the visible prefix of the input placeholder;
- the title row's style sequences differ between two captures 1 second
  apart in Reasoning;
- in Idle, the title row of one of four captures at 50 ms intervals after
  `n` differs from the title row of the capture before `n`;
- after the case (c) keys, the start gate, gate, reg, compliance, and
  drift values of each report row equal those of a headless mount at
  160x48 given the same keys and resizes from launch;
- text typed after `i` appears in the input row;
- after Escape and `q`, the demo exits zero and `stty -g` output equals its
  value before launch.

Spinner frames are the set that a headless mount of the same profile
selects. Record OS, tmux and Textual versions, revision, settings,
commands, and the capture files. Visual glyph rendering in a graphical
terminal is a manual check; mark it unverified if it does not run. This
establishes appearance, not production performance.

### Tests (4)

- `test_cmd_layout_and_controls_follow_scene_keys` — prevents controls that
  the terminal procedure cannot reach; covers CMD-3-AC4.
- `test_cmd_retirement_releases_owned_resources` — prevents idle work leaks;
  covers the replacement, refused replacement, hidden-screen, resize,
  count, and quit steps of CMD-3-AC2.
- `test_cmd_failure_is_visible_and_logged` — prevents a silent dead preview;
  covers the failure, F2, and budget steps of CMD-3-AC2.
- `test_cmd_terminal_scene_matrix` — owns the tmux procedure of CMD-3-AC3.
  If `tmux` is not installed, the test skips with that reason and
  CMD-3-AC3 stays unverified.

## Implementation order

This child owns host execution. Drafting and approval authorize no code.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMD-T1 | CMD-1-AC1/AC2 | SDE-T4; approval and implementation authority | Add the optional isolated host and controls. | complete | Four named tests verify actual owners, timing, arrangement, and profile isolation. | 2026-10-24: Three tests pass alone; the 154-test targeted set passes with a CSS copy check; see [CMD-T1 evidence](chrome-motion-demo-verification/cmd-t1/SUMMARY.md). Next: CMD-T2 scenes; the scene actions must hide the spinner overlay and restore the input placeholder at turn end, as `HermesApp.watch_agent_running` does. |
| CMD-T2 | CMD-2-AC1/AC2 | CMD-T1 | Add phase scenes and production handoffs. | complete | Three scene tests pass with stale callbacks rejected. | 2026-10-24: Three tests pass alone; 5 of 5 mutations fail them; the targeted set passes, 157 tests, 0 skipped, after a fix to a race in the new glitch test; see [CMD-T2 evidence](chrome-motion-demo-verification/cmd-t2/SUMMARY.md). Next: CMD-T3. Dependency-map row 9 records the production `_HermesScreen` that CMD-T2 added. |
| CMD-T3 | CMD-3-AC4 | CMD-T2; re-approval of the 2026-10-24 CMD-3 amendment; implementation authority | Add the layout, focus rules, scene and control keys, `#in-budget`, and `#policy-summary` placement. | complete | The CMD-3-AC4 test passes; the CMD-1 and CMD-2 tests pass again after the layout change. | 2026-10-24: CMD-3-AC4 passes alone at both sizes; the final five-file set passes 158 tests, 0 skipped. CMD-1/CMD-2 evidence is renewed. See [CMD-T3 evidence](chrome-motion-demo-verification/cmd-t3/SUMMARY.md). Next: CMR-T1, then CMD-T4. |
| CMD-T4 | CMD-3-AC2 and CMD-3-AC3 | CMR-T1 in the [report child](2026-10-24-chrome-motion-demo-report-spec.md) | Add replacement, the hidden screen, the quit snapshot, and the failure guard; run the terminal procedure. | complete | Three named tests pass, with every terminal case observed or marked unverified. | 2026-10-24: Retirement, failure, and tmux tests pass alone and in the 164-test set. Resource counts, 37 captures, and the graphical check left unverified are in [CMD-T4 evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md). |

After authority, run the following set once before and once after the host
change. The baseline runs before the task's tests exist. Run each new test alone between
those passes. Follow repository CPU, memory, swap, and serial-run limits.
Do not run the whole TUI directory. Select additional owners only if code
changes expand beyond this script; such repairs require their own scope.

```bash
scripts/run_tests.sh tests/tui/test_demo_chrome_motion.py tests/tui/test_demo_stream_effects.py tests/tui/test_nameplate.py tests/tui/test_nameplate_thinking.py tests/tui/test_polish_animation.py -q
```

## Verification evidence

Source inspection supplies problem locations only. It proves no acceptance.

| Criterion | Result | Tested revision and changes | Environment | Command or procedure | Evidence and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMD-1-AC1 | passed | Working tree on `f7f9cfb7431`; host in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set | Mounted launch, shared clock, disabled pause/scale, and construction guards; [CMD-T1 evidence](chrome-motion-demo-verification/cmd-t1/SUMMARY.md) | CMD-T2 made the startup row of the CMD-T1 subscription table stale: CHROME now starts in Idle with no STREAM run. The four CMD-1 test functions, including the arrangement test, passed again in CMD-T2 run 2. Renewed by the 158-test CMD-T3 final set; see [CMD-T3 evidence](chrome-motion-demo-verification/cmd-t3/SUMMARY.md). |
| CMD-1-AC2 | passed | Working tree on `f7f9cfb7431`; host in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set | PTY launcher with synthetic external profile and sentinel credential; [CMD-T1 evidence](chrome-motion-demo-verification/cmd-t1/SUMMARY.md) | None for this criterion. Renewed by the 158-test CMD-T3 final set; see [CMD-T3 evidence](chrome-motion-demo-verification/cmd-t3/SUMMARY.md). |
| CMD-2-AC1 | passed | Working tree on `97f70f9249f`; scenes in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set and `cmd-t2/observe_scenes.py` | Scene outputs, hook calls, disabled controls, and glitch calls; [CMD-T2 evidence](chrome-motion-demo-verification/cmd-t2/SUMMARY.md) | None for this criterion. Renewed by the 158-test CMD-T3 final set; see [CMD-T3 evidence](chrome-motion-demo-verification/cmd-t3/SUMMARY.md). |
| CMD-2-AC2 | passed | Working tree on `97f70f9249f`; scenes in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set and `cmd-t2/observe_scenes.py` | Generations 1 to 4, rejected old callback, finite and continuous automatic Idle; [CMD-T2 evidence](chrome-motion-demo-verification/cmd-t2/SUMMARY.md) | None for this criterion. Renewed by the 158-test CMD-T3 final set; see [CMD-T3 evidence](chrome-motion-demo-verification/cmd-t3/SUMMARY.md). |
| CMD-3-AC4 | passed | Working tree on `be3d425aaa1`; demo script and its test | Linux, Python 3.11.13, Textual 8.2.8; bounded serial run | Named test alone and five-file set | Both sizes and keys pass; [CMD-T3 evidence](chrome-motion-demo-verification/cmd-t3/SUMMARY.md) | No skipped check for this criterion. |
| CMD-3-AC2 | passed | Working tree on `453f0ce5c10`; demo and tests | Linux, Python 3.11.13, Textual 8.2.8; bounded serial run | Named retirement and failure tests; final set | Counts, refused replacement, traceback, recovery, and quit pass; [CMD-T4 evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md) | No skipped check for this criterion. |
| CMD-3-AC3 | unverified | Working tree on `453f0ce5c10`; demo and tests | tmux 3.4, xterm-256color, 80x24 and 160x48 | Named terminal test in dedicated socket | PTY scene, resize, policy comparison, typing, exit, and terminal settings pass; [CMD-T4 evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md) | Graphical-terminal glyph rendering has not run. |

## Rollout and recovery

This adds no deployment or durable-data migration. Keep CHROME opt-in.
If host acceptance fails, leave the flag unavailable and retain ordinary
STREAM mode. Revert the host integration independently of the library.
Preserve temporary-profile cleanup on failure and normal exit.

## Open decisions

None. CMD-O1 resolves through the user's 2026-10-24 observational-scope
decision: show and report production policy failures, including idle-beat
design-voice drift. The policy repair index owns proposed repairs and any
concept decision; it does not block this demo. CMD-O2 resolves through the
standalone dependency map. Runtime verification remains unverified.

## Change control

Keep this child DRAFT until its focused review has zero unresolved findings.
Do not change concepts or production code during spec work. Behavior changes
invalidate affected criterion evidence. Approval and explicit implementation
authority remain separate. The thinking child can be removed independently.

The 2026-10-24 CMD-3 amendment changes the CHROME layout, focus, and keys,
so the CMD-1 and CMD-2 evidence rows are stale until CMD-T3 reruns their
tests. The amendment also records dependency-map row 9 and the Idle start
scene, which CMD-T2 already implements.

## Implementation result — 2026-10-24

CMD-T1 through CMD-T4 are complete on `dev`; the 164-test targeted set
renews the previously passing criteria. CMD-3-AC3 retains an explicit
unverified graphical-terminal check. The policy report child passes its
own criterion. See [final evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md)
for commands, environment, observations, and checks not run. The thinking
child remains separate work. No production motion repair is included.
