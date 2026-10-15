# TUI Audit — Screenshot 2026-05-19 (execute_code + prose rendering)

**Date:** 2026-05-19  
**Auditor:** claude-sonnet-4-6  
**Branch:** feat/textual-migration  
**Screenshot:** `/home/xush/Screenshot from 2026-05-19 20-19-20.png`

---

## Screenshot inventory

| # | Widget | State |
|---|---|---|
| 1 | `snap` / `browser_snapshot` | DONE, collapsed |
| 2 | Prose block | "Even with full=true…" |
| 3 | `python` execute_code block | ERR, expanded, showing traceback |
| 4 | Prose block | "Right, execute_code doesn't have…" |
| 5 | `browser_console` tool block | DONE, expanded, showing expression arg |
| 6 | Large prose block | Agent news dump response |
| 7 | Status bar | Matrix skin, deepseek-v4-pro, ◐ thinking |

---

## Issues

### HIGH

---

#### H-SKL-EC-1: Skeleton glyph `· · ·` persists after execute_code error output

**File:** `hermes_cli/tui/execute_code_block.py:455`  
**Symptom:** The bottom of the ERR execute_code block shows `◆ · · · ·` after the full traceback has rendered. The skeleton placeholder (`GLYPH_SKELETON = "· · ·"`, `constants.py:49`) was never dismissed.

**Root cause:** `ExecuteCodeBlock.complete()` is a full override of `StreamingToolBlock.complete()`. The base implementation calls `self._dismiss_skeleton()` at line `_streaming.py:570`. The override at `execute_code_block.py:455` calls `_stop_all_managed()` and `_flush_pending()` but **never calls `_dismiss_skeleton()`**.

**Path diff:**

| Step | `StreamingToolBlock.complete()` | `ExecuteCodeBlock.complete()` |
|---|---|---|
| Stop timers | `_stop_all_managed()` ✓ | `_stop_all_managed()` ✓ |
| Drop skeleton | `_dismiss_skeleton()` ✓ | ✗ **MISSING** |
| Flush | `_flush_pending()` ✓ | `_flush_pending()` ✓ |
| Flash | `flash_error()` ✓ | `flash_error()` ✓ |

**Fix:** Add `self._dismiss_skeleton()` to `ExecuteCodeBlock.complete()` immediately after `self._stop_all_managed()`, matching the ordering in the base class.

```python
# execute_code_block.py ~line 466
self._stop_all_managed()
self._dismiss_skeleton()   # ← add this line
self._header._pulse_stop()
```

**Test:** `test_regression_h_skl_ec_1_skeleton_dismissed_on_error` — assert that after `complete(duration="1.0s", is_error=True)`, no child widget with `GLYPH_SKELETON` text is mounted in the block.

---

#### H-EMO-1: `:globe:` shortcode renders as literal text

**File:** `hermes_cli/tui/emoji_registry.py:38`, `hermes_cli/tui/response_flow.py:194`  
**Symptom:** Prose output shows `:globe:` as literal text instead of 🌍.

**Root cause:** `_substitute_unicode_shortcodes()` documents "Unknown shortcodes pass through as literals" (`response_flow.py:194`). The emoji_registry only registers `earth_americas` (🌎) for earth glyphs — it does not register `globe`, `earth`, `earth_africa`, or `earth_asia`. The shortcode `:globe:` has no entry → passes through unchanged.

**Registry gap (emoji_registry.py):**
- Registered: `earth_americas` → 🌎
- Missing: `globe` → 🌍, `earth` → 🌍, `earth_africa` → 🌍, `earth_asia` → 🌏

The shortcode `:globe:` is a common Claude output token (used for "world/international" bullet markers). The absence makes prose output visually broken.

**Fix:** Add common earth/globe aliases to `emoji_registry.py`:

```python
"globe":          "\U0001F30D",   # 🌍
"earth":          "\U0001F30D",   # 🌍
"earth_africa":   "\U0001F30D",   # 🌍
"earth_asia":     "\U0001F30F",   # 🌏
"globe_with_meridians": "\U0001F310",  # 🌐
```

**Test:** `test_regression_h_emo_1_globe_shortcode_renders` — assert `_substitute_unicode_shortcodes(":globe: World news")` returns `"🌍 World news"`.

---

### MEDIUM

---

#### M-ERR-HDR-1: execute_code ERR header double-labels error state

**File:** `hermes_cli/tui/tool_blocks/_header.py:576-579`  
**Symptom:** Header reads `🔴 python  error · ERR` — the word "error" from `_error_category_text()` sits immediately before the `ERR` phase badge. When error_category maps to `"error"` or `"runtime"`, both slots say the same thing.

**Root cause:** `_error_category_text()` at `_header.py:662` returns the `.value` of the `ErrorCategory` enum. The `UNKNOWN` and `RUNTIME` categories map to generic string values. The ERR badge at line 579 already signals error phase. Having both a redundant category text AND the badge wastes header space and looks like a bug.

**Cases:**

| error_category | `_error_category_text()` | ERR badge | Net info |
|---|---|---|---|
| `RUNTIME` | `"error"` | `ERR` | Redundant |
| `UNKNOWN` | `"unknown"` | `ERR` | Marginally useful |
| `TIMEOUT` | `"timeout"` | `ERR` | Useful — keep |
| `PERMISSION` | `"permission"` | `ERR` | Useful — keep |
| `IMPORT` | `"import"` | `ERR` | Useful — keep |

**Fix:** Suppress `_error_category_text()` when it would return `"error"` or `"runtime"` — these add no information beyond the ERR badge. Elide the category slot for those values. Retain display for specific categories (timeout, permission, import, syntax, etc.).

**Test:** `test_regression_m_err_hdr_1_generic_category_elided` — for RUNTIME error_category, assert header text does not contain `"error · ERR"` (two "error" tokens). For TIMEOUT, assert `"timeout"` appears before `ERR`.

---

#### M-SEP-1: OutputSeparator `─── output` is a fixed-width stub

**File:** `hermes_cli/tui/execute_code_block.py:67`  
**Symptom:** The `─── output` separator inside execute_code blocks is a hardcoded static string 3 box-drawing chars wide. On terminals wider than ~30 cols it appears as a short leftward stub rather than a full-width divider.

**Root cause:**
```python
# execute_code_block.py:67
yield Static("  ─── output", classes="output-sep-label")
```
Static string → never adapts to block width.

**Fix:** Replace with a `Widget.render()` override that reads `self.size.width` and renders a rule up to that width, similar to `_make_rule()` in `response_flow.py`. Or use a Textual `Rule` widget with a label.

**Test:** `test_regression_m_sep_1_output_separator_fills_width` — after setting block width to 80, assert the rendered separator text is ≥ 40 chars wide (or uses a full-width Rule widget).

---

#### M-ARG-TRUNC-1: browser_console body shows expression without continuation marker

**File:** `hermes_cli/tui/tool_panel/_completion.py:22-24`  
**Symptom:** The `browser_console` block shows the expression argument body multi-line and cut off at block height with no visual indicator that there's more code. The user sees `const headlines = [];` as the last visible line with no `…` or "N more lines" hint.

**Root cause:** `_fmt_arg_preview()` applies 120-char truncation for the single-line header preview, but the multi-line body rendering of the expression (in the block body, not the header) doesn't have equivalent truncation signaling. The block height truncates the content visually but the content has no explicit `…` continuation marker at the cut-off point.

**Fix:** When the expression body is rendered in the block body widget, append a dim `↓ N more lines` hint if the content exceeds the visible height — similar to how the tail badge shows line count.

**Test:** `test_regression_m_arg_trunc_1_body_continuation_hint` — when expression content exceeds block height, assert a continuation hint is visible.

---

### LOW

---

#### L-EMO-REG-1: emoji_registry has sparse earth/globe coverage

**File:** `hermes_cli/tui/emoji_registry.py`  
**Symptom:** Only `earth_americas` registered for earth-class glyphs. Claude commonly outputs `:globe:`, `:earth:`, `:earth_africa:`, `:earth_asia:`, `:globe_with_meridians:` — all render as literal text.

This is the coverage gap that causes H-EMO-1. The fix for H-EMO-1 covers this; flagged separately to track the broader registry gap pattern.

---

#### L-SCROLL-1: `↓ 1 new` scroll badge — position ambiguity

**File:** `hermes_cli/tui/widgets/output_panel.py:761-773`  
**Symptom:** The `↓ 1 new` badge renders bottom-left above the status bar. This position is non-standard — scroll indicators typically appear bottom-right or anchored to the scroll edge. Bottom-left proximity to the skin/mode indicator creates visual ambiguity (is it a status indicator or a notification?).

This is cosmetic and low-risk. Fix: anchor to bottom-right, or add a brief animation on appearance to signal "this is a scroll notification, not status."

---

#### L-PROSE-RAIL-1: Prose accent rail color equals DONE tool state accent

**Symptom:** Both inter-tool prose blocks and completed (DONE) tool blocks show the same green left accent rail. A user scanning the output cannot quickly distinguish "model prose" from "tool block finished OK."

**Fix:** Use a distinct (e.g., neutral/muted) accent color for prose rails, or use no rail at all for prose (since prose doesn't have a "state"). The DONE tool block rail should remain green as its state signal.

---

## Summary table

| ID | Severity | Description | File |
|---|---|---|---|
| H-SKL-EC-1 | HIGH | Skeleton not dismissed in execute_code error path | `execute_code_block.py:466` |
| H-EMO-1 | HIGH | `:globe:` shortcode renders as literal text | `emoji_registry.py:38` |
| M-ERR-HDR-1 | MEDIUM | ERR header double-labels error state | `_header.py:576-579` |
| M-SEP-1 | MEDIUM | OutputSeparator fixed-width stub | `execute_code_block.py:67` |
| M-ARG-TRUNC-1 | MEDIUM | browser_console body lacks continuation marker | `_completion.py:22-24` |
| L-EMO-REG-1 | LOW | Sparse emoji registry coverage | `emoji_registry.py` |
| L-SCROLL-1 | LOW | Scroll badge position ambiguous | `output_panel.py:761` |
| L-PROSE-RAIL-1 | LOW | Prose rail color = DONE tool rail | TCSS |

**Counts:** 2H / 3M / 3L = 8 total

---

## Spec assignments

| Spec | Issues | Rationale |
|---|---|---|
| `spec_execute_code_ux_fixes.md` | H-SKL-EC-1, M-ERR-HDR-1, M-SEP-1 | All touch execute_code_block.py / _header.py — one worktree |
| `spec_emoji_shortcode_coverage.md` | H-EMO-1, L-EMO-REG-1 | Pure emoji_registry expansion + test |
| `spec_prose_output_polish.md` | M-ARG-TRUNC-1, L-SCROLL-1, L-PROSE-RAIL-1 | Visual polish, no state-machine risk |
