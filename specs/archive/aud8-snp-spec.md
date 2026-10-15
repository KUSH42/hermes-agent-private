# AUD8-SNP — browser_snapshot density default + OmissionBar trigger

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** AUD8 H-SNP-1 (accessibility tree blows perception budget)
**Test file:** `tests/tui/test_br_snapshot_density.py`
**Estimated tests:** 8

---

## Summary

`BrowserSnapshotRenderer` currently renders the entire accessibility
tree (40+ rows in observed sessions — screenshots 21-52-27, 21-52-11)
under StreamingToolBlock's default `_visible_cap = 200`. The
OmissionBar mechanism (`tool_blocks/_shared.py:_VISIBLE_CAP`, page size
50, threshold 60ch) is the existing collapse/expand surface — it just
never triggers because the snapshot output fits inside 200 lines.

Lower the effective cap **for snapshot blocks only** to a small value
(default 1), so OmissionBar mounts immediately with `[N more lines —
expand]` controls visible from frame 0. Other renderers are
unaffected. No new widget, no new concept clause — just a per-renderer
cap override path the block already half-supports
(`StreamingToolBlock.__init__` reads `display_cfg["tool_visible_cap"]`).

---

## H-SNP-1 — Snapshot body must collapse to count-only by default

### Problem

`_VISIBLE_CAP = 200` (`hermes_cli/tui/tool_blocks/_shared.py:120`) is
applied uniformly. For `browser_snapshot` the typical output is
50–500 rows of nested `- listitem: - link "X" [ref=…]: - /url: …`.
With cap 200 the OmissionBar never appears until the *very* long case;
in the 40–200 row band, the whole tree dumps into the visible scroll
region and pushes the next assistant message far below the fold.

Screenshot 21-52-27 shows ~40 rows occupying the entire visible
viewport with no collapse control. Screenshot 21-52-11 shows
`[... rows truncated, use browser_snapshot for full content]` — that's
a renderer-level truncation hint, not the interactive OmissionBar.

The user's preference (clarified in chat): collapse to a single
count-only summary by default, let OmissionBar `[+]` expand on demand.

### Fix

**(1)** Add a `ClassVar[int] | None` named `visible_cap_override` to
`BodyRenderer` (default `None` — means "inherit block default"). The
contract: when non-None, `StreamingToolBlock._swap_renderer` (and the
streaming-tier initial mount, see below) writes
`self._visible_cap = renderer.visible_cap_override` *before* invoking
`_refresh_omission_bars`.

```python
# body_renderers/base.py
class BodyRenderer:
    visible_cap_override: ClassVar[int | None] = None
```

**(2)** On `BrowserSnapshotRenderer`:

```python
# body_renderers/browser_snapshot.py
class BrowserSnapshotRenderer(BodyRenderer):
    visible_cap_override: ClassVar[int] = 1   # AUD8-SNP H-SNP-1
```

**(3)** In `tool_panel/_completion.py::_swap_renderer` (at line 274
— not in `tool_blocks/_streaming.py`), after the renderer instance is
built (`renderer = new_renderer_cls(...)`) and before
`renderer.build_widget()` is called:

```python
override = getattr(renderer, "visible_cap_override", None)
if override is not None and self._block is not None:
    self._block._visible_cap = int(override)
```

`BrowserSnapshotRenderer` has `supports_streaming = False` and is
Phase-C only, so the override is applied exactly once — at swap time —
and `_visible_cap` on the block is already used by `_flush_pending`
and `_refresh_omission_bars` to gate line visibility.

No streaming-tier override path is needed (the renderer is not
selected during STREAMING phase; the Phase-C swap clears streaming
output before mounting the new body).

**(4)** OmissionBar copy: when `_visible_count > _visible_cap`, the
bar already shows `[+N more]`. No copy change needed — the existing
"N omitted ▼" / "expand" affordance is sufficient.

**(5)** Remove the renderer-internal truncation hint lines — they
duplicate the OmissionBar and confuse the user. Two sites in
`body_renderers/browser_snapshot.py`:
- Line ~100: `f"  … {format_truncation(_MAX_TREE_LINES, len(raw_lines), 'lines')}"`
  — delete the `.append(...)` statement (and the surrounding `if len(raw_lines) > _MAX_TREE_LINES` guard if it becomes dead).
- Line ~174: `f"  … {format_truncation(_MAX_TREE_LINES, len(lines), 'tree nodes')}"`
  — same treatment.

Do NOT remove the `format_truncation` import or `_MAX_TREE_LINES` constant if still used elsewhere in the file.

### Behavior table

| Snapshot rows | Old (cap=200) | New (cap=1) |
|---|---|---|
| 0 rows | empty body | empty body |
| 1 row | 1 row visible, no bar | 1 row visible, no bar |
| 5 rows | 5 rows visible, no bar | 1 row + OmissionBar "[+4 more]" |
| 40 rows | 40 rows visible, no bar | 1 row + OmissionBar "[+39 more]" |
| 500 rows | 200 rows + truncation hint | 1 row + OmissionBar "[+499 more]" |

### Tests (9)

- `test_browser_snapshot_override_is_one` — `BrowserSnapshotRenderer.visible_cap_override == 1`.
- `test_block_applies_override_on_swap` — `_swap_renderer` with BrowserSnapshotRenderer sets `block._visible_cap = 1`.
- `test_block_ignores_none_override` — generic renderer (`visible_cap_override = None`) leaves `_visible_cap` at the configured default.
- `test_omission_bar_appears_with_two_rows` — block with cap=1 and 2 rows in body has OmissionBar mounted (`_omission_bar_bottom_mounted is True`).
- `test_omission_bar_count_correct` — block with cap=1 and 40 rows reports 39 hidden in the bar's display text.
- `test_internal_truncation_hint_removed` — render output for a 500-row snapshot never contains the string `"rows truncated, use browser_snapshot"`.
- `test_regression_h_snp_1_perception_budget` — full pilot run: stream 40 snapshot rows, mounted body height is ≤ (1 row + 1 OmissionBar row + chrome). Asserts the perception-budget invariant in the user's terms.
- `test_non_snapshot_renderer_unaffected` — same pilot run with a MarkdownRenderer body of 40 rows uses cap 200, no OmissionBar.

---

## Implementation order

Single issue, single ordered change set:

1. Add `visible_cap_override = None` to `BodyRenderer` (`body_renderers/base.py`).
2. Set `visible_cap_override = 1` on `BrowserSnapshotRenderer` (`body_renderers/browser_snapshot.py`).
3. Wire override in `tool_panel/_completion.py::_swap_renderer` (after renderer instantiated, before `build_widget()`).
4. Remove the in-renderer truncation hint (`body_renderers/browser_snapshot.py`).
5. Add tests.

---

## Test file layout

```python
# tests/tui/test_br_snapshot_density.py

class TestVisibleCapOverride: ...        # 3 tests (renderer + block plumbing)
class TestOmissionBarMounts: ...         # 2 tests (bar visibility & count)
class TestHintRemoval: ...               # 1 test
class TestRegressionPerceptionBudget: …  # 2 tests
# Total: 8 tests
```

Use the existing `_make_block` helper from `test_tool_blocks.py` for
StreamingToolBlock construction. The pilot regression test reuses
the harness in `test_br_snapshot_renderer.py`.
