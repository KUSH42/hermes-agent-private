# Approval preview investigation (L-A1, L-A2)

**Date:** 2026-10-11
**Spec:** `2026-10-08-tool-rendering-lifecycle-approval-spec.md` (DRAFT, not edited except for a link to this report)
**Code state:** `feat/textual-migration` at `c00a85728e1`. No production code or test changed.
**Status of this report:** evidence only. It does not approve any fix.

## 1. Result

1. L-R1 closed the panel-adoption gap. The preview-eligibility gap stays open. After adoption, `view.panel` and `panel._view_state` are bound, but `previewable_renderer` stays `False` when approval starts. Only `_swap_renderer_impl` sets it. A write approval opens before completion, so no swap runs and `o` cannot open the preview.
2. L-A2 is confirmed on a real `HermesApp`. In APPROVAL, key `o` calls `dismiss_current("once")` and never calls `action_open_proposed`. This holds with a previewable view and without one. It holds for all four choice sets. Decision 1 precondition holds: Up, Down, Enter on `once` returns `once`.
3. `_swap_renderer_impl` publishes eligibility for the candidate class before the build. Five paths leave the published value different from the installed body (section 4).
4. Eligibility never clears. `mark_awaiting_user_input(False)`, `mark_tool_denied`, and completion leave `previewable_renderer` set. A later approval on the same view reuses the stale value (probe D4).
5. Failure site (b) (absent overlay) cannot be detected by the callback. Site (c) waits until the 60 s deadline. Site (a) denies at once but leaves state uncleaned if the publish partly succeeded (section 6).
6. Three existing tests pass whatever the code does: `TestPhaseC` C01 to C06 and the two `_swap_renderer` tests in `test_apv_open_proposed.py` copy the logic inline (section 7).

## 2. Scope, method, limits

- Read with line ranges: `cli.py`, `tool_panel/_completion.py`, `tool_panel/_footer.py`, `tool_panel/_core.py`, `overlays/interrupt.py`, `overlays/proposed_preview.py`, `overlays/_adapters.py`, `services/watchers.py`, `services/tools.py`, `services/keys.py`, `tool_blocks/_block.py`, `transcript/live.py`. Tests were read in part.
- Probes are throwaway scripts in `$CLAUDE_JOB_DIR/tmp` (outside the repo): `probe_la2.py`, `probe_la1_a.py` to `probe_la1_g.py`. Each ran on a real `HermesApp` with `HERMES_HOME` set to a scratch directory. The scratch run logs archive-preflight errors; they do not touch these paths.
- Probe classes `NotPreviewable` and `NonStreamPreviewable` subclass `FileRenderer`. They are registered in `RENDERER_SLOTS` inside the probe only, because the real builder raises `CapacityError` for any class name missing from that table (finding F6).
- **Unverified:** physical terminal appearance; real model/tool traffic; a late mount where the panel mounts after the view exists (code read only, section 5); the `transcript` service disabled case (no lease); thread timing of `call_from_thread` in the real callback (probe used an inline fake).

## 3. Findings

| ID | Fact | Evidence |
| --- | --- | --- |
| F1 | `mark_awaiting_user_input` sets `awaiting_user_input` and the block flag only. It does not set `previewable_renderer`. | `services/tools.py:2173-2189`; probes A and G: awaiting gives `previewable_renderer=False` while `bp._renderer.previewable=True`. |
| F2 | The only writer of `previewable_renderer` is `_swap_renderer_impl`. The only reader is `InterruptOverlay.action_open_proposed`. | `tool_panel/_completion.py:359-361`; `overlays/interrupt.py:1167`; grep over `hermes_cli/tui`. |
| F3 | The value is never cleared by approval end, denial, or completion. | `services/tools.py:1820-1824, 2191-2207`; probe D4. |
| F4 | The published value follows the candidate class, not the installed renderer or body. | Probes S3, S3b, S4, S5, S6. |
| F5 | `action_open_proposed` checks the flag only. It never checks that a body is attached. `live_awaiting_view()` returns the first awaiting view in dict order, not the view tied to the open overlay. | `overlays/interrupt.py:1154-1171`; `services/tools.py:2166-2171`. |
| F6 | With a transcript lease, `build_renderer_widget` raises `CapacityError` for every renderer class not in `RENDERER_SLOTS`. `FileRenderer` is not in the table. The swap to `FileRenderer` returns at the `CapacityError` branch while `previewable_renderer` is already `True`. | `transcript/live.py:179-208`; probe C (`FileRenderer build under lease: CapacityError`), probe B S1. Cause of the table gap is unknown; this may be intended or a defect. |
| F7 | `BodyPane` density, slow, and worker fallbacks mount a fallback widget but leave `_renderer` and `_block` unchanged. After D1 the `_block` reference is a detached widget. | Probe C D1, D2, D3, D3b. |
| F8 | Concept clause drift: `docs/concept.md:222-224` says a `build_widget` raise mounts `FallbackRenderer` output. The code does this only when the first build fails and the fallback build succeeds. If both fail, or on `CapacityError`, the old body stays and no fallback mounts. | `_completion.py:385-413`; probes S3, S4, S5. Report only; the concept doc is unchanged. |
| F9 | `mark_tool_denied` and `mark_awaiting_user_input(False)` use `tool_id` from a `ContextVar`; the probe ran with it unset. Not tested with a real tool context. | `cli.py:14158`. |

## 4. Installation table

Line numbers are for `c00a85728e1`. "Elig." is `view.previewable_renderer`. Rows come from probes B, C, and G unless marked "read".

Common facts for `_swap_renderer_impl` (`_completion.py:314`): the eligibility write is at 359-361 and runs only if `view_state.awaiting_user_input` is true. `saved_renderer` is captured at 381. The streaming clear at 370-373 runs only if `supports_streaming=False`. The mount boundary: `replace_body_widget` (`tool_blocks/_block.py:402-418`) calls `remove()` and `mount()` without await; the DOM change completes after the call returns.

| Row | Renderer reference | Attached body | Mutation order | Async mount boundary | Failure cleanup | Elig. source | Lines | Observed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Initial mount | `BodyPane._renderer = renderer_cls(...)` | Block passed to `BodyPane` (here `WriteFileBlock`) | Renderer picked in `__init__`, no widget built | none | On error: `PlainBodyRenderer`, `_renderer_degraded=True` | none (flag default `False`) | `_footer.py:153-197` | A: renderer `FileRenderer`, elig. `False` |
| Late mount | unchanged | unchanged | `ToolPanel.on_mount` flushes `_pending_renderer_swap`, then `_associate_tool_panel` | none | swap failure logged, slot kept | none added by association | `_core.py:348-366`; `tools.py:1388-1412` | read only |
| Candidate build | `_body_pane._renderer` assigned after a successful build | old body until replace | build (381-384), assign, `replace_body_widget` (425) | `replace_body_widget` | see below | candidate class `previewable` | `_completion.py:381-384` | B S1: see F6 |
| Streaming clear | none | `CopyableRichLog` children of `BodyPane` removed | clear (373) before build (383) and again after (463) | `remove()` is not awaited | none: clear is not undone | candidate class | `_completion.py:370-373, 462-463`; `_footer.py:527-540` | S3: logs 2 to 0, old block stays |
| Dual build failure | restored to `saved_renderer` (412) | old body, minus cleared logs | first build fails, fallback build fails, restore, return | none | restore only | candidate (already published) | `_completion.py:385-413` | S3: elig. `True`, renderer old. S3b: elig. `True`, installed `NotPreviewable` |
| Fallback build ok | `FallbackRenderer` (405) | fallback widget via `replace_body_widget` | first build fails, fallback built, assign, replace | `replace_body_widget` | `failed_renderer_classes` updated | candidate (stale) | `_completion.py:392-406` | S5: elig. `True`, renderer `FallbackRenderer` |
| Body replacement | `_body_pane._renderer` set before replace | new widget after replace | assign (384), replace (425) | `replace_body_widget` | on raise: log, return; `_renderer` stays new | candidate | `_completion.py:416-428` | S6: elig. `True`, widget unchanged, `_renderer` already new (code read; same class in probe) |
| `return` `_err_body_locked` | unchanged | unchanged | none | none | none | unchanged (stale) | `_completion.py:320-321` | S7: elig. unchanged |
| `return` deferred (`_body_pane is None`) | unchanged | none yet | slot saved for `on_mount` | none | none | unchanged | `_completion.py:322-326` | S9: elig. unchanged; swap replays at mount, which publishes then |
| `return` `_owns_rendering` | unchanged | block-owned body | none | none | none | unchanged | `_completion.py:332-335` | S8: elig. unchanged |
| `return` `CapacityError` | unchanged | old body, minus cleared logs | clear (373), build raises, flash, return | none | `_history_paged_output=True` | candidate (already published) | `_completion.py:385-389` | S4: elig. `True`, no new body; also F6 |
| `return` dual build failure | see "Dual build failure" | | | | | | `_completion.py:413` | S3, S3b |
| `return` `replace_body_widget` failure | see "Body replacement" | | | | | | `_completion.py:428` | S6 |
| Density fallback | `_renderer` unchanged | `FallbackRenderer` `BodyFrame` only; old block detached | build, fallback build, `query("*").remove()`, mount | `mount` not awaited | both builds fail: exception leaves `apply_density`; body intact | none touched | `_footer.py:399-410` | D1: elig. `False`, renderer `FileRenderer`, `_block` detached. D1b: `RuntimeError` out, body intact |
| Slow placeholder | unchanged | old children plus `BudgetStatic` placeholder | build skipped, `query("*").remove()`, mount placeholder, start worker, set 2 s timer | worker thread; `call_from_thread` | none | none touched | `_footer.py:426-438` | D2 placeholder row: children `[WriteFileBlock, CopyableRichLog, BudgetStatic]` |
| Worker fallback | unchanged | `FallbackRenderer` `BodyFrame` after `_swap_in_real_widget` | worker build raises, fallback build, marshal, clear placeholder, mount | thread to loop | `_swap_in_real_widget` releases widget if flag cleared | none touched | `_footer.py:476-525` | D2 after: `BodyFrame`, `_renderer` unchanged |
| `_slow_kill` | unchanged | fallback widget mounted beside old children | cancel worker, build fallback, clear flag, clear placeholder, mount | none | on build raise: `Static("(render failed ...)")` | none touched | `_footer.py:444-472` | D3: `[WriteFileBlock, CopyableRichLog, BodyFrame]`. D3b: `Static` |
| Failed fallback build | see density, worker, `_slow_kill` rows | | | | | | | D1b, D3b |

Probe note: no row changed `previewable_renderer` in `BodyPane` code. That is correct today only because `BodyPane` never reads the flag.

## 5. L-R1 re-trace

- `open_tool_generation` binds the block to the view and calls `_associate_tool_panel` (`services/tools.py:1566-1567`). `start_tool_call` repeats both (`1783-1784`). `ToolPanel._on_mount_impl` calls `_associate_tool_panel(vs, panel=self)` (`_core.py:361-366`).
- Probe G: after `open_tool_generation(0, "write_file")` and `start_tool_call(..., gen_index=0)`, the view object is the same, `p is gp`, and `panel._view_state is view`. Probe A (direct start) shows the same binding. **L-R1 closed the adoption gap.**
- `_associate_tool_panel` does not touch `previewable_renderer`. The L-A1 gap that remains is the eligibility source (F1, F2), not adoption.
- Late mount (panel mounts after the view): code path exists at `_core.py:361-366`. Not probed. Recorded as unverified.
- Reuse for the fix: call the eligibility refresh from `_associate_tool_panel` and from `mark_awaiting_user_input(True)`. Do not add a second association path.

## 6. Callback publication (L-A1 failure sites)

Probe E used a fake `tui` whose `call_from_thread` runs inline. It called `HermesCLI._write_approval_callback` in a worker thread.

| Site | Observed | Gap |
| --- | --- | --- |
| (a) publish raises | Returns `deny` at once. One flash. `approval_state` and awaiting flag were never set in this fake. | When the setattr runs but the raise comes later, the outer `except` (`cli.py:14162-14179`) does not clear `approval_state` or the flag (code read). |
| (b) overlay absent | Probe E (b): `app.approval_state = state` returns normally. The overlay count is 0. No exception. No log. Nobody reads the queue. | `on_approval_state` (`watchers.py:600-618`) has no `else` for `ov is None`. The callback loops to the 60 s deadline, then denies. |
| (c) mark raises | Thread stays alive after 2 s, `approval_state` stays set, no flash, no deny. A later queue `deny` ends it. | The inner `except` (`cli.py:14160-14161`) logs at debug only and does not deny. The deadline deny is the only exit. |
| baseline | Waits on queue, then clears state and flag. | none |

Order today: publish `approval_state` (watcher shows overlay), then mark awaiting, then wait on queue.

## 7. L-A2 key path and inventories

### Key path (probe `probe_la2.py`)

- `HermesApp.on_key` calls `_svc_keys.dispatch_key` (`app.py:2721`). In APPROVAL, `dispatch_key` handles Up, Down, Enter, Tab and diff scroll (`services/keys.py:563-606`). It does not handle `o`.
- `InterruptOverlay.on_key` (`interrupt.py:905-950`) runs the accelerator block for UNDO, CLARIFY, APPROVAL. Pass 1: exact id. Pass 2: unique first character. For `o`, pass 2 selects `once` and calls `dismiss_current("once")`, then `prevent_default()`.
- The Binding `o` to `open_proposed` (`interrupt.py:238`) is not `priority=True`. Probe: in all four runs `action_open_proposed` was never called; `dismiss_current("once")` was called once and `once` reached the queue. I infer, from the observed result and Textual's key-event-before-binding order, that `on_key` handles the key first. This inference was not probed in isolation.
- App-level `Binding("o", "focus_output")` exists (`app.py:285`). It did not fire in APPROVAL. It does not affect the result.
- Choice sets probed: write `[once, session, always, deny]`; command with a long command `[once, session, always, deny, view]`; command without permanent `[once, session, deny]`. A short command with permanent choices equals the write set; not run separately. In each, only `once` starts with `o`. `ChoiceOverlayState` approval producers at HEAD: `cli.py:14142` (write) and `cli.py:14006` (command, via `_approval_choices`, `cli.py:14074`). `cli.py:13831` is the CLARIFY producer, not APPROVAL.
- Up, Down, Enter on `once` returns `once` (probe `up/down/enter -> once`). Decision 1 condition holds.
- `action_open_proposed` with no awaiting view: silent return, no exception, no hint (probe F, last line). With `previewable_renderer=False`: silent return. With `True`: `ProposedPreviewModal` opens, `approval_state` stays set, Esc closes it, state still set. Preview opens and closes without any permission answer.

### UI strings that show `o`

- `Binding("o", "open_proposed", "Open proposed", show=True)` at `interrupt.py:238`. Where the footer renders this label was not probed.
- Docstring `proposed_preview.py:3` ("Opened by InterruptOverlay.[o]").
- Choice labels are the ids (`_adapters.py:30-32`): `once`. No `o` hint is drawn in the choice rows (code read; render not probed).
- UNDO text at `interrupt.py:985` uses `[y]` and `[n]`; unaffected.

### Tests that copy logic instead of calling code

- `test_interrupt_hardening.py::TestPhaseC`: C01 to C06 each inline a one-pass loop (`event.key == choice.id or event.key == choice.id[:1]`). Lines 344-460. None calls `InterruptOverlay.on_key`. All pass whatever `on_key` does. C03 asserts `once` for `o`. C04, C05, C06 copy the same loop. Recommend: C03 migrates to the real `on_key` as the spec requires; C01, C02, C04, C05, C06 also gain no protection and may migrate in the same fix. This is a recommendation, not a decision.
- `test_apv_open_proposed.py`: 20 tests. `test_swap_renderer_sets_previewable_renderer_when_awaiting` and `test_swap_renderer_does_not_set_previewable_when_not_awaiting` (lines 226-250) copy the publication lines and use `MagicMock` views. They pin the stale order only in name, not in behavior. Migrate both to call `_swap_renderer_impl` on a mounted panel.
- Other APV-OP tests (`test_o_action_*`, modal tests) call real `action_open_proposed` or the modal and stay valid.
- `test_apv_e_file_renderer_awaiting.py` binds the real `_swap_renderer` and checks `view_state` threading. It does not pin eligibility.

## 8. Decision proposals (for the user)

Each item names a choice for an approval blocker. None is approved.

1. **Eligibility owner:** `ToolRenderingService` (`services/tools.py`) owns `previewable_renderer`. It computes the value from the effective renderer class of the attached body. It recomputes on: `mark_awaiting_user_input(True)`, `_associate_tool_panel`, and after each body mutation in `_swap_renderer_impl`. It clears the value on `mark_awaiting_user_input(False)`, `mark_tool_denied`, and completion.
2. **Installed-body owner:** `BodyPane` owns `_renderer` and the attached body widget. It must set `_renderer` only after the new body is mounted, and clear the previewable flag when the effective renderer is a fallback. Density, slow, worker, and `_slow_kill` paths must publish the same effective-renderer fact. If this needs a `BodyPane` change that alters behavior beyond the flag, split it into its own spec (spec text already allows this).
3. **Callback order:** (1) refresh eligibility, (2) publish `approval_state`, (3) overlay show is confirmed, (4) `mark_tool_awaiting_approval(True)`.
4. **Absent-overlay detection (blocker):** recommend the watcher. `on_approval_state` returns an acknowledgement (or the app exposes `approval_overlay_ready`) and the callback checks it after `call_from_thread` returns. The watcher owns the error log; the callback owns the deny. Reason: the callback cannot see the DOM; the watcher cannot reach the queue except through the state object, which it already has. Alternative (watcher puts `deny` on `state.response_queue`) is simpler, and `_make_on_resolve` already shows the pattern. This choice needs the user.
5. **Site (c) (blocker):** keep the spec default: the inner `except` denies and returns, with `exc_info` at warning level or higher.
6. **Cancel mechanism for a late `dismiss_current` (blocker):** after an immediate deny, set `state.response_queue = None` in the cleanup, or mark the state as resolved, and make `_make_on_resolve` skip a resolved state. Not probed.
7. **Hint for `o` in command approvals (blocker):** owner `InterruptOverlay.action_open_proposed`; channel `app._flash_hint` with a short text, level info. Today the no-view path is silent (probe F).
8. **Cleanup-failure rule:** log warning with traceback, deny exactly once, do not reach the outer `except`. Matches spec text.
9. **Order of work:** L-A1 first, then L-A2 (spec rule). Add F6 to the fix spec: decide whether `FileRenderer` belongs in `RENDERER_SLOTS`. Without that, the preview eligibility fix still may not install the body under a lease.

## 9. Open items and unverified paths

- Physical appearance and a live write approval: unverified.
- Late mount of a panel after the view: unverified (code read only).
- Lease-disabled run (`service.enabled=False`): unverified; F6 may not apply.
- Whether `RENDERER_SLOTS` omitting `FileRenderer` is intended: unknown; ask the owner of `transcript/live.py`.
- `ContextVar` tool id in a real agent thread: unverified (F9).
- Hint rendering of the `o` Binding label: not probed.
- Existing silent catch in a file read: `cli.py:14185-14186`, `14210-14211`, and `14215-14216` (`except Exception: pass` around the `approval_state` and awaiting-flag clears), plus `14205-14206` (`invalidate`). Reported per the error-handling rule; not changed.
- Concept doc drift F8: report to the user; not edited.

## 10. Size of work

Files read: 17 (all with line ranges) plus 6 throwaway probe scripts written outside the repo. Files written in the repo: 0 (the spec link line is the only planned edit).
