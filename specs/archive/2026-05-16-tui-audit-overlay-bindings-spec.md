# Overlays / Animations — Bindings + Drift Fix Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI deep audit 2026-05-16 — H-O-1 + M-O-1..M-O-5
**Test file:** `tests/tui/test_overlay_anim_audit.py`
**Estimated tests:** 9

---

## Summary

Add the missing Esc binding to `ContextMenu`, reconcile the thinking chroma gradient spec with the shipped implementation, fix the multi-color braille trailing newline, correct misleading swallow comments in `_stream_effect.py`, and clean up two minor drift points (ReferenceModal docstring, inert `"System"` category exclusion).

---

## O-1 — ContextMenu has no Esc binding

### Problem

`hermes_cli/tui/context_menu.py:109` (docstring) claims `on_key(escape)` dismisses the menu. There is no `on_key` method and no `escape` Binding. `ModalOverlayMixin.BINDINGS` are invisible to subclasses per `feedback_textual_mixin_bindings_invisible`. Esc cannot dismiss the menu via key dispatch.

### Fix

Add to `ContextMenu.BINDINGS`:

```python
Binding("escape", "dismiss_overlay", show=False, priority=True),
```

If `dismiss_overlay` is not already an action (`action_*`), add a thin wrapper:

```python
def action_dismiss_overlay(self) -> None:
    self.dismiss_overlay()
```

Update the class docstring at line 109 to reference the binding instead of `on_key`.

### Tests (2)

- `test_context_menu_escape_dismisses` — mount under `app.run_test()`, press escape, assert menu is removed.
- `test_context_menu_bindings_includes_escape` — static assertion on `ContextMenu.BINDINGS`.

---

## O-2 — Thinking chroma gradient drifted from spec

### Problem

`docs/spec_thinking_chroma_gradient.md` TW-CHROMA-1 specifies vertical per-row interpolation with a `dim` prefix. `hermes_cli/tui/widgets/thinking.py:306-325` implements per-character sine sweep with row phase offset and no `dim` prefix. Spec is labelled IMPLEMENTED.

### Fix

Update the spec (the implementation is intentional and visually superior):

1. Amend TW-CHROMA-1 description to "per-character sine sweep with row phase offset; OkLab interpolation between `_chroma_a_hex` and `_chroma_b_hex`; `dim` prefix dropped".
2. Add a dated note: "Spec implementation diverged 2026-04-XX; this section reflects shipped behaviour."
3. Keep Status: IMPLEMENTED.

### Tests (1)

- `test_thinking_chroma_spec_matches_impl` — read the spec, parse the description, assert it mentions `sine` and does NOT mandate `dim`.

---

## O-3 — Multi-color braille trailing newline

### Problem

`hermes_cli/tui/drawbraille_renderer.py:224` — `_render_multi_color` unconditionally appends `("\n", Style())` after each row, including the last. Single-color path uses `Text(frame_str, ...)` which preserves the original separator count. Multi-color output has one extra trailing newline → 1-row offset for height-constrained or bottom-anchored overlays.

### Fix

```python
for row_idx, row in enumerate(rows):
    # ... build row text ...
    if row_idx < len(rows) - 1:
        text.append("\n", Style())
```

### Tests (1)

- `test_multi_color_no_trailing_newline` — call `_render_multi_color` with N-row input, assert `len(text.plain.split("\n")) == N`.

---

## O-4 — `_stream_effect.py` misleading swallow comments + leaked file handle

### Problem

`hermes_cli/tui/widgets/_stream_effect.py`:

- Line 29: `il-ex-1-exempt` comment reads "widget refresh failed pre-mount" — actual block swallows config dict access errors (`raw.get("display", {})` / `display_cfg.get("skin")`), not a widget-lifecycle failure.
- Line 50: comment reads "reactive set failed before mount" — actual block swallows YAML parse and file-open errors from `yaml.safe_load(open(skin_path))`, not a reactive set.
- Line 43: `yaml.safe_load(open(skin_path))` without `with`.

### Fix

Rewrite comments to match actual swallow surface; wrap `open()` in context manager:

```python
with open(skin_path) as fh:
    skin = yaml.safe_load(fh) or {}
```

### Tests (1)

- `test_stream_effect_skin_load_failures_logged` — patch yaml to raise; assert `_log.warning` (or whichever severity) called.

---

## O-5 — `ReferenceModal` docstring contradicts mixin-bindings rule

### Problem

`hermes_cli/tui/overlays/reference.py:71-72` says ReferenceModal inherits escape from `ModalOverlayMixin`. Per `feedback_textual_mixin_bindings_invisible`, mixin `BINDINGS` are invisible. Every concrete subclass redeclares the binding; a future subclass trusting the comment would silently lose Esc.

### Fix

Replace the docstring with:

```text
Concrete subclasses MUST redeclare ``Binding("escape", "dismiss", priority=True)`` in
their own ``BINDINGS`` — Textual does not flatten mixin BINDINGS through
``_merge_bindings``. See ``feedback_textual_mixin_bindings_invisible``.
```

Optional (recommended): hoist `Binding("escape", "dismiss", priority=True)` into `ReferenceModal.BINDINGS` so it flows through the DOMNode chain (the mixin path is what's broken; class-level BINDINGS work fine).

### Tests (1)

- `test_reference_modal_subclasses_have_escape` — for each concrete subclass of `ReferenceModal`, assert `escape` appears in its BINDINGS list (if hoist option taken: assert on `ReferenceModal.BINDINGS` itself).

---

## O-6 — Inert `"System"` category exclusion (M-O-5)

### Problem

`hermes_cli/tui/anim_orchestrator.py:364` filters `category not in {"Premium", "System"}`. `_RAW_ENGINE_META` defines only `Classic`, `Organic`, `Mathematical`, `Premium` — `"System"` is never used.

### Fix

Pick one:

**(A)** Remove `"System"` from the set.
**(B)** Add a `# Reserved for future internal-only engines` comment and keep.

Recommend (A) — dead exclusion is noise.

### Tests (1)

- `test_init_carousel_no_dead_category_excluded` — only meaningful if (A); assert the exclusion set equals `{"Premium"}`.

---

## O-7 — Dead `tools_overlay.py:630` Esc branch (L5)

### Problem

`hermes_cli/tui/tools_overlay.py:628-631` defines `on_key` that handles `escape`. The class BINDINGS at L327 already bind escape; Textual routes via binding before `on_key`. The branch is unreachable.

### Fix

Delete lines 628-631.

### Tests (1)

- `test_tools_overlay_no_on_key_escape` — `inspect.getsource(ToolsOverlay)` does not contain `"on_key"` (or the method has been deleted).

---

## O-8 — `_RAW_ANIMATION_LABELS` effectively dead (L2)

### Problem

`hermes_cli/tui/anim_engines/__init__.py:141-171` builds `_RAW_ANIMATION_LABELS` only to filter it through `ANIMATION_LABELS` at import time. The "raw" version is never re-read.

### Fix

Inline the filter into `ANIMATION_LABELS` construction; delete `_RAW_ANIMATION_LABELS`. Or leave with a comment if forward-extensibility is desired.

### Tests (1)

- `test_animation_labels_module_level` — assert `_RAW_ANIMATION_LABELS` does not exist OR is reachable from at least one consumer.

---

## Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/context_menu.py` | O-1: add `Binding("escape", ...)` + `action_dismiss_overlay`; update docstring |
| `docs/spec_thinking_chroma_gradient.md` | O-2: amend TW-CHROMA-1 description; add dated note |
| `hermes_cli/tui/drawbraille_renderer.py` | O-3: guard trailing `\n` in `_render_multi_color` |
| `hermes_cli/tui/widgets/_stream_effect.py` | O-4: fix `il-ex-1-exempt` comments; wrap `open()` in context manager |
| `hermes_cli/tui/overlays/reference.py` | O-5: update docstring; hoist escape `Binding` into `ReferenceModal.BINDINGS` |
| `hermes_cli/tui/anim_orchestrator.py` | O-6: remove `"System"` from exclusion set |
| `hermes_cli/tui/tools_overlay.py` | O-7: delete dead `on_key` escape branch |
| `hermes_cli/tui/anim_engines/__init__.py` | O-8: inline filter; delete `_RAW_ANIMATION_LABELS` |
| `tests/tui/test_overlay_anim_audit.py` | new test file (9 tests) |

---

## Implementation order

1. **O-1** — closes user-visible Esc bug; small surface.
2. **O-3** — visual offset bug; fixes a regression vector.
3. **O-4** — file-handle hygiene + comment accuracy.
4. **O-5, O-7, O-8** — cleanup.
5. **O-2** — pure spec edit.
6. **O-6** — single-line change.

---

## Test file layout

```python
# tests/tui/test_overlay_anim_audit.py
class TestO1_ContextMenuEscape: ...    # 2
class TestO2_ChromaSpec: ...           # 1
class TestO3_MultiColorNewline: ...    # 1
class TestO4_StreamEffectLogs: ...     # 1
class TestO5_ReferenceModalSubclasses: ... # 1
class TestO6_NoSystemCategory: ...     # 1
class TestO7_NoDeadOnKey: ...          # 1
class TestO8_RawLabelsRemoved: ...     # 1
# Total: 9 tests
```
