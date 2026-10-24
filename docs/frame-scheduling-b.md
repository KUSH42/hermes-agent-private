# Textual frame scheduling B

Frame B extends `AnimationClock` with shared scheduling, bounded application
work, visibility gates, and combined invalidations. The external
[approved spec](../../2026-10-10-textual-frame-pipeline-spec-B.md) owns
requirements. The [handover](../../2026-10-10-textual-pipeline-handover.md)
records execution state. This document records implementation and evidence.

## Scheduling owners

`animation.py::FramePolicy` owns frame cadence and preparation budgets.
`HermesApp` owns the recurring timer. `SpinnerService` registers status work.
`frame_screen.py::_HermesScreen` preserves focus routing and measures deferred
layout and compositor/display work. Textual remains the compositor.

Ingress wakes and committed-source notifications request projection work.
They do not apply records outside frames. Archive body preparation and live
output application share the projection window. Archive admission and receipts
remain independent. Window mounts and unloads retain their reconciliation
window and separate measurement.

Decorations use cached eligibility from Textual layout and screen notifications.
Modal and motion changes also update eligibility. Required status continues
while invisible. Invisible dirty owners retain one combined layout flag and
flush after reveal. Feedback keeps immediate refresh and one-shot deadlines.
Unmount removes ownership. Session replacement invalidates delayed work;
same-session resume preserves pending work. A decoration callback that runs
longer than `FramePolicy.decoration_seconds` is suspended; time spent in garbage
collection, on any thread, during the call is not counted (Frame B amendment
GC, `.handoff/frame-b/`).

## Timer inventory

The inventory accounts for every `rg 'set_interval' hermes_cli/tui` production
match and each migrated family. Comments and examples are not production timers.

| Path or family | Classification | Reason or replacement |
| --- | --- | --- |
| `app.py` | Migrated | One recurring frame timer replaces animation, spinner, FPS, duration, and metrics intervals. |
| `tool_blocks/_streaming.py` | Migrated | Flush and line messages use projection subscriptions; duration uses status; skeleton uses decoration. |
| `widgets/nameplate.py` | Migrated | Shared decoration; hidden source uses visible title-rule owners. |
| `widgets/thinking.py` | Migrated | Required projection updates state and static elapsed text; separate decoration updates optional effects. |
| `drawbraille_overlay.py` | Migrated | Shared decoration; private interval remains only for standalone hosts without a clock. |
| `animation.py` | Migrated/helper fallback | Header pulse uses the clock; interval helpers retain standalone-host compatibility. |
| `completion_list.py`, `widgets/status_bar.py` | Migrated/legacy fallback | Existing clock subscribers gain owner metadata and combined refreshes; private intervals serve hosts without a clock. |
| `widgets/renderers.py`, `execute_code_block.py` | Migrated | Stream effects and cursor use shared decoration. |
| `character_pacer.py` | Migrated/legacy fallback | Required paced content uses projection; private interval serves standalone hosts without a clock. |
| `widgets/image_bar.py`, `widgets/anim_config_panel.py` | Migrated | Attachment shimmer and gallery preview use shared decoration. |
| `widgets/bash_output_block.py`, `widgets/plan_panel.py` | Migrated | Elapsed status uses shared subscriptions with existing stop paths. |
| `overlays/interrupt.py` | Control, outside visual scheduling | Countdown also owns prompt resolution. Preserve that control deadline. |
| `services/watchers.py`, `services/sessions.py` | Control, outside visual scheduling | Git and cross-process session polling have independent input and I/O contracts. |
| `tools_overlay.py` | Outside this spec | Registry snapshot polling and snapshot-age diagnostics own tool-management refresh, rather than transcript animation. |
| `_timer_handle.py` | Control helper | Generic managed interval factory has no current production caller. |
| `managed_timer_mixin.py`, `perf.py`, `theme_manager.py`, `widgets/__init__.py`, `hermes.tcss` | Documentation matches | Examples and comments introduce no production interval. |

## Verification and limits

The baseline selects 16 owner files: **741 passed, 31 failed, 0 skipped**.
The broader verification selects 28 files: **914 passed, 52 failed, 0 skipped**.
All 26 Frame B tests present in that pass pass. Additional app-status, retired-source, and reduced-motion thinking
regressions pass individually, for 29 new tests including all 23 spec names.

Corrective individual checks verify the new deterministic failures. The mounted
tool bridge times out in the broader pass and passes its first individual rerun.
Ten additional failures reproduce in an unchanged detached checkout: eight
image-chip checks, one prose-dedup check, and one pacer-burst check. The baseline
also retains unrelated feedback, timer-fixture, thinking-fixture, and invariant
failures. Preserve those results; the complete pass is not green.

Compilation and diff checks pass. Scoped Ruff has one pre-existing undefined
`Strip` annotation in `widgets/status_bar.py`; no new fatal lint finding remains.
Existing commented exception passes remain in changed owner files. The local
`existing-exception-passes.json` records their locations. New exception paths
log, propagate failures, or explain their expected detached-host fallback.

[Numeric verification record](reports/2026-10-10-frame-scheduling-b.json)
records counts and failure identities. Detailed local logs live in
`~/.hermes/frame-b-verification/`. No third complete pass runs. The whole
repository suite is not run because project instructions require selected
Textual owner files. No test is skipped in either recorded pass. Repository npm
formatting is not applicable to this Python/Textual change.

The deterministic fixture covers 100 calls, 20 animated owners, 1,000 settled
owners, and 698 ordered chunks over 19.18 simulated seconds, plus an unslept
variant. Headless tests verify ordering and bounded launches. Live-terminal
30-second CPU and latency targets remain unmeasured in both motion modes.
Animation worker C remains separate work; an expensive decorative callback
retains its last frame after suspension.
