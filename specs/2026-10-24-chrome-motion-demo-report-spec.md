# CHROME motion demo: policy report

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `34f02847fbb`
**Concept owners:** [Motion](../docs/motion-concept.md) M-1, M-2, M-3, D-2,
D-8, D-9, and the TIER table
**Addresses:** CMR-1 (split from host CMD-3 on 2026-10-24)
**Test file:** `tests/tui/test_demo_chrome_motion.py`
**Estimated tests:** 1 new function

## Summary

The CHROME preview shows, for each unit of production motion, what the
policy gate answered and what the widget then did. This child owns the
report: its rows, recorders, compliance rules, row display, and CMR-1-AC1.

## Scope and owners

This child belongs to the [CHROME index](2026-10-24-chrome-motion-demo-spec.md).
The [host](2026-10-24-chrome-motion-demo-host-spec.md) owns the app, the
reduced-motion and budget controls, the layout, `#policy-summary`
placement, the hidden screen, retirement, failure, and the terminal
procedure. The [thinking child](2026-10-24-thinking-motion-demo-spec.md)
owns the thinking widget; this child owns its report row. Change
`scripts/demo_stream_effects.py` and the test file only.

The host's observational scope applies: show and report production policy
failures; do not repair or conceal them. Never change a gate argument or
result, never change `_active`, never relabel a channel, and never call a
substitute gate. A production failure passes demo acceptance only when the
report states it accurately. A hidden, fabricated, or incorrectly passing
report fails demo acceptance.

## CMR-1 — Report production motion policy

### Problem

Motion concept D-2/D-8/D-9 records CHROME callers that skip the gate,
query without registering, or deny themselves. Visible motion alone does
not show which rule failed, and a demo-local gate would hide the failure.

### Fix

#### Recorders

The host installs the recorders in `ChromeMotionDemo.__init__`, after
`MotionService` and the clock exist and before any child mounts. Each
recorder is an instance attribute that calls the class method with the same
arguments and returns its result unchanged. Both instances keep their
production types.

| Wrapped method | Recorded fields |
| --- | --- |
| `should_animate`, `should_animate_widget` | channel, tier, result, caller, caller `self` type, sorted `_active` before the call, zero-area flag (`should_animate_widget` only) |
| `register`, `unregister` | channel, caller, caller `self` type |
| `AnimationClock.subscribe` | sub id, callback qualified name, owner type, kind, caller |
| demo `motion_allowed` | result, whether it called a gate |

Every record also holds a sequence number, the clock time, the scene, the
reduced-motion setting, and the effective budget. The caller is the nearest
frame outside `motion.py` and the recorders whose `co_qualname` names a
function, not a comprehension or lambda. Records hold names and numbers
only, never a frame or widget reference. Drop the nested `should_animate`
record that `should_animate_widget` makes through `self`.

Each record updates the per-row state below and is then discarded. The
report retains only that state, the stored violations, and each row's last
four samples. The test can feed synthetic records to the same update
function.

#### Rows

Each row is one unit of work. A gate or `register` record joins a row by
its caller; an `unregister` record joins by channel and caller `self`
type; a `subscribe` record joins by callback and owner type, except that
a `subscribe` record whose caller is `SpinnerService.sync_frame_status`
joins `cad`; a `motion_allowed` record joins `strm`. Start gates precede a
start; tick queries run on each tick. Lines refer to `34f02847fbb`.

| Row (short) | Start sites | Tick queries | Handles | Sample |
| --- | --- | --- | --- | --- |
| Nameplate timer (`np`) | `AssistantNameplate.on_mount` (`widgets/nameplate.py:205–213`): `SHIMMER`/`EXPRESSIVE` gate, then `register`. `on_reduced_motion_changed` (`nameplate.py:255–275`): `should_animate_widget`, then `register`. `_set_timer_rate` (`nameplate.py:700–703`) from every caller: no gate. | `_tick_active_idle` (`nameplate.py:555–563`): `SHIMMER`/`EXPRESSIVE`, no `register` | callback `AssistantNameplate._advance` | nameplate render text and spans |
| Spinner shimmer (`spin`) | none | `SpinnerService.tick_spinner` (`services/spinner.py:120–121`): `SHIMMER`/`EXPRESSIVE`, no `register`; a denied result writes plain frames (`spinner.py:143`) | none | overlay text and spans |
| Status cadences (`cad`) | `SpinnerService.sync_frame_status` (`spinner.py:41–62`): no gate | none | `_frame_status_handles` (kind `status`) | none |
| Status pulse (`pulse`) | `PulseMixin._pulse_start` (`animation.py:878–899`) with `self` a `StatusBar`: `PULSE`/`EXPRESSIVE` `should_animate_widget`, then `register` | none | callback `PulseMixin._pulse_step`, owner type `StatusBar` | status-bar text and spans |
| Status streaming shimmer (`ssh`) | `StatusBar._start_stream_anim` (`status_bar.py:793–806`): no gate (D-8) | none | callback `StatusBar._stream_tick_cb` | status-bar text and spans |
| STREAM group (`strm`) | demo `motion_allowed` (`scripts/demo_stream_effects.py:652–660`): `CURSOR`/`EXPRESSIVE` gate, then `register`, once per group registration | none | callback `EffectPane.sample` | target pane text and spans |
| Thinking (`think`, only with `--chrome-thinking`) | `ThinkingWidget.activate` (`widgets/thinking.py:801`): Auto queries `TTE`/`AMBIENT` in `_resolve_mode` (`thinking.py:619–627`) and does not `register`; an explicit mode skips the query (TMD-1). `_sync_label_timer` (`thinking.py:1174–1195`): `SHIMMER`/`EXPRESSIVE` gate, then a subscribe of `_tick_label`, no `register` | `_sync_label_timer`, also called by `_tick_state` and `_tick_label` (`thinking.py:1172,1234`): `SHIMMER`/`EXPRESSIVE`, no `register` | owner type `ThinkingWidget` | thinking widget render text and spans |

Every `_sync_label_timer` query updates `gate`. That call starts work only
when it creates `_label_timer`; a query without a new subscription is a
tick query and creates no start record.

`TitledRule(id="chrome-rule")` has `show_state=False`, so its pulse path
(`widgets/renderers.py:1101–1109`) does not run; its unmount
`unregister(PULSE)` (`animation.py:917–919`) joins `unlisted`. A record or
handle that matches no row joins an `unlisted` row named by its caller or
callback.

`MotionService.set_reduced_motion` posts `ReducedMotionChanged` to the app
(`services/motion.py:111`). Neither production nor the demo forwards it to
widgets, so the nameplate and pulse `on_reduced_motion_changed` handlers
(`nameplate.py:255`, `animation.py:925`) do not run. The host must not
forward the message. The report shows what happens: those start sites stay
unrecorded and V4 does not occur unless production changes. This finding
is source inference until CMR-T1 runs.

#### Fields

Each row shows the values of these fields in this order, without field
labels. With the SDE sidebar, a row takes at most two lines; with the
36-column sidebar, it takes at most three lines of the sidebar content
width (31 cells with the scrollbar) and uses the short forms in brackets.

| Field | Values |
| --- | --- |
| row | row name (short form) |
| channel | channel/tier from its records, or `not declared` (`n/d`) |
| start gate | `all gated` (`gated`), `ungated start` (`UNGATED`), or `unverified` (`unv`) before a start |
| gate | latest start-gate or tick-query result: `allowed` (`allow`), `denied` (`deny`), `demo denied` (`demo-deny`) from a `motion_allowed` record with result False and no gate call, or `unverified` (`unv`) |
| reg | `yes` when the row's channel is in `_active`, `no` otherwise, `n/a` without a declared channel; registration is per channel (M-2, D-2) |
| handles | count of the row's live sub ids |
| output | `changing` (`chg`) when the last four samples are not all equal, `static` (`sta`) when equal, `no work` (`idle`) without a live handle, `unverified` (`unv`) before four samples |
| compliance | `observed` (`obs`), `violation` (`VIOL`), or `unverified` (`unv`) |
| drift | the row's distinct drift IDs in ID order, or `none recorded` (`none`) |

For `spin`, the live `SpinnerService.tick_spinner` cadence handle is its
live handle for sampling, `output`, and V5; its `handles` field stays 0.
The host samples every 15 frames on the shared clock and records each live handle's `eligible` value with the sample. A start
record is gated when the row has an allowed start-gate record after its
previous start record. A STREAM start is also gated while the group's
`CURSOR` registration from `motion_allowed` is held. Rendering reads only
the retained report. `#policy-summary` shows the scene, the reduced-motion
setting, the effective budget, and the count of distinct violations.

#### Compliance

The `cad` row is the only row of kind `status`; it stays `unverified`: M-2 covers animation, and the TIER
table records no caller for `Channel.SPINNER`. Every other row is a
`violation` when one of these rules holds. Each rule names its drift ID.

| Rule | Condition | Drift |
| --- | --- | --- |
| V1 ungated start | a start record that is not gated | D-8 for `ssh`; `none recorded` otherwise |
| V2 unregistered query | an allowed query of a non-`ESSENTIAL` channel that the row does not follow with `register` of that channel before its next query, next start, retirement, or the end of the case | D-9 |
| V3 self-denial | a denied query with reduced motion off, no zero-area flag, the query's channel in the recorded `_active`, and recorded `_active` size minus 1 below the budget | D-9 |
| V4 hidden-owner denial | a `should_animate_widget` denial with the zero-area flag on the nameplate, whose render feeds `#chrome-rule` | D-9 |
| V5 motion after denial | while the row has a live eligible handle, within one scene, after its latest gate result is `denied`, two samples differ in spans while their plain text is equal | `none recorded` |
| V6 hidden decoration | while the host's hidden screen shows, a decoration handle of the row is eligible | `none recorded` |

A row is `observed` when it has gate records and no rule holds; otherwise
it is `unverified`. Store each violation once per row, rule, scene,
reduced-motion setting, and budget, with the first and last sequence
numbers.

### Acceptance criteria

CMR-1-AC1: Run three cases in each CMD-2 scene: (a) reduced motion on
during active work, then off, at the default budget; (b) budget 1 with
reduced motion off; (c) budget 1 with reduced motion on. Read the
effective budget after each change. In Streaming, run the nameplate,
status, and STREAM work together. Require accurate scene and error labels
and accepted STREAM text. For each mounted row and case, record and
require every field above. Require each rule that the records satisfy to
appear in the report and in the evidence, and no violation that the
records do not support. For `ssh`, require channel `not declared`, start
gate `ungated start`, gate `unverified`, reg `n/a`, a V1 D-8 violation,
and its handles and output. Cover the thinking row and V1 to V6 with
synthetic record sequences. For thinking, follow an allowed start query
and subscription with a denied `_sync_label_timer` query and no new
subscription; require gate `denied`, no new start, and no false V1.
TMD-1-AC2 owns the mounted thinking check. An
omitted or false report fails this criterion; an unmeasured case remains
unverified. A failed production policy guarantee is a reported
observation, not a demo-approval blocker. Do not require an already
repaired widget to reproduce drift.

### Tests (1)

- `test_cmd_policy_failures_are_reported_without_bypass` — prevents false
  compliance claims; covers CMR-1-AC1 from synthetic record sequences and
  from the mounted case matrix.

## Implementation order

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMR-T1 | CMR-1-AC1 | Host CMD-T3; approval of this child and the host amendment; implementation authority | Add the recorders, rows, fields, compliance rules, and row display. | complete | The named test passes alone and in the host's targeted set. | 2026-10-24: The named test passes alone and in the 164-test targeted set. Twenty mounted cases, synthetic V1–V6, repeated thinking queries, and bounded samples pass; see [CMR-T1 evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md). |

Use the host's targeted test command, limits, and baseline rule.

## Verification evidence

| Criterion | Result | Tested revision and changes | Environment | Command or procedure | Evidence and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMR-1-AC1 | passed | Working tree on `453f0ce5c10`; demo and tests | Linux, Python 3.11.13, Textual 8.2.8; bounded serial run | Named policy test alone and final set | Twenty cases, accurate fields, eight production violations, and synthetic V1–V6 pass; [CMR-T1 evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md) | Mounted thinking belongs to TMD-1-AC2; no thinking flag is added here. |

## Change control

Keep this child DRAFT until the CMD-R3 review reaches zero findings.
Behavior changes invalidate affected evidence. Approval and implementation
authority remain separate.
