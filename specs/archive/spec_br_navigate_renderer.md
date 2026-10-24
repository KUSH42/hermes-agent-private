# Browser Navigate + Action Receipt Renderer — Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** browser_navigate phase-C display, action tool receipts, category wiring
**Test file:** `tests/tui/test_br_navigate_renderer.py`
**Estimated tests:** 14

---

## Summary

`browser_navigate` currently lands in `WebRenderer` (streaming JSON pretty-printer) because
it has a `url` argument. At phase C this produces a plain JSON dump — no visual hierarchy,
no status colour, no page title prominence. Five action tools (`browser_click`,
`browser_type`, `browser_scroll`, `browser_press`, `browser_back`) land in `TextRenderer`
(UNKNOWN category) and display raw JSON with no context.

This spec introduces `BrowserNavigateRenderer` — a phase-C renderer that:
- For navigate: renders a URL chip, page title, and HTTP status badge.
- For actions: renders a single-line action receipt (verb + target + success/fail).

It also registers the five action tools explicitly as `ToolCategory.WEB` so they participate
in the web renderer path and receive correct streaming handling during STARTED/STREAMING.

---

## BR-NAV-1 — Category registration for action tools

### Problem

`browser_click`, `browser_type`, `browser_scroll`, `browser_press`, `browser_back` have no
`url` argument and no explicit `ToolSpec` entry. `spec_for()` falls through to `UNKNOWN`,
so they use `TextRenderer` during streaming and get no special phase-C dispatch.

### Fix

Add five entries to `_SEED_SPECS` in `hermes_cli/tui/tool_category.py` (the canonical home
of all explicit seed specs — `TOOL_REGISTRY`, `register_tool()`, and `_install_seed_specs()`
all live there, not in `services/tools.py`).

```python
# append to _SEED_SPECS in tool_category.py:
ToolSpec(name="browser_navigate", category=_WEB, primary_arg="url",  primary_result="status", streaming=False),
ToolSpec(name="browser_click",    category=_WEB, primary_arg=None,   primary_result="done",   streaming=False),
ToolSpec(name="browser_type",     category=_WEB, primary_arg=None,   primary_result="done",   streaming=False),
ToolSpec(name="browser_scroll",   category=_WEB, primary_arg=None,   primary_result="done",   streaming=False),
ToolSpec(name="browser_press",    category=_WEB, primary_arg=None,   primary_result="done",   streaming=False),
ToolSpec(name="browser_back",     category=_WEB, primary_arg=None,   primary_result="status", streaming=False),
```

Note: `browser_navigate` already resolves to WEB via the `url` arg heuristic, but an
explicit seed spec locks in the category against arg-heuristic drift and adds
`primary_result="status"` consistency with the other WEB seed specs.

### Behavior table

| tool_name       | Before   | After    |
|-----------------|----------|----------|
| browser_click   | UNKNOWN  | WEB      |
| browser_type    | UNKNOWN  | WEB      |
| browser_scroll  | UNKNOWN  | WEB      |
| browser_press   | UNKNOWN  | WEB      |
| browser_back    | UNKNOWN  | WEB      |
| browser_navigate| WEB (no change) | WEB |

### Tests (2)

- `test_action_tools_categorise_as_web` — `spec_for("browser_click")` etc. each return
  `ToolCategory.WEB`
- `test_navigate_category_unchanged` — `spec_for("browser_navigate")` still returns WEB

---

## BR-NAV-2 — BrowserNavigateRenderer

### Problem

Phase-C output for `browser_navigate` is a pretty-printed JSON blob. The user must scan
for `title`, `url`, `status_code` themselves. No colour, no hierarchy.

### Fix

Add `hermes_cli/tui/body_renderers/browser_navigate.py`:

```python
import json
from rich.text import Text

_NAV_TOOLS = frozenset({
    "browser_navigate",
    "browser_back",
})

_ACTION_TOOLS = frozenset({
    "browser_click",
    "browser_type",
    "browser_scroll",
    "browser_press",
})

_STATUS_COLORS = {
    range(200, 300): "green",
    range(300, 400): "yellow",
    range(400, 500): "red",
    range(500, 600): "bright_red",
}


class BrowserNavigateRenderer(BodyRenderer):
    kind = ResultKind.JSON
    supports_streaming = False
    # accepted_phases left empty → base class defaults to {COMPLETING, DONE}
    footer_entries = (("y", "copy"),)
    truncation_bias = "tail"
    kind_icon = "🌐"

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        return getattr(payload, "tool_name", "") in (_NAV_TOOLS | _ACTION_TOOLS)

    def build(self) -> "RenderableType":
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return Text(raw)

        success = bool(data.get("success", True))
        tool_name = getattr(self.payload, "tool_name", "")

        if tool_name in _NAV_TOOLS:
            return self._build_nav(data, success)
        return self._build_action(data, success, tool_name)

    def _build_nav(self, data: dict, success: bool) -> "RenderableType":
        """URL chip + title + status badge layout."""
        from rich.console import Group as _Group
        group = []
        url   = data.get("url") or data.get("final_url") or ""
        title = data.get("title") or data.get("page_title") or ""
        raw_status = data.get("status_code") or data.get("status") or (200 if success else 0)
        try:
            status = int(raw_status)
        except (TypeError, ValueError):
            status = 200 if success else 0

        status_color = "red"
        for r, color in _STATUS_COLORS.items():
            if status in r:
                status_color = color
                break

        # Line 1: status badge + URL
        line1 = Text()
        line1.append(f" {status} ", style=f"bold {status_color} on default")
        line1.append("  ")
        line1.append(url, style="link")
        group.append(line1)

        # Line 2: page title (if any)
        if title:
            group.append(Text(f"  {title}", style="bold"))

        # Any error message
        if not success and data.get("error"):
            group.append(Text(f"  {data['error']}", style="red"))

        return _Group(*group)

    def _build_action(self, data: dict, success: bool, tool_name: str) -> "RenderableType":
        """Single-line action receipt: verb target success/fail."""
        verb_map = {
            "browser_click":  "Clicked",
            "browser_type":   "Typed",
            "browser_scroll": "Scrolled",
            "browser_press":  "Pressed",
        }
        verb = verb_map.get(tool_name, tool_name)
        target = (
            data.get("element")
            or data.get("ref")
            or data.get("key")
            or data.get("text", "")[:40]
            or ""
        )
        icon = "✓" if success else "✗"
        color = "green" if success else "red"
        line = Text()
        line.append(f"{icon} {verb}", style=f"bold {color}")
        if target:
            line.append(f"  {target}", style="default")
        if not success and data.get("error"):
            line.append(f"\n  {data['error']}", style="red")
        return line

    def summary_line(self, *, density=None, cls_result=None) -> str:
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            # non-JSON output is expected when the browser tool crashes or returns plain text
            return "(navigate)"
        title = data.get("title") or data.get("page_title") or ""
        url   = data.get("url") or ""
        if title:
            return title[:60]
        if url:
            return url[:60]
        return "(navigate)"
```

Register in `REGISTRY` before `JsonRenderer`:
```python
# body_renderers/__init__.py REGISTRY list — insert at top of Phase-C block:
BrowserNavigateRenderer,   # must come before JsonRenderer
```

### Behavior table

| tool_name       | success | Display                                  |
|-----------------|---------|------------------------------------------|
| browser_navigate| True    | `200` chip + URL + title                 |
| browser_navigate| False   | `404` red chip + URL + error msg         |
| browser_back    | True    | `200` chip + previous URL (if in data)   |
| browser_click   | True    | `✓ Clicked  More information...`         |
| browser_type    | False   | `✗ Typed  Search query\n  <error>`       |
| browser_scroll  | True    | `✓ Scrolled  down`                       |
| malformed JSON  | —       | raw text passthrough                     |

### Tests (8)

- `test_nav_success_shows_status_url_title` — 200 status, URL and title appear
- `test_nav_404_shows_red_status_and_error` — 404 in red, error text present
- `test_nav_redirect_uses_final_url` — `final_url` key takes priority over `url`
- `test_nav_no_title_skips_title_line` — no title key → only URL line rendered
- `test_action_click_success` — `✓ Clicked  @e5 …` rendered
- `test_action_type_failure` — `✗ Typed` + error message
- `test_action_scroll_no_target` — `✓ Scrolled` no target segment crash
- `test_malformed_json_passthrough` — non-JSON output → raw text, no exception

---

## BR-NAV-3 — COMPACT summary_line

### Problem

`summary_line()` in `BR-NAV-2` above is spec'd but must also handle action tools.

### Fix

Extend `summary_line()` to cover action paths:

```python
def summary_line(self, *, density=None, cls_result=None) -> str:
    raw = getattr(self.payload, "output_raw", "") or ""
    tool_name = getattr(self.payload, "tool_name", "")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        # non-JSON output is expected when the browser tool crashes or returns plain text
        return f"({tool_name})"
    if tool_name in _ACTION_TOOLS:
        success = bool(data.get("success", True))
        icon = "✓" if success else "✗"
        target = data.get("element") or data.get("ref") or data.get("text", "")[:30] or ""
        verb_map = {"browser_click": "click", "browser_type": "type",
                    "browser_scroll": "scroll", "browser_press": "press"}
        verb = verb_map.get(tool_name, tool_name)
        return f"{icon} {verb} {target}".strip()
    # navigate path
    title = data.get("title") or data.get("page_title") or ""
    url   = data.get("url") or ""
    return (title or url or "(navigate)")[:60]
```

(Already included in the `build` class above; this issue documents the contract for
the action summary path specifically.)

### Tests (4)

- `test_summary_nav_shows_title` — returns page title
- `test_summary_nav_no_title_shows_url` — returns URL when title absent
- `test_summary_action_success_compact` — `✓ click @e5`
- `test_summary_action_failure_compact` — `✗ type search query`

---

## Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_category.py` | Modified — append 6 entries to `_SEED_SPECS` (browser_navigate + 5 action tools) |
| `hermes_cli/tui/body_renderers/browser_navigate.py` | New — `BrowserNavigateRenderer` class |
| `hermes_cli/tui/body_renderers/__init__.py` | Modified — insert `BrowserNavigateRenderer` in `REGISTRY` before `JsonRenderer` |
| `tests/tui/test_br_navigate_renderer.py` | New — 14 tests across 3 test classes |

---

## Implementation order

1. **BR-NAV-1** — category registration; no renderer yet, safe to land first
2. **BR-NAV-2** — new renderer file + REGISTRY entry
3. **BR-NAV-3** — summary_line tests (already in BR-NAV-2 class, just verify)

---

## Test file layout

```python
# tests/tui/test_br_navigate_renderer.py

class TestCategoryRegistration:  # 2 tests  (BR-NAV-1)
class TestBrowserNavigateRenderer:  # 8 tests  (BR-NAV-2)
class TestSummaryLine:  # 4 tests  (BR-NAV-3)
# Total: 14 tests
```

All tests construct `BrowserNavigateRenderer` directly with
`types.SimpleNamespace` payloads. No mounted DOM required.
