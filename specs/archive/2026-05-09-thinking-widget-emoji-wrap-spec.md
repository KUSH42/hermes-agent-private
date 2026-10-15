# Reasoning Flow — Emoji-Prefixed Line Wrap Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F4 (screenshot audit 2026-05-09)
**Test file:** `tests/tui/test_response_flow_emoji_wrap.py`
**Estimated tests:** 7
**Related doc:** `docs/spec_thinking_chroma_gradient.md`

---

## Summary

Screenshot S1 (2026-05-09 21:50:20) shows a reasoning/thinking block rendering an emoji-prefixed line with broken wrap geometry:

```
🤓 aight bet let me peek at
   the current state of our collective dumpster fire
```

The LLM reasoning text is rendered by `ReasoningFlowEngine` (a subclass of `ResponseFlowEngine` in `hermes_cli/tui/response_flow.py`), not by `ThinkingWidget`. `ThinkingWidget` (`hermes_cli/tui/widgets/thinking.py`) is an animation spinner that renders only short status strings like `"Connecting…"` / `"Thinking…"` — it has no prose wrap path.

Wrap point lands after too few words and the continuation offset does not align with the visible prefix. Root cause: the pre-wrap helpers `_apply_cont_indent` (line 406) and `_apply_cont_indent_ansi` (line 440) in `response_flow.py` measure word widths with `len()` / `len(_strip_ansi())`, which yields Python character count (1 per codepoint) rather than display cell count (2 per wide-cell emoji). A leading `🤓` consumes 2 cells but is counted as 1, causing the available-width budget to be off by one cell on every emoji-prefixed line.

Note: both helpers are currently gated by `_detect_list_cont_indent`, which only matches `[-*+]` and `\d+[.)]` bullet markers — **not** emoji bullets (`•` is in `_LIST_PREFIX_RE` but not in `_detect_list_cont_indent`). The spec therefore covers two sub-tasks: (1) fix the `cell_len` measurement bug in both helpers, and (2) extend `_detect_list_cont_indent` to recognise wide-cell emoji as informal list-like prefixes so the corrected helpers are actually invoked.

---

## TWEMO-1 — Correct cell-width measurement in pre-wrap helpers

### Problem

`_apply_cont_indent` (`response_flow.py:406`) and `_apply_cont_indent_ansi` (`response_flow.py:440`) compute word widths with plain `len()` / `len(_strip_ansi())`:

```python
# _apply_cont_indent (line 422-428) — plain version
wlen = len(word)          # BUG: counts codepoints, not cells

# _apply_cont_indent_ansi (line 449, 460, 466) — ANSI-aware version
visual_line_len = len(_strip_ansi(line))   # BUG
wlen = len(_strip_ansi(word))              # BUG
cur_vis = len(indent) + wlen               # BUG (indent is spaces here, but mirrors the pattern)
```

For `"🤓 aight bet let me peek at…"` at a 60-column pane, each emoji is counted as 1 cell when it occupies 2, so the first wrap threshold is reached one word too late and the continuation indent is computed one space narrower than the visual prefix requires.

### Fix

Replace `len()` with `rich.cells.cell_len()` at every word-width measurement site in both helpers. `cell_len` is **not** currently imported in `response_flow.py`; add the import as part of this fix.

```python
# Step 0: add to response_flow.py module imports (after existing `from rich.text import Text`)
from rich.cells import cell_len

# _apply_cont_indent — updated lines 410, 422, 428
visual_line_len = cell_len(_strip_ansi(line))   # was len(_strip_ansi(line))
...
    wlen = cell_len(word)                        # was len(word)
    ...
        cur_vis = cell_len(indent) + wlen        # was len(indent) + wlen

# _apply_cont_indent_ansi — updated lines 449, 460, 466
visual_line_len = cell_len(_strip_ansi(line))   # was len(_strip_ansi(line))
...
    wlen = cell_len(_strip_ansi(word))           # was len(_strip_ansi(word))
    ...
        cur_vis = cell_len(indent) + wlen        # was len(indent) + wlen
```

### Behavior table

| Input | Pane width | Old result | New result |
|---|---|---|---|
| `"🤓 " + "x" * 58` | 60 | `len()` = 60 ≤ 60 → pre-wrap skipped; RichLog wraps with no indent (next line at col 0) | `cell_len()` = 61 > 60 → pre-wrap fires; wraps at word boundary; continuation indented by 3 spaces |
| `"- 🤓 short"` (list item) | 60 | unchanged (no wrap needed) | unchanged |
| `"- 🤓 " + "x" * 56` (list item, `_MD_UL_RE` match) | 60 | pre-wrap skipped (`len()` = 60 ≤ width, returns line unchanged); terminal/RichLog wraps at wrong cell boundary | `cell_len()` = 61 > 60, so pre-wrap fires; wraps at last word fitting in 58 cells (width − 2-space indent); continuation indent stays 2 spaces (from `_MD_UL_RE` — TWEMO-2 does not change `_MD_UL_RE` behavior) |
| `"- normal word"` | 60 | unchanged | unchanged (no wide-cell chars) |

---

## TWEMO-2 — Extend `_detect_list_cont_indent` to handle emoji-prefixed lines

### Problem

`_detect_list_cont_indent` only recognises `[-*+•]` and `\d+[.)]` list markers (lines 387–388, 395–403). A line that begins with a wide-cell emoji followed by a space (e.g. `"🤓 some content"`) is not detected as a list-like item, so `_apply_cont_indent_ansi` is never invoked for it. Rich's `RichLog.write()` then handles the word-wrap without any continuation indent, producing a ragged second line that starts at column 0 instead of column `cell_len(emoji) + 1`.

### Fix

Extend `_detect_list_cont_indent` with a third branch that matches a single grapheme cluster whose `cell_len` is ≥ 2 (wide-cell emoji) followed by a space:

```python
# No new import needed — cell_len added in TWEMO-1.
# After existing _MD_UL_RE and _MD_OL_RE checks:
_MD_EMOJI_BULLET_RE = re.compile(r"^(\S{1,4})\s+(\S.*)$")

def _detect_list_cont_indent(line: str) -> str:
    m = _MD_UL_RE.match(line)
    if m:
        return " " * (len(m.group(1)) + 2)
    m = _MD_OL_RE.match(line)
    if m:
        return " " * (len(m.group(1)) + len(m.group(2)) + 2)
    # Wide-cell emoji bullet: cell_len > len() discriminates emoji from ASCII.
    # ASCII chars have cell_len == len(); emoji have cell_len > len().
    # This prevents short ASCII words like "hi" from false-positive matching.
    m = _MD_EMOJI_BULLET_RE.match(line)
    if m:
        prefix = m.group(1)
        prefix_cells = cell_len(prefix)
        if 2 <= prefix_cells <= 4 and prefix_cells > len(prefix):  # wide-cell emoji only
            return " " * (prefix_cells + 1)
    return ""
```

Continuation indent = `cell_len(emoji) + 1` so wrapped text aligns under the first content word, not under the emoji.

### Behavior table

| Input | `_detect_list_cont_indent` returns | Continuation indent |
|---|---|---|
| `"🤓 aight bet…"` | `"   "` (3 spaces) | 3 |
| `"🤖 foo bar"` | `"   "` (3 spaces) | 3 |
| `"aight bet"` | `""` | none |
| `"- item"` | `"  "` (2 spaces) | 2 (unchanged) |
| `"hello world"` | `""` | none |

---

## Implementation order

1. TWEMO-1 — `cell_len` fix in `_apply_cont_indent` and `_apply_cont_indent_ansi` (pure measurement correction, no behaviour change for non-wide-char inputs).
2. TWEMO-2 — extend `_detect_list_cont_indent` to recognise emoji bullets, so TWEMO-1 is actually invoked for emoji-prefixed lines.

---

## Files changed

- `hermes_cli/tui/response_flow.py` — add `from rich.cells import cell_len` import; fix `_apply_cont_indent` (lines 406–437); fix `_apply_cont_indent_ansi` (lines 440–475); extend `_detect_list_cont_indent` (lines 395–403)

---

## Test file layout

```python
# tests/tui/test_response_flow_emoji_wrap.py

class TestCellLenPrewrap:               # 4 tests (TWEMO-1)
class TestEmojiListDetection:           # 2 tests (TWEMO-2)
class TestAuditFixture:                 # 1 test  (golden-file: screenshot case)
```

### Tests (7)

**TWEMO-1 (4 tests):**
- `test_wide_emoji_word_counted_as_two_cells` — `_apply_cont_indent_ansi("🤓 " + "x"*58, "   ", 60)`: old `len()` = 60 ≤ 60 → returns unchanged; new `cell_len()` = 61 > 60 → wraps at word boundary with 3-space indent. Parametrise with multiple wide-cell emoji: 🤓, 🥲, 🌎, 🐍.
- `test_ansi_emoji_word_width_correct` — line with ANSI escape + wide emoji; after `_strip_ansi`, `cell_len` gives correct width.
- `test_plain_wrap_unchanged_for_ascii` — ASCII-only line: result identical before and after fix.
- `test_list_item_emoji_bullet_indent_cell_aligned` — `"- 🤓 " + "x"*56` at width 60; old code returns line unchanged (`len()` = 60 ≤ 60); new code with `cell_len()` = 61 > 60 wraps the line at a word boundary within 58-cell rest-width. Continuation indent remains `"  "` (2 spaces from `_MD_UL_RE`).

**TWEMO-2 (2 tests):**
- `test_detect_emoji_bullet_returns_indent` — `_detect_list_cont_indent("🤓 content")` returns `"   "` (3 spaces).
- `test_detect_non_emoji_short_prefix_no_indent` — `_detect_list_cont_indent("hi content")` returns `""` (not misidentified as emoji bullet).

**Golden file (1 test):**
- `test_audit_2026_05_09_screenshot_fixture` — feed the screenshot's exact line through `_apply_cont_indent_ansi` with detected indent; assert line-by-line output matches `tests/tui/fixtures/response_flow_emoji_wrap/audit_2026_05_09.txt`.
