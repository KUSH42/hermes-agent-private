# TUI Spec 17 — Modal arbiter / assist invariant II

**Date:** 2026-05-13
**Status:** IMPLEMENTED (2026-05-13)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (WID2-1..21)
**Severity:** HIGH (WID2-1); MED (WID2-2..8); LOW (WID2-9..21)
**Test file:** `tests/tui/test_modal_arbiter_ii.py`
**Estimated tests:** ~25

---

## Summary

Survivor widget/overlay issues after MOD-R1..R5, TAUD-6 (ILASSIST-1), and Spec 06 mount-guard sweep.

Most consequential: (1) `MinSizeBackdrop` is manually push/pop'd outside the `ModalOverlayMixin` contract — any code path that removes the widget without `pop_modal` leaves a stale stack entry; (2) `action_dismiss_autocomplete` bypasses `_resolve_assist(AssistKind.NONE)` — direct ILASSIST-1 violation that the AST sweep missed because the assist-mutating call isn't a direct reactive assignment; (3) `_NowSection.show_call` mounts a child with id `"now-line"` before the prior `old.remove()` (async) completes — `DuplicateIds` under stress.

---

## WID2-1 [HIGH] `MinSizeBackdrop` not in modal arbiter contract

### Problem
`min_size_overlay.py:57`, `app.py:1080-1089`. `MinSizeBackdrop` inherits `Widget`, not `ModalOverlayMixin`. The push/pop happens manually in `_evaluate_min_size_overlay`:
```python
self.push_modal(bd)
...
self.pop_modal(bd)
```
But the widget is also removed via `bd.remove()` on screen rebuild and via error paths. Removal without paired `pop_modal` leaves a stale entry — `is_modal_active()` returns True forever and `top_modal()` returns a dangling widget.

### Fix
Convert to `MinSizeBackdrop(ModalOverlayMixin, Widget)` with `_push_modal_on_mount=False` (manual push retained for the "only when window too small" semantic).

**Do NOT add a separate `on_unmount` override.** `ModalOverlayMixin.on_unmount` (line 96-110 of `_modal_mixin.py`) already calls `self.app.pop_modal(self)`. Adding a second explicit `pop_modal` before `super().on_unmount()` would cause a double-pop: the explicit call removes the widget from `_modal_stack`, then `ModalOverlayMixin.on_unmount` calls `pop_modal` again — `list.remove` raises `ValueError` on the missing entry.

The correct implementation:
1. `MinSizeBackdrop(ModalOverlayMixin, Widget)`, `_push_modal_on_mount = False`.
2. In `_evaluate_min_size_overlay`, **remove** the explicit `self.pop_modal(bd)` call at line 1088 — `on_unmount` from the mixin will handle it when `bd.remove()` fires.
3. Override `dismiss_overlay()` to be a no-op (backdrop is removed only by window-size logic, not Esc/dismiss):
   ```python
   def dismiss_overlay(self) -> None:
       pass  # removal controlled by _evaluate_min_size_overlay, not Esc
   ```
4. `has_focus_capturing_modal()` already whitelists the type; no change needed there.

### Tests (3)
- `test_minsize_backdrop_unmount_pops_modal` — push, then `await bd.remove()`; assert stack empty.
- `test_minsize_backdrop_double_remove_idempotent` — remove twice; no exception.
- `test_minsize_backdrop_no_focus_capture` — push; assert `app.has_focus_capturing_modal()` is False (type-whitelisted).

---

## WID2-2 [MED] `action_dismiss_autocomplete` bypasses `_resolve_assist`

### Problem
`input/_autocomplete.py:283-286`:
```python
def action_dismiss_autocomplete(self) -> None:
    """Dismiss completion overlay without affecting agent-interrupt semantics."""
    if self._completion_overlay_visible():
        self._hide_completion_overlay()
```
Violates TAUD-6 ILASSIST-1: every assist-state mutation must route through `_resolve_assist(AssistKind.NONE)`. After this action, `self.assist` reactive still says `OVERLAY` while UI is hidden → `_compute_mode()`, `picker_legend`, `placeholder` drift.

Note: the `_set_ghost("")` call shown in the original audit is NOT present in the current code; only `_hide_completion_overlay()` is called. The assist-reactive drift problem remains regardless.

The ILASSIST-1 AST sweep didn't fire because this method doesn't write `self.assist =`; it mutates the *consequences* (overlay visibility) without going through the canonical setter.

### Fix
1. Replace with `self._resolve_assist(AssistKind.NONE)`.
2. Tighten ILASSIST-1: in addition to "every `self.assist = X` must be inside `_resolve_assist`", add a second rule: "no `_hide_completion_overlay` / `_set_ghost` call outside `_resolve_assist` (with allow-list for `_resolve_assist` itself)". AST scan.

### Tests (2)
- `test_action_dismiss_autocomplete_resolves_assist` — call action; assert `self.assist == AssistKind.NONE`.
- `test_ilassist1_extended_scan` — AST scan flags any direct `_hide_completion_overlay` outside `_resolve_assist`.

---

## WID2-3 [MED] `_NowSection.show_call` race on async remove

### Problem
`widgets/plan_panel.py:172-183`. `old.remove()` returns `AwaitRemove` (async). The next line `self.mount(entry)` with `id="now-line"` can fire before the remove drains → `DuplicateIds`.

### Fix
Either:
1. Make `show_call` `async`, `await old.remove()` before `mount`.
2. OR mutate the existing widget in place by adding an `update(text: str)` method to `_PlanEntry` that writes to its inner `Label`/`Static` child, then calling `entry.update(text)` inside `show_call` instead of remove+mount.

Option 2 preferred (no widget churn). **Implementation note for Option 2**: `_PlanEntry` must expose `def update(self, text: str) -> None` that delegates to `self.query_one(Label).update(text)` (or equivalent). The spec considers `_PlanEntry` opaque; implementors must add this method before wiring `show_call`.

### Tests (1)
- `test_show_call_rapid_succession_no_duplicate_ids` — call `show_call(c1)` then `show_call(c2)` within the same compose tick; assert no `DuplicateIds`.

---

## WID2-4 [MED] `SubAgentPanel._open_time` captured at `__init__`

### Problem
`sub_agent_panel.py:139`. `self._open_time = monotonic()` runs at `__init__`. Eager-constructed panels report inflated elapsed.

### Fix
Move to `on_mount`. Document the source-of-truth ("time since panel mounted, not since panel created").

### Tests (1)
- `test_open_time_set_on_mount` — construct panel; sleep 0.1s; mount; elapsed reads ≤0.05s.

---

## WID2-5 [MED] `InterruptOverlay.present(replace=…)` focus gap

### Problem
`overlays/interrupt.py:263-272, 273-284`. `_teardown_current` pops modal stack, then `call_after_refresh(_activate, payload)` re-pushes. Between the two refresh ticks `has_focus_capturing_modal()` returns False → `HermesInput.can_focus` flips True transiently.

### Fix
Re-push synchronously BEFORE `call_after_refresh`. Or defer the pop until inside `_activate` so stack is never empty.

### Tests (1)
- `test_present_replace_modal_stack_non_empty` — instrument `app._modal_stack`; call `present(replace=…)`; assert at no point the stack contains zero modal-capturing widgets.

---

## WID2-6 [MED] `CompletionOverlay` not in modal arbiter

### Problem
`completion_overlay.py:103` (no mixin). `input/widget.py:583-589` `_on_key` calls `dismiss_top_modal()` first; only on False does it dismiss the overlay. If any stale modal is on the stack, escape misroutes.

### Fix
Invert the order in `HermesInput._on_key`: dismiss completion overlay first, then `dismiss_top_modal()`. Completion overlay does not need to be a focus-capturing modal (it's input-anchored), but its dismiss must precede the generic modal pipeline.

### Tests (2)
- `test_escape_dismisses_completion_before_modal` — completion visible AND a stale `ContextMenu` modal on stack; press Esc; assert completion hidden first; second Esc dismisses ContextMenu.
- `test_escape_routes_correctly_without_stale_modal` — only completion visible; one Esc hides it.

---

## WID2-7 [MED] `HermesInput.can_focus` as `@property`

### Problem
`input/widget.py:112-118`. The current `@property` returns `not self.app.has_focus_capturing_modal()`. In Textual's focus traversal (`_is_focusable`), `can_focus` is accessed on the instance, which calls the property correctly — but Textual's `App.query_one(can_focus=True)` and some internal traversals read `type(widget).can_focus` (the class attribute), which returns the **property object** (truthy) rather than invoking it. This means the modal check is bypassed for those paths.

The existing `on_focus` redirect at line 120-133 already handles the "deny focus while modal is up" case by calling `self.blur()` and redirecting. That redirect is the correct gating mechanism.

### Fix
Replace `@property can_focus` with `can_focus = True` (class attribute). The `on_focus` redirect remains as the sole modal-focus gate. Add `event.stop()` after the redirect call in `on_focus` (this also covers WID2-20 and prevents event propagation after redirect).

### Tests (1)
- `test_can_focus_class_attr` — `HermesInput.can_focus is True` as class attribute.

---

## WID2-8 [MED] `ContextMenu.show()` re-entry hazard

### Problem
`context_menu.py:226-279`. `push_modal` and `add_class("--modal")` fire BEFORE `await child.remove()`. A re-entrant `show()` during the await sees `"--modal" in self.classes` and pop_modal/push_modal again; the first coroutine then clobbers state.

### Fix
Reorder: capture all state (focus caller, browse target, focus position) **before** any awaits. Move push_modal to after the await. OR add a monotonic re-entry token, abort first coroutine if token changed.

### Tests (1)
- `test_show_reentry_safe` — call `show()` twice in rapid succession (mock the await); assert final state matches the second call's payload.

---

## WID2-9 — WID2-21 [LOW]

Bundled hygiene fixes:
- **WID2-9:** Have `SkillPickerOverlay.action_dismiss_picker` delegate to `dismiss_overlay()`; remove the Binding name divergence.
- **WID2-10:** Override `action_dismiss_modal` in `InterruptOverlay` to delegate to `dismiss_current("__cancel__")`.
- **WID2-11:** Guard `ReferenceModal.show_overlay()`: `if self.has_class("--visible"): return`.
- **WID2-12:** Verify Textual auto-unwatches on unmount (it currently does); document. If not, add cleanup.
- **WID2-13:** Move `_PlanEntry.on_key` `event.stop()` inside the try-success branch.
- **WID2-14:** Guard `SubAgentHeader.compose` with `hasattr(self, "_gutter")`, OR move to `_init_children()` pattern.
- **WID2-15:** Add `app.has_focus_capturing_modal()` guard to `_BudgetSection.on_click`.
- **WID2-16:** Wrap `PreviewPanel._render_syntax`'s Syntax construction in try/except → fall back to plain text.
- **WID2-17:** Set `_tooltip_widget` before `screen.mount`; `try: screen.mount() except DuplicateIds: pass` (or query for stragglers).
- **WID2-18:** Promote `dismiss_top_modal` exception log from debug → warning. Fallback `pop_modal(top)` so a broken overlay can still be cleared.
- **WID2-19:** Move `DrawbrailleOverlay` scalar state to `__init__`.
- **WID2-20:** Add `event.stop()` after `HermesInput.on_focus` blur-redirect.
- **WID2-21:** `ToolsScreen` override `on_unmount` (or set `_push_modal_on_mount=False` + manual push) to make modal lifecycle symmetric.

### Tests (~12)
One per item, mostly scoped.

---

## Implementation order

Phase 1 (HIGH): WID2-1.
Phase 2 (MED arbiter): WID2-5, WID2-6, WID2-8.
Phase 3 (MED assist/input): WID2-2, WID2-3, WID2-4, WID2-7.
Phase 4 (LOW): WID2-9..21.
