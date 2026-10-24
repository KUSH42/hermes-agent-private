# TUI Spec 12 — Skin correctness + drift gate expansion

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (SKN-1..SKN-17)
**Severity:** HIGH (SKN-1..5); MED (SKN-6..11); LOW (SKN-12..17)
**Test file:** `tests/tui/test_skin_correctness.py`
**Estimated tests:** 20

---

## Summary

Fixes 5 HIGH skin correctness bugs (wrong hex stored as glyph, dead fields on
CategoryDefaults, hardcoded hex in DEFAULT_CSS, missing required component_vars
in all bundled skins, nameplate-hint-row widget mismatch) plus 12 MED/LOW
drift-gate and cleanup issues.  The overarching theme is a single-source-of-truth
tightening: glyphs live in Python literals, not skin YAML; border colors live in
COMPONENT_VAR_DEFAULTS, not DEFAULT_CSS; TCSS vars with no Python defaults are
either added or deleted.

---

## SKN-1 — tool-glyph-mcp stored as hex color in all bundled skins

### Problem

All 11 bundled skins set `tool-glyph-mcp: '#9b59b6'` in their `component_vars`
block.  `tool-glyph-mcp` is declared in `_NON_HEX_COMPONENT_VARS` (type: `str`)
and in `COMPONENT_VAR_DEFAULTS` with value `"󰡨"` (a Nerd Font glyph).  The skin
overrides the glyph with a hex color string `#9b59b6`; any consumer reading the
glyph from the skin will render the literal text `#9b59b6` instead of the icon.

Affected skins (`hermes_cli/skins/*/DESIGN.md`): ares, catppuccin, charizard,
hermes, matrix, mono, poseidon, sisyphus, slate, solarized-dark, tokyo-night.

### Fix

1. Remove the `tool-glyph-mcp: '#9b59b6'` line from the `component-vars` block
   in each of the 11 affected `DESIGN.md` files.  The glyph default `"󰡨"` in
   `COMPONENT_VAR_DEFAULTS` already provides the correct value.

2. Tighten validation in `theme_manager.validate_skin_payload`: for keys whose
   `_NON_HEX_TYPES` entry is `str` (i.e. glyph-typed keys), reject values that
   match `^#[0-9a-fA-F]{3,8}$` with a `SkinValidationError` (not a warning):

```python
# theme_manager.py — inside validate_skin_payload, after the type-coercion block
if expected_ctor is str:
    import re as _re
    _HEX_LIKE = _re.compile(r'^#[0-9a-fA-F]{3,8}$')
    if _HEX_LIKE.match(value):
        raise SkinValidationError(
            f"{source}.component_vars[{name!r}] is a glyph key; "
            f"got hex color {value!r} — store the Unicode character directly"
        )
```

### Behavior table

| Key type | Value | Result |
|----------|-------|--------|
| glyph (`str`) | `"󰡨"` (Unicode glyph) | accepted |
| glyph (`str`) | `"#9b59b6"` (hex color) | SkinValidationError |
| glyph (`str`) | `"catppuccin"` (scheme name) | accepted (non-hex str) |
| hex color | `"#9b59b6"` | accepted (goes through `_validate_hex`) |

### Tests (2)

- `test_skn1_glyph_hex_rejected` — assert `validate_skin_payload({"component_vars": {"tool-glyph-mcp": "#9b59b6"}})` raises `SkinValidationError` with message containing "glyph key".
- `test_skn1_glyph_unicode_accepted` — assert `validate_skin_payload({"component_vars": {"tool-glyph-mcp": "󰡨"}})` does not raise.

---

## SKN-2 — `accent_var` / `glyph_var` fields dead in CategoryDefaults

### Problem

`CategoryDefaults` (`tool_category.py:39-46`) declares `accent_var: str` and
`glyph_var: str`.  No code outside `tool_category.py` reads `.accent_var` or
`.glyph_var` from any `CategoryDefaults` instance (grep confirms zero callers).
The fields were introduced for a planned TCSS routing that was never wired.
The `result_parser: str` field is also never read outside the module.

Keeping dead fields on a frozen dataclass increases cognitive surface and invites
future misuse.

### Fix

Delete `accent_var`, `glyph_var`, and `result_parser` from the `CategoryDefaults`
dataclass definition (`tool_category.py:41-44`) and from all 9 entries in
`_CATEGORY_DEFAULTS` (`tool_category.py:53-63`).  Confirm no external call sites
before deleting (grep `\.accent_var\|\.glyph_var\|\.result_parser`).

After deletion the dataclass becomes:

```python
@dataclass(frozen=True, slots=True)
class CategoryDefaults:
    ascii_fallback: str
    default_collapsed_lines: int
    icon_nf: str = ""
```

Update `_CATEGORY_DEFAULTS` entries accordingly.  Current constructor signature
is `CategoryDefaults(accent_var, glyph_var, ascii_fallback, result_parser,
default_collapsed_lines, icon_nf=...)`.  After deletion the first positional
argument becomes `ascii_fallback`.  Example before/after for the FILE row:

```python
# Before:
ToolCategory.FILE: CategoryDefaults("tool-file-accent", "tool-glyph-file", "F", "file_result", 15, icon_nf=""),
# After:
ToolCategory.FILE: CategoryDefaults("F", 15, icon_nf=""),
```

Apply the same pattern to all 9 rows.

### Tests (1)

- `test_skn2_no_accent_var_field` — assert `CategoryDefaults` does not have
  an `accent_var` attribute: `not hasattr(CategoryDefaults("F", 10), "accent_var")`.

---

## SKN-3 — PaneContainer.DEFAULT_CSS hardcodes hex colors

### Problem

`widgets/pane_container.py:18,21` (`DEFAULT_CSS`) contains:
```css
border: round #333333;
border: round #5f87d7;
```
These bypass the skin system.  When the user loads a custom skin, the pane
borders remain fixed at these values.  The skinnable equivalents already exist:
`$pane-border` (`COMPONENT_VAR_DEFAULTS["pane-border"] = "#333333"`) and
`$pane-border-focused` (`COMPONENT_VAR_DEFAULTS["pane-border-focused"] = "#5f87d7"`).

### Fix

Replace the two hardcoded hex literals with TCSS variable references:

```python
DEFAULT_CSS = """
PaneContainer {
    border: round $pane-border;
}
PaneContainer:focus-within {
    border: round $pane-border-focused;
}
"""
```

Also extend `_scan_hardcoded_border_hex` in `build_skin_vars.py` to walk
`DEFAULT_CSS = """..."""` triple-string literals in all `.py` files under
`hermes_cli/tui/`, not just `hermes.tcss`.  The scan should:
1. Find all files with a `DEFAULT_CSS` triple-string attribute.
2. Extract the content between the triple-quote delimiters.
3. Apply the same `border[^:]*:` + `#[0-9a-fA-F]{3,6}` check already used for
   `hermes.tcss`.

This prevents future regressions when new widgets are added.

### Tests (2)

- `test_skn3_pane_container_no_hex` — assert `PaneContainer.DEFAULT_CSS`
  contains no match for `#[0-9a-fA-F]{6}`.
- `test_skn3_drift_gate_walks_py` — call the extended `_scan_hardcoded_border_hex`
  (or a new `_scan_default_css_hex` function) on the project tree; assert returns
  `[]` after the fix is applied.

---

## SKN-4 — All bundled skins missing required component_vars keys

### Problem

`COMPONENT_VAR_DEFAULTS` requires `drawbraille-fg`, `rule-settled-color`,
`rule-streaming-color`, `sub-agent-border`, and `user-accent`.  None of the
11 bundled skins define `drawbraille-fg`, `rule-settled-color`, or
`rule-streaming-color` (grep confirms 0 matches).  `sub-agent-border` and
`user-accent` are also absent from most skins.  Each missing key causes a
`UserWarning` on skin load.

Affected skins: all 11 in `hermes_cli/skins/` (ares, catppuccin, charizard,
hermes, matrix, mono, poseidon, sisyphus, slate, solarized-dark, tokyo-night).

### Fix

For each of the 11 bundled `DESIGN.md` files, add the 5 missing keys to the
`x-hermes.component-vars:` block with per-skin appropriate hex values.
Reference values (using TCSS defaults as inspiration):

| Key | Default hex | Per-skin guidance |
|-----|-------------|-------------------|
| `drawbraille-fg` | `#00d7ff` | bright accent; cyan for dark skins |
| `rule-settled-color` | `#4a7aaa` | muted accent; steel-blue for dark skins |
| `rule-streaming-color` | `#5f87d7` | streaming brand; sky-blue for dark skins |
| `sub-agent-border` | `#666666` | neutral mid-grey for dark skins |
| `user-accent` | `#888888` | already present in matrix/catppuccin; add to others |

Keys that are already present in a given skin (e.g. `user-accent` in catppuccin
and matrix) should not be duplicated.

After adding the keys, run `validate_skin_payload` (or `fill_skin`) in CI to
confirm zero `UserWarning` emissions.

### Tests (2)

- `test_skn4_bundled_skins_no_missing_keys` — for each `DESIGN.md` in
  `hermes_cli/skins/`, parse `x-hermes.component-vars` and assert all 5 keys
  are present; use `warnings.catch_warnings(record=True)` to assert no
  `UserWarning` emitted.
- `test_skn4_validate_no_warnings` — call `validate_skin_payload(payload,
  warn_missing=True)` on a fully-populated payload; assert `warnings.warn` is
  not called.

---

## SKN-5 — `#nameplate-hint-row` widget does not exist in compose

### Problem

`hermes.tcss:266-275` defines a `#nameplate-hint-row` block with height/layout
rules, and `hermes.tcss:789` references `HermesApp.density-compact
#nameplate-hint-row AssistantNameplate`.  `test_bottom_chrome_consolidation.py:38`
asserts `Horizontal(id="nameplate-hint-row")` exists in `app.py:compose()`.

Inspecting `app.py:758-766` shows `AssistantNameplate` and `HintBar` are yielded
as bare siblings — **not** wrapped in a `Horizontal(id="nameplate-hint-row")`.
The wrapper was never added, so all four CSS rules targeting `#nameplate-hint-row`
are dead and the test is asserting an invariant that is false.

Decision: the test is wrong and the CSS wrapper was never implemented.  There is
no UX reason to wrap `AssistantNameplate` and `HintBar` in an extra `Horizontal`
container; the existing sibling layout works correctly.

### Fix

1. Delete the 4 CSS rules in `hermes.tcss` that reference `#nameplate-hint-row`
   (lines 266-275 and line 789).

2. In `test_bottom_chrome_consolidation.py`, delete the `TestNameplateHintMerge`
   class (~6 BD-1 tests that assert the non-existent wrapper).  Keep
   `TestSessionInlineIndicator` (~6 BD-2 tests for `SessionBar` CSS, session
   bindings, and `StatusBar.render()` session label — these are independent of
   the nameplate wrapper).

Do **not** add the `Horizontal` wrapper to compose.  The wrapper adds a DOM node
with no UX benefit and would require re-verifying all existing nameplate tests.

### Tests (1)

- `test_skn5_no_nameplate_hint_row_in_tcss` — assert `"#nameplate-hint-row"`
  does not appear in `hermes.tcss` content after the deletion.

---

## SKN-6 — completion_list.py has two mismatched fallback colors

### Problem

`completion_list.py:126`: `self._style_empty: Style = Style(bgcolor="#2A2000")`
`completion_list.py:154`: `css.get("completion-empty-bg", "#2A2000")`

Both use `#2A2000` (dark brownish) but `COMPONENT_VAR_DEFAULTS["completion-empty-bg"]
= "#2A2A2A"` (dark grey) and `hermes.tcss:94` declares `$completion-empty-bg: #2A2A2A`.
When the skin omits this key, both Python fallbacks render a visually distinct
brownish tint instead of the neutral grey the skin designer intended.

### Fix

Add a module-level import at the top of `completion_list.py`:

```python
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS
```

Then replace both hardcoded fallbacks:

```python
# line 126 (inside __init__):
self._style_empty: Style = Style(bgcolor=_CVARS["completion-empty-bg"])

# line 154 (inside _sync_skin_colors or equivalent):
empty_bg = css.get("completion-empty-bg", _CVARS["completion-empty-bg"])
```

This ensures a single source of truth.  If the skin key is renamed or its
default changes, both sites update automatically.

### Tests (1)

- `test_skn6_empty_bg_default_matches_cvars` — assert the default value at
  `completion_list.py:154` (when no CSS var is provided) equals
  `COMPONENT_VAR_DEFAULTS["completion-empty-bg"]`.

---

## SKN-7 — `$completion-empty-bg` and `$user-echo-bullet-color` are Python-only vars in TCSS

### Problem

`hermes.tcss:94` declares `$completion-empty-bg: #2A2A2A;` and
`hermes.tcss:124` declares `$user-echo-bullet-color: #FFBF00;`.
Neither var is referenced by any TCSS selector (`grep '\$completion-empty-bg'`
and `grep '\$user-echo-bullet-color'` in `hermes.tcss` find only the declaration
lines).  Both values are consumed directly from Python via
`css.get(...)` / `COMPONENT_VAR_DEFAULTS`.  The orphan declarations cause the
inverse drift gate to flag them as Python-only (they have TCSS decls but no
TCSS usage), and they mislead readers into thinking a TCSS selector consumes them.

### Fix

Option (a) — recommended: delete both orphan declaration lines from `hermes.tcss`
and add both keys to `_PYTHON_ONLY_COMPONENT_VARS` in `build_skin_vars.py`:

```python
_PYTHON_ONLY_COMPONENT_VARS: frozenset[str] = frozenset({
    "nameplate-idle-color",
    "nameplate-active-color",
    "completion-empty-bg",        # consumed via Python css.get() only
    "user-echo-bullet-color",     # consumed via Python css.get() only
})
```

This tells the forward drift gate to skip requiring a TCSS `$var:` declaration
for these keys.

### Tests (1)

- `test_skn7_python_only_vars_not_in_tcss` — assert neither
  `"$completion-empty-bg"` nor `"$user-echo-bullet-color"` appears in the
  `hermes.tcss` content after the fix.

---

## SKN-8 — Dead TCSS selectors

### Problem

The following TCSS selectors in `hermes.tcss` have no Python producer:

| Selector | Line | Evidence of no producer |
|----------|------|------------------------|
| `VirtualCompletionList > .completion--row-selected` | 524 | `completion_list.py` uses `render_line()` + `_selected_style` attribute; no `add_class("completion--row-selected")` anywhere in the codebase |
| `.error-banner` | 940 | no `classes="error-banner"` or `add_class("error-banner")` in any `.py` file; dismiss logic targets `footer-remediation--error` class, not `.error-banner` |
| `ToolPanel.group-hidden` | 968 | no `add_class("group-hidden")` or `classes="group-hidden"` in any `.py` file |
| `InputSection > #input-content` | 1145 | `InputSection` widget class is never instantiated in any `.py` file |

Note: `.hint-row` (`ToolPanel.--minified .hint-row` at line 960) is **not**
dead — `_child.py:41` creates `Static("", classes="--focus-hint")` but the TCSS
selector targets `.hint-row` (a different class name).  This is a class-name
mismatch bug rather than a dead rule; fix is out of scope for this spec (separate
bug).

Note: `.code-block-footer` (`ReasoningPanel StreamingCodeBlock .code-block-footer`
at line 254) targets a class that may be set by `StreamingCodeBlock`; verify
before deleting.  Out of scope for this spec if producer is found.

### Fix

Delete the 4 confirmed dead selectors and their associated rule blocks:
- Line 524 (`VirtualCompletionList > .completion--row-selected`)
- Lines 939-948 (`.error-banner` block including the preceding comment: `/* C1: heavier error banner */` through the closing `}`)
- Line 968 (`ToolPanel.group-hidden`)
- Line 1145 (`InputSection > #input-content`)

Before deleting `.error-banner`: confirm no dynamic `classes="error-banner"` or
`add_class("error-banner")` call was introduced since the last grep; the action
bindings in `tool_panel/_core.py:210` (`action_dismiss_error_banner`) now target
`footer-remediation--error`, not `.error-banner`.

### Tests (1)

- `test_skn8_dead_selectors_removed` — assert none of the 4 selector strings
  (`".completion--row-selected"`, `".error-banner"`, `".group-hidden"`,
  `"#input-content"`) appear in `hermes.tcss` after the fix.

---

## SKN-9 — `tool-glyph-mcp` asymmetric in COMPONENT_VAR_DEFAULTS

### Problem

`COMPONENT_VAR_DEFAULTS` contains `"tool-glyph-mcp": "󰡨"` but no other
`tool-glyph-*` keys.  This is asymmetric: for all other categories the glyph is
the static `icon_nf` literal on `_CATEGORY_DEFAULTS`.  The MCP glyph lives in
two places: `COMPONENT_VAR_DEFAULTS["tool-glyph-mcp"]` and
`_CATEGORY_DEFAULTS[ToolCategory.MCP].icon_nf` (codepoint U+F868, same glyph, different storage).

`theme_manager.py:790` already strips all `tool-glyph-*` keys from the CSS
variable dict before Textual injection, so the key never reaches a TCSS selector.
Its only purpose is as a Python-accessible glyph store — but `_CATEGORY_DEFAULTS`
already provides that.

### Fix

Delete `"tool-glyph-mcp"` from `COMPONENT_VAR_DEFAULTS` (theme_manager.py:392).
Delete `"tool-glyph-mcp"` from `_NON_HEX_COMPONENT_VARS` (theme_manager.py:163).
Delete `"tool-glyph-mcp": str` from `_NON_HEX_TYPES` (theme_manager.py:173).

Consumers that need the MCP glyph must read `_CATEGORY_DEFAULTS[ToolCategory.MCP].icon_nf`
directly.  No CSS variable consumers exist (line 790 strips glyphs).

This fix must come **after** SKN-1's validation tightening is verified: once
`tool-glyph-mcp` is removed from `_NON_HEX_COMPONENT_VARS`, skins that set
`tool-glyph-mcp: '#9b59b6'` will hit the unknown-key `UserWarning` path instead
of the new `SkinValidationError` path.  SKN-1's skin-file cleanups (remove the
hex value from all 11 DESIGN.md files) must be completed first.

### Tests (1)

- `test_skn9_tool_glyph_mcp_not_in_defaults` — assert `"tool-glyph-mcp"` not
  in `COMPONENT_VAR_DEFAULTS` after the fix.

---

## SKN-10 — `.category-unknown` runtime class has no TCSS selector

### Problem

`tool_panel/_core.py:307` calls `self.add_class(f"category-{self._category.value}")`,
which produces `category-unknown` for `ToolCategory.UNKNOWN` tools.
`hermes.tcss:880` has `ToolPanel.category-mcp.tool-panel--accent` with a muted
style, but no equivalent for `.category-unknown`.  Unknown tools receive no accent
styling, which is visually inconsistent with the MCP and vision category styling.

Note: after SKN-2 is applied, the `accent_var` field is deleted from
`CategoryDefaults`.  The `tool-unknown-accent` token name comes from what was
previously `_CATEGORY_DEFAULTS[UNKNOWN].accent_var = "tool-unknown-accent"`; this
spec captures it directly as the new `COMPONENT_VAR_DEFAULTS` key name.

### Fix

Add to `hermes.tcss` (after the `category-mcp` rule):

```css
ToolPanel.category-unknown.tool-panel--accent { border-left: vkey $tool-unknown-accent 60%; }
```

Also add `"tool-unknown-accent": "#888888"` to `COMPONENT_VAR_DEFAULTS` in
`theme_manager.py` (neutral grey; see SKN-17 — these two fixes are linked).

### Tests (1)

- `test_skn10_category_unknown_selector_exists` — assert
  `".category-unknown"` appears in `hermes.tcss`.

---

## SKN-11 — `_INVERSE_ALLOWLIST` and `_NON_HEX_COMPONENT_VARS` are distinct lists, not duplicates

### Problem

The audit claimed these two lists are "near-duplicate" but they serve different
exemption purposes:
- `_INVERSE_ALLOWLIST` in `build_skin_vars.py:564` exempts TCSS `$var:`
  declarations that have no Python counterpart in `COMPONENT_VAR_DEFAULTS`
  (e.g. `body-indent` is a layout integer in TCSS with no skin default).
- `_NON_HEX_COMPONENT_VARS` in `theme_manager.py:157` exempts component_vars
  keys from hex-format validation (e.g. `syntax-theme` is a string, not a color).

These are orthogonal.  The real issue is that `_PYTHON_ONLY_COMPONENT_VARS` in
`build_skin_vars.py:557` is a third exemption list that serves yet another
purpose (Python-consumed vars with no TCSS declaration).  This is three separate
lists for three separate concerns — correct, but confusing.

### Fix

Add a module-level comment block in `build_skin_vars.py` above the three lists
explaining each list's purpose and how they interact:

```python
# --- Exemption lists for _check_drift() ---
#
# _PYTHON_ONLY_COMPONENT_VARS  — in COMPONENT_VAR_DEFAULTS; consumed from Python;
#                                 no $var: declaration in hermes.tcss by design.
# _INVERSE_ALLOWLIST           — declared as $var: in hermes.tcss; no entry in
#                                 COMPONENT_VAR_DEFAULTS (layout integers, not colors).
# _NON_HEX_COMPONENT_VARS      — (in theme_manager.py) in COMPONENT_VAR_DEFAULTS;
#                                 value is not a hex color; exempt from hex validation.
```

No production logic changes.  This resolves the confusion without incorrectly
merging lists that serve different contracts.

### Tests (1)

- `test_skn11_exemption_lists_disjoint` — assert `_PYTHON_ONLY_COMPONENT_VARS`,
  `_INVERSE_ALLOWLIST`, and `_NON_HEX_COMPONENT_VARS` are pairwise disjoint
  (no key appears in more than one list).

---

## SKN-12 — `_color_utils.py` hardcodes `#00d7ff` fallback in 3 places

### Problem

`_color_utils.py:57,78,80` each return/assign `"#00d7ff"` as a fallback.
`COMPONENT_VAR_DEFAULTS["drawbraille-canvas-color"] = "#00d7ff"` is already the
canonical default.  If the default changes, the 3 hardcoded fallbacks will silently
diverge.

### Fix

At module init, read the canonical default once:

```python
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS
_DRAWBRAILLE_FALLBACK: str = _CVARS["drawbraille-canvas-color"]
```

Replace all 3 `"#00d7ff"` literals in `_color_utils.py` with `_DRAWBRAILLE_FALLBACK`.

### Tests (1)

- `test_skn12_no_hardcoded_cyan` — assert `"#00d7ff"` does not appear as a
  string literal in the source of `_color_utils.py` (via `inspect.getsource`
  or file read).

---

## SKN-13 — `accent-dim` fans out to both `primary-darken-2` and `primary-darken-3`

### Problem

`skin_loader.py:46`: `"accent-dim": ("primary-darken-2", "primary-darken-3")`.
Textual derives `primary-darken-2` from `primary` automatically; injecting it
explicitly via the skin fan-out risks value divergence if `primary` changes via
another path.  The fan-out to `primary-darken-3` is the intended custom color.

`hermes.tcss` does not declare `$primary-darken-2` (grep confirms zero
occurrences of `$primary-darken-2` in the file), so removing it from the fan-out
has no TCSS consumers to break.

### Fix

`skin_loader.py:46`: change to `"accent-dim": ("primary-darken-3",)`.
Remove `"primary-darken-2"` from the fan-out tuple.

### Tests (1)

- `test_skn13_accent_dim_fanout` — assert `skin_loader._SEMANTIC_FANS["accent-dim"]`
  equals `("primary-darken-3",)` (tuple with single element, not two).

---

## SKN-14 — `nameplate-{idle,active}-color` invisible to TCSS readers

### Problem

`build_skin_vars.py:557-560` lists `nameplate-idle-color` and
`nameplate-active-color` in `_PYTHON_ONLY_COMPONENT_VARS`.  They are injected
via `get_css_variables()` but have no TCSS `$var:` declaration and no comment
near the GENERATED block explaining that they exist.  A TCSS developer editing
`hermes.tcss` who wants to use these vars cannot discover them without grepping Python.

### Fix

Add a comment block near the GENERATED section marker in `hermes.tcss`:

```css
/* --- Python-only component vars (no $var: declaration by design) ---
 * These are injected at runtime by ThemeManager.css_variables() but are
 * consumed exclusively from Python (not referenced in any selector):
 *   nameplate-idle-color   — AssistantNameplate idle animation color
 *   nameplate-active-color — AssistantNameplate active/decrypt animation color
 *   completion-empty-bg    — VirtualCompletionList empty-state background (Python css.get)
 *   user-echo-bullet-color — UserEchoPanel bullet color (Python css.get)
 */
```

### Tests (1)

- `test_skn14_python_only_comment_present` — assert the string
  `"Python-only component vars"` (or `"nameplate-idle-color"`) appears in
  `hermes.tcss`.

---

## SKN-15 — `overlays/skill_picker.py` redeclares `$pane-border` locally

### Problem

`overlays/skill_picker.py:48`: `$pane-border: #333333;` re-declares the TCSS
variable locally.  `COMPONENT_VAR_DEFAULTS["pane-border"] = "#333333"` already
provides this value.  The local redeclaration pins the color to `#333333`
regardless of skin, overriding a user's `pane-border` skin override.

### Fix

Delete line 48 (`$pane-border: #333333;`) from the inline CSS in
`overlays/skill_picker.py`.  The `$pane-border` reference on line 65
(`border-right: solid $pane-border;`) will resolve from the global skin
variables instead.

### Tests (1)

- `test_skn15_skill_picker_no_local_pane_border` — assert `"$pane-border: #"` 
  does not appear in `SkillPickerOverlay.DEFAULT_CSS` or its inline CSS.

---

## SKN-16 — `_warn_if_not_hex` not called on DESIGN.md load path

### Problem

`skin_loader.py:77-79` loads DESIGN.md payloads via `load_design_md_payload`
but does not call `_warn_if_not_hex` on the resulting values, while the YAML/JSON
path calls `_warn_if_not_hex` at lines 98, 110, 146, 153.  Malformed colors in
DESIGN.md are not flagged at load time.

### Fix

Either:
- (a) Call `_warn_if_not_hex(k, v)` inside `load_design_md_payload` for each
  key in the returned dict, OR
- (b) Delete `_warn_if_not_hex` entirely and rely on the full
  `validate_skin_payload` call which already runs hex validation with better
  error paths.

Recommend (b): `validate_skin_payload` already catches hex errors via
`SkinValidationError`; `_warn_if_not_hex` is a weaker duplicate.  If (b) is
chosen, ensure `validate_skin_payload` is called consistently on the DESIGN.md
load path.

### Tests (1)

- `test_skn16_design_md_load_validated` — load a DESIGN.md payload with a known
  bad hex value (e.g. `cursor-color: "not-a-color"`); assert `SkinValidationError`
  is raised (not merely a warning) on the DESIGN.md load path.

---

## SKN-17 — `tool-unknown-accent` missing from COMPONENT_VAR_DEFAULTS

### Problem

`COMPONENT_VAR_DEFAULTS` has `tool-mcp-accent` and `tool-vision-accent` but not
`tool-unknown-accent`.  The TCSS selector added by SKN-10 references
`$tool-unknown-accent`; without a Python default the forward drift gate will flag
a missing entry and the TCSS value will be unresolved at runtime.  (Before
SKN-2 is applied, the token name `"tool-unknown-accent"` appeared in
`_CATEGORY_DEFAULTS[UNKNOWN].accent_var`; SKN-2 deletes that field but the token
itself must still live in `COMPONENT_VAR_DEFAULTS` for the TCSS selector to work.)

This fix is linked to SKN-10 (adding the `.category-unknown` TCSS selector).

### Fix

Add to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`:

```python
"tool-unknown-accent": "#888888",  # neutral grey; unknown-category tools
```

Add the corresponding `$tool-unknown-accent: #888888;` line to `hermes.tcss`
in the generated vars block.

### Tests (1)

- `test_skn17_tool_unknown_accent_in_defaults` — assert
  `"tool-unknown-accent"` in `COMPONENT_VAR_DEFAULTS`.

---

## Implementation order

1. **SKN-4** first — add missing keys to all 11 bundled skins. Zero-warnings
   baseline enables accurate regression testing.
2. **SKN-1** fix skins (remove hex glyph) — must precede SKN-9.
3. **SKN-1** tighten validation — add `SkinValidationError` for glyph+hex combo.
4. **SKN-9** — delete `tool-glyph-mcp` from `COMPONENT_VAR_DEFAULTS` only after
   SKN-1 skin files are clean (skins no longer set the key).
5. **SKN-2** — delete dead `CategoryDefaults` fields (no dependencies).
6. **SKN-3** — replace hardcoded hex in `PaneContainer.DEFAULT_CSS`, then extend
   drift gate.
7. **SKN-5** — delete `#nameplate-hint-row` TCSS rules and `TestNameplateHintMerge` class.
8. **SKN-6** — fix two fallback color sites in `completion_list.py`.
9. **SKN-7** — delete orphan TCSS declarations, add to `_PYTHON_ONLY_COMPONENT_VARS`.
10. **SKN-8** — delete 4 dead TCSS selectors.
11. **SKN-10 + SKN-17** together — add `.category-unknown` selector and
    `tool-unknown-accent` default (they reference the same new token).
12. **SKN-11** — comment block only; no dependency.
13. **SKN-12** — replace 3 hardcoded fallbacks in `_color_utils.py`.
14. **SKN-13** — fix `accent-dim` fan-out tuple.
15. **SKN-14** — add Python-only comment block to `hermes.tcss`.
16. **SKN-15** — delete local `$pane-border` redeclaration.
17. **SKN-16** — fix `_warn_if_not_hex` / validation on DESIGN.md path.

---

## Test file layout

```python
# tests/tui/test_skin_correctness.py

class TestSKN1GlyphValidation:       # 2 tests
class TestSKN2DeadFields:            # 1 test
class TestSKN3HardcodedHex:          # 2 tests
class TestSKN4MissingKeys:           # 2 tests
class TestSKN5NameplateHintRow:      # 1 test
class TestSKN6CompletionFallback:    # 1 test
class TestSKN7PythonOnlyVars:        # 1 test
class TestSKN8DeadSelectors:         # 1 test
class TestSKN9GlyphMcpRemoved:       # 1 test
class TestSKN10CategoryUnknown:      # 1 test
class TestSKN11ExemptionLists:       # 1 test
class TestSKN12HardcodedCyan:        # 1 test
class TestSKN13AccentDimFanout:      # 1 test
class TestSKN14PythonOnlyComment:    # 1 test
class TestSKN15SkillPickerBorder:    # 1 test
class TestSKN16DesignMdValidation:   # 1 test
class TestSKN17UnknownAccent:        # 1 test
# Total: 20 tests
```

All tests use file reads, module imports, and targeted mocks.  No full app runs.

---

## Invariant gates

`TestILSKIN1` — extended SKIN-H2 drift gate:
- Walk `.py` files for `DEFAULT_CSS = """..."""` blocks; reject
  `#[0-9a-fA-F]{3,8}` literals inside `border` property lines.

`TestILSKIN2` — for every selector in `hermes.tcss` (`.class-name`, `#id`),
at least one match in `hermes_cli/tui/**/*.py` for `classes="*class-name*"` or
`id="id"` or `add_class("class-name")`.

`TestILSKIN3` — for every key in `COMPONENT_VAR_DEFAULTS`, validate its value
matches the declared type (hex string for color keys; non-hex string for glyph
keys listed in `_NON_HEX_COMPONENT_VARS`).

---

## Risks

- **SKN-2 deletion** — grep confirms `accent_var`, `glyph_var`, `result_parser`
  are not read outside `tool_category.py`, but confirm with a grep before
  deleting (fields may be used via `getattr` or introspection in test code).
- **SKN-3 drift gate extension** — the new scanner must allow `$var` references
  and reject only bare hex literals; do not flag `border: round $pane-border`.
- **SKN-8 error-banner** — before deleting, confirm `add_error_banner` is truly
  removed and no dynamic `classes=` usage exists; the action bindings in
  `_core.py:210` and `_legacy.py:639` suggest the error-banner was recently
  refactored out but bindings may remain.
- **SKN-9 ordering** — deleting `tool-glyph-mcp` from `COMPONENT_VAR_DEFAULTS`
  before cleaning skin files will turn a `SkinValidationError` (SKN-1) into a
  `UserWarning` (unknown key).  Do skins first.

---

## Cache invalidation

`rm -rf ~/.cache/hermes/{tte,banner_geo,banner_data}` after landing (skin changes
per memory `feedback_delete_startup_cache.md`).

---

## Acceptance

- 20 tests pass.
- ILSKIN-1, ILSKIN-2, ILSKIN-3 gates pass on full tree.
- All 11 bundled skins load with zero `UserWarning`s.
- MCP tool icon renders as `󰡨`, not `#9b59b6`.
- `_check_drift()` returns `[]` on the full project tree.
