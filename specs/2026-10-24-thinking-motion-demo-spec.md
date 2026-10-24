# CHROME motion demo: thinking preview

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `d70e3c229a27bf32fd2313358315730871fb3d3e`
**Concept owners:** [Motion](../docs/motion-concept.md), CHROME owners,
M-1 through M-3, M-5, M-7, and M-9;
[thinking chroma](../docs/spec_thinking_chroma_gradient.md), TW-CHROMA-1
through TW-CHROMA-5 and the shipped-behavior note
**Addresses:** TMD-1, TMD-2
**Test file:** `tests/tui/test_demo_thinking_motion.py` (new)
**Estimated tests:** 6 new functions

## Summary

Extend the optional CHROME demo with the production thinking widget.
Show its mode resolution, animated surface, label, and chroma beside the
host's existing indicators. Verify activation and retirement independently
of the nameplate/spinner/status host.

## Scope and owners

This child belongs to the [CHROME index](2026-10-24-chrome-motion-demo-spec.md)
and depends on the [host](2026-10-24-chrome-motion-demo-host-spec.md), CMD-T4.
Change the same demo script and this child's test file after approval.
The host owns profile isolation, real-time controls, phase scenes, policy
service, shared clock, and teardown. Reference CMD-1/CMD-2/CMD-3 instead of
copying those contracts. The STREAM demo retains source/reveal ownership.

Use `ThinkingWidget` and its existing `ThinkingMode`, engine resolution,
label effects, timer management, and configured progression. The chroma
document retains interpolation and skin-token ownership. Its shipped-behavior
note describes a per-character sine sweep; do not implement the earlier
row-only proposal from that document. No concept amendment is proposed.

Exclude new thinking modes, effect algorithms, timing defaults, intensity
policy, skin controls, provider reasoning, tool blocks, and library changes.
This preview verifies resolved production examples, not every overlay engine
or every label effect. It makes no transcript or performance parity claim.

## TMD-1 — Activate the real thinking surface safely

### Problem

`ThinkingWidget.activate` (`widgets/thinking.py:801–806`) accepts mode,
engine, and effect inputs. Its resolver (`:619–634`) returns explicit mode
before checking policy or width. Passing a selected mode directly can
therefore bypass the production automatic LINE fallback. A copied animation
pane would also miss production label progression and skin resolution.

### Fix

Add `--chrome-thinking`, which implies the host's `--chrome` mode. Without
it, mount no thinking widget or thinking timers. With it, mount one real
`ThinkingWidget` in the CHROME preview. Use the host's isolated production
configuration and theme, not a second color renderer or theme manager.

Provide Auto and the current `ThinkingMode` enum values as mode choices.
Build the list from that owner; do not copy an enum or dimension table.
Show requested mode and actual resolved mode separately. Start in Auto.
Use `activate(mode=None)` for Auto so production width and policy resolution
apply. Keep default engine/effect selection with the production resolver;
record their resolved identities for evidence without changing private state.

For an explicit mode, call `activate(mode=selected_mode)` directly. Observe
the same TTE/AMBIENT policy as the production resolver without substituting
a host gate. Report an explicit-mode bypass as a production violation under
CMR-1 in the [report child](2026-10-24-chrome-motion-demo-report-spec.md), rather than silently forcing Auto. OFF always stays inactive.
Explicit modes retain their selected layout; Auto claims production width
resolution only at activation. On a terminal-width change in Auto, replace
the widget through TMD-2 and call `activate(mode=None)` again. Do not copy
width thresholds or claim the widget's own resize path re-runs Auto: its
`on_resize` passes `_ceiling_mode` to the explicit-mode branch
(`thinking.py:560–577,619–621`). Explicit selections retain their layout on
resize and expose any resulting production failure in the observation.
Add no registration on behalf of the thinking widget.

Activate only in the host's Reasoning scene. In the other scenes, retire
the widget through TMD-2. The widget can coexist with nameplate and spinner
because that combination exposes actual competition; do not invent another
liveness animation. Required phase text remains owned by the host.

The production widget owns STARTED/WORKING and long-wait progression.
Do not add demo-local copies of those deadlines or fast-forward its clock.
Tests can set existing options in the isolated profile to exercise a phase
within a bounded run; evidence records those explicit fixture overrides.
Terminal observations use the production values resolved for that run.

### Acceptance criteria

TMD-1-AC1: Through parser and mounted controls, launch both flag states.
With the thinking flag, enter Reasoning and exercise Auto plus every current
mode enum value. Require one production widget, the owner's layout and
resolved engine/effect, visible source label progression, and no extra
clock driver. OFF stays inactive. Without the flag, require no thinking
instance or subscription. Record requested/resolved modes and fixture values
in this child's evidence table with revision and Python/Textual versions.

TMD-1-AC2: In Auto, resize across the production resolver's width boundaries.
Derive boundary fixtures from the owner rather than adding another product
limit. Then deny TTE/AMBIENT through reduced motion and budget pressure;
repeat with an explicit non-LINE selection. Require host-driven Auto
replacement and production resolution from `activate(None)`. Observe actual
fallback, label readability, and retained work; report any production gate
or static-label failure under CMR-1. Keep host phase text readable. Explicit
selection must reach production unchanged and expose any bypass. A hidden
failure or false compliance report fails this criterion; a faithfully
reported production defect does not. Record each requested/resolved result.

### Tests (3)

- `test_tmd_optional_widget_uses_production_modes` — prevents a copied preview.
- `test_tmd_auto_mode_uses_production_width_resolution` — prevents layout drift.
- `test_tmd_explicit_policy_bypass_is_reported` — exposes real policy behavior.

## TMD-2 — Retire thinking without delayed stale paint

### Problem

`ThinkingWidget.deactivate` (`widgets/thinking.py:950–960`) stops managed
work and schedules delayed hiding. `_do_hide` (`:962–992`) removes children
and reserves a row until output starts or its existing fallback expires.
`clear_reserve` (`:1002–1012`) is the production output handoff. Merely
hiding a demo container can retain that work or let an old hide callback
affect a new preview. Forced removal cancels `_do_hide`, which normally
clears the app's `thinking-active` class (`:971`). `on_unmount`
(`:581–596`) does not clear that class.

### Fix

On leaving Reasoning, retire that widget identity. Call `deactivate()` only
if the widget has the production `--active` class and is not already
`--fading`. For a widget that never activated, including resolved OFF,
await direct removal without deactivation. Do not start fade, hide, or
reserve work for that widget. An already fading or reserved widget keeps
its existing retirement work until removal; do not deactivate it again.
The fading widget may remain mounted until output or its normal fallback.
At the first displayed STREAM unit, remove the retired widget and await
removal before the next scene activation. If the widget is already reserved,
call `clear_reserve()` first. Removal ends any remaining fade. This covers
early output: `clear_reserve()` alone does nothing before `--reserved`, and
a delayed `_do_hide` would otherwise reserve a row after output
(`thinking.py:989–1012`). The reveal callback queues this removal without
blocking source admission; it never targets an active replacement. Preserve
the active STREAM identity and pending arrivals during this thinking-only
removal. Later units from that run remain admitted and displayed.
If no source starts, retain the production fallback until re-entry or
retirement. Do not duplicate its timing constants.

Before every later activation, including rapid Reasoning re-entry, await
removal of the old widget even if its fade or reserve is still pending.
Mode replacement, Auto width change, reduced-motion/budget re-evaluation,
the host's `h` and `p` actions (CMD-3), and quit follow the same deactivation rule and await
removal before any replacement mounts. Use production unmount cleanup to
cancel delayed hides and reserve timers. Advance a separate thinking-preview
identity before removal so queued thinking callbacks cannot address the replacement.
Thinking-only removal preserves the STREAM identity; host and STREAM events
retain CMD-1/CMD-2 and SDE retirement rules. Do not mutate
private widget timer fields or clear the app's scheduler/channel sets.

After awaited removal, clear the demo app's `thinking-active` class if no
active thinking widget remains. Complete this host cleanup before mounting
or activating a replacement. Apply it to every removal path, including
Reasoning to OFF and output that arrives before `_do_hide`. The demo owns
this cleanup; production widget behavior remains unchanged.

After a policy change, rebuild the active Reasoning preview through TMD-1's
requested-mode path; explicit selections remain explicit even when denied.
Report observed bypasses instead of masking them. Replacement restarts
production label progression; only uninterrupted activation claims elapsed
label progression. Keep phase text visible throughout replacement. A failed
activation logs its traceback, retires the failed widget, and leaves a
static failure notice and working host controls.

### Acceptance criteria

TMD-2-AC1: Through mounted scene and mode controls, activate Reasoning, leave
for Streaming, reveal the first unit, then return to Reasoning before the
previous hide/reserve callbacks would finish. Repeat with a mode replacement,
policy change, hidden-screen retirement, injected activation failure, and
quit. Require no old-widget paint, one live replacement at most, correct
reserve release, traceback evidence on failure, and baseline owned resource
counts after final retirement. Record widget identities, callbacks, and
handle counts here. Use real lifecycle entry points, not private tick calls.
Include Reasoning to OFF and a first STREAM unit before delayed hiding.
In the early-output case, require an unchanged STREAM identity and later
units from the same run admitted and displayed after thinking removal.
After removal, require `thinking-active` absent when no active widget remains;
after a replacement activates in a non-OFF mode, require the class present.
With OFF selected in Reasoning, select Idle and then repeat for Tool.
Require direct removal with no hide/reserve timer, reserved row, or
`thinking-active` class. Include these assertions in the existing mode and
replacement lifecycle tests.

TMD-2-AC2: In a real PTY, extend CMD-3-AC3 with Reasoning at 80x24 and
160x48, Auto resolution, one permitted animated mode, reduced motion, mode
replacement, Streaming handoff, and quit. Observe the actual braille surface,
progressing label, and skin-derived chroma. Require readable host phase text,
accurate fallback/violation reports, no stale thinking row after removal,
no duplicate widget, and restored input.
Record OS, terminal, dimensions, resolved settings, revision, commands, and
recordings here. Color movement and terminal cleanup remain unverified until
observed; headless samples do not replace this criterion.

### Tests (3)

- `test_tmd_replacement_retires_delayed_callbacks` — prevents stale hiding.
- `test_tmd_stream_handoff_releases_reserve` — prevents a stranded empty row
  and verifies later units from the same STREAM run survive thinking removal.
- `test_tmd_terminal_chroma_and_handoff` — owns the opt-in real-PTY procedure.

## Implementation order

This child owns thinking execution. It can be removed without removing CMD.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| TMD-T1 | TMD-1-AC1/AC2 | CMD-T4; approval and implementation authority | Add the optional production thinking preview and observed mode choices. | pending | Three named mode/policy tests pass without another frame driver. | Record baseline and the requested/resolved observations. |
| TMD-T2 | TMD-2-AC1/AC2 | TMD-T1 | Add retirement/handoff and terminal evidence. | pending | Three named checks pass; all terminal cases are observed. | Record delayed-callback and resource evidence. |

After authority, run this set once before and once after the change; omit
the new file from baseline. Between those passes, run each new test alone.
Apply repository resource limits and serial execution. Keep the host tests
in the final set because both children change the same demo script.

```bash
scripts/run_tests.sh tests/tui/test_demo_thinking_motion.py tests/tui/test_demo_chrome_motion.py tests/tui/test_thinking_widget_activate.py tests/tui/test_thinking_widget_v2.py tests/tui/test_thinking_chroma_gradient.py -q
```

## Verification evidence

Source inspection supplies the lifecycle risk, not acceptance evidence.

| Criterion | Result | Tested revision and changes | Environment | Command or procedure | Evidence and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TMD-1-AC1 | unverified | No implementation | Not run | Mounted mode matrix | No runtime evidence | Verify the real optional widget. |
| TMD-1-AC2 | unverified | No implementation | Not run | Width/policy matrix | Source shows explicit-mode bypass | Verify Auto replacement and accurate reporting. |
| TMD-2-AC1 | unverified | No implementation | Not run | Retirement and source handoff | No runtime evidence | Observe callbacks and owned resources. |
| TMD-2-AC2 | unverified | No implementation | Not run | Real-PTY chroma/handoff matrix | No terminal evidence | Record visible motion and cleanup. |

## Rollout and recovery

This adds no deployment or durable-data migration. Keep thinking behind its
own flag. If it regresses host behavior, remove the thinking integration
while retaining CMD and ordinary STREAM mode. Production thinking code and
the presentation library remain unchanged by this child.

## Open decisions

None. TMD-O1 resolves through the user's 2026-10-24 observational-scope
decision and CMD-1's dependency map. TMD-1 exposes explicit-mode policy
bypass; TMD-2 owns host replacement rather than production repair. The
[thinking policy follow-up](2026-10-24-chrome-thinking-policy-repair-spec.md)
owns proposed production repair. Runtime behavior remains unverified.

## Change control

Keep DRAFT until focused review has zero unresolved findings. The chroma
owner and motion concept remain unchanged. Behavior changes invalidate
affected evidence. Drafting starts no review loop and authorizes no code.
