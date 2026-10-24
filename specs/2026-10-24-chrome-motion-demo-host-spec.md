# CHROME motion demo: host and phase scenes

**Status:** APPROVED
**Implementation:** in progress (CMD-T1 and CMD-T2 complete)
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `d70e3c229a27bf32fd2313358315730871fb3d3e`
**Concept owners:** [Motion](../docs/motion-concept.md), CHROME owners,
design voice, M-1 through M-5, M-7, and M-9
**Addresses:** CMD-1, CMD-2, CMD-3
**Test file:** `tests/tui/test_demo_chrome_motion.py` (new)
**Estimated tests:** 10 new functions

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

### Tests (3)

- `test_cmd_real_widgets_share_one_clock` — prevents a copied preview engine.
- `test_cmd_realtime_mode_preserves_stream_only_pause_controls` — prevents
  partial pause and changed ordinary STREAM behavior.
- `test_cmd_profile_isolation_preserves_external_files` — prevents user writes.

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

Expose the existing demo reduced-motion control and a budget control that
calls `MotionService.set_budget`; use its defined range without copying it.
Show selected scene, motion setting, and observed channel registrations.
Call `set_reduced_motion` for changes. Use real policy outcomes and report
failed gates visibly; never patch `should_animate` or relabel a channel.
For each surface, display its real channel/tier, start-gate call, current
gate result, observed registration, and whether sampled output changes.
When production declares no channel or tier, show `not declared`; when it
starts without a gate call, show `not called`. Never infer a channel/tier
or call a substitute gate. Keep subscription and output observations even
when admission metadata is absent. A missing start gate is an M-2 violation,
including the status streaming subscription under D-8.
Gate results are `allowed`, `denied`, or `unverified`; use `unverified` when
no declared channel/tier supports a query. Compliance results are `observed`,
`violation`, or `unverified`. Compare actual start/registration behavior
with M-1/M-2, not only a later gate query: a registered channel can deny
itself under D-9. Sample real output and retained handles on the shared
clock; rendering reads the retained report only. Missing observations stay
unverified. Record each violation's surface, scene, policy settings, and
motion-concept drift ID where known. A production failure passes demo
acceptance only when the preview reports it accurately. A hidden,
fabricated, or incorrectly passing report fails demo acceptance.

Required text, phase/error labels, and STREAM admission remain live while
decoration is denied. On scene replacement, hidden-screen retirement, or
quit, stop demo-owned work and use production widget/service cleanup.
Restore the input placeholder and terminal input. Release all demo-owned
subscriptions and hooks. Report production-owned registration or handle
leaks with their owner and before/after counts. Never clear shared sets to
conceal a leak. Await removal before mounting replacement widgets. If a
production callback survives removal, stop that preview and report it;
never let it address a replacement. Unexpected host failures log a
traceback, show a
static failure notice, and retire the affected preview before another run.

### Acceptance criteria

CMD-3-AC1: In each CMD-2 scene, toggle reduced motion during active work,
then restore it. Exercise the policy owner's minimum budget with competing
CHROME/STREAM work. Require accurate host phase/error labels and accepted
STREAM text. Record real motion, gate queries, registrations, and retained
work separately. Require each observed M-1/M-2 violation to appear visibly
and in evidence, including D-8/D-9 when reproduced. A failed production
policy guarantee is a reported observation, not a demo-approval blocker.
For status streaming without declared admission metadata, require
`not declared` channel/tier, `not called` start gate, an `unverified` gate
result, and a visible M-2/D-8 violation. Retain the actual subscription
and sampled-output observations in the same report.
An omitted or false report fails this criterion; an unmeasured case remains
unverified. Do not require an already repaired widget to reproduce drift.

CMD-3-AC2: Replace the preview, hide its screen, restore it, resize, inject
one host callback failure, and quit. Require retired callbacks to make no
paint into replacement widgets, exception traceback evidence, and
demo-owned counts returning to baseline. Record production-owned counts
separately; require visible leak reports if those counts do not return.
Check controls remain usable after the recoverable host failure. Record
owned handles, hooks, channels, and the error procedure.

CMD-3-AC3: In a real pseudo-terminal (PTY), run the CMD-2 scene sequence
at 80x24 and 160x48, then resize between them. Observe nameplate movement,
spinner/status handoff, reduced-motion observations and host labels, glitch, focused input
editing, and quit. Record OS, terminal, Textual version, revision, settings,
commands, and recordings. Require readable text, no duplicate spinner,
no stale overlay, and restored terminal input. Mark every unobserved case
unverified. This establishes appearance, not production performance.

### Tests (4)

- `test_cmd_policy_failures_are_reported_without_bypass` — prevents false compliance claims.
- `test_cmd_retirement_releases_owned_resources` — prevents idle work leaks.
- `test_cmd_failure_is_visible_and_logged` — prevents a silent dead preview.
- `test_cmd_terminal_scene_matrix` — owns the opt-in real-PTY procedure.

## Implementation order

This child owns host execution. Drafting and approval authorize no code.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMD-T1 | CMD-1-AC1/AC2 | SDE-T4; approval and implementation authority | Add the optional isolated host and controls. | complete | Three named tests verify actual owners, timing, and profile isolation. | 2026-10-24: Three tests pass alone; the 154-test targeted set passes with a CSS copy check; see [CMD-T1 evidence](chrome-motion-demo-verification/cmd-t1/SUMMARY.md). Next: CMD-T2 scenes; the scene actions must hide the spinner overlay and restore the input placeholder at turn end, as `HermesApp.watch_agent_running` does. |
| CMD-T2 | CMD-2-AC1/AC2 | CMD-T1 | Add phase scenes and production handoffs. | complete | Three scene tests pass with stale callbacks rejected. | 2026-10-24: Three tests pass alone; 5 of 5 mutations fail them; the targeted set passes, 157 tests, 0 skipped, after a fix to a race in the new glitch test; see [CMD-T2 evidence](chrome-motion-demo-verification/cmd-t2/SUMMARY.md). Next: CMD-T3. The host now uses the production `_HermesScreen`, which the dependency map does not list; the map needs an update. |
| CMD-T3 | CMD-3-AC1 through CMD-3-AC3 | CMD-T2 | Verify policy, cleanup, failure, and terminal cases. | pending | Four checks pass, with every terminal case observed. | Record each resource and policy result. |

After authority, run the following set once before and once after the host
change; omit the new file from baseline. Run each new test alone between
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
| CMD-1-AC1 | passed | Working tree on `f7f9cfb7431`; host in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set | Mounted launch, shared clock, disabled pause/scale, and construction guards; [CMD-T1 evidence](chrome-motion-demo-verification/cmd-t1/SUMMARY.md) | CMD-T2 made the startup row of the CMD-T1 subscription table stale: CHROME now starts in Idle with no STREAM run. The three CMD-1 tests passed again in CMD-T2 run 2. |
| CMD-1-AC2 | passed | Working tree on `f7f9cfb7431`; host in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set | PTY launcher with synthetic external profile and sentinel credential; [CMD-T1 evidence](chrome-motion-demo-verification/cmd-t1/SUMMARY.md) | None for this criterion. |
| CMD-2-AC1 | passed | Working tree on `97f70f9249f`; scenes in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set and `cmd-t2/observe_scenes.py` | Scene outputs, hook calls, disabled controls, and glitch calls; [CMD-T2 evidence](chrome-motion-demo-verification/cmd-t2/SUMMARY.md) | None for this criterion. |
| CMD-2-AC2 | passed | Working tree on `97f70f9249f`; scenes in `scripts/demo_stream_effects.py` | Linux 6.8.0, Python 3.11.13, Textual 8.2.8; 1 CPU, 4 GiB, no swap, Nice 19, idle I/O, serial | `scripts/run_tests.sh` targeted set and `cmd-t2/observe_scenes.py` | Generations 1 to 4, rejected old callback, finite and continuous automatic Idle; [CMD-T2 evidence](chrome-motion-demo-verification/cmd-t2/SUMMARY.md) | None for this criterion. |
| CMD-3-AC1 | unverified | No implementation | Not run | Reduced-motion/budget matrix | Known drift, not runtime evidence | Observe and report each policy outcome. |
| CMD-3-AC2 | unverified | No implementation | Not run | Retirement/failure matrix | No runtime evidence | Record baseline resource counts. |
| CMD-3-AC3 | unverified | No implementation | Not run | Real-PTY scene matrix | No terminal evidence | Record both sizes and resize. |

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
