# TableRenderer · LogRenderer — Polish

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** R-T1, R-T2, R-T3, R-L1, R-L2, R-L3
**Test file:** `tests/tui/test_render_table_log.py`
**Estimated tests:** 20
**Depends on:** `render-visual-grammar-spec` (uses `SkinColors`, `GLYPH_GUTTER`).
**Companion spec:** `2026-04-24-render-code-json-table-log-spec.md` (CodeRenderer + JsonRenderer).

---

## Summary

Two renderers. The concerns are symmetrical: shape validation, skin-aware output, trust the
classifier.

- `TableRenderer`: refuse to render when the table shape is inconsistent; no synthesised headers;
  proportional numeric-alignment detection.
- `LogRenderer`: kill the `_LEVEL_STYLES` dead code and wire level colours to skin vars at
  call time; keep or hide timestamps instead of silent truncation; gutter continuation lines.

---

## R-T1 — TableRenderer: shape sanity check

### Problem

`_detect_delimiter` picks `|` whenever `pipe_count >= tab_count`. Log output with ternaries/regex
qualifies and gets malformed-table rendered.

### Fix

Add a module helper `_looks_like_table(lines, delim) -> bool`. When it returns `False`, `build()`
falls back to `FallbackRenderer(self.payload, self.cls_result).build()`.

```python
def _looks_like_table(lines: list[str], delim: str) -> bool:
    if not lines:
        return False
    col_counts = [len(_split_row(l, delim)) for l in lines]
    from collections import Counter
    most_common = Counter(col_counts).most_common(1)
    if not most_common:
        return False
    mode_count, mode_freq = most_common[0]
    ratio = mode_freq / len(lines)
    return ratio >= 0.7 and mode_count >= 2
```

The empty-lines guard (`if not lines: return False`) prevents `IndexError` on
`Counter.most_common(1)[0]` when the payload is empty.

### Tests (4)

- `test_clean_pipe_table_accepted` — 5 rows all with 3 columns → `_looks_like_table == True`.
- `test_noisy_logs_rejected` — mixture of 1/3/2/1/4 column counts → `_looks_like_table == False`.
- `test_single_column_rejected` — all rows 1 column → `False` (not a table).
- `test_renderer_falls_back_on_reject` — `build()` with noisy data returns a value that is NOT
  a `rich.table.Table` instance.

---

## R-T2 — TableRenderer: no fake headers

### Problem

`table.py:109` — `f"Col{j+1}"` synthesised when no header detected.

### Fix

When `has_header` is False, build the `Table` with `show_header=False`. Drop the `f"Col{j+1}"`
path entirely:

```python
table = Table(box=box.HORIZONTALS, show_header=has_header, padding=(0, 1))
for j in range(ncols):
    justify = "right" if j in numeric_cols else "left"
    if has_header:
        header = header_cols[j] if j < len(header_cols) else ""
        table.add_column(header, justify=justify)
    else:
        table.add_column(justify=justify)
```

### Tests (3)

Test inputs must use data that cannot contain the strings `"Col1"` or `"Col2"` in values.
Use purely numeric/named data (e.g. `"Alice | 30 | NYC\nBob | 25 | LA"`).

- `test_no_header_no_col_labels` — data-only input (e.g. `"Alice | 30 | NYC\nBob | 25 | LA"`) →
  rendered table has `show_header=False` (assert `table.show_header == False`).
- `test_no_col1_col2_in_output` — same input; rendered plain text contains neither `"Col1"` nor
  `"Col2"`.
- `test_header_detected_shown` — explicit `| name | age |` header → header row present with
  `"name"`, `"age"`.

---

## R-T3 — TableRenderer: proportional numeric detection

### Problem

A column with one `"N/A"` outlier becomes left-aligned (whole-column boolean check).

### Fix

Per-column, count numeric cells vs non-numeric non-empty cells using the existing `_is_numeric`
helper (defined at `table.py:15`). Column is numeric-aligned when
`numeric / (numeric + non_numeric) >= 0.8` (excluding empties). Guard against all-empty columns
(division by zero). Non-numeric cells in numeric columns are rendered with
`Style(color=colors.muted)`.

Extract a helper that returns the ratio and flag together:

```python
def _column_numeric_stats(rows: list[list[str]], j: int) -> tuple[int, int, bool]:
    """Return (numeric_count, non_numeric_count, is_numeric_col)."""
    num = nonnum = 0
    for r in rows:
        if j >= len(r):
            continue
        cell = r[j].strip()
        if not cell:
            continue
        if _is_numeric(cell):
            num += 1
        else:
            nonnum += 1
    total = num + nonnum
    is_numeric_col = (num / total >= 0.8) if total > 0 else False
    return num, nonnum, is_numeric_col
```

The numeric-column set is built using `_column_numeric_stats`. The row-building loop must apply
per-cell styling to non-numeric cells in numeric columns:

```python
from rich.text import Text
from rich.style import Style

for row in data_rows:
    padded = (row + [""] * ncols)[:ncols]
    styled = []
    for j, cell in enumerate(padded):
        if j in numeric_cols and cell.strip() and not _is_numeric(cell):
            styled.append(Text(cell, style=Style(color=self.colors.muted)))
        else:
            styled.append(cell)
    table.add_row(*styled)
```

### Tests (3)

- `test_mostly_numeric_column_right_aligned` — 9 numeric + 1 `"N/A"` → column `justify="right"`.
- `test_mixed_column_left_aligned` — 5 numeric + 5 non-numeric → column `justify="left"`.
- `test_na_outlier_rendered_dim` — `"N/A"` cell in a mostly-numeric column rendered with
  `Style(color=colors.muted)`.

---

## R-L1 — LogRenderer: wire level colours to skin

### Problem

`log.py:16` `_LEVEL_STYLES` stores `"$primary"` strings never consumed. `_LEVEL_COLORS` with Rich
color names always wins. Log levels do not adopt the skin.

`SkinColors` fields used: `info`, `warning`, `error`, `muted` (all confirmed on the frozen
dataclass in `body_renderers/_grammar.py`).

### Fix

1. Delete `_LEVEL_STYLES` and `_LEVEL_COLORS` entirely (both become dead code after this fix).
2. Change `build()` to read `self.colors` and build a per-call style map:
   ```python
   c = self.colors
   style_map = {
       "INFO":    Style(color=c.info),
       "WARN":    Style(color=c.warning),
       "WARNING": Style(color=c.warning),
       "ERROR":   Style(color=c.error),
       "FATAL":   Style(color=c.error, bold=True),
       "DEBUG":   Style(color=c.muted),
       "TRACE":   Style(color=c.muted),
   }
   ```
3. Replace `_LEVEL_COLORS.get(level_token, "")` at `log.py:78` with
   `style_map.get(level_token, Style())`.

### Tests (4)

- `test_error_uses_skin_error_color` — app returns `{"error": "#ff3333"}`; ERROR token rendered
  with `Style(color="#ff3333")`.
- `test_warn_uses_skin_warning_color` — same for WARN with `{"warning": "#ffaa00"}`.
- `test_level_styles_dead_code_removed` — `inspect.getsource(log_module)` does NOT contain the
  string `"$primary"`.
- `test_fatal_is_bold` — FATAL token's `Style` has `bold=True`.

---

## R-L2 — LogRenderer: keep or hide timestamps, never truncate

### Problem

`log.py:68` — `line_t.append(ts[:19], style="dim")` truncates `2026-04-24 12:34:56.789Z` to
`2026-04-24 12:34:56`. Sub-second + timezone info vanishes.

### Fix

Change `_TS_RE` to capture the full timestamp with optional fractional seconds and optional TZ:

```python
_TS_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
)
```

Add a `tui.log.timestamps` config key: `"full"` | `"relative"` | `"none"` (default `"full"`).
The class attr `_timestamps_visible: bool` becomes `_timestamp_mode: str = "full"`.

**Mode behaviours:**

- `"full"` — emit the full captured timestamp group, dim. No truncation.
- `"relative"` — emit offset `f"+{elapsed:.3f}s"` (e.g. `+1.000s`) from the **first parseable
  timestamp found in any line** (not necessarily the first line). Lines preceding the first
  parseable timestamp emit no offset. If no line has a parseable timestamp, omit offsets entirely.
- `"none"` — omit timestamps.

### Tests (3)

- `test_full_timestamp_preserved` — input line with `"2026-04-24 12:34:56.789Z"` → emitted Text
  plain contains the full string `"2026-04-24 12:34:56.789Z"` (sub-second + TZ intact).
- `test_relative_mode_emits_offsets` — mode `"relative"`, two lines 1.0 s apart; second line
  contains `"+1.000s"` (format `f"+{elapsed:.3f}s"`).
- `test_none_mode_strips_timestamps` — mode `"none"` → emitted text does not contain any
  ISO-8601 prefix (`\d{4}-\d{2}-\d{2}`).

---

## R-L3 — LogRenderer: continuation-line gutter

### Problem

Multi-line log entries (stack traces, JSON payloads) render each continuation line with no
timestamp/level, visually floating.

### Fix

Detect indent-continuation. A line is a continuation when:
- It starts with whitespace (tab or ≥2 spaces), AND
- The immediately preceding rendered line carried a level token or timestamp match.

Render continuation lines with a 2-col leading gutter. Use `glyph(GLYPH_GUTTER)` from the
grammar module — it already returns the ASCII `"|"` fallback when `accessibility_mode()` is on:

```python
from hermes_cli.tui.body_renderers._grammar import GLYPH_GUTTER, glyph
from rich.text import Text
from rich.style import Style

gutter = Text(glyph(GLYPH_GUTTER) + " ", style=Style(color=self.colors.muted))
line_t.append_text(gutter)
line_t.append(raw_line.lstrip("\t ").rstrip("\n"))
```

### Tests (3)

- `test_continuation_gets_gutter` — two-line input, second line tab-indented → second line's
  Text starts with a span whose string equals `glyph(GLYPH_GUTTER) + " "` (i.e. `"│ "` or `"| "`
  in accessibility mode).
- `test_non_continuation_no_gutter` — two log lines both with timestamps → neither has a gutter
  prefix.
- `test_gutter_uses_muted_color` — gutter span's `Style.color` equals `colors.muted`.

---

## Implementation order

1. **R-T1** (shape sanity check) — must land before R-T2/R-T3 (shape is the gate).
2. **R-L1** (skin wiring) — kills `_LEVEL_STYLES` dead code.
3. **R-T2 / R-T3** — fake-header removal + numeric alignment.
4. **R-L2 / R-L3** — timestamp modes + continuation gutter.

---

## Test file layout

```python
# tests/tui/test_render_table_log.py

class TestTableShapeSanity: ...         # 4  (R-T1)
class TestTableNoFakeHeaders: ...       # 3  (R-T2)
class TestTableNumericDetection: ...    # 3  (R-T3)
class TestLogLevelSkin: ...             # 4  (R-L1)
class TestLogTimestamps: ...            # 3  (R-L2)
class TestLogContinuationGutter: ...    # 3  (R-L3)
# Total: 20 tests

All pure-unit over renderer class methods. No `run_test` required.
```
