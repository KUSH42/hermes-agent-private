# TUI — v2 Pane PlanPanel Wiring Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** P1 (PlanPanel in v2 pane layout)
**Test file:** `tests/tui/test_v2_pane_wiring.py`
**Estimated tests:** 14

---

## Summary

The R2 pane layout (`display.layout: "v2"`) currently mounts a `PlanPanelStub`
placeholder in the left pane. `PlanPanel` (R1) is fully implemented. This spec
wires the real widget into the v2 layout and deletes the stub. To avoid two
simultaneous `PlanPanel` instances sharing app reactives, the bottom-docked
mount is suppressed when `layout=v2` — the left-pane mount becomes the single
instance in that mode.

---

## P1 — Wire real `PlanPanel` into v2 left pane; delete `plan_panel_stub.py`

### Problem

`app.py:808–818` (inside `on_mount`, `layout=v2` branch — `try:` starts at line
808, bare `except Exception: pass` at lines 817–818):

```python
from hermes_cli.tui.widgets.plan_panel_stub import PlanPanelStub
from hermes_cli.tui.widgets.context_panel_stub import ContextPanelStub
pane_center = self.query_one("#pane-center")
pane_left   = self.query_one("#pane-left")
pane_right  = self.query_one("#pane-right")
pane_center.set_content(self._output_panel)
pane_left.set_content(PlanPanelStub())          # ← placeholder
pane_right.set_content(ContextPanelStub())
```

The `try/except Exception: pass` wrapper is a bare swallow with no logging — a
project rule violation. This spec fixes it.

`app.py:619` (inside `compose`, unconditional):

```python
yield _PP(id="plan-panel")
```

When `layout=v2`, both paths run: one bottom-docked `PlanPanel` and one
`PlanPanelStub` in the left pane. The stub shows stale placeholder text while
the real panel is docked invisibly.

`hermes_cli/tui/widgets/plan_panel_stub.py` — the stub — is otherwise unused.

**CSS conflict:** `PlanPanel.DEFAULT_CSS` (`plan_panel.py:528`) has `dock: bottom;`,
`height: auto;`, and `max-height: 12;`. Without an override, mounting `PlanPanel`
inside `PaneContainer#pane-left` docks it to the bottom edge of the pane rather
than filling the left column. `hermes.tcss` has no `layout-v2` rule for
`PlanPanel`. This spec adds one.

**Visibility note:** `PlanPanel.DEFAULT_CSS` also has `display: none;`; the panel
becomes visible only via `PlanPanel.--active { display: block; }` when tool calls
are present. This behavior is **preserved unchanged** in v2 mode. The CSS override
addresses only `dock` and `height`; the left pane shows an empty container until
the first tool call activates the panel.

### Fix

**Step 1 — Gate the bottom-dock mount on non-v2 layout (`app.py` compose, replacing
lines 618–619):**

```python
# PlanPanel: bottom-docked strip above StatusBar (non-v2 layout only).
if self._display_layout != "v2":
    from hermes_cli.tui.widgets.plan_panel import PlanPanel as _PP
    yield _PP(id="plan-panel")
```

`self._display_layout` is set in `__init__` (line 556) before `compose` runs.

**Step 2 — Replace stub with real widget in v2 on_mount block (`app.py` ~L808);
fix the bare `except Exception: pass`:**

```python
try:
    from hermes_cli.tui.widgets.plan_panel import PlanPanel as _PP
    from hermes_cli.tui.widgets.context_panel_stub import ContextPanelStub
    pane_center = self.query_one("#pane-center")
    pane_left   = self.query_one("#pane-left")
    pane_right  = self.query_one("#pane-right")
    pane_center.set_content(self._output_panel)
    pane_left.set_content(_PP(id="plan-panel"))     # ← real widget
    pane_right.set_content(ContextPanelStub())
except Exception:
    logger.exception("v2 pane wiring failed")
```

Note: `ContextPanelStub` stays — the context panel (R6/R9) is not yet
implemented. Do NOT delete `context_panel_stub.py` in this spec.

**Step 2b — Add CSS override in `hermes.tcss` immediately after line 1060** (the
closing `}` of the `HermesApp.layout-v2 PaneContainer#pane-center.--split SplitTargetStub`
rule) and before the `/* SplitTargetStub hidden by default outside split context */`
comment at line 1061:**

```css
HermesApp.layout-v2 #pane-left PlanPanel {
    dock: none;
    height: 1fr;
    max-height: 100%;
}
```

`dock: none` clears the default `dock: bottom` from `PlanPanel.DEFAULT_CSS`.
`DockEdge = Literal["none", "top", "right", "bottom", "left"]` — `"none"` is the
valid zero-value; `"unset"` is not recognized and will be silently ignored.

**Step 3a — Update `tests/tui/test_pane_layout_compose.py`** (must happen before
deleting the stub module):

- Line 19: replace `from hermes_cli.tui.widgets.plan_panel_stub import PlanPanelStub`
  with `from hermes_cli.tui.widgets.plan_panel import PlanPanel`.
- Rename `test_v2_plan_stub_in_left_pane` → `test_v2_plan_panel_in_left_pane`
  and replace its body (around line 174):
  ```python
  panels = pane_left.query(PlanPanel)
  assert len(panels) == 1
  ```

**Step 3b — Delete `hermes_cli/tui/widgets/plan_panel_stub.py`** only after Step 3a.

No production callers remain after Step 2 removes the only import site.

### Behavior table

**Textual parent chain note:** `App.mount()` delegates to `self.screen.mount()`, so
widgets yielded from `App.compose()` have `widget.parent is app.screen`, not
`widget.parent is app`. Tests use `app.screen` for bottom-dock assertions.

| `display.layout` | Bottom PlanPanel | Left pane widget | `id` | CSS (left pane) | Left pane visible |
|---|---|---|---|---|---|
| `"v2"` | not mounted | `PlanPanel` | `"plan-panel"` | `dock: none; height: 1fr; max-height: 100%` | hidden until `--active` (first tool call) |
| anything else | `PlanPanel` | n/a | `"plan-panel"` | `dock: bottom; height: auto; max-height: 12` (DEFAULT_CSS) | hidden until `--active` |

### Tests (14)

- `test_v2_left_pane_has_plan_panel` — use `async with app.run_test(size=(140, 40)) as pilot` with `layout=v2`; `await pilot.pause()`; assert `len(app.query_one("#pane-left").query(PlanPanel)) == 1`

- `test_v2_left_pane_not_stub` — same setup; assert `not any(type(w).__name__ == "PlanPanelStub" for w in app.query_one("#pane-left").walk_children())` (string check avoids `ImportError` on the deleted class; `PlanPanelStub` cannot be imported after Step 3b)

- `test_v2_no_bottom_docked_plan_panel` — with v2 app running; `await pilot.pause()`; assert `len(app.query("#plan-panel")) == 1` (exactly one instance; no bottom-docked duplicate)

- `test_v2_no_bottom_docked_plan_panel_location` — same setup; assert `app.query_one("#pane-left").query_one("#plan-panel")` does not raise (the one `#plan-panel` is inside `#pane-left`)

- `test_v2_compose_no_free_plan_panel` — with v2 app running; `await pilot.pause()`; assert `app.query_one("#plan-panel").parent is not app.screen` (plan panel's parent is a PaneContainer, not the Screen — confirming compose gating removed the free bottom-docked instance)

- `test_v2_plan_panel_id_is_plan_panel` — with v2 app running; assert `app.query_one("#pane-left").query_one(PlanPanel).id == "plan-panel"`

- `test_v2_planned_calls_reactive_reaches_panel` — use `async with app.run_test(size=(140, 40)) as pilot` with `layout=v2`; `await pilot.pause()`; create `mock_call = MagicMock(); mock_call.state = PlanState.RUNNING`; set `app.planned_calls = [mock_call]`; `await pilot.pause()`; `await pilot.pause()` (two pauses to flush reactive + watcher callback through the event loop); assert `app.query_one("#plan-panel", PlanPanel).has_class("--active")`

- `test_v2_right_pane_has_context_stub` — with v2 app running; `await pilot.pause()`; assert `len(app.query_one("#pane-right").query(ContextPanelStub)) == 1`

- `test_v2_wiring_exception_logs` — patch at the **instance** level (not class level) so the `MagicMock` side-effect receives only `(selector, ...)` without an injected `self`:
  ```python
  app = _make_app("v2")
  _real_qo = app.query_one          # capture bound method before patching
  def _raise_on_pane_left(selector, *a, **kw):
      if "#pane-left" in str(selector):
          raise NoMatches(selector)
      return _real_qo(selector, *a, **kw)
  with patch.object(app, "query_one", side_effect=_raise_on_pane_left), \
       patch("hermes_cli.tui.app.logger") as mock_logger:
      async with app.run_test(size=(140, 40)) as pilot:
          await pilot.pause()
          # completes without raising = app did not crash
  mock_logger.exception.assert_called_once_with("v2 pane wiring failed")
  ```
  Note: `_real_qo` is captured before `patch.object` replaces it, so all non-`#pane-left` `query_one` calls delegate correctly without needing `self`.

- `test_non_v2_bottom_docked_plan_panel` — run app with non-v2 config; `await pilot.pause()`; assert `isinstance(app.query_one("#plan-panel"), PlanPanel)`; assert `app.query_one("#plan-panel").parent is app.screen` (bottom-docked widget is a direct child of the Screen, not inside a PaneContainer)

- `test_non_v2_compose_yields_plan_panel` — run app with non-v2 config; `await pilot.pause()`; assert `len(app.query("#plan-panel")) == 1` and `app.query_one("#plan-panel").parent is app.screen`

- `test_plan_panel_stub_module_absent` — `import hermes_cli.tui.widgets.plan_panel_stub` raises `ModuleNotFoundError`

- `test_context_panel_stub_still_present` — `import hermes_cli.tui.widgets.context_panel_stub` succeeds (not deleted)

- `test_v2_pane_left_plan_panel_no_dock` — `css_path = pathlib.Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"`; `css = css_path.read_text()`; assert `re.search(r"layout-v2 #pane-left PlanPanel\s*\{[^}]*dock:\s*none", css, re.DOTALL)` is not None; assert `re.search(r"layout-v2 #pane-left PlanPanel\s*\{[^}]*height:\s*1fr", css, re.DOTALL)` is not None; assert `re.search(r"layout-v2 #pane-left PlanPanel\s*\{[^}]*max-height:\s*100%", css, re.DOTALL)` is not None

---

## Implementation order

1. **Step 1** — gate bottom-dock mount in `compose`. Confirm: `python3 -c "from hermes_cli.tui.app import HermesApp; import inspect; assert '!= \"v2\"' in inspect.getsource(HermesApp.compose); print('OK')"`.
2. **Step 2** — replace stub and fix bare except in v2 on_mount.
3. **Step 2b** — add CSS override to `hermes.tcss`.
4. **Step 3a** — update `test_pane_layout_compose.py` (replace import + rename + test body).
5. **Step 3b** — delete `plan_panel_stub.py` only after Step 3a. Run: `pytest tests/tui/test_v2_pane_wiring.py tests/tui/test_pane_layout_compose.py -x -q` (14 new tests + updated pane layout tests).

---

## Test file layout

```python
# tests/tui/test_v2_pane_wiring.py
import pathlib
import re
import pytest
from unittest.mock import MagicMock, patch
from textual.css.query import NoMatches
from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.plan_types import PlanState
from hermes_cli.tui.widgets.plan_panel import PlanPanel
from hermes_cli.tui.widgets.context_panel_stub import ContextPanelStub

def _make_app(layout: str = "v1") -> HermesApp:
    """Mirror of test_pane_layout_compose._make_app."""
    cli = MagicMock()
    cli._cfg = {"display": {"layout": layout}}
    cli.agent = MagicMock()
    cli.agent.model = "claude-sonnet-4-6"
    app = HermesApp(cli=cli)
    return app

class TestV2LayoutPlanPanel:  # 9 tests
    pytestmark = pytest.mark.asyncio
    def test_v2_left_pane_has_plan_panel(self): ...
    def test_v2_left_pane_not_stub(self): ...
    def test_v2_no_bottom_docked_plan_panel(self): ...
    def test_v2_no_bottom_docked_plan_panel_location(self): ...
    def test_v2_compose_no_free_plan_panel(self): ...
    def test_v2_plan_panel_id_is_plan_panel(self): ...
    def test_v2_planned_calls_reactive_reaches_panel(self): ...
    def test_v2_right_pane_has_context_stub(self): ...
    def test_v2_wiring_exception_logs(self): ...

class TestNonV2Layout:  # 2 tests
    pytestmark = pytest.mark.asyncio
    def test_non_v2_bottom_docked_plan_panel(self): ...
    def test_non_v2_compose_yields_plan_panel(self): ...

class TestDeletedStub:  # 2 tests
    def test_plan_panel_stub_module_absent(self): ...
    def test_context_panel_stub_still_present(self): ...

class TestCSSOverride:  # 1 test
    def test_v2_pane_left_plan_panel_no_dock(self): ...

# Total: 14 tests
```

All tests that need a running Textual app use
`async with _make_app(layout).run_test(size=(140, 40)) as pilot` — matching the
size used by `test_pane_layout_compose.py`.
