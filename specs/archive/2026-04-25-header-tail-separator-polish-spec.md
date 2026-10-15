# Tool Header — Tail Separator Polish Spec

**Status:** DRAFT
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue #4 (tool-call-system UX audit, 2026-04-25)
**Test file:** `tests/tui/test_header_tail_separators.py`
**Estimated tests:** 12

---

## Summary

The tool header right-tail uses `·` as the segment separator (`✓ 11.8kb · 1.3s`). When a segment between two separators drops under width pressure (drop-order pre-existing from header_signal_hardening spec), the separators do not collapse — producing strings like `✓ 11.8kb · · 1.3s` that read as a half-rendered loading state. Additionally, the chevron placeholder (`·` in dim) for non-collapsible tools shares the same glyph as the separator, making it impossible to tell whether the dot is "no chevron available" or "missing segment." This spec collapses adjacent separators after the drop-order pass and gives the chevron-placeholder slot its own glyph.

---

## TAIL-1 — Collapse adjacent `·` separators after segment drops

### Problem

`tool_blocks/_header.py:_compose_tail_segments` (around lines 195–400) builds a list of `(name, text, can_drop)` segments, runs the drop-order pass against width, then joins survivors with `f"  {SEP}  ".join(...)` where `SEP = "·"`. The join uses survivors only, so in principle separators don't appear next to each other. But the **chevron placeholder** is a non-droppable segment whose text is itself `"·"`, and the duration tooltip slot can render an empty-but-non-droppable segment, producing `text + "  ·  " + "·" + "  ·  " + text` → `text · · text` after rendering.

Visible in screenshots 05-28-31, 05-28-41 — every right-tail shows `· ·`.

### Fix

After the drop-order pass and before join, run a normalization step:

```python
def _normalize_segments(segments: list[Segment]) -> list[Segment]:
    """Drop empty/whitespace-only segments; collapse runs of pure-separator
    segments to a single instance."""
    out: list[Segment] = []
    for seg in segments:
        if not seg.text.strip():
            continue                    # drop empty
        if seg.text == SEP and out and out[-1].text == SEP:
            continue                    # collapse adjacent
        out.append(seg)
    return out
```

Apply before `SEP.join` so the joined output never contains `· ·`.

### Behavior table

| Input segments (after drop) | Joined output (before fix) | Joined output (after fix) |
|------------------------------|----------------------------|----------------------------|
| `[exit, size, dur]` | `✓  ·  11.8kb  ·  1.3s` | `✓  ·  11.8kb  ·  1.3s` |
| `[exit, size, "", dur]` | `✓  ·  11.8kb  ·    ·  1.3s` | `✓  ·  11.8kb  ·  1.3s` |
| `[exit, "·", size]` (chev placeholder) | `✓  ·  ·  ·  11.8kb` | `✓  ·  11.8kb` |
| `[exit, "·", "", "·"]` | `✓  ·  ·  ·  ·` | `✓  ·` |

### Tests (5)

- `test_no_double_separator_after_segment_drop`
- `test_chevron_placeholder_collapses_into_separator`
- `test_empty_segment_dropped`
- `test_all_separators_collapse_to_one`
- `test_normal_segments_unchanged`

---

## TAIL-2 — Distinct glyph for chevron placeholder

### Problem

When a tool is non-collapsible (≤3 lines), the chevron slot renders `"·"` in dim color (`_header.py` ~line 280, `B-1` from header_signal_hardening). This is the same glyph as the segment separator. After TAIL-1 collapses runs, a non-collapsible tool's tail looks identical to a collapsible-but-collapsed tool's tail. The user can't tell "this tool can be expanded" from "this tool is too short to expand."

### Fix

- Replace the placeholder glyph with **U+2007 FIGURE SPACE** (` `, fixed-width) wrapped in a 1-cell zone with the same dim color. This reserves the column without competing with separator semantics.
- Alternatively: use `·` in `dim_emphasis` color (different shade than separator dim) — but a non-rendering placeholder is cleaner because it removes the visual element entirely while preserving alignment.
- Update `_DROP_ORDER` so the chevron placeholder slot is **not** treated as a droppable visual segment by TAIL-1's collapse logic (it never carries content; alignment-only).

### Behavior table

| Tool state | Chevron slot |
|------------|--------------|
| Collapsed (collapsible) | `▶` accent color |
| Expanded (collapsible) | `▼` accent color |
| Non-collapsible (≤3 lines) | figure-space (invisible, 1 cell reserved) |
| Streaming (no chevron yet) | figure-space |

### Tests (4)

- `test_non_collapsible_chevron_invisible`
- `test_non_collapsible_preserves_column_alignment`
- `test_collapsible_chevron_visible_with_tone`
- `test_streaming_chevron_invisible`

---

## TAIL-3 — Drop-order docstring + invariant assertion

### Problem

The drop order is defined as a tuple in `_header.py` but its semantics ("flash drops first under width pressure, exit-code never drops") are only documented across spec files. A future change to the order could silently break the audit-1 / header_signal_hardening invariants.

### Fix

- Add a module-level docstring block listing each segment in priority order with a one-line rationale.
- Add a `_assert_drop_order_invariants()` function called once at module import in dev mode that verifies: (1) `exit_code` and `chevron` are at the end (lowest drop priority), (2) `flash` is at index 0, (3) every segment listed in audit-1 is present.

### Tests (3)

- `test_drop_order_invariants_pass`
- `test_drop_order_assertion_catches_swap` — simulate a bad order, expect AssertionError
- `test_drop_order_documented_in_module_docstring` — sanity grep

---

## Implementation order

1. **TAIL-2** first — removes the source of the collision (placeholder using `·`).
2. **TAIL-1** — collapse logic; safe regardless of TAIL-2 but cleaner after.
3. **TAIL-3** — documentation + guard rail; do last.

---

## Test file layout

```python
# tests/tui/test_header_tail_separators.py

class TestTail1SeparatorCollapse: ...      # 5 tests
class TestTail2ChevronPlaceholder: ...     # 4 tests
class TestTail3DropOrderInvariants: ...    # 3 tests
# Total: 12 tests
```

Tests construct `ToolHeader` instances directly with synthetic segment lists and assert on the rendered Rich text. No mounted DOM needed.
