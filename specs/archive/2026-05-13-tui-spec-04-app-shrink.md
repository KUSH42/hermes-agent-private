# TUI Spec 04 — Shrink `app.py` to ≤1500 LOC

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Test file:** `tests/tui/test_invariants.py` (invariant gates) + `tests/tui/test_app_shrink_phases.py` (per-phase regression)
**Estimated tests:** ~22
**Addresses:** ARC-4, ARC-9, ARC-13, ARC-14, ARC-19
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md`
**Severity:** HIGH (ARC-4); MED for the rest

---

## Summary

`app.py` is 2886 LOC. About a third is mechanical boilerplate — lifecycle hook bodies, tool-service passthroughs, and context-menu forwarders — that belongs on the owning service, not the app shell. This spec drains five categories of bloat in independent phases, each PR-able separately, leaving `app.py` as a thin wiring layer (≤ 1500 LOC).

---

## 1. Problem

`app.py` is 2886 LOC and a third of it is mechanical:
- **Lifecycle hooks (ARC-4/9):** `_lc_*` methods at `:1725-1999` — 20 of them. `services/lifecycle_hooks.py` (166 LOC) exists but only contains the registration plumbing; the bodies live on the app.
- **Tool-service passthroughs (ARC-4/19):** `:2504-2646` — 18+ methods (`mount_tool_block`, `open_streaming_tool_block`, `complete_tool_call`, `append_tool_output`, `open_reasoning`, `append_reasoning`, `close_reasoning`, `start_tool_call`, `cancel_tool_call`, `open_tool_generation`, `append_generation_args_delta`, `append_streaming_line`, `close_streaming_tool_block`, `close_streaming_tool_block_with_diff`, `remove_streaming_tool_block`, `set_plan_batch`, `mark_plan_running`, `mark_plan_done`, `current_turn_tool_calls`) plus 3 more forwarding to `_svc_io` (`play_tte_blocking`, `_stop_tte_main`, `stop_tte`). All just forward to the owning service; the wrapper serves no caller.
- **MCP message handlers (ARC-4):** `:1350-1371`.
- **Context-menu passthroughs (ARC-4):** `:2669-2725` — 19 methods forwarding to `_svc_context` (3 async: `on_click`, `_show_context_menu_for_focused`, `_show_context_menu_at`; 16 sync including `on_tool_panel_path_focused`, `_dismiss_all_info_overlays`). `_focus_blocking_overlay_visible` at `:2728` is NOT a passthrough (real DOM-query logic). Browse-mode methods at `:2651-2668` are `_svc_browse` passthroughs — deferred to future cleanup.
- **Theme-service passthroughs (ARC-4):** `:2787-2814` — 7 methods forwarding to `_svc_theme` (`apply_skin`, `_apply_override_dict`, `refresh_slash_commands`, `_get_selected_text`, `_populate_slash_commands`, `set_status_error`, `_copy_text_with_hint`). Note: `_flash_hint` at `:2802` is in this range but is NOT a passthrough — it contains its own logic and is handled in Phase E.
- **Shim `input_widget.py` (ARC-13):** 6-line module imported by one production site, `overlays/_modal_mixin.py:137`.
- **`flash_*` API sprawl (ARC-14):** Sites that bypass `FeedbackService.flash()` (i.e. still call the `app._flash_hint()` passthrough instead of `feedback.flash()` directly): `app._flash_hint` itself, `services/theme.py:317` (`flash_hint`), `services/sessions.py:164` (`flash_sessions_max`), `overlays/interrupt.py:899` (`_flash_replace_border`). Note: `tool_blocks/_header.py` (lines 647, 662, 676) and `tool_panel/_actions.py._flash_header` (line 202) already delegate to `self.app.feedback.flash()` and are pre-compliant.

## 2. Fix

Sequenced refactor — each phase landable independently.

### Phase A — lifecycle hooks
- Move each `_lc_*` body to its owning service:
  - turn-warning / warning-banner hooks (`_lc_dismiss_turn_warning_banner`) → `services/feedback.py`
  - `_lc_drain_gen_queue` → `services/tools.py`
  - `_lc_desktop_notify` → `desktop_notify.py` (already-existing module)
  - `_lc_session_switch_cleanup`, `_lc_session_resume_reset` → `services/sessions.py`
  - OSC progress hooks (`_lc_osc_progress_start`, `_lc_osc_progress_end`) → `services/io.py`
  - Remaining stateless hooks (`_lc_reset_turn_state`, `_lc_clear_output_dropped`, `_lc_clear_spinner_label`, `_lc_clear_active_file`, `_lc_reset_response_metrics`, `_lc_clear_streaming_blocks`, `_lc_restore_input_placeholder`, `_lc_chevron_done_pulse`, `_lc_auto_title`, `_lc_reset_compact_flags`, `_lc_schedule_error_autoclear`, `_lc_cancel_error_timer`, `_lc_dismiss_info_overlays`) → new `services/app_hooks.py`, containing a new `AppHooksService(AppService)` class. **Do NOT add bodies to `services/lifecycle_hooks.py`** — that module is the pure registry (`AgentLifecycleHooks`) and must stay so.
- `app.py` keeps only `_register_lifecycle_hooks()` (the registration loop). The handler bodies become service methods registered via `_register_lifecycle_hook("event_name", service.handler)`.

### Phase B — tool-service passthroughs
- Delete the 21+ passthrough methods at `app.py:2504-2646` (18 to `_svc_tools` + 3 to `_svc_io`).
- Add a public alias `self.tools = self._svc_tools` on `HermesApp` so callers can do `self.app.tools.mount_tool_block(...)`. Do NOT leave callers accessing `self.app._svc_tools` directly (that's a private attribute).
- Update callers: `self.app.mount_tool_block(...)` → `self.app.tools.mount_tool_block(...)`.

### Phase C — context-menu and theme-service passthroughs
- Delete the 19 context-menu passthrough methods at `app.py:2669-2725`: 3 async (`on_click`, `_show_context_menu_for_focused`, `_show_context_menu_at`) + 16 sync (`on_path_search_provider_batch`, `_build_context_items`, `_copy_code_block`, `_copy_tool_output`, `_build_tool_block_menu_items`, `_copy_path_action`, `_open_external_url`, `on_copyable_rich_log_link_clicked`, `_open_path_action`, `_copy_all_output`, `_copy_panel`, `_copy_text`, `_paste_into_input`, `_clear_input`, `on_tool_panel_path_focused`, `_dismiss_all_info_overlays`), all forwarding to `_svc_context`. Note: `_focus_blocking_overlay_visible` at :2728 contains real DOM-query logic — keep it on the app. Add a public alias `self.ctx = self._svc_context`; update callers to `self.app.ctx.<method>(...)`.
- Delete the 7 theme-service passthrough methods at `app.py:2787-2814` (forwarding to `_svc_theme`): `apply_skin`, `_apply_override_dict`, `refresh_slash_commands`, `_get_selected_text`, `_populate_slash_commands`, `set_status_error`, `_copy_text_with_hint`. Add a public alias `self.theme = self._svc_theme`; update callers.
- Do NOT touch browse-mode methods at `:2651-2668` (`action_toggle_minimap`, `action_toggle_browse_mode`, `watch_browse_index`, `action_jump_subagent_prev`, `action_jump_subagent_next`) or `_flash_hint` at `:2802`. The browse methods are `_svc_browse` passthroughs scoped for a future cleanup; `_flash_hint` is handled by Phase E.

### Phase D — shim removal
- `input_widget.py` is a 6-line re-export shim. It is imported from **~31 production sites** across: `app.py` (×5), `overlays/_modal_mixin.py`, `overlays/skill_picker.py` (×4), `overlays/config.py` (×2), `tool_panel/_actions.py`, `services/theme.py` (×3), `services/commands.py` (×3), `services/context_menu.py` (×3), `services/keys.py` (×7), `widgets/anim_config_panel.py` (×2). All import `HermesInput`; the shim re-exports it from `hermes_cli.tui.input.widget`.
- Migrate **all 33 import sites** from `from hermes_cli.tui.input_widget import HermesInput` → `from hermes_cli.tui.input.widget import HermesInput`. The `subprocess` re-export in `input_widget.py` is only used by tests (for patching); migrate those test patch targets separately.
- Delete `input_widget.py` only after all production import sites are migrated.
- Note: all imports are already local (function-scoped) to avoid circular deps; keep them local.

### Phase E — flash service consolidation (ARC-14)
- `FeedbackService.flash(channel: str, priority: int, ...)` is the single chokepoint (already exists per `feedback.py`).
- The following sites still bypass it and must be converted to thin wrappers:
  - `app._flash_hint` → keep the method, make body `self.feedback.flash("hint-bar", text, duration=duration, key=key, priority=priority)` (it already does this — verify no private state remains).
  - `services/theme.py:317` (`flash_hint`) → already calls `self.app.feedback.flash(...)`. Confirm no private timer.
  - `services/sessions.py:164` (`flash_sessions_max`) → currently calls `self.app._flash_hint(...)`; update to call `self.app.feedback.flash(...)` directly.
  - `overlays/interrupt.py:899` (`_flash_replace_border`) — **out of Phase E scope**. This method toggles a CSS class via `self.set_timer(0.3, ...)` to produce a border pulse animation. It is not a flash-service call and has no feedback channel. Leave as-is.
- Pre-compliant sites (no action needed): `tool_blocks/_header.py` lines 647/662/676; `tool_panel/_actions.py` line 202; `pane_manager.py`, `tool_panel/_core.py`, `_completion.py`.
- A wrapper is allowed (UX ergonomics) but it MUST delegate to `FeedbackService.flash(...)`. No private timers, no private state.

## 3. Scope (in)

- All five phases. Each can land as its own PR.
- Invariant gates added to `tests/tui/test_invariants.py`.
- Per-phase regression tests in `tests/tui/test_app_shrink_phases.py`.

## 4. Tests

- **D1** — `wc -l hermes_cli/tui/app.py` ≤ 1500. Gate: `test_invariants.py::TestILAPP1`.
- **D2** — `app.py` has zero method bodies that are a sole delegation to a service. AST sweep: collect methods whose body is exactly one `Return(Call(Attribute(...)))` node where the callee root is `self._svc_*`; assert count == 0. This is an AST-level check — multi-line calls with kwargs count the same as one-liners (they still produce a single `Return` node wrapping a `Call`). Gate: `test_invariants.py::TestILAPP2`.
- **D3** — `input_widget.py` does not exist in the git tree. Gate: `test_app_shrink_phases.py::TestPhaseD`.
- **D4** — Every `flash_*`-named method in non-`FeedbackService` modules either calls `FeedbackService.flash(...)` or delegates through a method that does (AST check, one level deep). Gate: `test_invariants.py::TestILFLASH1`.
- **D5** — Existing tests pass with no regressions: `test_app_shell.py`, `test_feedback_service.py`, `test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`. These are run as-is after each phase; no new tests needed for D5 — their passage is the gate.

## 5. Invariant gate

`tests/tui/test_invariants.py`:
- `TestILAPP1` — line-count gate on `app.py`.
- `TestILAPP2` — AST sweep rejecting `def fn(self, ...): return self._svc_*.fn(...)`-style 1-liner passthroughs in `app.py`.
- `TestILFLASH1` — every `flash_*` method body in non-`FeedbackService` code either calls `FeedbackService.flash(...)` or is a delegating wrapper (one-hop rule).

## 6. Implementation order

1. **Phase D** first — smallest change (2 lines), zero caller impact, deletes technical debt with no risk.
2. **Phase B** — tool passthroughs; high call-site count but mechanical; add `app.tools` alias first, then delete forwarders.
3. **Phase C** — context passthroughs; same pattern as B; add `app.ctx` alias first, then delete forwarders.
4. **Phase A** — lifecycle hooks; requires reading each hook body and choosing correct owning service; do last among structural changes.
5. **Phase E** — flash consolidation; requires Phase A done (to confirm no new `_flash_hint` callers were added); run TestILFLASH1 gate after.

## 7. Risks

- Phase B / C update many call sites; if any caller passes kwargs the service method doesn't accept, migration breaks. Grep all callers before deleting any forwarder.
- Phase E: `services/sessions.py.flash_sessions_max` currently calls `self.app._flash_hint(...)` — changing to `self.app.feedback.flash(...)` requires the session service to have `self.app`. All services inherit `AppService` (`services/base.py`) which provides `self.app`; `self.app.feedback` is the `FeedbackService` instance. This is safe.
- Phase E flash consolidation must preserve cancellation/priority semantics locked in by spec RX1 (`/home/xush/.hermes/2026-04-22-tui-v2-RX1-feedback-service-spec.md`), specifically the channel priority contract. Run the existing `test_feedback_service.py` suite after Phase E to verify.

## 8. Test file layout

```python
# tests/tui/test_app_shrink_phases.py

class TestPhaseD:  # 4 tests
    def test_input_widget_shim_removed(self): ...       # D3: file absent from tree
    def test_all_callers_use_direct_import(self): ...   # D3: grep confirms no remaining input_widget imports in production code
    def test_no_circular_import(self): ...              # import hermes_cli.tui.app succeeds
    def test_subprocess_patch_target_updated(self): ... # test patch target for subprocess moved to input.widget

class TestPhaseALifecycleHooks:  # 4 tests
    def test_app_hooks_service_exists(self): ...          # services/app_hooks.py exists, AppHooksService importable
    def test_lc_methods_removed_from_app(self): ...       # AST: no def _lc_* methods on HermesApp class body
    def test_hooks_still_registered(self): ...            # AgentLifecycleHooks registry has expected hook names after init
    def test_on_turn_end_fires_drain_gen_queue(self): ... # mock _svc_tools; fire on_turn_end_any; confirm drain_gen_queue called

class TestPhaseBPassthroughs:  # 4 tests
    def test_tools_alias_public(self): ...              # app.tools is _svc_tools
    def test_no_svc_tools_passthroughs(self): ...       # AST: 0 single-line return self._svc_tools.*
    def test_svc_io_passthroughs_removed(self): ...     # AST: 0 single-line return self._svc_io.*
    def test_callers_use_app_tools(self): ...           # grep: no remaining app.mount_tool_block calls

class TestPhaseCPassthroughs:  # 5 tests
    def test_ctx_alias_public(self): ...                # app.ctx is _svc_context
    def test_no_svc_context_passthroughs(self): ...     # AST: 0 single-line return self._svc_context.* in app.py
    def test_callers_use_app_ctx(self): ...             # grep: no remaining app._copy_code_block calls
    def test_theme_alias_public(self): ...              # app.theme is _svc_theme
    def test_no_svc_theme_passthroughs(self): ...       # AST: 0 single-line return self._svc_theme.*

class TestPhaseEFlash:  # 2 tests
    def test_sessions_flash_max_delegates(self): ...   # sessions.flash_sessions_max calls feedback.flash
    def test_flash_hint_no_private_timer(self): ...    # app._flash_hint body only calls feedback.flash

# TestILAPP1, TestILAPP2, TestILFLASH1 live in test_invariants.py (existing gate file)
# D5 uses existing test files (no new tests needed — regression gate)
# Total new tests: ~22 (4 + 4 + 4 + 5 + 2 = 19 in test_app_shrink_phases.py, 3 gates in test_invariants.py)
```

## 9. Acceptance

- 5 phases shipped; each can be reverted independently.
- 3 invariant gates in `test_invariants.py` pass.
- `app.py` line count ≤ 1500.
