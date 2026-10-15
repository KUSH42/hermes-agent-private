# Overlays / Animation — MED + LOW Remediation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** `audit_2026-05-16_overlays.md` M-1, M-2, M-3, M-4, M-5 + L-3, L-4.
   (Overlay L-1 `_render_color` short-circuit, L-2 `hue_delta` scope are claimed by `2026-05-16-overlays-high-spec.md`; IMPLEMENTED 2026-05-16.)
**Test file:** `tests/tui/test_overlays_med_spec.py`
**Estimated tests:** ~10
**Dependency:** `2026-05-16-overlays-high-spec.md` SHOULD merge before
   this spec begins, since M-2 (trailing-newline parity) lives on the
   `_render_color` surface the high-tier spec refactored. Verified
   IMPLEMENTED via `project_widgets_overlays_high_2026_05_16.md`.

---

## Summary

Closes the 7 remaining overlay/animation audit items after the
HIGH-tier `_render_color` refactor landed. Two are dead-code cleanups
(M-1 redundant guards, M-3 Premium category indirection), one is a
1-line rendering parity fix (M-2 trailing newline), one is a
`super().on_mount` walk hoist across 5 overlay subclasses (M-4), one
is an unused import (M-5), and two are exception/comment polish
(L-3, L-4). All edits in `anim_orchestrator.py`,
`anim_engines/registry.py`, `drawbraille_renderer.py`, `context_menu.py`,
`overlays/reference.py`, `overlays/config.py`, `overlays/_legacy.py`,
`overlays/skill_picker.py`, `overlays/_modal_mixin.py`.

---

## M-1 — Redundant `k != "sdf_morph"` guards after Premium filter

### Problem

`anim_orchestrator.py:243, 248`: both `pick_carousel_candidate` and
the non-phase-aware branch carry `and k != "sdf_morph"` clauses.
`_carousel_engines` is built at `init_carousel` (line 362-365)
excluding `category == "Premium"`. Per `anim_engines/registry.py:48`,
`sdf_morph` is the only Premium entry. The comment in `registry.py:9-12`
explicitly states the orchestrator no longer needs these guards.

### Fix

Delete both `and k != "sdf_morph"` clauses. The Premium-category
filter in `init_carousel` is the single source of truth.

```python
# anim_orchestrator.py:243 (before)
candidates = [k for k in self._carousel_engines if _eligible(k) and k != "sdf_morph"]
# (after)
candidates = [k for k in self._carousel_engines if _eligible(k)]

# Line 248 same pattern.
```

### Tests (1)

- `test_carousel_picker_no_sdf_morph_guard` — `inspect.getsource` of
  `pick_carousel_candidate`; assert the substring `"sdf_morph"` does
  not appear in either filtering branch.

---

## M-2 — Trailing-newline asymmetry between gradient and multi-color paths

### Problem

`drawbraille_renderer.py`:
- Gradient path (line 161): `row + "\n"` for every row, including
  last → trailing newline always appended.
- Multi-color path (lines 190-191, 225-226): guarded by
  `if row_idx < len(rows) - 1` → no trailing newline.

Same input frame yields a `Text` of different height between modes;
downstream `Rich.measure` / `Static.height` may differ by one cell
when callers toggle modes.

### Fix

Symmetrise the gradient branch. After the overlays-high refactor,
the affected loop lives inside the unified `_render_color` helper.
Apply the same `i < n - 1` guard:

```python
# Gradient loop (refactored surface)
n = len(rows)
for i, row in enumerate(rows):
    suffix = "\n" if i < n - 1 else ""
    pieces.append((row + suffix, Style(color=hex_c)))
```

### Tests (2)

- `test_gradient_render_no_trailing_newline` — render a 3-row gradient
  frame; assert the resulting `Text.plain` ends with the last row
  content, not `"\n"`.
- `test_gradient_and_multi_color_same_height` — same input frame,
  rendered through both code paths; assert
  `Text.cell_len_at_row(-1)` and total line count match.

---

## M-3 — Premium category dead from carousel's perspective

### Problem

`anim_engines/registry.py:48`: `PHASE_CATEGORIES` (line 116-123) never
lists `"Premium"`. `init_carousel` explicitly drops it. The category
exists only as a tag on `sdf_morph` and is purely informational. The
SKN3-7 comment alludes to this but obliquely.

### Fix

Pick **(a) explicit key exclusion**. Replace `init_carousel`'s
category check with an explicit non-carousel set:

```python
# anim_engines/registry.py (top-level constant, alongside existing _ENGINES)
_NON_CAROUSEL_ENGINES: frozenset[str] = frozenset({"sdf_morph"})

# anim_orchestrator.py init_carousel (replaces the category check at line 362-365)
self._carousel_engines = [
    k for k in _ENGINES if k not in _NON_CAROUSEL_ENGINES
]
```

Note: the existing init_carousel body uses `_ENGINES` (confirmed at
`anim_orchestrator.py:363`), not `_ALL_ENGINES`. Use `_ENGINES` in the
replacement.

And in `_RAW_ENGINE_META` for `sdf_morph`, **remove the `"category"` key
entirely** (do not set to empty string or `None`). After this edit,
`sdf_morph`'s metadata dict has no `category` field; readers must check
membership in `_NON_CAROUSEL_ENGINES` for routing decisions. Sweep
`anim_engines/` for any remaining `category == "Premium"` checks and
delete them — the Premium category is fully retired.

Update the SKN3-7 comment to point at `_NON_CAROUSEL_ENGINES`. Cleaner
than the two-layer indirection (category-string check then implicit
key match).

### Tests (2)

- `test_non_carousel_engines_constant_excludes_sdf_morph` —
  `from anim_engines.registry import _NON_CAROUSEL_ENGINES`;
  assert `"sdf_morph" in _NON_CAROUSEL_ENGINES`.
- `test_init_carousel_skips_non_carousel` — call `init_carousel(...)`;
  assert `_carousel_engines` does not contain `"sdf_morph"`; assert
  no engine in `_carousel_engines` has `category == "Premium"` (Premium
  is fully removed).

---

## M-4 — `super().on_mount` chain walk missing in 5 overlay subclasses

### Problem

`context_menu.py:150-160` comments say "Intentionally does NOT call
`ModalOverlayMixin.on_mount()`" and the methods are `pass`. This is
the correct pattern for permanent overlays (matches ReferenceModal,
ConfigOverlay, SessionOverlay, ToolPanelHelpOverlay), but
`ContextMenu`'s `on_mount` does not walk past `ModalOverlayMixin` via
the MRO either. If a future Widget subclass (Textual) adds meaningful
on_mount logic, it is silently dropped.

Same gap in:
- `ReferenceModal` (`reference.py:80-86`)
- `ConfigOverlay` (`config.py:197-209`)
- `SessionOverlay` (`_legacy.py:165-168`)
- `ToolPanelHelpOverlay` (`_legacy.py:665-668`)

### Fix

In each of those `on_mount` methods, end with a `super()`-walk that
explicitly bypasses `ModalOverlayMixin.on_mount` but reaches the rest
of the MRO. Use exactly this form (matches the audit recommendation,
applied identically across all 5 overlays):

```python
def on_mount(self) -> None:
    # ... overlay-specific setup ...
    # Intentionally bypass ModalOverlayMixin.on_mount; still walk past
    # it via the MRO so future Widget.on_mount hooks are not dropped.
    parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
    if callable(parent_on_mount):
        parent_on_mount()
```

`super(ModalOverlayMixin, self)` starts the MRO walk at the class
immediately after `ModalOverlayMixin`, so the mixin's `on_mount` is
skipped while any Widget ancestor `on_mount` still runs. Use this
exact form in all 5 sites; do not substitute index-based MRO walks
or other shapes.

### Tests (2)

- `test_overlay_on_mount_walks_past_modal_mixin` — parametrise across
  the 5 overlay classes; monkey-patch `Widget.on_mount` (or the next
  base after `ModalOverlayMixin` in MRO) to record calls; instantiate
  each overlay and run `on_mount`; assert the patched hook fired.
- `test_overlay_on_mount_does_not_call_modal_mixin_on_mount` —
  parametrise across the 5; patch `ModalOverlayMixin.on_mount` to
  record calls; assert it was NOT invoked (intentional bypass holds).

---

## M-5 — Unused `Label` import in skill_picker

### Problem

`overlays/skill_picker.py:22`: `from textual.widgets import Input, Label, OptionList, Static`
— grep shows only one occurrence (the import line itself).

### Fix

Drop `Label`:

```python
from textual.widgets import Input, OptionList, Static
```

### Tests (1)

- `test_skill_picker_no_unused_label_import` — read
  `overlays/skill_picker.py`; assert `"Label"` does not appear in
  the file (and `from textual.widgets import` does not include it).

---

## L-3 — Three-level `dismiss()` chain documentation

### Problem

`overlays/_legacy.py:755-761`, `reference.py:126-132`,
`config.py:333-340`: three overlays expose `dismiss()` → `action_dismiss()`
→ `dismiss_overlay()` — a tri-name public API. The chain is intentional
(regression callers test each shim independently per docstrings) but
the rationale is not documented in one place.

### Fix

Add a one-line comment block to `ModalOverlayMixin.dismiss_overlay`
(the terminal method in the chain) documenting the tri-name contract:

```python
def dismiss_overlay(self) -> None:
    # Public dismiss API has three names by design:
    #   - dismiss()         — Textual modal convention
    #   - action_dismiss()  — binding-action convention
    #   - dismiss_overlay() — concrete implementation
    # Each is tested independently; keep the chain even if it looks
    # redundant. See audit 2026-05-16 §L-3.
    ...
```

### Tests (1)

- `test_modal_mixin_documents_tri_name_dismiss` —
  `inspect.getsource(ModalOverlayMixin.dismiss_overlay)`; assert source
  contains the substring `"three names by design"` (regression guard
  against future deletion of the doc block).

---

## L-4 — `MODAL_MIXIN.dismiss_overlay` swallows `self.remove()` Exception broadly

### Problem

`overlays/_modal_mixin.py:175-178`:

```python
try:
    self.remove()
except Exception:
    _log.debug("dismiss_overlay: remove failed", exc_info=True)
```

Broad catch; per CLAUDE.md exception rule, broad catches need either
narrowing or a justifying comment. `remove()` can raise `NoMatches` on
an already-removed widget (idempotent dismiss), but `Exception` is
wider than that.

### Fix

Narrow to the two known recoverable types and keep the debug log:

```python
from textual.css.query import NoMatches  # add only if not already imported

try:
    self.remove()
except (NoMatches, RuntimeError):
    # Overlay already detached (idempotent dismiss) or modal stack
    # mid-teardown; safe to skip the remove.
    _log.debug("dismiss_overlay: remove on already-detached overlay", exc_info=True)
```

### Tests (1)

- `test_dismiss_overlay_swallows_nomatches_only` — call
  `dismiss_overlay()` on an already-removed overlay; assert no
  exception propagates. Then patch `self.remove` to raise `ValueError`;
  call again; assert `ValueError` propagates (broad catch removed).

---

## Implementation order

1. **M-5, L-3, L-4** — micro cleanups + comment + narrow catch.
   Single commit.
2. **M-1, M-3** — Premium-filter dead-code pair. Touches
   `anim_orchestrator.py` + `registry.py` together.
3. **M-2** — trailing-newline parity in `drawbraille_renderer`. Sits
   on the refactored `_render_color` surface from overlays-high.
4. **M-4** — `super().on_mount` chain hoist across 5 overlay classes.
   Largest blast radius in this spec; ship last so other cleanups
   don't pile up behind a 5-file edit.

---

## Test file layout

```python
# tests/tui/test_overlays_med_spec.py

class TestM1RedundantSdfMorphGuard: ...      # 1 test
class TestM2TrailingNewlineParity: ...       # 2 tests
class TestM3NonCarouselEngines: ...          # 2 tests
class TestM4OverlayOnMountSuperWalk: ...     # 2 tests (parametrised across 5 classes)
class TestM5SkillPickerNoLabelImport: ...    # 1 test
class TestL3DismissTriNameDocumented: ...    # 1 test
class TestL4DismissOverlayNarrowCatch: ...   # 1 test
# Total: 10 tests
```

All tests instantiate overlay classes directly with stub `app`;
no full mounted `App` runs needed. M-4 uses `unittest.mock.patch.object`
on each class's MRO ancestor's `on_mount`.
