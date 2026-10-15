# Skin — Syntax Palette Spec

**Status:** SUPERSEDED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** SYN-1, SYN-2, SYN-3
**Supersedes by:** 2026-04-24-design-md-skin-rework-spec.md
**Test file:** `tests/tui/test_skin_palette.py`
**Estimated tests:** 22

---

## Summary

YAML skins have `syntax-theme` (a pygments theme name for Rich's `Syntax` widget) but no access to the rich token-level palettes in `SYNTAX_SCHEMES` (`skin_engine.py`) that engine skins use for custom Hermes syntax highlighting. This spec adds `syntax-scheme` support to YAML skins, exposes it through `SkinColors`, and fixes a latent validation bug where non-hex component vars (`syntax-theme: 'catppuccin'`) cause `validate_skin_payload` to reject every bundled skin on load.

---

## SYN-1 — Non-hex component var allowlist in `validate_skin_payload`

### Problem

`ThemeManager._load_path` calls `validate_skin_payload`, which hex-validates every key in `component_vars` (line 174–175, `theme_manager.py`):

```python
for name, value in cv.items():
    _validate_hex(f"{source}.component_vars.{name}", value)
```

All 4 bundled skins have `syntax-theme: 'catppuccin'` (etc.) in `component_vars`. These are theme-name strings, not hex colors. Every `_load_path` call on a bundled skin would raise `SkinValidationError`. No existing test loads the actual bundled skin files through `_load_path`, so the bug is silent.

### Fix

Add a module-level frozenset of known non-hex component var keys. Skip hex validation for members of this set.

In `hermes_cli/tui/theme_manager.py`:

```python
# Keys in component_vars that hold non-hex string values (theme/scheme names).
# Exempt from _validate_hex in validate_skin_payload.
_NON_HEX_COMPONENT_VARS: frozenset[str] = frozenset({
    "syntax-theme",   # pygments theme name for Rich Syntax widget
    "syntax-scheme",  # named SYNTAX_SCHEMES entry for token-level highlighting
})
```

In `validate_skin_payload`, change:

```python
# Before
for name, value in cv.items():
    _validate_hex(f"{source}.component_vars.{name}", value)

# After
for name, value in cv.items():
    if name in _NON_HEX_COMPONENT_VARS:
        continue  # string-valued config keys; not hex colors
    _validate_hex(f"{source}.component_vars.{name}", value)
```

### Behavior table

| `component_vars` entry | Before fix | After fix |
|---|---|---|
| `cursor-color: '#FF0000'` | pass | pass |
| `syntax-theme: 'catppuccin'` | `SkinValidationError` | pass |
| `syntax-scheme: 'monokai'` | `SkinValidationError` | pass |
| `cursor-color: 'not-hex'` | `SkinValidationError` | `SkinValidationError` |
| `syntax-theme: '#FF0000'` | `SkinValidationError` (non-hex skipped) | pass (allowlisted, no hex check) |

Note: allowlisted keys are not hex-validated even if a hex string is provided — acceptable, since the validator's job is to reject bad colors, not enforce schema type for known string fields.

### Tests (5)

- `test_validate_allows_syntax_theme_string` — `validate_skin_payload({"component_vars": {"syntax-theme": "catppuccin"}}, warn_missing=False)` must not raise
- `test_validate_allows_syntax_scheme_string` — same for `"syntax-scheme": "monokai"`
- `test_validate_still_rejects_bad_hex` — `cursor-color: "not-hex"` still raises `SkinValidationError`
- `test_bundled_skins_load_without_validation_error` — for each YAML in `skins/`, call `load_skin_full(path)` and `validate_skin_payload({"component_vars": cv}, warn_missing=False)` — must not raise
- `test_non_hex_set_contains_expected_keys` — `_NON_HEX_COMPONENT_VARS` contains `"syntax-theme"` and `"syntax-scheme"`

---

## SYN-2 — `SkinColors.syntax_scheme` field + `resolve_syntax_palette()` method

### Problem

`SkinColors` (`body_renderers/_grammar.py`) has `syntax_theme: str` for pygments but no way for a renderer to get the SYNTAX_SCHEMES token palette for the active YAML skin. Renderers that do token-level highlighting (e.g. future DiffRenderer, CodeRenderer) have no path from skin → palette dict.

`syntax_theme` and `syntax_scheme` are different concepts:
- `syntax_theme` — pygments theme name passed to `rich.syntax.Syntax(theme=...)`. Built in to Rich.
- `syntax_scheme` — key into `SYNTAX_SCHEMES` in `skin_engine.py`. Hermes-specific token coloring used by streaming and body renderers.

### Fix

**Step 1** — Add `syntax_scheme: str` field to `SkinColors` (frozen dataclass):

```python
@dataclass(frozen=True)
class SkinColors:
    accent: str
    muted: str
    success: str
    error: str
    warning: str
    info: str
    diff_add_bg: str
    diff_del_bg: str
    syntax_theme: str    # existing — pygments theme name
    syntax_scheme: str   # NEW — SYNTAX_SCHEMES key
```

Update `SkinColors.default()`:

```python
@classmethod
def default(cls) -> "SkinColors":
    return cls(
        ...,              # existing fields unchanged
        syntax_theme="ansi_dark",
        syntax_scheme="hermes",   # NEW
    )
```

**Step 2** — Add `resolve_syntax_palette()` method that returns the merged token palette:

```python
def resolve_syntax_palette(
    self,
    overrides: "dict[str, str] | None" = None,
) -> "dict[str, str]":
    """Return the token-level color palette for this skin.

    Merges the named SYNTAX_SCHEMES entry with any per-skin token overrides.
    Returns {} if the scheme name is unrecognised (defensive default).
    """
    from hermes_cli.skin_engine import SYNTAX_SCHEMES
    base = dict(SYNTAX_SCHEMES.get(self.syntax_scheme, {}))
    if overrides:
        base.update(overrides)
    return base
```

**Step 3** — `SkinColors.from_app` reads `syntax-scheme` from `css_vars`.

In the `from_app` classmethod, the existing non-hex bypass already handles `syntax-theme` via `if fallback == "ansi_dark" or key == "syntax-theme": return v`. Extend to also bypass for `syntax-scheme`:

```python
# Before
if fallback == "ansi_dark" or key == "syntax-theme":
    return v

# After
if key in ("syntax-theme", "syntax-scheme"):
    return v
```

And add the `syntax_scheme` field read in the `from_app` body:

```python
return cls(
    ...,                        # existing fields
    syntax_theme=_get("syntax-theme", d.syntax_theme),
    syntax_scheme=_get("syntax-scheme", d.syntax_scheme),  # NEW
)
```

### Behavior table

| css_vars `syntax-scheme` | Fallback | `colors.syntax_scheme` |
|---|---|---|
| `"catppuccin"` | — | `"catppuccin"` |
| `""` (absent) | `d.syntax_scheme` | `"hermes"` |
| `"#FF0000"` (hex passed by mistake) | returned as-is (non-hex bypass) | `"#FF0000"` (harmless, `SYNTAX_SCHEMES.get` returns `{}`) |
| `app=None` | `default()` | `"hermes"` |

`resolve_syntax_palette()` behaviour:

| `syntax_scheme` | `overrides` | Result |
|---|---|---|
| `"catppuccin"` | `None` | `dict(SYNTAX_SCHEMES["catppuccin"])` |
| `"catppuccin"` | `{"keyword": "bold red"}` | catppuccin palette with keyword overridden |
| `"unknown"` | `None` | `{}` (unknown scheme → empty, not crash) |
| `"hermes"` | `None` | `dict(SYNTAX_SCHEMES["hermes"])` |

### Tests (9)

- `test_skin_colors_has_syntax_scheme_field` — `SkinColors.default().syntax_scheme == "hermes"`
- `test_skin_colors_default_syntax_scheme_is_hermes` — same assertion from a `SkinColors.default()` instance
- `test_from_app_reads_syntax_scheme` — mock `app.get_css_variables()` returns `{"syntax-scheme": "catppuccin"}`; `SkinColors.from_app(app).syntax_scheme == "catppuccin"`
- `test_from_app_syntax_scheme_falls_back_on_missing` — `get_css_variables()` returns `{}`; `colors.syntax_scheme == "hermes"`
- `test_from_app_syntax_scheme_non_hex_bypass` — `get_css_variables()` returns `{"syntax-scheme": "tokyo-night"}`; no exception; scheme set correctly
- `test_resolve_syntax_palette_known_scheme` — `SkinColors.default().resolve_syntax_palette()` returns dict with `"keyword"` key; checks `isinstance(result, dict)` and `"keyword" in result`
- `test_resolve_syntax_palette_unknown_scheme_returns_empty` — set `syntax_scheme="nonexistent"`; `resolve_syntax_palette()` returns `{}`
- `test_resolve_syntax_palette_with_overrides` — `resolve_syntax_palette({"keyword": "bold red"})["keyword"] == "bold red"`
- `test_resolve_syntax_palette_overrides_do_not_mutate_scheme` — call twice with different overrides; confirm base palette unchanged

---

## SYN-3 — 4 bundled YAML skins: `syntax-scheme` values + scan coverage

### Problem

All 4 bundled YAML skins (`matrix`, `catppuccin`, `solarized-dark`, `tokyo-night`) have no `syntax-scheme` in their `component_vars`. `SkinColors.from_app` would fall back to `"hermes"` for all of them, giving every theme the same warm-gold token palette regardless of their actual color palette.

Additionally, the existing `test_t3_bundled_skins_cover_all_keys` test only checks required keys from `COMPONENT_VAR_DEFAULTS`. `syntax-scheme` won't be in `COMPONENT_VAR_DEFAULTS` (it's non-hex), so it must be covered by a dedicated skin scan test.

### Fix

**Step 1** — Add `syntax-scheme` to each skin's `component_vars`:

`skins/matrix.yaml`:
```yaml
component_vars:
  ...existing...
  syntax-scheme: 'hermes'
```

`skins/catppuccin.yaml`:
```yaml
component_vars:
  ...existing...
  syntax-scheme: 'catppuccin'
```

`skins/solarized-dark.yaml`:
```yaml
component_vars:
  ...existing...
  syntax-scheme: 'solarized-dark'
```

`skins/tokyo-night.yaml`:
```yaml
component_vars:
  ...existing...
  syntax-scheme: 'tokyo-night'
```

**Step 2** — Do NOT add `syntax-scheme` to `COMPONENT_VAR_DEFAULTS` (non-hex; breaks `test_defaults_as_strs_all_hex`). Do NOT add `$syntax-scheme` to `hermes.tcss` (would be orphan; breaks `test_t4_no_orphan_tcss_declarations`). The key lives only in skins and is read via `get_css_variables()` which returns `ThemeManager.css_variables` (which includes `_component_vars`).

**Step 3** — Verify: `SkinColors.from_app` reads `syntax-scheme` through the `ThemeManager.css_variables` path. The mapping is:

```
skins/catppuccin.yaml  →  component_vars: {syntax-scheme: 'catppuccin'}
                       →  ThemeManager._component_vars["syntax-scheme"] = "catppuccin"
                       →  ThemeManager.css_variables → {"syntax-scheme": "catppuccin", ...}
                       →  HermesApp.get_css_variables() → {"syntax-scheme": "catppuccin", ...}
                       →  SkinColors.from_app(app).syntax_scheme == "catppuccin"
```

### Behavior table

| Skin | `syntax-scheme` | `resolve_syntax_palette()` keyword color |
|---|---|---|
| `matrix` | `hermes` | `"bold #E8A838"` |
| `catppuccin` | `catppuccin` | `"bold #CBA6F7"` |
| `solarized-dark` | `solarized-dark` | `"bold #268BD2"` |
| `tokyo-night` | `tokyo-night` | `"bold #BB9AF7"` |

### Tests (8)

- `test_all_bundled_skins_have_syntax_scheme` — `scan_bundled_skins()` result: every skin has `"syntax-scheme"` in its key set (using `scan_skin_keys`)
- `test_catppuccin_syntax_scheme_is_catppuccin` — load `skins/catppuccin.yaml` via `load_skin_full`; `component_vars["syntax-scheme"] == "catppuccin"`
- `test_tokyo_night_syntax_scheme_is_tokyo_night` — same for `skins/tokyo-night.yaml`
- `test_solarized_dark_syntax_scheme_is_solarized_dark` — same for `skins/solarized-dark.yaml`
- `test_matrix_syntax_scheme_is_hermes` — same for `skins/matrix.yaml`
- `test_bundled_skin_scheme_resolves_to_known_palette` — for each of 4 skins: load `component_vars["syntax-scheme"]`; assert it's a key in `SYNTAX_SCHEMES`
- `test_syntax_scheme_not_in_component_var_defaults` — `"syntax-scheme" not in COMPONENT_VAR_DEFAULTS` (guard against future accidental addition)
- `test_syntax_scheme_in_non_hex_allowlist` — `"syntax-scheme" in _NON_HEX_COMPONENT_VARS`

---

## Implementation order

1. **SYN-1** first — fixes the latent `validate_skin_payload` bug; must land before SYN-3's bundled-skin load test
2. **SYN-2** second — `SkinColors` field + method; self-contained, no skin file deps
3. **SYN-3** last — edits 4 YAML skins + scan test; depends on SYN-1 (validation passes) and SYN-2 (field exists)

---

## Test file layout

```python
# tests/tui/test_skin_palette.py

class TestValidateNonHexAllowlist:   # 5 tests — SYN-1
class TestSkinColorsSyntaxScheme:    # 9 tests — SYN-2
class TestBundledSkinsSyntaxScheme:  # 8 tests — SYN-3
# Total: 22 tests
```

All tests are pure-unit. `TestBundledSkinsSyntaxScheme` reads actual YAML files via `load_skin_full` (no Textual app needed — these are plain dict reads).
