# CHROME motion demo: host and phase scenes

**Status:** DRAFT
**Implementation:** not started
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

Known drift remains an approval blocker, not permission to repair production
code. Exclude banners, overlays, tool blocks, provider/session creation,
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
Initialize remaining service dependencies from their production owners;
CMD-O2 requires an exact dependency map before approval. Do not start the
agent, IO service, archive, or production CLI to satisfy missing fields.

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
add these choices to product defaults. Resolve the profile's lifetime and
configuration caches under CMD-O2. Remove the temporary data after cleanup.

### Acceptance criteria

CMD-1-AC1: Launch both flag states through the real parser and mounted app.
In CHROME mode, require production widget/service types, the hidden
nameplate's visible title output, one shared clock, and no timer fallback.
Require disabled pause/scale actions with the stated reason. Without the
flag, require the SDE pause/scale behavior. Import guards must fail on agent,
CLI, provider, or archive construction. Record commands, Python/Textual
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
changes on the event loop. Retire the previous STREAM run before changing
away from Streaming; invalidate its queued callbacks through the SDE owner.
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

When the SDE run finishes reveal, return host phase to Idle while SDE-2
retains control of finite settling or continuous preview. An SDE automatic
restart enters Streaming again. Restart and burst are enabled only in the
Streaming scene or its SDE finishing/preview state. Other scenes show the
controls disabled. Selecting Streaming starts a new run. Export stays
available and retains SDE-3's STREAM settings only.

Nameplate startup and configured idle beats remain production behavior.
Add an explicit glitch action that calls `glitch_idle()` in Idle or
`glitch()` in Reasoning. Disable it in other scenes, during a transition,
or when production glitch settings deny it. Do not promise perpetual
stillness while idle beats are enabled;
label them as an optional production effect under motion design-voice drift.

### Acceptance criteria

CMD-2-AC1: Through mounted controls, select Idle, Reasoning, Tool, Streaming,
Error, then Idle. Require the table's state, visible title, spinner handoff,
static error text, and cleared error. In Streaming, verify spinner output
stays absent and status pulse stops. Trigger glitch through its action.
Record observed production output and callback calls here; copying a glyph
into a demo label does not satisfy this criterion.

CMD-2-AC2: With pending reveal, select Tool and then Streaming. Deliver an
old-run callback after replacement. Require no old-run text or paint, one
new run, and SDE canonical promotion/retirement behavior. Complete a finite
run and a continuous run; require the scene transition above while SDE-2
keeps its own finish and loop rules. Record generations and sampled output.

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

### Fix

Expose the existing demo reduced-motion control and a budget control that
calls `MotionService.set_budget`; use its defined range without copying it.
Show selected scene, motion setting, and observed channel registrations.
Call `set_reduced_motion` for changes. Use real policy outcomes and report
failed gates visibly; never patch `should_animate` or relabel a channel.
Resolve CMD-O1 before approval of the expected policy behavior below.

Required text, phase/error labels, and STREAM admission remain live while
decoration is denied. On scene replacement, hidden-screen retirement, or
quit, stop demo-owned work and use production widget/service cleanup.
Restore the input placeholder and terminal input. Release all app-owned
subscriptions, hooks, and channel registrations; do not clear shared sets
to conceal an owner leak. Unexpected failures log a traceback, show a
static failure notice, and retire the affected preview before another run.

### Acceptance criteria

CMD-3-AC1: In each CMD-2 scene, toggle reduced motion during active work,
then restore it. Exercise the policy owner's minimum budget with competing
CHROME/STREAM work. Require accurate static labels and accepted text,
decoration only when its real gate permits it, no stale callback paint, and
no hidden registration leak. Record each outcome separately. A production
gate violation is failed evidence and a CMD-O1 blocker, not an allowed skip.

CMD-3-AC2: Replace the preview, hide its screen, restore it, resize, inject
one host callback failure, and quit. Require retired callbacks to make no
paint, exception traceback evidence, and resource counts returning to their
pre-preview baseline. Check controls remain usable after the recoverable
failure. Record owned handles, hooks, channels, and the error procedure.

CMD-3-AC3: In a real pseudo-terminal (PTY), run the CMD-2 scene sequence
at 80x24 and 160x48, then resize between them. Observe nameplate movement,
spinner/status handoff, reduced-motion static labels, glitch, focused input
editing, and quit. Record OS, terminal, Textual version, revision, settings,
commands, and recordings. Require readable text, no duplicate spinner,
no stale overlay, and restored terminal input. Mark every unobserved case
unverified. This establishes appearance, not production performance.

### Tests (4)

- `test_cmd_policy_denial_keeps_static_state_and_text` — preserves information.
- `test_cmd_retirement_releases_owned_resources` — prevents idle work leaks.
- `test_cmd_failure_is_visible_and_logged` — prevents a silent dead preview.
- `test_cmd_terminal_scene_matrix` — owns the opt-in real-PTY procedure.

## Implementation order

This child owns host execution. Drafting and approval authorize no code.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMD-T1 | CMD-1-AC1/AC2 | SDE-T4; CMD-O1/CMD-O2 resolved; approval and implementation authority | Add the optional isolated host and controls. | pending | Three named tests verify actual owners, timing, and profile isolation. | Resolve blockers, then record bounded baseline. |
| CMD-T2 | CMD-2-AC1/AC2 | CMD-T1 | Add phase scenes and production handoffs. | pending | Three scene tests pass with stale callbacks rejected. | Record generation and source observations. |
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
| CMD-1-AC1 | unverified | No implementation | Not run | Mounted launch and timing checks | No runtime evidence | Resolve CMD-O2 and implement. |
| CMD-1-AC2 | unverified | No implementation | Not run | Isolated launcher fixture | No runtime evidence | Verify profile and cache isolation. |
| CMD-2-AC1 | unverified | No implementation | Not run | Mounted scene sequence | No runtime evidence | Verify actual production output. |
| CMD-2-AC2 | unverified | No implementation | Not run | Replacement and SDE completion | No runtime evidence | Observe generations and callbacks. |
| CMD-3-AC1 | unverified | No implementation | Not run | Reduced-motion/budget matrix | Known drift, not runtime evidence | Resolve CMD-O1. |
| CMD-3-AC2 | unverified | No implementation | Not run | Retirement/failure matrix | No runtime evidence | Record baseline resource counts. |
| CMD-3-AC3 | unverified | No implementation | Not run | Real-PTY scene matrix | No terminal evidence | Record both sizes and resize. |

## Rollout and recovery

This adds no deployment or durable-data migration. Keep CHROME opt-in.
If host acceptance fails, leave the flag unavailable and retain ordinary
STREAM mode. Revert the host integration independently of the library.
Preserve temporary-profile cleanup on failure and normal exit.

## Open decisions

CMD-O1: Before approval, recheck motion D-2/D-8/D-9 against current code.
Name the production repair owner for each violation needed by CMD-3-AC1,
or obtain an explicit observational-only scope decision and revise that
criterion. Recommend separate production repair specs, with no demo-local
policy bypass. Idle-beat behavior also needs an explicit design-voice
disposition; this draft proposes showing existing behavior with a label.

CMD-O2: Before approval, complete the standalone app dependency map for
theme, hooks, spinner input/overlay, status watchers, and profile caches.
Identify each production initializer and its side effects. If existing
initializers require agent/archive startup or cannot isolate configuration,
draft a separately owned adapter change before approval. No mock service
or copied initialization counts as the production preview.

## Change control

Keep this child DRAFT until its blockers and focused review are resolved.
Do not change concepts or production code during spec work. Behavior changes
invalidate affected criterion evidence. Approval and explicit implementation
authority remain separate. The thinking child can be removed independently.
