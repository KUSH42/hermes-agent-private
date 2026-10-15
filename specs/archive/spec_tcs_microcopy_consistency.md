# Tool Call System — Microcopy Rich Text Consistency (Worktree C)

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** Finding 4 from `docs/audit_tool_call_system_2026-04-27.md`
**Test file:** `tests/tui/test_streaming_microcopy_richtext.py`
**Estimated tests:** 6

---

## Summary

`microcopy_line()` returns a mix of `str` (six branches) and `Rich Text` (AGENT, UNKNOWN-stalled). Every other tool-surface output (header, footer, hint row) builds Rich Text incrementally. The asymmetry blocks future per-component skinning (e.g. dimming separators, coloring rate independently of byte count) and forces callers to accept `Union[str, Text]`.

This spec converts all branches to return `Rich Text`, built incrementally with explicit styles per component (label, value, separator, suffix). No new visual change today; sets the surface up for later styling.

**Note:** if Worktree B (SCT-1) lands first, several branches will already have moved to `Text`. This spec then folds the rest. If C lands first, B's stall-suffix work is simpler. Either order works.

---

## MCC-1 — Convert all `microcopy_line()` branches to return Rich Text

### Problem

`hermes_cli/tui/streaming_microcopy.py:88–149` — six branches build f-strings. (`ToolCategory.VISION` tools all have `streaming=False`, so `microcopy_line` is never called for them; the catch-all `return ""` at line 149 covers any future categories that reach it.)

```python
if cat == ToolCategory.SHELL:
    base = f"▸ {state.lines_received} lines {_SEP} {_human_size(state.bytes_received)}"
    if state.rate_bps is not None and state.rate_bps > 0:
        base += f" {_SEP} {state.rate_bps / 1024:.0f} kB/s"
    return base + _elapsed_suffix() + _stall_suffix()
```

Compared to header / footer / hint-row code that uses `Text().append(..., style=...)` per fragment. Components (lines, bytes, rate, elapsed, stall) are not separately stylable. The catch-all `return ""` (line 149) also returns a bare `str`.

### Fix

Introduce two private helpers and convert every branch.

**`_stall_text` helper** (replaces inline `_stall_suffix()` in every branch):

```python
_STALL_STYLE = "bold yellow"

def _stall_text(stalled: bool) -> "Text | None":
    if not stalled:
        return None
    t = Text()
    t.append(" ⚠ stalled?", style=_STALL_STYLE)
    return t
```

**`_microcopy_text` builder** (shared by all branches):

```python
# _glyph / GLYPH_META_SEP already imported from _grammar at top of module

_GUTTER = "▸ "
_GUTTER_STYLE = "dim"
_VALUE_STYLE = ""
_SEP_STYLE = "dim"
_ELAPSED_STYLE = "dim"

def _microcopy_text(
    segments: list[tuple[str, str]],   # [(text, style)]
    elapsed_s: float,
    stall: "Text | None",
) -> Text:
    _SEP = _glyph(GLYPH_META_SEP)
    t = Text()
    t.append(_GUTTER, style=_GUTTER_STYLE)
    for i, (frag, style) in enumerate(segments):
        if i > 0:
            t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(frag, style=style)
    if elapsed_s > 2.0:
        t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(f"{elapsed_s:.1f}s", style=_ELAPSED_STYLE)
    if stall is not None:
        t.append_text(stall)
    return t
```

Each str-returning branch becomes a small list-build. Examples:

```python
# SHELL / CODE / FILE (primary_result in "lines"/"bytes") — same shape:
if cat == ToolCategory.SHELL:
    segments = [
        (f"{state.lines_received} lines", _VALUE_STYLE),
        (_human_size(state.bytes_received), _VALUE_STYLE),
    ]
    if state.rate_bps is not None and state.rate_bps > 0:
        segments.append((f"{state.rate_bps / 1024:.0f} kB/s", _VALUE_STYLE))
    return _microcopy_text(segments, elapsed_s, _stall_text(stalled))

# FILE — write sub-branch (else path of `if spec.primary_result in ("lines", "bytes")`):
else:
    segments = [(f"{state.lines_received} lines written", _VALUE_STYLE)]
    return _microcopy_text(segments, elapsed_s, _stall_text(stalled))
```

`_elapsed_suffix()` and `_stall_suffix()` nested functions are deleted; their logic moves into `_microcopy_text` and `_stall_text` respectively.

The existing AGENT branches already build `Text` manually. Their inline
`result.append(" ⚠ stalled?", style="bold yellow")` calls are replaced with:
```python
if (st := _stall_text(stalled)) is not None:
    result.append_text(st)
```

The catch-all `return ""` (line 149) becomes `return Text()`. `bool(Text()) == False` because `Text.__len__` returns 0 for an empty instance, so the caller's existing `if text:` guard in `tool_blocks/_streaming.py` continues to work correctly with no change needed.

Return type annotation narrows: `-> "Union[str, Text]"` → `-> Text`. Remove the `Union` import if no longer used.

### Behavior

No visible change in default skin. Verifies via Text equality, not str equality.

### Tests (6)

- `test_shell_branch_returns_text_not_str` — SHELL category → `isinstance(result, Text)`
- `test_segment_separator_uses_grammar_glyph` — output's plain text contains the rendered separator glyph character (return value of `_glyph(GLYPH_META_SEP)`) between the first and second segments
- `test_elapsed_suffix_styled_dim` — elapsed_s=5.0 → output spans include the elapsed fragment with `dim` style
- `test_return_type_is_always_text` — iterate all ToolCategory members via parametrize; each `microcopy_line()` call returns `isinstance(result, Text)` (uses minimal StreamingState defaults)
- `test_unknown_branch_returns_text` — UNKNOWN category with `stalled=True` → `isinstance(result, Text)` and plain text contains "⚠ stalled?"
- `test_agent_reduced_motion_returns_text` — AGENT category `reduced_motion=True` → `isinstance(result, Text)` (regression guard; AGENT was already Text)

---

## Implementation order

Single-issue spec; no internal ordering. Recommend landing **after** SCT-1 (Worktree B) so the stall-suffix Text helper is already defined.

---

## Test file layout

```python
# tests/tui/test_streaming_microcopy_richtext.py

class TestMCC1RichTextReturn: ...   # 6 tests
# Total: 6 tests
```

Pure-Python tests against `microcopy_line()` directly. Build minimal `ToolSpec` / `StreamingState` fixtures. No app mount.
