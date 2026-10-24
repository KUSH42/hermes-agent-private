# Gutter — Spec GUT-C: Diff gutter unification

**Status:** APPROVED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-GUT-2
**Test file:** `tests/tui/test_gutter_diff_unification.py`
**Estimated tests:** ~8

---

## Summary

`body_renderers/_grammar.diff_gutter()` is the canonical builder for `+ ` / `- ` / `  ` diff line gutters. It attaches `meta={"copyable": False}` so the gutter sign is skipped on selection/copy. The streaming diff path in `body_renderers/streaming.py` open-codes the same characters without the meta — a streaming diff that the user selects copies with `+` prefixes intact, breaking paste-into-patch workflows. This spec routes both paths through the canonical builder.

---

## H-GUT-2 — All diff gutter writes go through `diff_gutter()`

### Problem

`body_renderers/streaming.py:434,441,448,510,517` open-codes:

```python
t.append("+ ", style=Style(color=colors.success))
t.append(content, style=Style(bgcolor=colors.diff_add_bg))
```

`body_renderers/_grammar.py:308-315`:

```python
def diff_gutter(sign: str, *, colors: SkinColors) -> Text:
    color = {"+": colors.success, "-": colors.error, " ": colors.muted}[sign]
    t = Text()
    t.append(sign + " ", style=Style(color=color, meta={"copyable": False}))
    return t
```

The `meta={"copyable": False}` flag is the contract that the copy-handler `CopyableRichLog._filter_non_copyable` in `widgets/renderers.py` (line 353) consults. The streaming open-code skips it.

There are also two near-duplicate render functions in `streaming.py`: `render_diff_line_static` (classmethod, unstyled-context path, near line 380) and `render_diff_line` (instance method, skin-colored path, near line 452). The diff content lines in each are near-duplicate. One spec to consolidate.

### Fix

1. Replace every open-coded `t.append("+ ", style=...)` / `"- "` / `"  "` in `body_renderers/streaming.py` (lines 428-450, 505-527 — three sites per method, including the context-line `"  "` at line 524 in `render_diff_line`) with the `t = diff_gutter(...); t.append(content, ...)` pattern (see helper below).
2. Consolidate the two diff-line code sections into a single helper `_render_streaming_diff_line(plain: str, colors: SkinColors) -> Text` in `streaming.py` and call it from both `render_diff_line_static` (the classmethod, unstyled-context path) and `render_diff_line` (the instance method, skin-colored path).
3. Add an invariant gate `test_no_open_coded_diff_gutter` in `tests/tui/test_invariants.py` that AST-scans `body_renderers/*.py` for `t.append("+ "` / `t.append("- "` literals (excluding the `diff_gutter` function itself) and asserts zero hits.

```python
# replacement in streaming.py
def _render_streaming_diff_line(plain: str, colors: SkinColors) -> "Text":
    from rich.text import Text
    from rich.style import Style
    from hermes_cli.tui.body_renderers._grammar import diff_gutter

    if plain.startswith("+"):
        content = plain[1:]
        t = diff_gutter("+", colors=colors)
        t.append(content, style=Style(bgcolor=colors.diff_add_bg))
        t.style = Style(bgcolor=colors.diff_add_bg)
        return t
    if plain.startswith("-"):
        content = plain[1:]
        t = diff_gutter("-", colors=colors)
        t.append(content, style=Style(bgcolor=colors.diff_del_bg))
        t.style = Style(bgcolor=colors.diff_del_bg)
        return t
    content = plain[1:] if plain.startswith(" ") else plain
    t = diff_gutter(" ", colors=colors)
    t.append(content, style=Style(color=colors.muted))
    return t
```

### Behavior table

| Source line | Before (streaming) | After (streaming) | After (canonical) |
|---|---|---|---|
| `"+import os"` | `+ import os` (copyable) | `+ import os` (gutter non-copyable) | `+ import os` (gutter non-copyable) |
| `"-print(x)"` | `- print(x)` (copyable) | `- print(x)` (non-copyable) | identical |
| `" context"` | `   context` (copyable) | `   context` (non-copyable) | identical |
| `"@@ ..."` | dim passthrough | dim passthrough | (hunk header path unchanged) |

### Tests (8)

- `test_streaming_diff_add_gutter_non_copyable` — render `"+foo"` via streaming path, assert first Text span has `meta={"copyable": False}`.
- `test_streaming_diff_del_gutter_non_copyable` — same for `"-bar"`.
- `test_streaming_diff_context_gutter_non_copyable` — same for `" baz"`.
- `test_streaming_diff_matches_canonical_for_add` — `_render_streaming_diff_line("+x", colors).plain == diff_gutter("+", colors=colors).plain + "x"`.
- `test_streaming_diff_matches_canonical_for_del` — same for `-`.
- `test_streaming_diff_hunk_header_passthrough` — `"@@ -1,1 +1,1 @@"` still dim-styled, no gutter.
- `test_streaming_diff_file_header_passthrough` — `--- a/foo` still styled with bold-underline filename, no diff_gutter prefix.
- `test_invariants_no_open_coded_diff_gutter` — AST scan of `body_renderers/*.py` finds zero `t.append("+ "` / `"- "` literals outside `_grammar.py::diff_gutter`.

---

## Implementation order

Single issue; no internal ordering.

---

## Test file layout

```python
# tests/tui/test_gutter_diff_unification.py

class TestStreamingDiffGutter:        # 7 tests
class TestStreamingDiffInvariant:     # 1 test (invariant gate companion)
# Total: 8 tests
```

The 8th test is added to `tests/tui/test_invariants.py` as `test_no_open_coded_diff_gutter` and the file here imports + re-runs it for completeness.
