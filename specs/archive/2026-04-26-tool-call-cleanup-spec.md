# Tool Call — Spinner Dead Code + Accessibility Glyphs Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** F-4, F-6 from `docs/audit_tool_call_system_2026-04-26_round2.md`
**Test file:** `tests/tui/test_grammar_glyphs.py` (new) + extend `tests/tui/test_animation.py` and `tests/tui/test_tool_blocks_header.py` (existing) for spinner deletion verification
**Estimated tests:** 6

---

## Summary

Two cleanup items. **F-6** deletes the dead spinner code path: `_spinner_char` is initialized to `None` in `_header.py` and only ever cleared back to `None` — no assignment of a non-None glyph exists anywhere in the production codebase. The render branch at `_header.py:270–280` and the `_spinner_identity` color computation it gates are dead. CL-1 deleted the spinner concept conceptually but left this plumbing behind. **F-4** extends the accessibility glyph map to cover the gutter glyphs added in GV-1 (`┃`, `╰─`, `┊`), which currently fall through unchanged when `accessibility_mode()` is on.

Both are mechanical sweeps. No behavior change for default users. F-6 is pure deletion; F-4 is a 3-line dict addition.

---

## CU-1 — Delete dead spinner render path and `_spinner_identity` plumbing

### Problem

CL-1 (TCS Canonical Liveness) deleted the spinner glyph from the design — the icon pulse is now the canonical "this tool is alive" signal. But the render path was left intact:

`hermes_cli/tui/tool_blocks/_header.py:80,100,206,240,270–282,528,540`:

```python
# line 80 — class-level default
_spinner_identity: "SpinnerIdentity | None" = None

# line 100 — instance init
self._spinner_char: str | None = None

# line 270–282 — render branch (the dead one)
if self._spinner_char is not None:
    if self._spinner_identity is not None:
        _phase = pulse_phase_offset(self._pulse_tick, self._spinner_identity.phase_offset)
        spin_color = lerp_color(
            self._spinner_identity.color_a,
            self._spinner_identity.color_b,
            _phase,
        )
        tail_segments.append(("spinner", Text(f"  {self._spinner_char}", style=spin_color)))
    else:
        tail_segments.append(("spinner", Text(f"  {self._spinner_char}", style="dim")))
    if self._duration:
        _pending_dur = self._duration
```

`hermes_cli/tui/tool_blocks/_streaming.py:25,129–130,217–219`:

```python
from hermes_cli.tui.animation import make_spinner_identity, SpinnerIdentity

# in __init__
self._spinner_identity: "SpinnerIdentity | None" = (
    make_spinner_identity(tool_call_id) if tool_call_id else None
)

# in attach-spec
self._header._spinner_identity = (
    make_spinner_identity(self._tool_call_id, category=_spec.category)
    if self._tool_call_id else None
)
```

`hermes_cli/tui/write_file_block.py:267` and `hermes_cli/tui/execute_code_block.py:477`:

```python
self._header._spinner_char = None
```

**Static evidence the path is dead:**

```bash
$ grep -rn "spinner_char\s*=" hermes_cli/ | grep -v "= None"
# (empty — no non-None assignments anywhere)
```

`_spinner_char` is initialized `None`, cleared `None`, never set to a glyph. Two `if self._spinner_char is not None` branches in `_header.py:206, 240, 270, 528, 540` are unreachable in production. The `_spinner_identity` lerp computation feeds them — also dead.

The animation module exports `make_spinner_identity` and `SpinnerIdentity`; both are only consumed by the dead path. They can be deleted from `animation.py` if confirmed unused after this sweep.

### Fix

Delete in this order (each step verifiable independently):

**1. `hermes_cli/tui/tool_blocks/_header.py`:**

- Delete line 80: `_spinner_identity` class attr.
- Delete line 100 init: `self._spinner_char` (replace with nothing — attribute removed).
- Delete the entire `if self._spinner_char is not None` block at lines 270–282 in the render method. The `else` branch (the icon-pulse path) becomes unconditional.
- Delete the `if self._spinner_char is not None` guards at lines 206, 240, 528, 540. Inline whichever branch is the always-true side. Specifically:
  - Line 206: `if self._spinner_char is not None: ... else: ...` — collapse to else branch.
  - Line 240: same pattern, collapse to else.
  - Line 528 & 540: review in-place (these are click handlers).
- Drop `SpinnerIdentity, lerp_color, pulse_phase_offset` from the import at line 15 if no longer referenced. Keep `PulseMixin`.
- Drop the docstring sentence at line 69: *"During streaming `_spinner_char` replaces the toggle chevron."*

**2. `hermes_cli/tui/tool_blocks/_streaming.py`:**

- Delete line 25 import of `make_spinner_identity, SpinnerIdentity`.
- Delete lines 129–130 (`self._spinner_identity` init).
- Delete lines 217–219 (`self._header._spinner_identity = ...` assignment).

**3. `hermes_cli/tui/write_file_block.py:267` and `hermes_cli/tui/execute_code_block.py:477`:**

- Delete the `self._header._spinner_char = None` line. The attribute no longer exists; assigning to a non-existent attr is harmless on a Widget but unnecessary.

**4. `hermes_cli/tui/animation.py`:**

- Verify by grep that `make_spinner_identity` and `SpinnerIdentity` are no longer imported anywhere. If clean, delete:
  - `class SpinnerIdentity` (line 104)
  - `def make_spinner_identity` (lines 112–137)
  - `_SPINNER_FRAME_SETS` (line 79) and `_SPINNER_COLOR_PAIRS` (line 90) if only used by `make_spinner_identity`. Note: `_SPINNER_FRAMES` in `tool_blocks/_shared.py:115` is a separate constant (re-exported via `tool_blocks/__init__.py:73`) — keep it; it's used by other spinner systems (e.g. `services/spinner.py` for status bar).
- Keep `pulse_phase_offset` (used at line 381 by `PulseMixin.tick`).

**5. Stale tests:**

The following tests reference the deleted attribute and must be updated or deleted:

- `tests/tui/test_streaming_tool_block.py:58` — `assert block._header._spinner_char is not None` — delete this assertion (unreachable in any case; the test currently fails with VarSpec error per memory).
- `tests/tui/test_streaming_tool_block.py:106` — `assert block._header._spinner_char is None` — delete or rewrite.
- `tests/tui/test_execute_code_block.py:62, 274, 421, 441, 592` — five sites, all `_spinner_char` reads/writes; delete the assertions/assignments.
- `tests/tui/test_ansi_rendering.py:192` — assertion on `_spinner_char is None`; delete.
- `tests/tui/test_tool_ux_pass5_a.py:103, 138` — `stb._header._spinner_char = "⠋"` (test-only assignment to force the dead path). Delete the assignments and any subsequent assertions that depended on the spinner segment rendering. If the test was specifically about spinner rendering, delete the test entirely.
- `tests/tui/test_tool_ux_pass5_a.py:38` and `test_tool_ux_pass5_c.py:17` — `_spinner_char=None` in mock kwargs; delete the kwarg.
- `tests/tui/test_ux_phase2_3.py:243` — `header._spinner_char = None`; delete.
- `tests/tui/test_r10_header_only.py:27, 89` — local mock class with `_spinner_char` field; delete the field and the `if self._spinner_char is None` branch.

This is mechanical — no production behavior changes, only stale-test cleanup.

### Behavior table

| Phase | Before this spec | After this spec |
|-------|------------------|-----------------|
| STARTED | Icon pulses; `_spinner_char` is None so dead branch skipped; tail has no spinner segment. | Icon pulses; tail has no spinner segment. **Identical render.** |
| STREAMING | Same. | Same. |
| DONE | Same. | Same. |
| Test asserting `_spinner_char is None` | Passes (init value). | AttributeError — attribute removed. Tests must be updated. |

User-visible behavior: zero change.

### Tests (3)

- `test_header_has_no_spinner_attribute` — assert `not hasattr(ToolCallHeader(...), "_spinner_char")` and `not hasattr(ToolCallHeader(...), "_spinner_identity")`. Confirms deletion.
- `test_animation_module_exports_no_spinner_identity` — `from hermes_cli.tui import animation`; assert `not hasattr(animation, "SpinnerIdentity")` and `not hasattr(animation, "make_spinner_identity")`. Confirms module cleanup.
- `test_header_render_skips_spinner_segment_during_streaming` — construct a header in streaming state; render to text; assert no spinner glyph (any of `⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏`) appears in the tail. Confirms render path is gone end-to-end.

---

## CU-2 — Extend accessibility glyph map to cover gutter additions

### Problem

`hermes_cli/tui/body_renderers/_grammar.py:34–40`:

```python
_ASCII_GLYPHS: dict[str, str] = {
    "▸": ">",
    "│": "|",
    "·": "-",
    "──": "--",
    "…": "...",
}
```

GV-1 added `GLYPH_GUTTER_FOCUSED = "┃"`, `GLYPH_GUTTER_GROUP = "┊"`, `GLYPH_GUTTER_CHILD_DIFF = "╰─"` to the same module (lines 24–26) but did not extend `_ASCII_GLYPHS`. The `glyph()` lookup function (lines 43–46):

```python
def glyph(g: str) -> str:
    """Return ASCII fallback when accessibility_mode() is on."""
    from hermes_cli.tui.constants import accessibility_mode
    return _ASCII_GLYPHS[g] if accessibility_mode() and g in _ASCII_GLYPHS else g
```

…falls through unchanged for the new gutter glyphs. Users with accessibility mode on still see Unicode box-drawing in the gutter column — the *one* place an a11y user is most likely to want ASCII for screen-reader friendliness.

### Fix

Extend `_ASCII_GLYPHS`:

```python
_ASCII_GLYPHS: dict[str, str] = {
    "▸": ">",
    "│": "|",
    "·": "-",
    "──": "--",
    "…": "...",
    # CU-2: gutter glyphs (GV-1 additions)
    "┃": "|",
    "┊": ":",
    "╰─": "\\-",
}
```

Mapping rationale:
- `┃` (heavy vertical) → `|` — same shape, ASCII pipe.
- `┊` (dotted vertical) → `:` — preserves the "broken/dotted" semantic.
- `╰─` (rounded corner + horizontal) → `\-` — literal ASCII corner; `\\-` in source is the escaped form. Using two characters preserves the column count.

### Behavior table

| Glyph | accessibility_mode = False | accessibility_mode = True (after CU-2) |
|-------|---------------------------|----------------------------------------|
| `┃`   | `┃` (unchanged)           | `|` |
| `┊`   | `┊` (unchanged)           | `:` |
| `╰─`  | `╰─` (unchanged)          | `\-` |

### Tests (3)

- `test_glyph_fallback_focused_gutter` — set `accessibility_mode()` true; assert `glyph(GLYPH_GUTTER_FOCUSED) == "|"`.
- `test_glyph_fallback_group_gutter` — set `accessibility_mode()` true; assert `glyph(GLYPH_GUTTER_GROUP) == ":"`.
- `test_glyph_fallback_child_diff_gutter` — set `accessibility_mode()` true; assert `glyph(GLYPH_GUTTER_CHILD_DIFF) == "\\-"` (literal two-char string).

Test fixtures use `monkeypatch.setattr` on `hermes_cli.tui.constants.accessibility_mode` to flip the mode. No widget mounts required — `glyph()` is a pure function.

---

## Implementation order

1. **CU-2** first — independent, 3 lines + 3 tests, can land in a small commit.
2. **CU-1** second — larger sweep with test cleanup. Sequenced *after* CU-2 so that the test sweep doesn't accidentally need to coordinate with the glyph addition.

CU-1 sub-order (within the sweep):
1. Delete production code in `_header.py`, `_streaming.py`, `write_file_block.py`, `execute_code_block.py`.
2. Run targeted import-check: `python3 -c "from hermes_cli.tui.tool_blocks._header import ToolCallHeader; print('OK')"`.
3. Update stale tests in 7 test files (delete assertions/assignments).
4. Delete `SpinnerIdentity` / `make_spinner_identity` from `animation.py` last (after all consumers cleaned).
5. Run `tests/tui/test_animation.py` and `tests/tui/test_tool_blocks_header.py` (or whatever the targeted file is) to confirm green.

---

## Test file layout

```python
# tests/tui/test_grammar_glyphs.py — NEW

class TestAsciiGlyphFallback:  # CU-2 (3 tests)
    def test_glyph_fallback_focused_gutter(self, monkeypatch): ...
    def test_glyph_fallback_group_gutter(self, monkeypatch): ...
    def test_glyph_fallback_child_diff_gutter(self, monkeypatch): ...

# tests/tui/test_tool_blocks_header.py — extend existing file (or
# create test_header_spinner_removal.py if no such file exists)

class TestSpinnerRemoval:  # CU-1 (3 tests)
    def test_header_has_no_spinner_attribute(self): ...
    def test_animation_module_exports_no_spinner_identity(self): ...
    def test_header_render_skips_spinner_segment_during_streaming(self): ...

# Total: 6 tests
```

All tests are pure-Python with no app mount required. CU-1 uses constructor-only header instances (no DOM). CU-2 patches `accessibility_mode` and calls `glyph()` directly.

---

## Out of scope

- Skin-customizable gutter glyphs — `glyph()` is the lookup hook but no skin var exists for these. Adding skin variables is a separate skin-contract spec.
- Spinner systems elsewhere in the app (status bar, command spinner, gantt) — those are independent code paths and remain in use.
- Renaming `_SPINNER_FRAMES` constant — still used by `services/spinner.py` for the app-level status bar; do not touch.
