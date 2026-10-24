# Approval — `[o]` Open Proposed View Hint Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** APV-E § Out-of-scope — FileRenderer awaiting placeholder cannot be expanded to show proposed content. Users see "⏸ Awaiting approval" with no path to inspect what they are approving.
**Test file:** `tests/tui/test_apv_open_proposed.py`
**Estimated tests:** ~12

---

## Summary

When a tool call is `awaiting_user_input`, the user cannot inspect the
proposed action without approving it first. FileRenderer hides the
proposed content behind a placeholder (correct per APV-E — proposed ≠
committed) but offers no way to preview. This spec adds an `[o]` keybind
in the approval overlay scope that opens a modal preview of the
proposed content for the currently-focused awaiting tool block.

Scope is FileRenderer only (read/write/patch/diff). Other renderers
either have no "proposed" concept or already render args inline.

---

## APV-OP-1 — `[o]` keybind in approval overlay scope

### Problem

There is no separate `approval.py` — approvals use `InterruptOverlay`
(`hermes_cli/tui/overlays/interrupt.py`) with
`InterruptKind.APPROVAL`. The overlay exposes `[y]/[n]/[esc]` only.
No path exists from the overlay to a preview surface.

### Fix

- Add `Binding("o", "action_open_proposed", "Open proposed", show=True)`
  to `InterruptOverlay.BINDINGS`, gated in the action to only run when
  `self.current_kind == InterruptKind.APPROVAL`.
- `action_open_proposed()` looks up the current awaiting view via
  `self.app._svc_tools.live_awaiting_view()` — a new method on
  `ToolRenderingService` that returns the first `ToolCallViewState`
  where `awaiting_user_input=True` (None if none). This avoids
  dependency on `_current_tool_id_var` (a cli.py ContextVar, not
  accessible from TUI event context).
- If view is not None and `view.previewable_renderer=True`, push
  `ProposedPreviewModal`.
- Hint row in overlay shows `[o] preview` only when
  `view.previewable_renderer=True`; otherwise the binding is
  a no-op (show=False is not dynamic per Textual, so the binding
  is always registered but `action_open_proposed` returns early with
  no visible effect when not in an approval context).

**New field on `ToolCallViewState`** (NOT in `_AXIS_FIELDS`):
`previewable_renderer: bool = False` — set by `ToolRenderingService`
when binding a `FileRenderer` while `awaiting_user_input` is True.

### Tests (5)

- `test_o_binding_present_in_interrupt_overlay`
- `test_o_action_no_op_when_not_approval_kind`
- `test_o_action_no_op_when_no_previewable_renderer`
- `test_o_action_pushes_modal_with_awaiting_view`
- `test_live_awaiting_view_returns_none_when_no_awaiting`

---

## APV-OP-2 — `ProposedPreviewModal` widget

### Problem

No modal exists for proposed-content preview. Reusing the standard
`FileRenderer.build()` would re-render committed-style output and
defeat APV-E.

### Fix

New widget `hermes_cli/tui/overlays/proposed_preview.py`:

- **`ModalScreen` subclass** (intentional — this is an ephemeral push/pop
  modal, not a permanent DOM widget). All other overlays use
  `ModalOverlayMixin + Widget` for permanent-resident panels; this modal
  is shown on demand and fully removed on dismiss. Pattern follows
  `ToolsScreen` (tools_overlay.py) which explicitly notes "Screen pushes
  to screen stack (Textual restores focus natively)". Textual's
  `ModalScreen` is the correct primitive for ephemeral focus-stealing
  modals. Pre-mount into DOM is NOT needed.
- `VerticalScroll` body.
- **`ProposedPreviewModal(view: ToolCallViewState)`** receives the view
  directly (no renderer instance needed).
- **Proposed content source:** reads `view.args` (field at
  `services/tools.py:151`) — `view.args.get("content", "")` for
  `write_file`; `view.args.get("patch", "")` for patch tools.
  `view.args` is populated before `awaiting_user_input` is set.
- If proposed content is empty string or key missing, show
  "⚠ No preview available" instead of an empty modal body.
- **No `FileRenderer.build_proposed_view()`** — the modal builds its
  own `Syntax` widget from the raw content string (same approach
  `FileRenderer.build()` uses for committed content). Import
  `Syntax` from `rich.syntax`.
- Header shows tool name + args summary; body shows proposed content
  with a "PROPOSED — NOT YET APPLIED" `Static` label at top.
- Dismiss with `esc`. The `[o]` re-press is handled by
  `action_open_proposed` in `InterruptOverlay` (which just pushes
  the modal again if it is not visible, or is a no-op — do not
  implement toggle; let the user dismiss via esc).

### Tests (5)

- `test_modal_renders_proposed_content`
- `test_modal_header_shows_tool_name`
- `test_modal_banner_present`
- `test_modal_dismiss_on_esc`
- `test_modal_no_toggle_second_o_is_noop`

---

## APV-OP-3 — Other renderers report previewable=False

### Problem

`BodyRenderer` base class needs to expose whether a preview exists so
APV-OP-1 can hide the binding.

### Fix

Class attribute `previewable: ClassVar[bool] = False` on `BodyRenderer`.
`FileRenderer.previewable = True`. `ToolRenderingService` reads
`renderer_class.previewable` when binding a renderer during
`awaiting_user_input=True` to set `view.previewable_renderer`.

APV-OP-3 is the capability declaration; APV-OP-1 is the consumer.
APV-OP-2 does NOT require `previewable` — the modal reads args directly.

### Tests (3)

- `test_body_renderer_previewable_default_false`
- `test_file_renderer_previewable_true`
- `test_browser_renderer_previewable_false`

---

## Out of scope

- Inline expand-in-place (no modal). Considered but rejected: would
  re-introduce the APV-E confusion (proposed shown as committed).
- BrowserRenderer / SkillRenderer preview. No proposed-vs-committed
  distinction.
- Edit-before-approve flow. Separate spec; large scope.

---

## Implementation order

1. APV-OP-3 first — capability flag.
2. APV-OP-2 — modal widget. No bindings yet; testable standalone.
3. APV-OP-1 last — wire the binding once the modal exists.
