# AUD5-TR — Tool Result Body Rendering Fixes

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-TR-1, M-TR-2
**Test file:** `tests/tui/test_aud5_tr_fixes.py`
**Estimated tests:** 18

---

## Summary

Two tool result body rendering bugs visible in screenshots. M-TR-1: `SkillRenderer`
falls back to `Text(raw)` for JSON output, which renders as a single horizontal
line (RichLog is `no_wrap=True`) that extends past the viewport. M-TR-2: `nav`
and `skill` tool blocks show the raw JSON result alongside (or instead of) the
structured renderer output — root cause is `_maybe_swap_renderer` returning early
when the classifier returns `ResultKind.TEXT`, leaving the streaming/completing
phase raw display in place.

---

## M-TR-1 — SkillRenderer JSON result overflows horizontally

### Problem

`body_renderers/skill.py:90`:

```python
def _body_renderable(self, raw: str):
    ...
    return Text(raw)  # ← single line, no wrapping
```

`_looks_like_markdown()` returns False for JSON (`{"success": true, ...}`). The
fallback `Text(raw)` wraps the entire JSON as one Rich Text span. Because
`RichLog` uses `no_wrap=True` (Textual's `_rich_log.py:222`), this renders as a
single line extending horizontally past the viewport width. A 400-char JSON blob
produces a ~400-column line that the user cannot see without horizontal scroll.

Affected: any skill call whose result is a JSON object (most MCP skill calls
return `{"success": true, "name": ..., "description": ..., "tags": [...]}`).

### Fix

File: `hermes_cli/tui/body_renderers/skill.py`

In `_body_renderable`, add a JSON detection + pretty-print branch before the
fallback:

```python
def _body_renderable(self, raw: str):
    from rich.text import Text
    if not raw.strip():
        from hermes_cli.tui.body_renderers._grammar import GLYPH_NO_DATA
        return Text(GLYPH_NO_DATA, style="dim")
    if self._looks_like_markdown(raw):
        try:
            from rich.markdown import Markdown
            return Markdown(raw, code_theme="ansi_dark")
        except Exception:  # il-ex-1-exempt: Markdown render failure falls back to text; safe to skip
            _log.debug("SkillRenderer: Markdown render failed; falling back to text", exc_info=True)
    # JSON path: pretty-print so long values break into multiple lines.
    # Each line is a separate write() call in RichLog (no_wrap=True),
    # so indented JSON renders correctly without horizontal overflow.
    import json as _json
    stripped = raw.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = _json.loads(stripped)
            pretty = _json.dumps(parsed, indent=2, ensure_ascii=False)
            from rich.syntax import Syntax
            return Syntax(pretty, "json", theme="ansi_dark", word_wrap=True)
        except (ValueError, _json.JSONDecodeError):  # il-ex-1-exempt: malformed JSON falls back to text; safe to skip
            _log.debug("SkillRenderer: JSON parse failed; falling back to raw text", exc_info=True)
    return Text(raw)
```

`Syntax` with `word_wrap=True` breaks long string values within the JSON pretty-
print. `indent=2` keeps the output compact. Total line count stays manageable
for typical skill result objects (< 20 fields).

### Behavior table

| `output_raw` format | Before | After |
|---|---|---|
| Markdown (starts with `#`, `- `, etc.) | Markdown render | Markdown render (unchanged) |
| JSON object `{"key": "val"}` | Single overflow line | Pretty-printed Syntax block |
| JSON array | Single overflow line | Pretty-printed Syntax block |
| Plain text (not JSON, not Markdown) | `Text(raw)` | `Text(raw)` (unchanged) |
| Empty string | GLYPH_NO_DATA | GLYPH_NO_DATA (unchanged) |
| Malformed JSON `{broken` | Single overflow line | `Text(raw)` fallback |

### Tests (8)

- `test_json_result_pretty_printed` — output_raw = `'{"success": true, "name": "foo"}'`; `_body_renderable` returns Syntax (not Text with the full JSON as one span)
- `test_json_array_pretty_printed` — output_raw = `'[1, 2, 3]'`; returns Syntax
- `test_markdown_result_unchanged` — output_raw = `'# Title\n- item'`; returns Markdown
- `test_plain_text_unchanged` — output_raw = `'plain text'`; returns Text
- `test_empty_unchanged` — output_raw = `''`; returns GLYPH_NO_DATA text
- `test_malformed_json_falls_back` — output_raw = `'{broken'`; returns Text (no crash)
- `test_json_no_single_line_overflow` — rendered Syntax renderable has no item spanning > 200 chars in a single plain-text segment
- `test_build_end_to_end_json` — full `SkillRenderer.build()` with JSON payload; Group returned, body element is Syntax

---

## M-TR-2 — nav block shows raw JSON alongside (or instead of) renderer output

### Problem

`tool_panel/_completion.py:369`:

```python
if result.kind in (ResultKind.TEXT, ResultKind.EMPTY):
    return  # no swap — body stays with streaming/completing content
```

`_classify_with_timeout()` may return `ResultKind.TEXT` for `browser_navigate`
results because the output is a JSON blob whose content doesn't strongly signal
`KIND_BROWSER_NAVIGATE`. The early-return means `_maybe_swap_renderer` never
calls `pick_renderer`, so `BrowserNavigateRenderer` is never invoked.

`pick_renderer` has a separate tool-name-keyed path (line ~286) that bypasses
the kind axis for renderers with `_kind_axis_keyed=False`. `BrowserNavigateRenderer`
is kind-axis-keyed (`_kind_axis_keyed` not set → default True), so it requires
the kind axis to NOT be TEXT/EMPTY to be picked.

Two separate fixes are needed:

**Fix 2-A**: make `BrowserNavigateRenderer` tool-name-keyed so it fires regardless
of the classifier's kind verdict (same pattern as `SkillRenderer`).

**Fix 2-B**: ensure that when `_maybe_swap_renderer` returns early (TEXT/EMPTY
kind, no override), any pre-existing COMPLETING-phase raw body is cleared or
replaced with a FallbackRenderer write, not left as raw JSON.

### Fix

**Fix 2-A** — two files

**2-A-i: Add `_kind_axis_keyed = False` to `BrowserNavigateRenderer`**

File: `body_renderers/browser_navigate.py` (add class var after line 51,
after `truncation_bias: ClassVar[str] = "tail"`):

```python
_kind_axis_keyed: ClassVar[bool] = False  # tool-name-keyed; bypasses KIND comparison
```

`can_render` is already correct (checks `tool_name`, not kind) and needs no changes.
No REGISTRY reordering needed — `BrowserNavigateRenderer` is already in
`_PHASE_C_RENDERERS` in `__init__.py`.

**2-A-ii: Move tool-name-keyed walk before Rules 1-4 in `pick_renderer`**

File: `body_renderers/__init__.py`

The Phase C branch currently applies tool-name-keyed renderers only inside the
override path (lines 265-304), skipping them when `kind in (TEXT, EMPTY)` with
no override. Insert a new walk BETWEEN the override path and Rule 1 so tool-name-keyed
renderers always fire, regardless of kind. The override path (lines 265-304) is
unchanged.

Replace the `# Phase C branch` comment and Rule 1 start (lines 306-311):

```python
    # before:
    # Phase C branch — existing R-2A-2 logic, unchanged.

    # Rule 1: SHELL — TEXT always stays; non-TEXT with low confidence stays too
    if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
```

```python
    # after:
    # Phase C branch.

    # Pre-rule: tool-name-keyed renderers ALWAYS fire, regardless of kind.
    # These renderers key on tool_name (can_render checks tool name, not KIND axis)
    # and must supersede kind-axis classification for their specific tools.
    # Unlike the override-path tool-name-keyed walk (lines 283-289), this walk
    # also gates on accepts() — consistent with the kind-axis Rule 3 walk.
    for r in REGISTRY:
        if not getattr(r, "_kind_axis_keyed", True):
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r

    # Rule 1: SHELL — TEXT always stays; non-TEXT with low confidence stays too
    if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
```

This ensures `BrowserNavigateRenderer` (and `SkillRenderer`, which already has
`_kind_axis_keyed=False`) always fire when `tool_name` matches, even when the
classifier returns TEXT.

No code change required in `_completion.py` — after this fix `pick_renderer`
returns `BrowserNavigateRenderer` for TEXT-kind browser_navigate/browser_scroll
results before reaching Rules 1-4.

### Behavior table

| Tool | Classifier result | Before | After |
|---|---|---|---|
| `browser_navigate` | `TEXT` | Raw JSON body | BrowserNavigateRenderer structured output |
| `browser_navigate` | `JSON` or other | Renderer (may work) | Renderer (unchanged) |
| `browser_scroll` | `TEXT` | Raw JSON body | BrowserNavigateRenderer action render |
| `skill` | `TEXT` | SkillRenderer fallback blocked | SkillRenderer JSON/Markdown render |
| `skill` | any non-TEXT | SkillRenderer | SkillRenderer (unchanged) |

### Tests (10)

- `test_pick_renderer_nav_text_kind_returns_browser_renderer` — call `pick_renderer` with TEXT kind + browser_navigate payload; expect BrowserNavigateRenderer
- `test_pick_renderer_scroll_text_kind_returns_browser_renderer` — browser_scroll + TEXT kind → BrowserNavigateRenderer
- `test_pick_renderer_skill_text_kind_returns_skill_renderer` — skill + TEXT kind → SkillRenderer
- `test_pick_renderer_unknown_tool_text_kind_returns_fallback` — non-nav/skill tool + TEXT → FallbackRenderer (unchanged)
- `test_browser_nav_kind_axis_keyed_false` — BrowserNavigateRenderer._kind_axis_keyed == False
- `test_browser_nav_can_render_nav_tools` — can_render with browser_navigate payload → True
- `test_browser_nav_can_render_action_tools` — can_render with browser_scroll payload → True
- `test_pick_renderer_ordering_tool_name_before_kind_axis` — tool-name-keyed renderer wins even when kind-keyed match also exists
- `test_pick_renderer_accepts_phase_respected` — tool-name-keyed renderer not returned when accepts() → False
- `test_build_nav_produces_structured_output` — BrowserNavigateRenderer.build() with nav JSON; result is Rich Text with URL, not raw JSON

---

## Implementation order

1. M-TR-1 first — isolated change in skill.py; no cross-module impact
2. M-TR-2 Fix 2-A-i: add `_kind_axis_keyed=False` to `BrowserNavigateRenderer` — standalone class var
3. M-TR-2 Fix 2-A-ii: insert pre-rule tool-name-keyed walk in `pick_renderer` — load-bearing; no other files touched
4. Run `tests/tui/test_br_navigate_renderer.py` + `tests/tui/test_br_console_renderer.py` after step 3

---

## Test file layout

```python
# tests/tui/test_aud5_tr_fixes.py

class TestSkillRendererJsonBody:   # 8 tests (M-TR-1)
class TestPickRendererToolNameKeyed:  # 10 tests (M-TR-2)
# Total: 18 tests
```

All tests use targeted mocks / SimpleNamespace stubs. No full app runs required
for unit-level pick_renderer / SkillRenderer tests.
