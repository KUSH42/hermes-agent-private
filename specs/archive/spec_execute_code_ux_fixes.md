# Spec: Execute Code UX Fixes

**Status:** IMPLEMENTED  
**Date:** 2026-05-19  
**Issues:** H-SKL-EC-1, M-ERR-HDR-1, M-SEP-1  
**Source audit:** `tui_audit_report_2026_05_19_screenshot.md`

---

## Scope

Three issues in the execute_code block rendering path. All changes confined to:
- `hermes_cli/tui/execute_code_block.py`
- `hermes_cli/tui/tool_blocks/_header.py`

No state-machine axis changes. No concept doc edits.

---

## H-SKL-EC-1 — Skeleton not dismissed in execute_code error path

### Problem

`ExecuteCodeBlock.complete()` (`execute_code_block.py:455`) is a full override of `StreamingToolBlock.complete()`. The base class calls `self._dismiss_skeleton()` at `_streaming.py:570` immediately after `_stop_all_managed()`. The override never calls `_dismiss_skeleton()`.

Result: the `GLYPH_SKELETON = "· · ·"` placeholder widget remains mounted inside the block body after the error traceback renders. Visible as `◆ · · · ·` at the bottom of the ERR block in the screenshot.

### Fix

In `execute_code_block.py`, add `self._dismiss_skeleton()` immediately after `self._stop_all_managed()`:

```python
# execute_code_block.py ~line 466
self._stop_all_managed()
self._dismiss_skeleton()   # SK-1: dismiss pre-content placeholder
self._header._pulse_stop()
```

This matches the ordering in `_streaming.py:568-570` where the comment explains why `_stop_all_managed` must precede `_dismiss_skeleton`.

### Test

**`tests/tui/test_execute_code_ux_fixes.py`**

```
test_regression_h_skl_ec_1_skeleton_dismissed_on_error
  - Build an ExecuteCodeBlock, mount, arm skeleton timer, call complete(is_error=True)
  - Assert _skeleton_widget is None after complete()
  - Assert no child Static with GLYPH_SKELETON text in the block's subtree

test_regression_h_skl_ec_1_skeleton_dismissed_on_success
  - Same but is_error=False — verify skeleton also dismissed on success path
```

---

## M-ERR-HDR-1 — ERR header double-labels error state

### Problem

`ToolHeader._error_category_text()` (`_header.py:662`) returns the `.value` of the `ErrorCategory` enum. For `RUNTIME` the value is `"error"`; for `UNKNOWN` it is `"unknown"`. These appear immediately before the `ERR` badge.

`python  error · ERR` — two error tokens in one header line.

The existing `_REMEDIATION_BY_CATEGORY` dict covers `TIMEOUT`, `PERMISSION`, `IMPORT`, `SYNTAX` with useful strings. `RUNTIME` and `UNKNOWN` are the problematic cases.

### Fix

In `_error_category_text()` (`_header.py:662`), return `""` (empty string) for categories whose display value adds no signal beyond the ERR badge. Add a `_GENERIC_ERROR_CATEGORIES` set:

```python
# _header.py (near _REMEDIATION_BY_CATEGORY, after the `from ... import ErrorCategory as _EC` line)
_GENERIC_ERROR_CATEGORIES: frozenset = frozenset({_EC.RUNTIME, _EC.UNKNOWN})
```

In `_error_category_text()`:

```python
def _error_category_text(self) -> str:
    """ER-2: return chip text for the error category; blank for generic categories."""
    _vs = getattr(self._panel, "_view_state", None) if self._panel is not None else None
    cat = getattr(_vs, "error_category", None) if _vs is not None else None
    if not isinstance(cat, _EC) or cat in _GENERIC_ERROR_CATEGORIES:
        return ""
    return cat.value
```

Note: `_header.py:89` already imports `ErrorCategory as _EC` at module scope. `_GENERIC_ERROR_CATEGORIES` and `_error_category_text` both use `_EC` (not `ErrorCategory`) so no additional import is needed.

The ERR badge still renders. The category text only shows for meaningful specific categories (TIMEOUT, PERMISSION, IMPORT, SYNTAX, ENOTDIR, EINVAL).

### Test

```
test_regression_m_err_hdr_1_runtime_category_elided
  - Build header with error_category=ErrorCategory.RUNTIME, phase=ERR
  - Assert rendered header text does NOT contain two error tokens ("error  error", "error · ERR")
  - Assert ERR badge is still present

test_regression_m_err_hdr_1_timeout_category_shown
  - error_category=ErrorCategory.TIMEOUT
  - Assert "timeout" appears in rendered header before ERR badge

test_regression_m_err_hdr_1_unknown_category_elided
  - error_category=ErrorCategory.UNKNOWN
  - Assert "unknown" not rendered; ERR badge present
```

---

## M-SEP-1 — OutputSeparator fixed-width stub

### Problem

`execute_code_block.py:67` renders:
```python
yield Static("  ─── output", classes="output-sep-label")
```

This is 3 box-drawing chars. On an 80-col terminal the separator is a 5-char stub in the far left. It does not signal "section boundary" clearly.

### Fix

Replace `OutputSeparator` with a `Widget.render()` that fills the available width. The label text `" output"` should appear on the left; the separator line extends to fill remaining width.

```python
class OutputSeparator(Widget):
    DEFAULT_CSS = "OutputSeparator { height: 1; display: none; }"

    def render(self) -> Text:
        w = max(self.size.width, 10)
        label = " output"
        line = "─" * (w - len(label))
        return Text(f"{line}{label}", style="dim")
```

This produces `──────────────────────── output` filling the block width exactly.

No API change — callers only call `.display = True/False`. Internal render only.

**Important:** Remove the existing `compose()` method entirely. If both `compose()` and `render()` exist on a `Widget`, Textual uses the composed children — `render()` is ignored. The rewrite replaces `compose()` with `render()`; do not keep both.

### Test

```
test_regression_m_sep_1_separator_fills_block_width
  - Mount OutputSeparator with size=(80, 1)
  - Assert rendered text width equals 80

test_regression_m_sep_1_separator_short_width
  - Mount with size=(10, 1)
  - Assert no crash and render returns a string of length ≤ 10
```

---

## Implementation order

1. H-SKL-EC-1 first — smallest change, highest severity, zero risk.
2. M-ERR-HDR-1 second — enum comparison, isolated to `_error_category_text()`.
3. M-SEP-1 last — replaces a composed widget, needs Textual mount test.

All three can be in a single commit if tests are green.

---

## Tests file

`tests/tui/test_execute_code_ux_fixes.py` — 7 tests total (2 + 3 + 2).

Run gate: `pytest tests/tui/test_execute_code_ux_fixes.py tests/tui/test_tool_blocks.py tests/tui/test_invariants.py`
