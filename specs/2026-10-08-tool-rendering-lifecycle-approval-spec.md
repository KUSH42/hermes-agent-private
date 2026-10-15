# Tool rendering — Pending-write preview and key precedence spec

**Status:** IMPLEMENTED 2026-10-12 (approved 2026-10-11: user chose "approve now" after two review passes)
**Implementation:** L-A1 IMPLEMENTED 2026-10-11 (commit 970ae9a38f0); L-A2 IMPLEMENTED 2026-10-11
**Acceptance:** unverified
**Date:** 2026-10-08
**Updated:** 2026-10-11 (review fixes; citations re-traced at be7e1900dfd)
**Branch base:** `feat/textual-migration`
**Investigation report:** `2026-10-11-approval-preview-investigation.md`
**Addresses:** blocked L-A1 (eligibility), L-A2
**Companion spec:** `2026-10-11-tool-rendering-lifecycle-approval-callback-spec.md` (callback failure handling; split out 2026-10-11)
**L-A1 test file (provisional):** `tests/tui/test_apv_open_proposed.py`
**L-A2 test file:** `tests/tui/test_interrupt_hardening.py`
**Estimated tests:** L-A1: 10 new test functions, plus 2 migrated.
L-A2: 4 proposed tests, plus one C03 rewrite outside the 4.

## Summary

This spec records the approval-preview defect, the investigation result, and the fix
design (installed-body owner, eligibility owner, callback order, failure rules).
L-A1 and L-A2 are implemented (see the header). Acceptance on a live terminal is unverified.

## Scope and evidence

Stage 2 opens direct and generated write approval overlays through real CLI
callbacks. Preview does not open; o selects once and returns allow. Runtime
requests remain zero. The Stage 2 note owns those observed traces. Physical
appearance and successful preview remain unverified. Stage 2 note:
`hermes-agent/docs/reports/2026-10-08-tool-rendering-stage-2.md`.
Source citations name functions and were re-traced at `be7e1900dfd` on 2026-10-11.
The spec gives no line numbers. The investigation report was written at an earlier
commit; its line numbers are historical. Every citation below holds except
the drifts corrected in this spec (C03 now calls the real `on_key`; the watcher now
denies on an absent overlay; the mutation table gained `apply_density`, `mount_static`,
and `_unlock_err_body` rows). Re-trace again if more than one commit lands on the
owner paths before implementation.

The concept and instruction files stay unchanged. Commit `dd16143c421` already
corrected the "If `build_widget` raises" clause in `docs/concept.md`. It matches the call
sites in `tool_panel/_completion.py` and `tool_panel/_footer.py`. Report any new drift to
the user; do not edit the concept doc.
The remediation restriction remains active. This draft changes no axis values,
resolver policy, retention rule, or runtime permissions.

## L-A1 — Pending preview lacks a trustworthy installed-body owner

### Problem

`services/tools.py::mark_awaiting_user_input` sets awaiting input
without initializing preview eligibility. At `10bfb2a8546`, generated adoption
lacks its parent panel reference. The association proposal is L-R1 in
[the retry spec](2026-10-08-tool-rendering-lifecycle-retry-spec.md). That spec
owns panel/view binding, arguments, watchers, and layout replay. Its status is
IMPLEMENTED for L-R1 only (user approval 2026-10-09). The first investigation
step is to re-trace whether L-R1 already closed the adoption gap at current HEAD.
Reuse the L-R1 association; do not redo it.

In `cli.py::_write_approval_callback`, the `call_from_thread(setattr, tui,
"approval_state", state)` call publishes approval_state. The
`mark_tool_awaiting_approval(True)` call follows it. If either call raises, the
callback logs a warning with `exc_info`, clears the published state through
`_clear_published()`, and returns "deny". The companion spec defines the failure sites
(a), (b), and (c). It fixed them in commits `5bc87172747` and `be7e1900dfd`. The
watcher `services/watchers.py:on_approval_state` now denies when the overlay is absent.

`tool_panel/_completion.py` (`_swap_renderer`, previewable publication) publishes candidate previewability before
renderer installation. The streaming clear runs only when the new renderer class
has `supports_streaming=False`.
The clear can remove streaming children before candidates are built.
The mutation order lives in `_swap_renderer_impl` (the `_swap_renderer` wrapper calls it;
the investigation report, section 4, confirms the owner of each step). The mutation order is: `saved_renderer` capture; three `_body_pane._renderer`
assignments (success, fallback, revert to `saved_renderer`); then the
`replace_body_widget` call. The report's installation table records exact lines.
A dual build failure can retain a reference to a
removed body. A replacement failure can leave reference and widget mismatched.

`tool_panel/_footer.py` (density rebuild fallback) builds fallback
content without assigning `_renderer`, so the prior renderer reference remains
while the fallback body is mounted. `_footer.py::_slow_kill`, `_render_in_worker`, and
`_swap_in_real_widget` also affect body installation. The investigation report,
section 4 (rows D1 to D3b), traced all of them. Reading `_body_pane._renderer` alone cannot
prove which renderer owns the attached body. A service flag refresh alone is
therefore insufficient. The "Fix design" section defines the installation contract.

### Investigation result (2026-10-11)

The bounded investigation is done. Evidence is in `2026-10-11-approval-preview-investigation.md`
(findings F1 to F9, installation table, callback probes). Facts that drive the fix:

- L-R1 closed the adoption gap. Panel and view are bound after `start_tool_call`.
- `previewable_renderer` has one writer (`_swap_renderer_impl`) and one reader
  (`action_open_proposed`). A write approval opens before any swap, so the flag stays
  `False` and `o` cannot open the preview.
- The swap publishes the candidate class before the build. Five paths leave the flag
  different from the installed body: dual build failure, fallback build, `CapacityError`,
  `replace_body_widget` failure, and the density, worker, and `_slow_kill` fallbacks.
- Nothing clears the flag on approval end, denial, or completion.
- F6 (`FileRenderer` missing from `RENDERER_SLOTS`) is closed by commit `a25969e1404`.
- F8 (concept wording) is closed by commit `dd16143c421`.

### Fix design

**Owners.**
- `BodyPane` owns the installed-body fact. It stores it in a private field
  `_installed_renderer` and exposes a read-only property `installed_renderer`. Its single
  writer is one `BodyPane` method, `_set_installed_renderer(renderer_or_none)`. The table
  below lists every call site. The value is the renderer whose body the pane has attached,
  or `None` when no such body exists. "Attached" means the mount or replace call has
  returned. Textual applies the DOM change later; eligibility needs only the renderer class,
  not the finished DOM.
- `ToolRenderingService` owns `previewable_renderer`. It writes the field only in one
  method, `_refresh_previewable(view)`. The method sets
  `view.previewable_renderer = view.awaiting_user_input and bool(getattr(type(installed), "previewable", False))`,
  where `installed` is `view`'s panel `_body_pane.installed_renderer`. The value is `False`
  when the view has no panel, no body pane, or no installed renderer. No other code writes the field.

**When the service recomputes the value.** All calls run on the TUI thread.
1. `mark_awaiting_user_input(True)`. This is the first moment `awaiting_user_input` is True.
   `_write_approval_callback` reaches it through `call_from_thread`.
2. `_associate_tool_panel` (covers late mount; reuse the L-R1 association, add no second path).
3. After every `BodyPane` body mutation that changes `installed_renderer`.
   `_set_installed_renderer` calls `app._svc_tools.on_installed_renderer_changed(self)`
   when the app and service exist. `app._svc_tools` is an attribute read, so no new
   cross-subpackage import (ARC-3) is added. The service finds the view by scanning
   `_tool_views_by_id` for the view whose panel's `_body_pane` is that pane, then calls
   `_refresh_previewable(view)`. If no view matches, the call does nothing. The swap no longer writes the field;
   `_swap_renderer_impl` removes its candidate-class write and its `awaiting_user_input` guard.
   The service gate in `_refresh_previewable` replaces that guard.

**Cases that leave the value `False`.** `_refresh_previewable` never runs, or finds nothing, for a
view whose panel is a `SubAgentPanel` or another non-`ToolPanel` (`_associate_tool_panel` returns
early), a view bound to a different panel, and a view with no panel. The field stays `False` there,
and `o` shows the hint. `mark_awaiting_user_input` also returns early when `tool_id` is `None` or no
live view exists. If the callback's `_tool_id` ContextVar is unset in a real agent thread (an
unverified item below), no view is ever awaiting and `o` is permanently a no-op with the hint.

**When the service clears the value.** Each site that clears `awaiting_user_input` calls
`_refresh_previewable(view)` after the clear. The sites are `mark_awaiting_user_input(False)`,
`mark_tool_denied`, and the APV-C-5 block in `complete_tool_call`. The gate then yields
`False`, so a later swap at completion cannot set the field True again. `mark_tool_denied`
has no production caller today; the rule covers it for when one exists.

**Mutation rules for `installed_renderer`.** The `BodyPane` calls `_set_installed_renderer`
at each site.

| Mutation | `installed_renderer` after |
| --- | --- |
| Initial mount (`BodyPane.on_mount`) | `self._renderer`: the block's initial renderer, `None` when the category is `None`, or the degraded `PlainBodyRenderer` after an init failure. It counts as installed before any swap, although the attached body is the streaming block. `__init__` sets the field to `None` as initialization; that is not a write through `_set_installed_renderer` |
| Swap succeeds (`replace_body_widget` returned) | the new renderer |
| Swap succeeds in the no-`ToolBlock` branch (direct `mount` returned) | the new renderer |
| Fallback build succeeds | `FallbackRenderer` instance (not previewable) |
| `clear_streaming_lines` (the swap calls it when the new class has `supports_streaming=False`) | `None`. The clear removes the old body's logs, so the old body is not previewable. A later successful swap overwrites the value. Failure paths do not restore it |
| Dual build failure, `CapacityError`, `replace_body_widget` failure | unchanged from the value after the clear step: the previous value if no clear ran, `None` if it ran |
| `_err_body_locked`, `_owns_rendering`, deferred swap | unchanged |
| Density fallback, worker fallback, `_slow_kill`, placeholder | `None` until a real body is installed |
| Worker build succeeds (`_swap_in_real_widget` mounted the widget) | the renderer that built the widget. `_render_in_worker` passes the renderer through `_do_swap_from_thread` to `_swap_in_real_widget`, which calls `_set_installed_renderer` after `mount`. The worker passes `None` when it built a fallback widget |
| `_mount_body_with_deadline` re-attaches a detached block and returns because the block is not completed | `self._renderer`, the streaming block's renderer |
| `apply_density` at a normal tier, when `_mount_body_with_deadline` mounts a real body | the renderer that built the body |
| `apply_density` with clamp 0 (children removed) | `None` |
| `apply_density` COMPACT (`_render_compact_body`) | `None`; the compact frame is not the renderer's body |
| `mount_static` (replaces the body with an error widget) | `None` |
| `_unlock_err_body` (sets `_renderer = None`) | `None` until a real body is installed |

The rows for normal tier, clamp 0, COMPACT, and `mount_static` are decision 9 below.
After a COMPACT toggle and back to a normal tier during an approval, the re-attach row
(not completed block) or the normal-tier row (completed block) restores the value, so `o`
works again.

If the `BodyPane` part changes behavior beyond the property, split it into its own spec.
The property and the extra assignments are additive and must not change what the user sees.

**Callback order (`_write_approval_callback`).** This spec adds no call to the callback.
Step 1 publishes `approval_state`. Step 2 calls `mark_tool_awaiting_approval(True)`. Both
belong to the companion spec. Step 2 reaches `mark_awaiting_user_input(True)`, which
recomputes the value (trigger 1). If the user presses `o` after step 1 and before step 2,
no view is awaiting. After L-A2 lands, `action_open_proposed` flashes the hint (decision 4) and the approval
stays pending. Before L-A2, that `o` still answers once. Command approvals (`_approval_callback`) keep their order.

**Hint.** `InterruptOverlay.action_open_proposed` flashes a hint when `o` finds no
previewable body (decision 4 in "Closed items").

Failure handling in `_write_approval_callback` (sites a, b, c, immediate deny, cleanup,
late `dismiss_current`) moved to the companion spec
`2026-10-11-tool-rendering-lifecycle-approval-callback-spec.md`. That spec is independent of
this one.

Known limit: `live_awaiting_view()` returns the first awaiting view, not the view tied
to the open overlay. This is safe while `HermesCLI._approval_lock` serializes approvals:
`_write_approval_callback` and `_approval_callback` hold it from the prompt until the
answer or timeout. At most one view is awaiting at a time. A view with a stale awaiting
flag would break this. If the cleanup fails, the companion spec logs a warning and denies
without retry, so the flag stays set. This limit remains known and open.
Each request gets its own 60 s deadline, which starts after the lock is acquired.

### Payload boundary and deferred acceptance

ProposedPreviewModal._extract_proposed_content currently selects the first
nonempty string from a fixed key list in view.args.
Empty or unsupported arguments show the current no-preview placeholder.
The approval callback's separate new_content/diff is not that payload source.
Preserve those facts. Decision 2 (see "Decisions (confirmed 2026-10-11)") keeps this boundary; broader
payload transfer is not approved. The extractor owns the key rule; this spec does not copy it.

`test_apv_open_proposed.py` already exists (20 tests at current HEAD, including
`test_swap_renderer_sets_previewable_renderer_when_awaiting`). New rows append to
it. Two existing tests copied the publication logic. Both now call the real
`_swap_renderer` (commit `5111d05dbef`). After the fix removes the swap write, they
must change to assert the service-owned value. The migrated
`test_swap_renderer_does_not_set_previewable_when_not_awaiting` asserts that a swap on a non-awaiting view
leaves the service-owned value `False`; it covers the awaiting gate and is not a new function.
Fixture level: the two migrated tests and the cleanup test use a real `ToolRenderingService`, a
real view, and a duck-typed panel whose `_body_pane` exposes `installed_renderer`. The mutation-table
test uses a real `BodyPane` under `run_test`. The hint test uses the real `InterruptOverlay`. Test file placement is provisional: rows that exercise tool_panel or service
paths may belong in `test_tool_panel.py` or `test_tool_call_*` files. The
later fix spec names one owner file per row.

The following are candidate assertions for the later implementable fix.
All use real callbacks/UI handlers, recording runtime, temporary synthetic paths,
and pending-callback teardown. The count is 10 new test functions, one for each row of the table. A parametrized row is one function and collects several cases. The two callback-failure rows moved to the companion spec.

| Proposed test (file provisional) | Expected assertion |
| --- | --- |
| test_pending_write_preview_keeps_permission_pending | Direct/generated supported writes open exact proposed content; callback stays pending; zero dispatch |
| test_preview_payload_limits_preserve_pending_approval | Empty/unsupported payload shows the owner's placeholder and never answers permission |
| test_late_mount_enables_inspection_without_answering_approval | Late mounted body has trustworthy eligibility; preview leaves permission pending |
| test_effective_renderer_controls_preview_after_swap_failure | Installed fallback, dual-build failure, and failed replacement cannot publish an uninstalled candidate |
| test_dual_build_failure_after_streaming_clear_disables_preview | Removed old previewable body cannot open a modal or answer permission |
| test_density_fallback_uses_attached_renderer_for_preview | Eligibility follows the effective attached renderer after density fallback |
| test_worker_fallback_invalidates_preview_during_placeholder | Placeholder and worker fallback never use a stale previewable reference |
| test_terminal_cleanup_removes_preview_eligibility | Denied/completed views clear awaiting and eligibility through `_refresh_previewable`; a swap after the completion clear leaves the value False |
| test_open_proposed_hint_when_no_preview | `o` flashes "No preview for this approval" and leaves the approval pending on both early-return paths: no awaiting view, and a view with `previewable_renderer` False |
| test_installed_renderer_follows_mutation_table | Parametrized: one case for each table row, including the normal-tier rebuild, clamp 0, COMPACT, `mount_static`, `_unlock_err_body`, and the direct-mount branch |

No row claims the current branch satisfies these assertions.

## L-A2 — Preview and once share o

### Problem

`overlays/interrupt.py` (`Binding("o", "open_proposed")`) binds o to preview. The accelerator block inside
`on_key` treats o as once. Stage 2 observes allow without a preview.
`InterruptOverlay.on_key` runs that accelerator block for UNDO, CLARIFY,
and APPROVAL: pass 1 matches the exact choice id, pass 2 matches a unique first
character. The `o` Binding is not `priority=True`. The investigation report (section 7) recorded the dispatch order. The first L-A2 probe repeats it as a regression check.
The choice ids come from the approval callback's `ChoiceOverlayState` through
`_choices_from_state` in `overlays/_adapters.py`. At commit `10bfb2a8546`,
`cli.py::_write_approval_callback` passes
`choices=["once", "session", "always", "deny"]`. `cli.py::_approval_callback`
and `_approval_choices` feed the same APPROVAL overlay
for command approvals. Only `once` starts with `o` in the write set. The investigation report listed every `ChoiceOverlayState` approval producer at current HEAD,
including the `view` choice from `_approval_choices`, which does not start with `o`.
The probe repeats the list at runtime.
`test_interrupt_hardening.py::TestPhaseC::test_C03_o_on_approval_dismisses_once`
calls the real `InterruptOverlay.on_key` (commit `5111d05dbef`) and asserts
`dismiss_current("once")`. It protects today's behavior, which L-A2 reverses.

### Decisions (confirmed 2026-10-11)

On 2026-10-11 the user wrote: "confirm delegated decisions and apply fixes".
This confirms the delegation of both decisions to the assistant. Decision 1: reserve
`o` for preview in APPROVAL, with the condition below. Decision 2: keep the current
payload boundary; do not expand it. Both decisions stand until the user reverses them.
They do not authorize implementation.

### Key precedence and blocked fix

Decided (decision 1): reserve o for preview while APPROVAL is active, including when
preview is unavailable. The investigation report (section 7) confirmed that, in APPROVAL at current HEAD, Up/Down plus Enter on
`once` calls `dismiss_current("once")`; the reservation depends on that path. The first probe repeats the check.
If that assertion fails, decision 1 does not apply; stop and ask the user.
The reservation covers
every APPROVAL producer, including command approvals from `_approval_callback`.
Those approvals lose the `o` shortcut for once, and the on-screen hint text that shows
`o`; decision 1 accepts this loss. The UI-string inventory below lists each such string.
Command approvals have no write payload and may have no tool view. The probe must
record what `o` does there (no-op, placeholder, or exception). The expected result
is a no-op or placeholder with permission still pending, never an exception. A no-op
is acceptable only with a user hint. The fix spec must name the hint owner and channel;
the hint belongs at the `action_open_proposed` call path in `interrupt.py`.
The required observable result is: in APPROVAL, key `o` calls
`action_open_proposed` and never `dismiss_current`. The first probe decides the
mechanism and must record the full key path: `services/keys.py` routing
(CLARIFY/APPROVAL interception), the App-level
binding check, `InterruptOverlay.on_key`, and the `o` Binding. The probe decides where the change goes (`on_key`, `services/keys.py`,
or the Binding). It applies to key `o` in APPROVAL only; other APPROVAL accelerators keep
pass 1 and pass 2. Verify by probe that no other APPROVAL choice id starts with
`o`. The probe also lists every UI string, hint, and label that shows `o` for
once (including the `Binding` label in `interrupt.py` and choice labels from
`_approval_choices`); the fix spec must update each.
UNDO and CLARIFY keep their existing accelerator behavior. This changes key
precedence. Do not rewrite the existing accelerator test until the fix spec is
approved. The fix spec must rewrite
`test_C03_o_on_approval_dismisses_once` (deletion alone is not allowed). It keeps the
real `on_key` call and asserts `action_open_proposed` runs and `dismiss_current` does
not. The fix spec must name the rewritten test. C01 to C06 already call the real
`on_key`; C04 (`d`) and C05 (`z`) need no change.

In the fix, place keyboard assertions in a new
`TestApprovalPreviewKeyPolicy` class in test_interrupt_hardening.py:
`test_preview_key_never_authorizes_a_write` (direct/generated; the implementer renames it to the pin name in the table below),
`test_unavailable_preview_key_leaves_approval_pending`,
`test_explicit_once_choice_still_resolves_after_preview`, and
`test_command_approval_o_is_noop_with_hint` (a command approval has no write payload; `o`
leaves the permission pending and flashes the hint).
Assert o never writes the permission queue, while a separate explicit once
choice retains its current allow result. Preserve nonapproval accelerators.
These are four proposed collected cases, not current passing tests.
L-A1 and L-A2 are treated as HIGH. Each fix needs one test named
`test_regression_l_a1_<phrase>` or `test_regression_l_a2_<phrase>`. That test is a
rename of one candidate row, not an added test. Final names:

| Fix | Collected tests | Regression pin (final name after rename) |
| --- | --- | --- |
| L-A1 | 10 new test functions | `test_regression_l_a1_dual_build_failure_disables_preview` (from `test_dual_build_failure_after_streaming_clear_disables_preview`) |
| L-A2 | the 4 `TestApprovalPreviewKeyPolicy` tests | `test_regression_l_a2_preview_key_never_authorizes_a_write` (from `test_preview_key_never_authorizes_a_write`) |
| L-A2 | C03 rewrite, in `TestPhaseC` in place of C03, not one of the 4 | none (it asserts today's behavior and fails after the fix by design; cannot be the pin) |

The explicit-once test also passes today and cannot be the pin.

## Implementation order, verification, and approval blockers

Order: L-A2 is gated on the L-A1 eligibility fix. The companion spec is independent and can land before or after both. Reserving `o` for preview makes `o` a dead key
while `previewable_renderer` is False, so L-A2 must not land first.

Test counts: L-A2 has 4 proposed tests. The C03 rewrite takes the place of C03
and is not one of the 4, so the net change for L-A2 is +4 collected tests. L-A1 adds
10 new test functions and migrates 2 (see "Fix design" and the test table).

Next step: review this spec, then approve it. Do not implement before approval.

Future baseline/verification must use scripts/run_tests.sh with
`tests/tui/test_apv_open_proposed.py`, `tests/tui/test_interrupt_overlay.py`,
`tests/tui/test_interrupt_hardening.py`,
`tests/tui/test_tool_call_lifecycle_regression.py`,
`tests/tui/test_tool_call_state_machine.py`, `tests/tui/test_tool_panel.py`,
`tests/tui/test_density_resolver.py`,
`tests/tui/test_tool_body_renderer_regression.py`,
`tests/tui/test_renderer_registry_streaming.py`, and
`tests/tui/test_invariants.py`. Adjust that owner set only when the
later fix names its exact paths. Run a changed test separately between baseline
and verification. Never run the entire TUI directory.

Approval blockers: none are open in the design. The investigation, the fix design, the
test count, and every decision in "Closed items" are in this spec or the companion spec. Two items stay
unverified and need a probe or live run: a panel that mounts after
its view, and the `ContextVar` tool id in a real agent thread. The spec was approved on 2026-10-11 and L-A1 and L-A2 are implemented. Acceptance on a live terminal is unverified.

## Closed items (2026-10-11)

The user accepted the recommendations from the investigation report (section 8)
for items 4 and 7. Full reasoning is in that report. Item 9 is new and
was approved with this spec on 2026-10-11.

Decisions on the absent overlay, late `dismiss_current`, site (c), callback order,
and cleanup failure moved to the companion spec. The numbers below keep their original
values so the investigation report's references stay valid; 1 to 3, 5, and 6 are in the
L-A2 section or the companion spec.

4. **Hint for `o` in command approvals:** `InterruptOverlay.action_open_proposed`
   calls `app._flash_hint("No preview for this approval")` (default `level=0`) on both
   early-return paths: no awaiting view, and a view whose `previewable_renderer` is
   `False`. `level` is a keyword-only integer; the spec does not use a string level.
7. **F6 `RENDERER_SLOTS` (closed, commit a25969e1404):** the table is an allowlist.
   `FileRenderer` and the other eight streaming-tier renderers were missing by
   oversight, not by design. All nine use the default `build_widget`, one
   `CopyableRichLog`, so each gets `("log",)`. The gate
   `test_every_body_renderer_has_a_component_contract` in `test_transcript_live.py`
   fails when a new renderer lacks an entry.
8. **Test migrations done (status note, not a decision):** `TestPhaseC` C01 to C06 call the real `on_key`. The two
   `_swap_renderer` tests in `test_apv_open_proposed.py` call the real code.
9. **`installed_renderer` is `None` for clamp 0, COMPACT, and `mount_static`:** these
   bodies are not the renderer's body. The normal-tier rebuild restores the renderer.
   Rejected alternative: keep the old value. It points at a body that is gone, so `o` would
   open a preview for a body the user cannot see.

## Review record

Two review loops (12 passes) ended without convergence. A third loop (5 passes, 2026-10-11)
also ended without convergence; its last pass found 0 HIGH, and the user then confirmed
the decisions and ordered the remaining findings applied. The last HIGH finding
came early; later passes found only citation and wording issues. On 2026-10-11 the
user ordered the spec shrunk: line numbers removed, history collapsed. The stop rule is owned by `AGENTS.md` ("Specs"). On 2026-10-11 the callback failure handling split into the companion spec (the user
accepted the split: this spec touched four subsystems). Status
was set to APPROVED on 2026-10-11 at the user's direction.
Rejected LOW findings: filename/title
mismatch (the filename is a stable identifier); retry-spec status citation (the
retry header names two states and this spec cites both).
