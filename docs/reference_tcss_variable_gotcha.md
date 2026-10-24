---
name: Textual TCSS custom variable declaration requirement
description: Custom $var-name references in TCSS must be declared in the TCSS file itself; get_css_variables() alone is insufficient at parse time
type: reference
originSessionId: 8cc1a1e5-1004-4a92-a9c9-187a3c336432
---
## The gotcha

Adding a new CSS variable reference like `color: $cursor-color;` in `hermes.tcss` will throw:

```
textual.css.errors.UnresolvedVariableError: reference to undefined variable '$cursor-color'
```

if `cursor-color` is not declared in the TCSS file AND `get_css_variables()` has not been called with that key before CSS is first parsed.

## Root cause

Textual validates `$name` references during TCSS parsing. On first render, `refresh_css()` (which calls `get_css_variables()`) may not have fired yet. Textual's built-in variables (`$primary`, `$background`, etc.) are declared in Textual's own `DEFAULT_CSS`, so they're always available at parse time.

**Custom application variables are NOT automatically registered.** `get_css_variables()` only provides override *values* for variables that already exist in the parse-time variable set.

## Fix

Declare default values at the top of `hermes.tcss` **before** any rule that references them:

```tcss
/* hermes.tcss — top of file */
$cursor-color: #FFF8DC;
$cursor-selection-bg: #3A5A8C;
$cursor-placeholder: #555555;
```

These TCSS-declared defaults are then overridable at runtime by `get_css_variables()` returning a dict that includes `cursor-color`, etc.

## Where defaults live

`theme_manager.COMPONENT_VAR_DEFAULTS` mirrors the TCSS defaults:
```python
COMPONENT_VAR_DEFAULTS = {
    "cursor-color":        "#FFF8DC",
    "cursor-selection-bg": "#3A5A8C",
    "cursor-placeholder":  "#555555",
}
```

Both must be kept in sync. If you add a new component var, add it to BOTH.

## Source

Discovered during implementation of ThemeManager (2026-04-11). The `UnresolvedVariableError` was thrown by `stylesheet.py:390` → `parse.py:447` during `app.run_test()`.

## Critical extension: variable-to-variable declarations always fail silently

`$my-var: $warning;` in hermes.tcss does NOT set `my-var` to the warning color — it silently drops `my-var` from `get_css_variables()` entirely. Confirmed with a live test (2026-04-24):

```python
CSS = "$test-var-warning: $warning;"
# get_css_variables().get("test-var-warning") → None (key missing, not "#FEA62B")
```

This applies to ALL rhs variable references — both Textual built-in theme vars (`$warning`, `$primary`, `$text-muted`) and other custom vars. Always use literal hex on the rhs of TCSS variable declarations.

Built-in theme var hex equivalents (Textual dark theme defaults):
- `$warning` = `#FEA62B`
- `$primary` = `#0178D4`

## Critical extension: border-left with component vars — WARNING RETIRED (2026-05-16)

The earlier warning that component vars must not appear in `border-left` is **retired**. As of Textual 8.x, TCSS-declared `$var` defaults work correctly in `border-left` when those vars are also supplied at runtime via `get_css_variables()`.  `hermes.tcss` currently uses `$tool-mcp-accent`, `$tool-vision-accent`, `$tool-unknown-accent`, `$sub-agent-border`, and the `$browse-*` palette vars in `border-left: vkey ...` rules without error. (`$reasoning-accent` was removed — any future consumer must add the var to both `COMPONENT_VAR_DEFAULTS` and `hermes.tcss` in the same commit.)

**What still applies:** the `$var: $other-var;` silent-failure rule above — variable-to-variable declarations (rhs is a `$ref`, not a hex literal) still produce a silently-missing key. Always use literal hex on the rhs of TCSS variable declarations.

**Original diagnosis (2026-04-17):** the silent failure was caused by `$text-muted` being a Textual built-in theme token (not a TCSS-declared `$var`). Built-in theme tokens cannot be referenced in TCSS `$var: ...` declarations and their behavior in `border-left` was the symptom, not the category. Pure TCSS `$var` declarations with hex defaults are safe in `border-left`.
