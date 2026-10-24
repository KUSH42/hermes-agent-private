# TAUD-10 — TCSS Literal / Python Default Alignment Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** SKIN-1, SKIN-2, SKIN-3, SKIN-5, SKIN-6
**Test file:** `tests/tui/test_tcss_python_alignment.py`
**Estimated tests:** 9

---

## Summary

The TUI maintains two parallel sources of truth for component vars: TCSS literal declarations (`hermes.tcss` `$var: ...;`) and Python `COMPONENT_VAR_DEFAULTS` (`theme_manager.py`). When they disagree, the TCSS literal wins at parse-time and again on every `refresh_css`; the Python value is only seen if `get_css_variables()` injects it. This audit found three live drifts (SKIN-1, SKIN-2), one var declared only in Python (SKIN-5, parse-time crash hazard), one purely-decorative TCSS decl (SKIN-3), and a validator hole (SKIN-6).

This spec aligns the values, adds the missing TCSS literals, decides the fate of decorative-only vars, type-checks non-hex vars, and adds a drift gate.

---

## SKIN-1 — `$tool-glyph-mcp` glyph-vs-hex contradiction

### Problem

`hermes.tcss:39`: `$tool-glyph-mcp: "󰡨";` — a Nerd Font glyph string.
`theme_manager.py:366`: `"tool-glyph-mcp": "#9b59b6"` — a hex color.

The name says "glyph". The TCSS value is the actual MCP Nerd Font icon. The Python default is a color hex, which contradicts the TCSS declaration and will never be rendered (TCSS wins at parse time).

### Fix

**`theme_manager.py:366`**: Change the `COMPONENT_VAR_DEFAULTS` entry value from `"#9b59b6"` to the glyph string `"󰡨"` so Python and TCSS agree. Do NOT delete the entry — it must remain in `COMPONENT_VAR_DEFAULTS` so skin authors can override it via `component_vars`.

**`theme_manager.py:156`**: Add `"tool-glyph-mcp"` to `_NON_HEX_COMPONENT_VARS` so the hex validator skips it:

```python
_NON_HEX_COMPONENT_VARS: frozenset[str] = frozenset({
    "syntax-theme",
    "syntax-scheme",
    "tool-header-max-gap",
    "thinking-hue-shift-speed",
    "tool-glyph-mcp",
})
```

No import changes required. The existing `validate_skin_payload` logic at line 182 already handles `_NON_HEX_COMPONENT_VARS` members by requiring them to be strings — the glyph value satisfies this.

### Behavior table

| Location | Before | After |
|----------|--------|-------|
| `COMPONENT_VAR_DEFAULTS["tool-glyph-mcp"]` | `"#9b59b6"` | `"󰡨"` |
| `_NON_HEX_COMPONENT_VARS` | absent | present |
| Hex validator on this key | raises (hex check) | passes (non-hex skip) |

### Tests (1)

- `test_tool_glyph_mcp_is_non_hex_var` — assert `"tool-glyph-mcp" in _NON_HEX_COMPONENT_VARS` and `COMPONENT_VAR_DEFAULTS["tool-glyph-mcp"]` is a non-hex string (`"󰡨"`), not a hex color. WHY: prevents silent TCSS-beats-Python override where the skin author's color override would have no visual effect.

---

## SKIN-2 — `cursor-placeholder` literal drift

### Problem

`hermes.tcss:79`: `$cursor-placeholder: #8a8a8a;` (higher contrast)
`theme_manager.py:241`: `"cursor-placeholder": "#555555"` (lower contrast, incorrect)

The TCSS literal wins at parse time; the Python value is injected via `get_css_variables()` but overrides only work after mount. Any skin that doesn't set this key sees `#8a8a8a` on first render, then `#555555` after mount — a flash.

### Fix

**`theme_manager.py:241`**: Change `"#555555"` → `"#8a8a8a"` so both sources agree on the higher-contrast value.

No TCSS change needed — `hermes.tcss:79` already has the correct value.

### Tests (1)

- `test_cursor_placeholder_aligned` — assert `COMPONENT_VAR_DEFAULTS["cursor-placeholder"] == "#8a8a8a"`. WHY: prevents the first-render flash caused by Python injecting a different value than the TCSS parse-time literal.

---

## SKIN-3 — `$nameplate-{idle,active}-color` decorative-only TCSS decls

### Problem

`hermes.tcss:1079-1084` contains:

```css
/* NOTE: $nameplate-idle-color is NOT runtime-read by Python ... */
$nameplate-idle-color: #888888;
/* NOTE: $nameplate-active-color is NOT runtime-read by Python ... */
$nameplate-active-color: #7b68ee;
```

The comments admit these are "documentation hints for skin authors only". `AssistantNameplate` reads colors at runtime via `_lerp_hex` (using `COMPONENT_VAR_DEFAULTS`, not TCSS parsing). Skin authors who set these vars get no visual change — the declarations are misleading.

Note: `$nameplate-decrypt-color: #00ff41;` at line 1085 and `$accent-interactive: #00bcd4;` at line 1086 are separate and must NOT be deleted.

### Fix

**`hermes.tcss:1079-1084`**: Delete the 6-line block (two multi-line comments + two declaration lines) exactly:

```
/* NOTE: $nameplate-idle-color is NOT runtime-read by Python (C-2 fix uses _lerp_hex at mount).
   Left here as a documentation hint for skin authors only. */
$nameplate-idle-color: #888888;
/* NOTE: $nameplate-active-color is NOT runtime-read by Python (C-5 fix uses accent hex at mount).
   Left here as a documentation hint for skin authors only. */
$nameplate-active-color: #7b68ee;
```

Keep entries in `COMPONENT_VAR_DEFAULTS`: `nameplate-active-color` is read at runtime via `css_vars.get("nameplate-active-color")` in `nameplate.py:154`; `nameplate-idle-color` drives `_lerp_hex` calculations at mount. Both are injected into `get_css_variables()` from `COMPONENT_VAR_DEFAULTS` and must remain there for skin overrides to take effect.

### Tests (1)

- `test_nameplate_color_python_only` — assert the raw text of `hermes.tcss` does NOT contain `$nameplate-idle-color` or `$nameplate-active-color`; assert `"nameplate-idle-color"` and `"nameplate-active-color"` remain in `COMPONENT_VAR_DEFAULTS`; assert `"nameplate-decrypt-color"` is still declared in `hermes.tcss` (regression guard that the adjacent decl was not accidentally deleted). WHY: decorative-only TCSS decls create false affordance — skin authors waste time overriding vars that have no effect.

---

## SKIN-5 — Missing TCSS literals for `drawbraille-fg`, `rule-streaming-color`, `rule-settled-color`

### Problem

These three keys exist in `COMPONENT_VAR_DEFAULTS` (and are referenced in widget code) but have NO `$var:` declaration in `hermes.tcss`. Textual raises a parse-time error when a `$var` reference appears in a selector/rule without a prior declaration. Any skin that omits them triggers a crash.

Current `COMPONENT_VAR_DEFAULTS` values (source of truth for the TCSS values to add):
- `"drawbraille-fg": "#00d7ff"` (`theme_manager.py:293`)
- `"rule-streaming-color": "#5f87d7"` (`theme_manager.py:276`)
- `"rule-settled-color": "#4a7aaa"` (`theme_manager.py:277`)

### Fix

Add the following three declarations to the top declaration block in `hermes.tcss`, after the existing `$drawbraille-canvas-color: #00d7ff;` declaration (currently at line 95) and before the `$primary-darken-3` declaration:

```css
$drawbraille-fg: #00d7ff;
$rule-streaming-color: #5f87d7;
$rule-settled-color: #4a7aaa;
```

Values mirror the current `COMPONENT_VAR_DEFAULTS` entries exactly.

### Tests (1)

- `test_tcss_parse_time_vars_declared` — for every key in `COMPONENT_VAR_DEFAULTS`, assert it appears as `$<key>:` in `hermes.tcss` OR is in `_NON_HEX_COMPONENT_VARS` OR is in the local skip set `_PYTHON_ONLY = {"nameplate-idle-color", "nameplate-active-color"}`. The skip set covers vars that are injected at runtime via `get_css_variables()` but have no TCSS `$var:` literal (e.g., because the TCSS decl is a misleading no-op that SKIN-3 deletes). WHY: a missing TCSS declaration causes a Textual parse-time crash on any skin that uses the var in a selector; the skip set prevents false failures for legitimately Python-only vars.

---

## SKIN-6 — Type-check non-hex vars in `validate_skin_payload`

### Problem

`theme_manager.py:182-187`: The existing `validate_skin_payload` skips hex checking for `_NON_HEX_COMPONENT_VARS` members, but only enforces `isinstance(value, str)`. Keys like `"tool-header-max-gap"` (int) and `"thinking-hue-shift-speed"` (float) are not validated for their actual expected type — a skin author can pass `"potato"` for a gap value and get a runtime error far from the source.

### Fix

**File:** `hermes_cli/tui/theme_manager.py`

**Step 1 — Add `Callable` to the existing import** at line 88:

```python
from typing import Any, Callable, TYPE_CHECKING
```

**Step 2 — Add `_NON_HEX_TYPES` dict** immediately after the `_NON_HEX_COMPONENT_VARS` declaration (after line 156):

```python
# Per-key type coercion map for non-hex component vars.
# Each value is the expected constructor; validate_skin_payload uses it
# to catch type mismatches before they surface as runtime errors.
_NON_HEX_TYPES: dict[str, Callable[[Any], Any]] = {
    "tool-header-max-gap": int,
    "thinking-hue-shift-speed": float,
    "syntax-theme": str,
    "syntax-scheme": str,
    "tool-glyph-mcp": str,
}
```

**Step 3 — Extend `validate_skin_payload`**: Replace the entire `for name, value in cv.items():` loop (currently lines 181-188, which spans the loop header, the inner `if name in _NON_HEX_COMPONENT_VARS` block with the `isinstance` check, and the final `_validate_hex` call) with:

```python
    for name, value in cv.items():
        if name in _NON_HEX_COMPONENT_VARS:
            expected_ctor = _NON_HEX_TYPES.get(name, str)
            try:
                expected_ctor(value)
            except (ValueError, TypeError) as exc:
                raise SkinValidationError(
                    f"{source}.component_vars[{name!r}] must be coercible to"
                    f" {expected_ctor.__name__}, got {value!r}"
                ) from exc
            if expected_ctor is str and not value:
                raise SkinValidationError(
                    f"{source}.component_vars[{name!r}] must be non-empty str"
                )
            continue
        _validate_hex(f"{source}.component_vars.{name}", value)
```

The outer `for` loop header is identical; the inner `if` branch replaces the old `isinstance` check with the coercion-based check; the final `_validate_hex` call is unchanged. No other call sites of `validate_skin_payload` need changes (it is only called at `theme_manager.py:476` and `theme_manager.py:771`, both passing through the same path).

### Behavior table

| Key | Skin value | Expected type | Result |
|-----|-----------|---------------|--------|
| `tool-header-max-gap` | `"4"` | `int` | accepted (coercible) |
| `tool-header-max-gap` | `4` | `int` | accepted |
| `tool-header-max-gap` | `"potato"` | `int` | `SkinValidationError` |
| `thinking-hue-shift-speed` | `"0.5"` | `float` | accepted |
| `thinking-hue-shift-speed` | `"fast"` | `float` | `SkinValidationError` |
| `syntax-theme` | `"monokai"` | `str` | accepted |
| `syntax-theme` | `""` | `str` | `SkinValidationError` (empty) |
| `tool-glyph-mcp` | `"󰡨"` | `str` | accepted |
| `tool-glyph-mcp` | `""` | `str` | `SkinValidationError` (empty) |

### Tests (3)

- `test_validate_rejects_non_int_tool_header_max_gap` — payload with `"tool-header-max-gap": "potato"` raises `SkinValidationError`. WHY: non-coercible value would cause a silent runtime crash when the gap is used in layout math.
- `test_validate_accepts_int_tool_header_max_gap` — `"tool-header-max-gap": "4"` and `"tool-header-max-gap": 4` both pass without error. WHY: both string-encoded and native-int forms are valid skin YAML representations.
- `test_validate_rejects_empty_syntax_theme` — payload with `"syntax-theme": ""` raises `SkinValidationError`. WHY: empty string is not a valid Pygments theme name and causes a downstream lookup failure.

---

## Drift gate

### Problem

No automated gate exists to catch future TCSS/Python drift after this spec is implemented. A developer can change `COMPONENT_VAR_DEFAULTS` without updating `hermes.tcss`, and the drift goes unnoticed until a user hits a parse-time crash.

`hermes.tcss` does NOT have the `GENERATED` marker block (the one produced by `python -m hermes_cli.tui.build_skin_vars`), so the existing `_cli_check()` function cannot be used as the gate — it checks for that block and would always fail on this codebase.

### Fix

**File:** `hermes_cli/tui/build_skin_vars.py`

Add a new module-level constant `_PYTHON_ONLY_COMPONENT_VARS` and a zero-argument function `_check_drift()` that compares individual TCSS `$var:` literal values against `COMPONENT_VAR_DEFAULTS` directly, using the existing `scan_tcss_declarations()` scanner. Add both immediately before the `# CLI` comment block that precedes `main()` (i.e., after `write_docstring`):

```python
# Keys in COMPONENT_VAR_DEFAULTS that have no TCSS $var: literal by design.
# These are injected at runtime via get_css_variables() from COMPONENT_VAR_DEFAULTS
# but the TCSS declaration is a no-op (SKIN-3 deletes the misleading decls).
_PYTHON_ONLY_COMPONENT_VARS: frozenset[str] = frozenset({
    "nameplate-idle-color",
    "nameplate-active-color",
})

def _check_drift() -> list[str]:
    """Return a list of drift descriptions, or [] if everything is in sync.

    Compares each hex key in COMPONENT_VAR_DEFAULTS against its $var: literal
    value in hermes.tcss. Keys in _NON_HEX_COMPONENT_VARS or
    _PYTHON_ONLY_COMPONENT_VARS are skipped (non-hex or legitimately have no
    TCSS literal).

    Used by the test suite to guard against edit-one-file-forget-the-other bugs.
    Does NOT require the GENERATED block marker to be present.
    """
    from hermes_cli.tui.theme_manager import (
        COMPONENT_VAR_DEFAULTS as _defaults,
        _NON_HEX_COMPONENT_VARS as _skip,
    )
    tcss_decls = scan_tcss_declarations()
    drifts: list[str] = []
    for name, raw in _defaults.items():
        if name in _skip or name in _PYTHON_ONLY_COMPONENT_VARS:
            continue
        py_val = _default_of(raw).strip().lower()
        tcss_val = tcss_decls.get(name, "").strip().lower()
        if not tcss_val:
            drifts.append(f"DRIFT: {name!r} has no $var: declaration in hermes.tcss")
        elif tcss_val != py_val:
            drifts.append(
                f"DRIFT: {name!r} Python={py_val!r} vs TCSS={tcss_val!r}"
            )
    return drifts
```

`scan_tcss_declarations()` and `_default_of()` are already defined in `build_skin_vars.py`; no new imports needed. `_PYTHON_ONLY_COMPONENT_VARS` is a new module-level constant added in the same file immediately before `_check_drift()`.

### Tests (1)

- `test_no_tcss_python_drift` — calls `_check_drift()` and asserts the result is an empty list. WHY: catches COMPONENT_VAR_DEFAULTS edits that were not reflected in hermes.tcss, preventing silent parse-time crashes on skin load.

```python
def test_no_tcss_python_drift():
    """Every hex $var in hermes.tcss must equal COMPONENT_VAR_DEFAULTS[name]."""
    from hermes_cli.tui.build_skin_vars import _check_drift
    drifts = _check_drift()
    assert drifts == [], f"TCSS / Python drift:\n" + "\n".join(drifts)
```

---

## Implementation order

1. **SKIN-2** (mechanical value fix, no dependencies) — change `cursor-placeholder` Python default to `#8a8a8a`.
2. **SKIN-5** (add 3 missing TCSS literals) — no Python changes; purely additive.
3. **SKIN-1** (fix `tool-glyph-mcp`) — update `COMPONENT_VAR_DEFAULTS` value to glyph string and add to `_NON_HEX_COMPONENT_VARS`; TCSS declaration already exists at line 39, so no TCSS change needed here.
4. **SKIN-3** (delete decorative decls) — TCSS-only deletion; no Python changes.
5. **SKIN-6** (validator extension) — add `Callable` import, `_NON_HEX_TYPES` dict, and extend `validate_skin_payload`; must follow SKIN-1 so `tool-glyph-mcp` is already in `_NON_HEX_COMPONENT_VARS`.
6. **Drift gate** (add `_PYTHON_ONLY_COMPONENT_VARS` constant and `_check_drift` to `build_skin_vars.py`, add `test_no_tcss_python_drift`) — must be last so all TCSS/Python values are already aligned when the gate runs.

---

## Test file layout

```python
# tests/tui/test_tcss_python_alignment.py

class TestSkin1GlyphMcp:           # 1 test
    def test_tool_glyph_mcp_is_non_hex_var(self): ...

class TestSkin2CursorPlaceholder:   # 1 test
    def test_cursor_placeholder_aligned(self): ...

class TestSkin3NameplateDecorativeDecls:  # 1 test
    def test_nameplate_color_python_only(self): ...

class TestSkin5MissingTcssLiterals:  # 1 test
    def test_tcss_parse_time_vars_declared(self): ...

class TestSkin6NonHexTypeCheck:     # 3 tests
    def test_validate_rejects_non_int_tool_header_max_gap(self): ...
    def test_validate_accepts_int_tool_header_max_gap(self): ...
    def test_validate_rejects_empty_syntax_theme(self): ...

class TestDriftGate:                # 1 test
    def test_no_tcss_python_drift(self): ...

# Total: 9 tests
# No full app runs required. Tests read hermes.tcss from disk and import
# theme_manager / build_skin_vars directly. Use types.SimpleNamespace for
# payload construction in validator tests.
```
