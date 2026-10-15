# TUI Audit 4 — InterruptOverlay Renderer Extraction Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** INTR-03, INTR-04
**Test file:** `tests/tui/test_audit4_interrupt_renderer.py`
**Estimated tests:** 28

---

## Summary

`InterruptOverlay` is 998 lines handling 7 interrupt kinds with per-kind `_render_*` methods, per-kind `on_button_pressed` branches, per-kind `on_key` accelerators, a shared FIFO queue, countdown logic, A-2 destructive guard, G-1 Enter-block, and C-1 preempt snapshot — all in one widget. INTR-03 extracts per-kind rendering into typed `_InterruptRenderer` classes following a protocol. INTR-04 splits `NEW_SESSION` and `MERGE_CONFIRM` (user-initiated flows, not agent interrupts) into a new `SessionFlowOverlay`, reducing InterruptOverlay to strictly agent-blocked kinds (CLARIFY, APPROVAL, SUDO, SECRET, UNDO).

---

## INTR-03 — Extract `_InterruptRenderer` protocol

### Problem

Every new interrupt kind requires touching 5 separate locations in `interrupt.py`:
1. `_render_*` method
2. `on_button_pressed` dispatch branch
3. `on_key` accelerators block
4. `_activate_payload` routing dict at line 531
5. `_choice_container_id` dict at line 941

The four existing letter-coded patches (A-2 double-Enter guard, B-1 masked-input, C-1/2/3 preempt snapshot, E-1 urgency escalation, F-2 accelerators, G-1 Enter-block) are symptoms of the container straining against its own abstractions. Renderer unit tests require constructing the full overlay.

### Fix

**Step 1 — Define `_InterruptRenderer` protocol** in a new file `hermes_cli/tui/overlays/_interrupt_renderer.py`:

```python
from __future__ import annotations
from typing import TYPE_CHECKING, Protocol, runtime_checkable
if TYPE_CHECKING:
    from hermes_cli.tui.overlays.interrupt import InterruptPayload

class _InterruptRenderer(Protocol):
    """One class per interrupt kind. Stateless — all mutable state lives on the overlay."""

    def render(self, body: "Vertical", payload: "InterruptPayload") -> None:
        """Mount kind-specific widgets into body container."""
        ...

    def resolve_key(self, key: str, payload: "InterruptPayload") -> str | None:
        """Return choice id to confirm, or None to let the key fall through."""
        ...

    def resolve_button(self, btn_id: str, payload: "InterruptPayload") -> str | None:
        """Return choice id to confirm from a button press, or None."""
        ...
```

**Step 2 — Implement one class per agent-interrupt kind.** Extract existing `_render_*` logic into renderer classes:

| Class | Kind |
|-------|------|
| `_ClarifyRenderer` | `InterruptKind.CLARIFY` |
| `_ApprovalRenderer` | `InterruptKind.APPROVAL` |
| `_SudoRenderer` | `InterruptKind.SUDO` |
| `_SecretRenderer` | `InterruptKind.SECRET` |
| `_UndoRenderer` | `InterruptKind.UNDO` |

Each class is a plain Python object (no Textual base, no `__init__` args):

```python
class _ClarifyRenderer:
    def render(self, body, payload):
        # exact copy of InterruptOverlay._render_clarify body
        body.mount(...)

    def resolve_key(self, key, payload):
        # F-2 accelerator logic for CLARIFY
        for choice in payload.choices:
            if key == choice.id or key == choice.id[:1]:
                return choice.id
        return None

    def resolve_button(self, btn_id, payload):
        return None  # clarify uses choice row, not buttons
```

**Step 3 — Build renderer registry in `interrupt.py`:**

```python
from hermes_cli.tui.overlays._interrupt_renderer import (
    _ClarifyRenderer, _ApprovalRenderer, _SudoRenderer,
    _SecretRenderer, _UndoRenderer,
)

_RENDERER_REGISTRY: dict[InterruptKind, _InterruptRenderer] = {
    InterruptKind.CLARIFY:  _ClarifyRenderer(),
    InterruptKind.APPROVAL: _ApprovalRenderer(),
    InterruptKind.SUDO:     _SudoRenderer(),
    InterruptKind.SECRET:   _SecretRenderer(),
    InterruptKind.UNDO:     _UndoRenderer(),
}
```

**Step 4 — Refactor InterruptOverlay dispatch points.**

`_activate_payload` render dispatch (was explicit dict of method refs):
```python
renderer = _RENDERER_REGISTRY.get(payload.kind)
if renderer is None:
    return
renderer.render(body, payload)
```

`on_key` accelerator block:
```python
renderer = _RENDERER_REGISTRY.get(payload.kind)
if renderer:
    choice_id = renderer.resolve_key(event.key, payload)
    if choice_id is not None:
        self.dismiss_current(choice_id)
        event.prevent_default()
        return
```

`on_button_pressed`:
```python
renderer = _RENDERER_REGISTRY.get(payload.kind)
if renderer:
    choice_id = renderer.resolve_button(event.button.id or "", payload)
    if choice_id is not None:
        self.dismiss_current(choice_id)
        event.stop()
        return
```

**Step 5 — Delete old `_render_*` methods** from InterruptOverlay after extracting to renderers. Delete per-kind button/key dispatch branches. Keep: queue logic (`present`, `dismiss_current`, `_teardown_current`, `_activate_payload` chrome), countdown logic (unchanged), A-2 guard, G-1 Enter-block, C-1 preempt snapshot.

**Step 6 — Masked-input state** (`_unmasked`, Alt+P toggle) is `_SudoRenderer`/`_SecretRenderer`-specific but mutates overlay state. Keep `_unmasked` on the overlay; add `toggle_mask(overlay)` call to `_SudoRenderer.resolve_key`. Renderer methods receive overlay reference via a context object or by passing `self` (the overlay) as a third arg — prefer a `ctx` dataclass to avoid tight coupling:

```python
@dataclass
class _RendererCtx:
    overlay: InterruptOverlay

# render(body, payload, ctx: _RendererCtx) — optional; only renderers that
# need to mutate overlay state (sudo/secret) use ctx.overlay.
```

### Tests (12)

- `test_clarify_renderer_render_mounts_choices` — call `_ClarifyRenderer().render(body, payload)` with mock body; assert `Static` with choices mounted
- `test_clarify_renderer_resolve_key_first_char` — call `resolve_key("a", payload)` where choice id = `"accept"`; assert returns `"accept"`
- `test_clarify_renderer_resolve_key_no_match` — call `resolve_key("z", payload)`; assert returns `None`
- `test_approval_renderer_render_mounts_diff_pane` — pass payload with `diff_text="..."` ; assert `CopyableRichLog#approval-diff` mounted
- `test_approval_renderer_render_no_diff_when_empty` — pass payload with `diff_text=None`; assert `#approval-diff` has `--hidden` class
- `test_sudo_renderer_render_mounts_input_field` — assert `Input#sudo-input` mounted with `password=True`
- `test_secret_renderer_render_mounts_masked_field` — assert `Input#secret-input` mounted
- `test_undo_renderer_render_shows_user_text` — pass payload with `user_text="do something"`; assert text in mounted Static
- `test_renderer_registry_has_all_five_agent_kinds` — assert all 5 kinds in `_RENDERER_REGISTRY`
- `test_registry_does_not_contain_session_flow_kinds` — assert `NEW_SESSION` and `MERGE_CONFIRM` NOT in `_RENDERER_REGISTRY`
- `test_activate_payload_calls_renderer_render` — mock registry; call `_activate_payload(payload)`; assert `renderer.render` called once
- `test_on_key_delegates_to_renderer_resolve_key` — mock renderer returning `"confirm"`; fire `on_key`; assert `dismiss_current("confirm")` called

---

## INTR-04 — Split `SessionFlowOverlay` from `InterruptOverlay`

### Problem

`InterruptKind.NEW_SESSION` and `MERGE_CONFIRM` have `countdown_s=None` by design because they are user-initiated flows (user pressed a button), not agent-blocked prompts. They happen to be modal forms. Their presence in `InterruptOverlay` drives the 998-line count and makes the contract "InterruptOverlay = agent blocked" false — which confuses callers and tests.

### Fix

**Step 1 — Create `hermes_cli/tui/overlays/session_flow.py`:**

```python
"""
SessionFlowOverlay — modal shell for user-initiated session actions.
Handles NEW_SESSION and MERGE_CONFIRM kinds.
Pre-mounted at layer: interrupt (same as InterruptOverlay).
"""
from __future__ import annotations
from textual.widget import Widget
from hermes_cli.tui.overlays.interrupt import InterruptPayload, InterruptKind

_SESSION_FLOW_KINDS = frozenset({InterruptKind.NEW_SESSION, InterruptKind.MERGE_CONFIRM})

class SessionFlowOverlay(Widget, can_focus=True):
    DEFAULT_CSS = """
    SessionFlowOverlay {
        layer: interrupt;
        dock: top;
        display: none;
        height: auto; max-height: 24;
        width: auto; max-width: 60;
        margin: 3 auto;
        padding: 1 2;
        background: $surface;
        border: tall $primary 20%;
    }
    SessionFlowOverlay.--visible { display: block; }
    """

    def compose(self):
        from textual.widgets import Static, Vertical
        yield Vertical(id="sf-body")
        yield Static("", id="sf-footer")

    def present(self, payload: InterruptPayload) -> None:
        """Show the overlay for the given session-flow kind."""
        assert payload.kind in _SESSION_FLOW_KINDS
        self._payload = payload
        self.add_class("--visible")
        self._render(payload)
        self.call_after_refresh(self.focus)

    def dismiss(self, value: str = "") -> None:
        self._payload = None
        self.remove_class("--visible")
        if self._payload_on_resolve:
            try:
                self._payload_on_resolve(value)
            except Exception:
                pass

    def _render(self, payload: InterruptPayload) -> None:
        body = self.query_one("#sf-body")
        body.remove_children()
        if payload.kind == InterruptKind.NEW_SESSION:
            self._render_new_session(body, payload)
        elif payload.kind == InterruptKind.MERGE_CONFIRM:
            self._render_merge_confirm(body, payload)

    def _render_new_session(self, body, payload):
        # exact content of InterruptOverlay._render_new_session
        ...

    def _render_merge_confirm(self, body, payload):
        # exact content of InterruptOverlay._render_merge_confirm
        ...
```

**Step 2 — Mount `SessionFlowOverlay` in `HermesApp.compose()`:**

```python
# app.py — compose(), alongside existing overlays
yield SessionFlowOverlay(id="session-flow-overlay")
```

Import `SessionFlowOverlay` in app.py alongside other overlay imports.

**Step 3 — Route NEW_SESSION/MERGE_CONFIRM to `SessionFlowOverlay`.**

In `InterruptOverlay.present()`, add an early guard:
```python
if payload.kind in (InterruptKind.NEW_SESSION, InterruptKind.MERGE_CONFIRM):
    raise ValueError(
        f"InterruptOverlay does not handle {payload.kind}; "
        "use SessionFlowOverlay.present() instead"
    )
```

Update all call sites that pass `NEW_SESSION` or `MERGE_CONFIRM` to `interrupt.present()`:
- `services/commands.py` — `run_new_session_flow` and `run_merge_confirm_flow`
- Any other `interrupt.present(payload)` calls where `payload.kind in {NEW_SESSION, MERGE_CONFIRM}`

Use `self.app.query_one(SessionFlowOverlay).present(payload)` at those sites.

**Step 4 — Remove `_render_new_session` and `_render_merge_confirm` from `InterruptOverlay`** after step 3 is verified. Also remove `NEW_SESSION` and `MERGE_CONFIRM` from `InterruptKind` if they are no longer needed there, OR leave them in `InterruptKind` as a shared enum but document that `InterruptOverlay` does not handle them.

**Step 5 — `_dismiss_all_info_overlays`** — add `SessionFlowOverlay` to the set in `app.py`:
```python
{ConfigOverlay, InterruptOverlay, SessionFlowOverlay, HistorySearchOverlay,
 KeymapOverlay, ToolPanelHelpOverlay}
```

**Step 6 — Update `InterruptOverlay` docstring** to state: "Handles strictly agent-blocked kinds: CLARIFY, APPROVAL, SUDO, SECRET, UNDO."

### Tests (16)

- `test_session_flow_overlay_pre_mounted` — assert `SessionFlowOverlay` in app compose
- `test_session_flow_overlay_not_visible_on_start` — assert `not has_class("--visible")`
- `test_present_new_session_shows_overlay` — call `present(new_session_payload)`; assert `has_class("--visible")`
- `test_present_merge_confirm_shows_overlay` — call `present(merge_confirm_payload)`; assert visible
- `test_dismiss_hides_overlay` — present then dismiss; assert not visible
- `test_dismiss_calls_on_resolve` — mock `on_resolve`; dismiss with `"confirm"`; assert called with `"confirm"`
- `test_interrupt_overlay_rejects_new_session` — call `InterruptOverlay.present(new_session_payload)`; assert raises `ValueError`
- `test_interrupt_overlay_rejects_merge_confirm` — same for MERGE_CONFIRM
- `test_interrupt_overlay_still_accepts_clarify` — present CLARIFY; assert no error
- `test_interrupt_overlay_still_accepts_approval` — present APPROVAL; assert no error
- `test_interrupt_overlay_still_accepts_undo` — present UNDO; assert no error
- `test_commands_service_routes_new_session_to_session_flow` — mock `query_one(SessionFlowOverlay)`; trigger new-session flow; assert `SessionFlowOverlay.present` called
- `test_commands_service_does_not_route_new_session_to_interrupt` — assert `InterruptOverlay.present` NOT called for new-session
- `test_dismiss_all_overlays_includes_session_flow` — check `_dismiss_all_info_overlays` iterates over `SessionFlowOverlay`
- `test_session_flow_kinds_not_in_renderer_registry` — assert `_RENDERER_REGISTRY` does not contain `NEW_SESSION` or `MERGE_CONFIRM`
- `test_interrupt_overlay_line_count_reduced` — `len(inspect.getsource(InterruptOverlay).splitlines()) < 850` — enforces size reduction

---

## Implementation order

1. INTR-03, Steps 1–3: Create protocol + renderer classes + registry. No changes to overlay yet.
2. INTR-03, Steps 4–5: Swap dispatch points in InterruptOverlay. Run existing interrupt tests to verify parity.
3. INTR-04, Steps 1–2: Create SessionFlowOverlay + mount. New overlay is invisible, no behavior change.
4. INTR-04, Steps 3–4: Route NEW_SESSION/MERGE_CONFIRM to new overlay. Verify with commands service.
5. INTR-04, Steps 5–6: Update dismiss-all + docstring.
6. Final: delete dead `_render_*` stubs from InterruptOverlay.

---

## Test file layout

```python
# tests/tui/test_audit4_interrupt_renderer.py

class TestRendererProtocol:       # 8 tests  (INTR-03 renderer unit tests)
class TestRegistryAndDispatch:    # 4 tests  (INTR-03 dispatch integration)
class TestSessionFlowOverlay:     # 10 tests (INTR-04 new overlay)
class TestRoutingEnforcement:     # 6 tests  (INTR-04 caller routing)
# Total: 28 tests
```

`TestRendererProtocol` — pure Python, no app. Each renderer constructed directly, `body` is a `MagicMock`.
`TestSessionFlowOverlay` — async app runner for DOM tests (mounted overlay).
`TestRoutingEnforcement` — mock `query_one` calls; no DOM.
