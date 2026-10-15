# DESIGN.md Skin Rework — DM-F TCSS Contract Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** DM-F
**Parent spec:** `2026-04-24-design-md-skin-rework-spec.md`
**Test file(s):** `tests/tui/test_css_var_single_source.py`, `tests/tui/test_design_md_skin.py`
**Estimated tests:** 9

---

## Summary

This child spec keeps Textual's parse-time `$var-name` contract intact while
DESIGN.md becomes the authored skin source. `COMPONENT_VAR_DEFAULTS` remains the
runtime default registry, `hermes.tcss` declarations remain literal hex values,
and DESIGN.md contributes only per-skin runtime overrides through
`x-hermes.component-vars`.

---

## DM-F1 — Preserve parse-time declarations

### Problem

Textual resolves `$var-name` references while parsing TCSS, before
`App.get_css_variables()` can inject runtime values. The gotcha is documented in
`reference_tcss_variable_gotcha.md:19`. `hermes.tcss` declares custom variables
at `hermes_cli/tui/hermes.tcss:24`, and those declarations are consumed by rules
such as `$app-bg` at `hermes_cli/tui/hermes.tcss:77` and `$cursor-color` at
`hermes_cli/tui/hermes.tcss:348`.

### Fix

Keep a generated declaration block at the top of `hermes.tcss`. The generator
must render only `COMPONENT_VAR_DEFAULTS` entries whose values are hex strings
or `VarSpec(default="#hex")`. The right-hand side must be a literal hex value,
never `{colors.*}` and never another `$var`.

### Behavior table

| Default value | Generated declaration |
|---|---|
| `"#1E1E1E"` | `$app-bg: #1E1E1E;` |
| `VarSpec(default="#00d7ff")` | `$drawbraille-canvas-color: #00d7ff;` |
| `"catppuccin"` | No declaration; invalid as a component color default. |

### Tests (4)

- `test_design_md_tcss_generator_uses_literal_hex` asserts no generated
  declaration RHS contains `$` or `{`.
- `test_design_md_tcss_generator_includes_referenced_defaults` asserts every
  referenced custom var has a declaration.
- `test_design_md_tcss_generator_rejects_non_hex_defaults` asserts a non-hex
  default raises before writing output.
- `test_design_md_tcss_generator_preserves_insertion_order` asserts generated
  declarations follow `COMPONENT_VAR_DEFAULTS` dict iteration order.

---

## DM-F2 — DESIGN.md component-var scanner

### Problem

RX3 scanner coverage currently reads bundled YAML component vars through
`scan_skin_keys()` in `hermes_cli/tui/build_skin_vars.py:170`. After the bundled
skins move to `skins/<name>/DESIGN.md`, the existing `test_t3_bundled_skins_cover_all_keys`
in `tests/tui/test_css_var_single_source.py:110` would miss the canonical files.

### Fix

Extend `scan_skin_keys()` so it accepts either a legacy YAML file or a DESIGN.md
file. For DESIGN.md, parse YAML front matter and return keys from
`x-hermes.component-vars`. `scan_bundled_skins()` reuses the parent DM-B
precedence rule (DESIGN.md wins when both exist); this child spec does **not**
re-define precedence — it only asserts the scanner consumes the resolved file.

### Behavior table

| Files present | Keys scanned |
|---|---|
| `skins/catppuccin/DESIGN.md` only | `x-hermes.component-vars` keys. |
| `skins/catppuccin.yaml` only | Legacy `component_vars` keys. |
| Both | DESIGN.md keys. |
| Malformed DESIGN.md plus YAML | Scanner reports malformed DESIGN.md failure, not YAML keys. |

### Tests (3)

- `test_scan_skin_keys_reads_design_md_component_vars` asserts DESIGN.md keys are
  returned.
- `test_scan_bundled_skins_uses_dm_b_precedence` asserts the scanner calls the
  shared DM-B resolver and returns its winner's keys (precedence itself is
  covered by parent's `test_bundled_design_md_path_wins_over_yaml`; this test
  asserts only that the scanner does not bypass the resolver).
- `test_scan_bundled_skins_malformed_design_md_fails_loud` asserts invalid
  front matter produces a failure path instead of silent YAML fallback.

---

## DM-F3 — Keep syntax strings out of TCSS defaults

### Problem

`syntax-theme` is a Pygments theme name, not a color. The existing default table
comments already note it is tracked only by skins and CSS variables
(`hermes_cli/tui/theme_manager.py:286`). SYN-2 adds `syntax-scheme`, another
string field. Adding either key to `COMPONENT_VAR_DEFAULTS` would force TCSS
declarations and break hex-only drift tests.

### Fix

Add a generator guard that rejects `syntax-theme` and `syntax-scheme` if they
appear in `COMPONENT_VAR_DEFAULTS`. Keep both keys in
`_NON_HEX_COMPONENT_VARS` for runtime validation only.

### Behavior table

| Key | In `COMPONENT_VAR_DEFAULTS` | In `_NON_HEX_COMPONENT_VARS` | In TCSS |
|---|---|---|---|
| `syntax-theme` | No | Yes | No |
| `syntax-scheme` | No | Yes | No |
| `cursor-color` | Yes | No | Yes |

### Tests (2)

- `test_syntax_strings_not_in_component_defaults` asserts both syntax keys are
  absent from `COMPONENT_VAR_DEFAULTS`.
- `test_syntax_strings_not_declared_in_tcss` asserts `scan_tcss_declarations()`
  has neither syntax key.

---

## Implementation order

1. DM-F3 first, because it defines the exclusion rule for string-valued syntax
   keys.
2. DM-F2 second, because scanner parity is needed before bundled DESIGN.md
   conversions can replace YAML in drift tests.
3. DM-F1 last, because generated TCSS output can be installed after scanner
   coverage proves the source matrix is complete.

---

## Test plan

Run only:

```bash
source venv/bin/activate
python -m pytest tests/tui/test_css_var_single_source.py tests/tui/test_design_md_skin.py -q
```

Use targeted single-test runs between the discovery and verification commands.

---

## Open questions

_(none — see decisions below)_

## Decisions

- **Generated TCSS sort order:** preserve `COMPONENT_VAR_DEFAULTS` insertion
  order. Reason: matches RX3 `VarSpec` registry iteration, keeps semantically
  related vars adjacent (e.g. all `drawbraille-*` together), and the generator
  block is bracketed by `BEGIN/END GENERATED` markers so diff review reads
  inserted lines locally rather than as full-file alphabetical churn. Generator
  test `test_design_md_tcss_generator_preserves_insertion_order` (DM-F1) asserts
  this.

---

## Internal review log

Review pass 1: 0 HIGH, 0 MEDIUM, 0 LOW. Score: 10/10.

Review pass 2 (post-implementation pre-flight): MED — DM-F2 redefined
precedence already owned by parent DM-B. Fixed by cross-referencing DM-B and
renaming the test to assert resolver delegation rather than precedence.
LOW — open question on sort order resolved (insertion order, +1 test).
Updated test count 8 → 9. 0 HIGH, 0 MEDIUM, 0 LOW after fixes. Score: 10/10.
