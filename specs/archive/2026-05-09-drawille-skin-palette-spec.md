# Drawille Overlay — Skin Palette Token Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F5 (screenshot audit 2026-05-09)
**Test file:** `tests/tui/test_drawille_skin_palette.py` (4 tests), `tests/tui/test_skin_payload_invariants.py` (1 test)
**Estimated tests:** 5
**Related doc:** `docs/project_skin_palette_spec.md`

---

## Summary

Screenshot S1 (2026-05-09 21:50:20) shows the drawille animation overlay rendered in a colour that does not match the active green skin. The overlay currently reads `$accent` (a general-purpose accent token) as its foreground colour. `$accent` is not a dedicated "animation overlay" token — skins cannot tune the drawille colour independently of every other accent surface.

This spec introduces a new token `drawbraille-fg` that skins can define explicitly. `DrawbrailleOverlayCfg.color` defaults to `"$drawbraille-fg"` so the overlay follows the skin out-of-the-box. Existing `$accent` semantics are preserved everywhere else.

No accessor pattern changes are needed: the codebase already resolves CSS variables at runtime via `_resolve_color("$drawbraille-fg", app)` (see `_color_utils.py:60`). There is no `app.current_skin.palette` accessor — the correct pattern is `_resolve_color(css_var_ref, app)`.

---

## DRAWSKIN-1 — Introduce `drawbraille-fg` skin token

### Problem

`DrawbrailleOverlayCfg.color` defaults to `"$accent"` (`drawbraille_overlay.py:84`). While `_resolve_color()` correctly resolves this to the skin's accent hex at runtime, `$accent` is shared with many other surfaces (header, gutter, key badges, etc.). Skins cannot give the drawille overlay a distinct colour without forking `$accent` for everything.

`DrawbrailleRenderer._resolved_color` is initialised to `"#00d7ff"` (`drawbraille_renderer.py:32`). At runtime, `resolve_colors()` overwrites it via `_resolve_color()`, which itself falls back to `"#00d7ff"` in `_color_utils.py:78` when the CSS var is absent. Both paths converge on the same cyan fallback, but neither is skin-aware unless the token exists.

There is no existing token covering "animation overlay foreground" in `COMPONENT_VAR_DEFAULTS` (`theme_manager.py:229–396`).

### Fix

1. **Add `drawbraille-fg` to `COMPONENT_VAR_DEFAULTS`** in `theme_manager.py`, using a hex default:

```python
# In COMPONENT_VAR_DEFAULTS (theme_manager.py, after the drawbraille-canvas-color entry):
"drawbraille-fg": "#00d7ff",   # animation overlay foreground; skins may override
```

Use a hex literal (not `"$accent"`) because `_resolve_color()` in `_color_utils.py:60–88` performs only a single level of CSS var lookup — when it calls `app.get_css_variables().get("drawbraille-fg")` and receives another `$`-prefixed string, it passes that string to `_rich_to_hex()`, which cannot resolve CSS var names and silently falls back to `"#00d7ff"`. A hex default avoids this silent failure. Skins that want a different colour define `drawbraille-fg: "#hexvalue"` in their `component_vars` (hex required — same constraint as all other component vars). If a skin supplies a non-hex value, `validate_skin_payload` (existing logic in `theme_manager.py`) rejects it at skin-load time, so no additional guard is needed here.

2. **Update `DrawbrailleOverlayCfg.color` default** from `"$accent"` to `"$drawbraille-fg"`:

```python
# drawbraille_overlay.py:84 — before:
color: str = "$accent"

# after:
color: str = "$drawbraille-fg"
```

3. **Update `_cfg_from_mapping()` fallback** (`drawbraille_overlay.py:167`) from `"$accent"` to `"$drawbraille-fg"`:

```python
color=str(d.get("color", "$drawbraille-fg")),
```

4. No changes to `_resolve_color()` or `DrawbrailleRenderer` — they already handle `$`-prefixed tokens correctly. The resolved value lands in `DrawbrailleRenderer._resolved_color` as before.

5. Clear startup cache after merging (manual post-merge step, captured in PR description):

```bash
rm -rf ~/.cache/hermes/{tte,banner_geo,banner_data}
```

### Behavior table

| Active skin | Defines `drawbraille-fg`? | Progress dot colour |
|---|---|---|
| Any existing skin (no override) | No | `#00d7ff` (cyan, COMPONENT_VAR_DEFAULTS default) |
| Custom green skin | Yes (`#00c050`) | `#00c050` |
| Aurora skin | Yes (aurora palette entry) | that skin's `drawbraille-fg` |
| Config YAML sets `color: "#hex"` | N/A | That explicit hex (user override unchanged) |

### Tests (4, in `tests/tui/test_drawille_skin_palette.py`)

- `test_drawille_fg_reads_skin_token` — mock `app.get_css_variables()` to return `{"drawbraille-fg": "#aabbcc"}`; call `renderer.resolve_colors("$drawbraille-fg", "$primary", [], app)`; assert `renderer._resolved_color == "#aabbcc"`.
- `test_drawille_fg_fallback_on_missing_var` — mock `app.get_css_variables()` returning `{}` (no `drawbraille-fg` entry); call `renderer.resolve_colors("$drawbraille-fg", "$primary", [], app)`; assert `renderer._resolved_color == "#00d7ff"` (cyan fallback in `_color_utils.py:78`).
- `test_drawille_fg_no_hardcoded_hex_in_defaults` — AST-parse `DrawbrailleOverlayCfg` class body; assert `color` field default is `"$drawbraille-fg"` (a CSS var ref), not a bare hex literal matching `r"#[0-9a-fA-F]{6}"`.
- `test_drawille_cfg_from_mapping_default` — call `_cfg_from_mapping({})` (empty dict); assert `cfg.color == "$drawbraille-fg"`.

---

## DRAWSKIN-2 — Skin token presence invariant

### Problem

If `drawbraille-fg` is removed from `COMPONENT_VAR_DEFAULTS`, the overlay silently falls back to `"#00d7ff"` (cyan from `DrawbrailleRenderer._resolved_color` default), losing skin theming without a CI signal. On skins with strict var validation (`validate_skin_payload`), a missing entry can also raise at startup (see `feedback_hermesapp_css_varspec_crash.md`).

### Fix

Add `test_drawbraille_fg_token_required` to `tests/tui/test_skin_payload_invariants.py` asserting:
1. `"drawbraille-fg"` is present in `COMPONENT_VAR_DEFAULTS` imported from `theme_manager`.
2. Its value matches `r"^#[0-9a-fA-F]{6}$"` — a bare hex literal (not a `$`-ref, per the single-level resolution constraint in `_resolve_color()`).

This test runs on every PR touching `theme_manager.py` and fails if the token is removed or changed to a non-hex value.

### Tests (1, in `tests/tui/test_skin_payload_invariants.py`)

- `test_drawbraille_fg_token_required` — `import re; from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS`; assert `"drawbraille-fg" in COMPONENT_VAR_DEFAULTS`; assert `re.match(r"^#[0-9a-fA-F]{6}$", COMPONENT_VAR_DEFAULTS["drawbraille-fg"])` is not None.

---

## Implementation order

1. DRAWSKIN-1 — add token and update defaults (3 files: `theme_manager.py`, `drawbraille_overlay.py` ×2 sites).
2. DRAWSKIN-2 — invariant test locks the token.

Cache clear (`rm -rf ~/.cache/hermes/{tte,banner_geo,banner_data}`) is a manual post-merge step, captured in PR description.

---

## Test file layout

```python
# tests/tui/test_drawille_skin_palette.py  — new file

class TestDrawilleSkinPalette: ...   # 4 new tests

# tests/tui/test_skin_payload_invariants.py  — may already exist; add method to class
class TestSkinPayloadInvariants: ... # add test_drawbraille_fg_token_required here
```
