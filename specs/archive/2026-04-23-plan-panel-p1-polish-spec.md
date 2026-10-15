# PlanPanel P1 Polish Spec — 2026-04-23

**Status:** IMPLEMENTED
**Status: IMPLEMENTED**

## Scope

Top P1 improvements from the 2026-04-23 PlanPanel UX audit. Four items:
- P1-1: Focus navigation — Now/Next entries link to ToolPanels in the scroll area
- P1-2: Segmented chip header — click-targets per count glyph
- P1-3: `[F9]` micro-badge on header right side
- P1-4: `$plan-now-fg` warm amber — already done in P0-2 Bug B-2; no additional work

Implement after P0 spec merges.

P1-5 (color-grade duration), P1-6 (breakpoint 140→110), and P2 items are deferred.

---

## P1-1 — Focus navigation: Now/Next entries scroll matching ToolPanel into view

### Problem

PlanPanel and the scroll area (OutputPanel) are parallel displays of the same turn.
Clicking a Now/Next entry should bridge them: scroll the matching ToolPanel into view
and apply the browse-focused highlight. This collapses the cognitive split the audit
identified.

### Design

Two interaction surfaces:
1. **Mouse click** on any Now or Next entry line: scroll + focus the matching ToolPanel.
2. **Keyboard**: Tab cycles focusable entries inside PlanPanel; Enter on a focused
   entry scrolls the matching ToolPanel. Focus returns to `#input-area` on Esc.

Internally: `BrowseService.scroll_to_tool(tool_call_id)` — a new single-entry-point
method on `BrowseService` that takes a `tool_call_id` and scrolls the first ToolPanel
that carries it into view.

### `tool_call_id` tracking on ToolPanel/StreamingToolBlock

`StreamingToolBlock.__init__` already accepts `tool_call_id: str | None = None` and
stores it (it's used by `make_spinner_identity`). We need it to be retrievable from
the ToolPanel that wraps the block.

Add `self._plan_tool_call_id: str | None = None` to `ToolPanel.__init__`
(`hermes_cli/tui/tool_panel.py`, inside the existing `__init__` body).

**Wiring location:** `ToolPanel` is NOT created in `ToolRenderingService.open_streaming_tool_block`
in `tools.py` — it's created inside `MessagePanel.open_streaming_tool_block` in
`message_panel.py`. The correct wiring is in the `else` branch of that method (top-level
tool panels only — not `SubAgentPanel` or `ChildPanel`):

```python
# message_panel.py, in open_streaming_tool_block(), else branch (~line 576):
else:
    panel = _ToolPanel(block, tool_name=tool_name)
    panel._plan_tool_call_id = tool_call_id  # P1-1: wire for BrowseService.scroll_to_tool
    block._tool_panel = panel
    self._mount_nonprose_block(panel)
```

`ChildPanel(ToolPanel)` inherits `_plan_tool_call_id = None` from `ToolPanel.__init__`
and is never assigned a non-None value — only top-level `ToolPanel` instances get wired.

### `BrowseService.scroll_to_tool(tool_call_id: str) -> bool`

New method on `BrowseService` (in `services/browse.py`):
```python
def scroll_to_tool(self, tool_call_id: str) -> bool:
    """Scroll and highlight the ToolPanel with the given tool_call_id.

    Returns True if found, False if not mounted yet.
    """
    from hermes_cli.tui.tool_panel import ToolPanel
    from hermes_cli.tui.widgets import OutputPanel
    try:
        output = self.app.query_one(OutputPanel)
        for panel in output.query(ToolPanel):
            if getattr(panel, "_plan_tool_call_id", None) == tool_call_id:
                output.scroll_to_widget(panel, animate=True, center=True)
                self.clear_browse_highlight()
                panel.add_class("--browse-focused")
                return True
    except Exception:
        pass
    return False
```

No new state: reuses the existing `--browse-focused` class and `clear_browse_highlight`.

### `_NowEntry` and `_NextEntry` clickable widget

Replace the plain `Static` lines in `_NowSection` and `_NextSection` with a new
widget that can be focused and clicked:

```python
class _PlanEntry(Static, can_focus=True):
    """Focusable plan entry line that links to its ToolPanel."""

    DEFAULT_CSS = """
    _PlanEntry {
        height: 1;
    }
    _PlanEntry:focus {
        background: $accent 10%;
    }
    _PlanEntry:hover {
        background: $accent 6%;
    }
    """

    def __init__(self, text: str, tool_call_id: str | None = None, **kwargs: object) -> None:
        super().__init__(text, **kwargs)
        self._tool_call_id = tool_call_id

    def on_click(self) -> None:
        self._jump()

    def on_key(self, event: events.Key) -> None:
        if event.key == "enter" and self._tool_call_id:
            self._jump()
            event.stop()
        elif event.key == "escape":
            try:
                self.app.query_one("#input-area").focus()
            except Exception:
                pass
            event.stop()

    def _jump(self) -> None:
        if not self._tool_call_id:
            return
        try:
            svc = getattr(self.app, "_svc_browse", None)
            if svc is not None:
                svc.scroll_to_tool(self._tool_call_id)
        except Exception:
            pass
```

**Import:** `from textual import events` is NOT currently in `plan_panel.py` — add it
alongside the existing textual imports.

### Wiring into `_NowSection.show_call()`

```python
def show_call(self, call: "PlannedCall") -> None:
    ...
    self._base_text = f"{_glyph_running()} {label}"
    # Replace static with a _PlanEntry to make it clickable
    try:
        old = self.query_one("#now-line")
        old.remove()
    except (NoMatches, Exception):
        pass
    entry = _PlanEntry(self._base_text, tool_call_id=call.tool_call_id, id="now-line")
    self.mount(entry)
    self._ensure_timer()
```

`_update_now_line()` keeps using `self.query_one("#now-line", Static)` — `_PlanEntry`
inherits `Static`, so the query type still resolves.

### Wiring into `_NextSection.update_calls()`

Replace:
```python
new_children.append(Static(f"  {indent}{glyph} {label}", classes="plan-pending-line"))
```
With:
```python
entry = _PlanEntry(
    f"  {indent}{glyph} {label}",
    tool_call_id=call.tool_call_id,
    classes="plan-pending-line",
)
new_children.append(entry)
```

The `+N more` overflow Static remains a non-focusable `Static` (no `tool_call_id`).

### Tab cycle inside PlanPanel

Textual's default Tab focus cycle already covers `can_focus=True` children. No
explicit focus-order override needed — Now entry first, then Next entries top-to-bottom.

### Esc from a `_PlanEntry`

Handled in `_PlanEntry.on_key` above — refocuses `#input-area`.

---

## P1-2 — Segmented chip header

### Problem

The chip label `Plan ▸  1▶ · 7✓ · 2✗` is a single unstyled Static. The audit
recommends making each count segment independently clickable:
- `1▶` → scroll to the currently-running ToolPanel (same as P1-1 Now entry click)
- `2✗` → scroll to first error ToolPanel
- `$0.12` → open UsageOverlay

### Design

Split `_PlanPanelHeader` from a single `Static` label into a `Horizontal` of small
`Button`-like Statics. Only render in collapsed (chip) mode — expanded header stays
as a single plain label.

```python
class _ChipSegment(Static, can_focus=False):
    """One clickable chip segment inside the collapsed plan header."""

    DEFAULT_CSS = """
    _ChipSegment {
        height: 1;
        width: auto;
        padding: 0 1;
    }
    _ChipSegment:hover {
        background: $accent 10%;
        color: $text;
    }
    """

    def __init__(self, text: str, action: str = "", **kwargs: object) -> None:
        super().__init__(text, **kwargs)
        self._chip_action = action  # "jump_running", "jump_first_error", "usage"

    def on_click(self) -> None:
        if self._chip_action == "jump_running":
            self._jump_running()
        elif self._chip_action == "jump_first_error":
            self._jump_first_error()
        elif self._chip_action == "usage":
            self._open_usage()

    def _jump_running(self) -> None:
        try:
            calls = getattr(self.app, "planned_calls", [])
            from hermes_cli.tui.plan_types import PlanState
            running = next((c for c in calls if c.state == PlanState.RUNNING), None)
            if running:
                self.app._svc_browse.scroll_to_tool(running.tool_call_id)
        except Exception:
            pass

    def _jump_first_error(self) -> None:
        try:
            calls = getattr(self.app, "planned_calls", [])
            from hermes_cli.tui.plan_types import PlanState
            err = next((c for c in calls if c.state == PlanState.ERROR), None)
            if err:
                self.app._svc_browse.scroll_to_tool(err.tool_call_id)
        except Exception:
            pass

    def _open_usage(self) -> None:
        try:
            from hermes_cli.tui.overlays import UsageOverlay
            ov = self.app.query_one(UsageOverlay)
            if hasattr(ov, "show_overlay"):
                ov.show_overlay()
            else:
                ov.add_class("--visible")
        except Exception:
            pass
```

### `_PlanPanelHeader` compose rewrite

```python
class _PlanPanelHeader(Horizontal):
    DEFAULT_CSS = """
    _PlanPanelHeader {
        height: 1;
        width: 1fr;
    }
    _PlanPanelHeader:hover { background: $accent 5%; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="plan-header-label")   # expanded: full label
        yield Static("", id="plan-chip-title")      # collapsed: "Plan ▸ "
        # chip segments (hidden when expanded)
        yield _ChipSegment("", id="chip-running",   action="jump_running")
        yield _ChipSegment("", id="chip-done",      action="")          # no action
        yield _ChipSegment("", id="chip-errors",    action="jump_first_error")
        yield _ChipSegment("", id="chip-cost",      action="usage")
        yield Static("[F9]", id="plan-f9-badge")    # P1-3

    def update_header(self, collapsed: bool, running: int, pending: int,
                      done: int, errors: int = 0, cost_usd: float = 0.0) -> None:
        chevron = "▸" if collapsed else "▾"
        if collapsed:
            self._show_chip(chevron, running, pending, done, errors, cost_usd)
        else:
            self._show_full(chevron)

    def _show_full(self, chevron: str) -> None:
        try:
            self.query_one("#plan-header-label", Static).update(f"Plan {chevron}")
            self.query_one("#plan-header-label").display = True
            for seg_id in ("plan-chip-title", "chip-running", "chip-done",
                           "chip-errors", "chip-cost"):
                self.query_one(f"#{seg_id}").display = False
            self.query_one("#plan-f9-badge").display = True
        except (NoMatches, Exception):
            pass

    def _show_chip(self, chevron: str, running: int, pending: int,
                   done: int, errors: int, cost_usd: float) -> None:
        try:
            self.query_one("#plan-header-label").display = False

            # pending shown in title (not a separate segment — no scroll target)
            title_text = f"Plan {chevron} "
            if pending:
                title_text += f"{pending}▸ "
            self.query_one("#plan-chip-title", Static).update(title_text)
            self.query_one("#plan-chip-title").display = True

            r_seg = self.query_one("#chip-running", _ChipSegment)
            r_seg.display = running > 0
            if running:
                r_seg.update(f"{running}▶")

            d_seg = self.query_one("#chip-done", _ChipSegment)
            d_seg.display = done > 0
            if done:
                d_seg.update(f"{done}✓")

            e_seg = self.query_one("#chip-errors", _ChipSegment)
            e_seg.display = errors > 0
            if errors:
                # RichText alias — plain string with [bold red] renders literally
                e_seg.update(RichText.from_markup(f"[bold red]{errors}✗[/bold red]"))

            c_seg = self.query_one("#chip-cost", _ChipSegment)
            c_seg.display = cost_usd > 0
            if cost_usd > 0:
                c_seg.update(f"${cost_usd:.2f}")

            self.query_one("#plan-f9-badge").display = True
        except (NoMatches, Exception):
            pass
```

**`on_click` on `_PlanPanelHeader` itself:** Keep the existing `on_click` that
toggles `app.plan_panel_collapsed`. The `_ChipSegment.on_click` stops propagation
implicitly (Textual does not bubble by default), so clicking a segment won't also
toggle collapse.

---

## P1-3 — `[F9]` micro-badge on header right side

### Problem

F9 is undiscoverable — no hint in the PlanPanel itself. Other keyed widgets render a
`[F9]` badge in their footer or header.

### Fix

The `#plan-f9-badge` Static is already yielded in the `_PlanPanelHeader.compose()`
rewrite above (P1-2). TCSS:

```css
/* In plan_panel.py DEFAULT_CSS on _PlanPanelHeader, or hermes.tcss: */
_PlanPanelHeader #plan-f9-badge {
    dock: right;
    width: auto;
    color: $text-muted 50%;
    padding: 0 1;
}
```

If P1-2 is not implemented (i.e. segmented chip is deferred), add the badge to the
existing `_PlanPanelHeader.compose()` as a second `Static`:

```python
def compose(self) -> ComposeResult:
    yield Static("", id="plan-header-label")
    yield Static("[F9]", id="plan-f9-badge")
```

With TCSS:
```css
_PlanPanelHeader #plan-f9-badge {
    dock: right;
    width: auto;
    color: $text-muted 50%;
    padding: 0 1;
}
```

No logic change — badge is always visible, in both collapsed and expanded states.

---

## Key gotchas

- **`_PlanEntry` id reuse:** `_NowSection.show_call()` removes the old `#now-line`
  widget and mounts a new `_PlanEntry` with the same id. `call_after_refresh` is not
  needed here (same-tick remove+mount is safe in Textual 8.x for replacing a child in
  place).
- **`scroll_to_tool` query scope:** query `OutputPanel` children only, not the full
  app, to avoid matching ToolPanels inside SubAgentPanel children that have a different
  `_plan_tool_call_id`.
- **`_plan_tool_call_id` on ChildPanel:** `ChildPanel(ToolPanel)` also gets
  `_plan_tool_call_id = None` by default. Only top-level ToolPanels (depth=0
  PlannedCalls) get a non-None id assigned. `scroll_to_tool` iterates all ToolPanels
  and stops at the first match.
- **Chip segment display toggling:** uses `.display = True/False` (not `add_class`).
  Requires `_ChipSegment` to not have `display: none` in its DEFAULT_CSS — it defaults
  to `display: block` and is hidden programmatically.
- **`RichText.from_markup` for error count:** `Static.update(RichText.from_markup(...))`
  works in Textual 8.x. Do NOT pass a raw string with Rich markup to `update()` — it
  renders `[bold red]2✗[/bold red]` literally. Use `RichText` (aliased from `rich.text.Text`
  as `from rich.text import Text as RichText` — already in `plan_panel.py` after P0).
- **`BrowseService` import in `_PlanEntry._jump()`:** `self.app._svc_browse` is always
  set after R4; use `getattr(self.app, "_svc_browse", None)` with a None guard for
  test safety.

---

## Test targets

**New file:** `tests/tui/test_plan_panel_p1.py`

Test groups:
- `TestPlanEntry`: `_PlanEntry._jump()` calls `app._svc_browse.scroll_to_tool()` with
  `_tool_call_id`; no-op when `_tool_call_id is None`; Esc refocuses `#input-area`.
- `TestScrollToTool`: `BrowseService.scroll_to_tool(id)` queries ToolPanels, calls
  `scroll_to_widget`, adds `--browse-focused`; returns False when not found.
- `TestPlanNowEntryClickable`: after `show_call()`, `#now-line` is a `_PlanEntry`
  (not plain Static); `on_click` triggers `_jump`.
- `TestNextEntryClickable`: `_NextSection.update_calls()` with pending calls mounts
  `_PlanEntry` instances (not Static) for each entry.
- `TestChipSegments`: `_PlanPanelHeader.update_header(collapsed=True, ...)` shows
  chip segments; `collapsed=False` hides them and shows full label.
- `TestChipJump`: `_ChipSegment._jump_running()` pulls RUNNING call from
  `planned_calls` and calls `scroll_to_tool`; `_jump_first_error()` picks first ERROR.
- `TestF9Badge`: `#plan-f9-badge` Static is in the DOM after compose; content is
  `"[F9]"`.

All pure-unit where possible; integration tests that need DOM can use small `_App`
fixtures with pre-mounted `PlanPanel`.

**P0 test impact:** P1-2 replaces the entire `_PlanPanelHeader.update_header()` body
(P0 built a single `RichText` label; P1-2 delegates to `_show_chip`/`_show_full` with
individual chip segments). `tests/tui/test_plan_panel_p0.py::TestErrorCountInChip`
tests the P0 label-building behavior which no longer exists — update or replace that
test to instead assert `#chip-errors` segment content when P1-2 is implemented.

Run: `python -m pytest tests/tui/test_plan_panel_p1.py -x -q --override-ini="addopts="`
