# Browser Console Log Renderer — Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** browser_console phase-C display with level-coloured log entries
**Test file:** `tests/tui/test_br_console_renderer.py`
**Estimated tests:** 14

---

## Summary

`browser_console` returns a JSON envelope with two arrays: `console_messages` (typed log
entries) and `js_errors` (uncaught exceptions). Currently `browser_console` is `UNKNOWN`
category and renders as a raw JSON blob, burying errors and mixing all log levels.

This spec introduces `BrowserConsoleRenderer` — a phase-C renderer that:
1. Registers `browser_console` as `ToolCategory.WEB`.
2. Renders log entries with per-level colour (log=dim, info=cyan, warn=yellow,
   error=red bold) and a JS-errors section with a red badge.
3. Shows an error/warn count badge in the `summary_line` COMPACT view.

---

## BR-CON-1 — Category registration

### Problem

`browser_console` has no `url` arg and no explicit `ToolSpec`. Falls through to
`ToolCategory.UNKNOWN` → `TextRenderer`.

### Fix

Append to `_SEED_SPECS` in `hermes_cli/tui/tool_category.py`:

```python
ToolSpec(name="browser_console", category=_WEB, primary_arg=None, primary_result="none", streaming=False),
```

`_SEED_SPECS` is a `list[ToolSpec]` (not a dict). `_install_seed_specs()` loads it into
`TOOL_REGISTRY` at import time via `setdefault`, so `spec_for("browser_console")` will
resolve at Tier 1 (explicit registry).

### Tests (1)

- `test_console_categorises_as_web` — `spec_for("browser_console")` → `ToolCategory.WEB`

---

## BR-CON-2 — BrowserConsoleRenderer

### Problem

Phase-C output is an uncoloured JSON dump. Errors are invisible among log lines.
Users must parse counts manually.

### Fix

Add `hermes_cli/tui/body_renderers/browser_console.py`:

```python
import json
from rich.text import Text
from rich.console import Group
from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.services.tools import ToolCallState

_CONSOLE_TOOLS = frozenset({"browser_console"})

_LEVEL_STYLES = {
    "log":     "dim",
    "debug":   "dim",
    "info":    "cyan",
    "warning": "yellow",
    "warn":    "yellow",
    "error":   "bold red",
    "assert":  "bold red",
}
_DEFAULT_LEVEL_STYLE = "default"


class BrowserConsoleRenderer(BodyRenderer):
    kind = ResultKind.JSON
    supports_streaming = False
    accepted_phases = frozenset({ToolCallState.COMPLETING, ToolCallState.DONE})
    footer_entries = (("y", "copy"),)
    truncation_bias = "tail"
    kind_icon = "⬛"

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        return getattr(payload, "tool_name", "") in _CONSOLE_TOOLS

    def build(self) -> "RenderableType":
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return Text(raw)

        group = []
        messages = data.get("console_messages") or []
        js_errors = data.get("js_errors") or []

        if not messages and not js_errors:
            return Text("(no console output)", style="dim")

        # Console messages
        for msg in messages:
            level = (msg.get("type") or msg.get("level") or "log").lower()
            style = _LEVEL_STYLES.get(level, _DEFAULT_LEVEL_STYLE)
            text  = msg.get("text") or msg.get("message") or ""
            line  = Text(no_wrap=False)
            line.append(f"{level:7} ", style=style)
            line.append(text, style=style)
            group.append(line)

        # JS errors section
        if js_errors:
            group.append(Text("──", style="dim red"))
            badge = Text()
            badge.append(f" {len(js_errors)} JS error(s) ", style="bold white on red")
            group.append(badge)
            for err in js_errors:
                msg = err.get("message") or err.get("text") or str(err)
                line = Text(no_wrap=False)
                line.append("  " + msg, style="red")
                stack = err.get("stack") or ""
                if stack:
                    for frame in stack.splitlines()[:4]:
                        line.append("\n    " + frame.strip(), style="dim red")
                group.append(line)

        return Group(*group)

    def summary_line(self, *, density=None, cls_result=None) -> str:
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except Exception:  # json.JSONDecodeError and others: render gracefully in summary_line
            return "(console)"
        messages  = data.get("console_messages") or []
        js_errors = data.get("js_errors") or []
        err_count  = data.get("total_errors", 0) or sum(
            1 for m in messages if (m.get("type") or m.get("level") or "").lower() in {"error", "assert"}
        ) + len(js_errors)
        warn_count = sum(
            1 for m in messages if (m.get("type") or m.get("level") or "").lower() in {"warning", "warn"}
        )
        total = len(messages) + len(js_errors)

        if err_count:
            return f"✗ {err_count} error(s), {warn_count} warn(s) — {total} total"
        if warn_count:
            return f"⚠ {warn_count} warn(s) — {total} messages"
        return f"✓ {total} message(s)"
```

Register in `REGISTRY` between `DiffRenderer` and `JsonRenderer` (Phase C block):
```python
# body_renderers/__init__.py — import:
from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer

# REGISTRY — insert between DiffRenderer and JsonRenderer:
DiffRenderer,
BrowserConsoleRenderer,   # <-- here
JsonRenderer,
```
`BrowserConsoleRenderer.can_render` checks `tool_name`; placing it before `JsonRenderer`
prevents `browser_console` JSON output from being caught by the generic JSON renderer.

### Behavior table

| Condition                         | Display                                              |
|-----------------------------------|------------------------------------------------------|
| log entry (type=log)              | `log     <text>` dim                                 |
| warn entry                        | `warn    <text>` yellow                              |
| error entry                       | `error   <text>` bold red                            |
| js_errors present                 | dim-red `──` separator + red badge + error lines + stack frames|
| stack > 4 frames                  | only first 4 frames shown                            |
| no messages, no js_errors         | `(no console output)` dim                            |
| malformed JSON                    | raw text passthrough                                 |

### Tests (10)

- `test_log_entries_rendered_with_correct_style` — log=dim, warn=yellow, error=red
- `test_info_level_uses_cyan` — type=info → cyan style
- `test_js_errors_section_shows_badge` — js_errors present → rule + red badge
- `test_js_error_stack_truncated_to_four_frames` — >4 frames → only 4 shown
- `test_no_output_shows_placeholder` — empty arrays → `(no console output)` dim
- `test_malformed_json_passthrough` — non-JSON → raw text, no exception
- `test_can_render_only_for_console` — False for browser_navigate, browser_click
- `test_summary_errors_present` — `✗ 1 error(s), 0 warn(s) — 2 total`
- `test_summary_warns_only` — `⚠ 1 warn(s) — 3 messages`
- `test_summary_clean` — `✓ 5 message(s)`

---

## BR-CON-3 — COMPACT summary_line edge cases

### Problem

`total_errors` field in the envelope may double-count errors already in `console_messages`.
The renderer must prefer `total_errors` from data but fall back to counting entries.

### Fix

Already in `summary_line()` above:
```python
err_count = data.get("total_errors", 0) or sum(...)
```
`data.get("total_errors", 0)` is truthy when > 0, so local count is only used when the
field is absent or 0. This is correct since MCP returns it pre-computed.

### Tests (3)

- `test_summary_prefers_total_errors_field` — `total_errors=3` in data, only 1 error in
  messages → reports 3
- `test_summary_falls_back_to_count_when_total_errors_zero` — `total_errors=0` but 2 error
  entries → counts 2
- `test_summary_falls_back_to_count_when_total_errors_absent` — key absent → counts entries

---

## Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_category.py` | Append `ToolSpec(name="browser_console", …)` to `_SEED_SPECS` |
| `hermes_cli/tui/body_renderers/browser_console.py` | **New file** — `BrowserConsoleRenderer` class |
| `hermes_cli/tui/body_renderers/__init__.py` | Add import + insert in `REGISTRY` between `DiffRenderer` and `JsonRenderer` |
| `tests/tui/test_br_console_renderer.py` | **New file** — 14 tests across 3 test classes |

---

## Implementation order

1. **BR-CON-1** — category registration (safe, no renderer yet)
2. **BR-CON-2** — renderer file + REGISTRY entry
3. **BR-CON-3** — summary_line edge-case tests (already in class, just verify)

---

## Test file layout

```python
# tests/tui/test_br_console_renderer.py

class TestCategoryRegistration:        # 1 test   (BR-CON-1)
class TestBrowserConsoleRenderer:      # 10 tests (BR-CON-2)
class TestSummaryEdgeCases:            # 3 tests  (BR-CON-3)
# Total: 14 tests
```

All tests construct `BrowserConsoleRenderer` directly with `types.SimpleNamespace`
payloads containing `output_raw` strings. No mounted DOM required.
