# Spec F — Skin + Theme Cleanup

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** SKN-1, SKN-2, SKN-3, SKN-7, SKN-8 + dead-TCSS audit (from `audit_2026_05_17_part_skin_theme.md`)
**Test file:** `tests/tui/test_skin_theme_cleanup.py` (new) + extensions to existing skin tests
**Estimated tests:** ~12
**Owner paths touched:** `hermes_cli/tui/hermes.tcss`, `hermes_cli/tui/skin_loader.py`, `hermes_cli/tui/build_skin_vars.py`, `hermes_cli/tui/theme_manager.py`, `hermes_cli/skin_engine.py`, `docs/skins/example-skin.yaml`, `docs/project_skin_palette_spec.md`

---

## Summary

Five HIGH-severity skin/theme defects plus a dead-CSS-rule sweep:
- Two TCSS variables referenced but never declared (`UnresolvedVariableError` waiting).
- 10+ `@skin-optional` mismatches between TCSS and `COMPONENT_VAR_DEFAULTS`.
- Built-in shadow: `$primary-darken-3` overrides Textual auto-derived.
- Typo in example skin: `drawille-canvas-color` (canonical `drawbraille-canvas-color`).
- Documented variable `running-indicator-hi-color` never registered.

---

## SKN-1 — Undeclared TCSS variables `$sub-agent-*-text-color` (HIGH)

### Problem
`hermes.tcss:1164` and `:1169` reference `$sub-agent-reasoning-text-color` and `$sub-agent-response-text-color` as TCSS variable references. Both ARE declared as `VarSpec` entries in `hermes_cli/tui/theme_manager.py:434–435` with defaults `#888888` (reasoning) and `#d8d8d8` (response), so Python-side defaults exist. However, the TCSS file itself never declares them as `$var: value;` — which means Textual cannot resolve the references at CSS compile time (only the Python-side injection path works). Any rule evaluated before the Python injection fires will resolve to an empty value.

### Fix
- Add explicit TCSS variable declarations near related `$sub-agent-*` declarations in `hermes.tcss`, e.g.:
  ```css
  $sub-agent-reasoning-text-color: #888888;
  $sub-agent-response-text-color: #d8d8d8;
  ```
- Do NOT change `theme_manager.py` (the VarSpec entries are correct).
- Update `docs/project_skin_palette_spec.md` and `docs/skins/example-skin.yaml`.

### Tests (2)
- `test_all_tcss_var_refs_declared` — parse TCSS, extract `$var` references and declarations; assert refs ⊆ declarations.
- `test_sub_agent_text_colors_registered_in_defaults`

---

## SKN-2 — `@skin-optional` / `COMPONENT_VAR_DEFAULTS` mismatch (HIGH)

### Problem
10+ TCSS variables carry `@skin-optional` annotation but are declared `str` (required) in `COMPONENT_VAR_DEFAULTS`. `validate_skin_payload` warns on every skin load.

### Fix
Single source of truth: TCSS annotation. Audit each `@skin-optional` token; for each, change `COMPONENT_VAR_DEFAULTS` entry type from `str` to `Optional[str]` (or whatever the skin loader uses to mark optional).

Generate the audit list with: `grep -n '@skin-optional' hermes_cli/tui/hermes.tcss` then cross-reference each name against `COMPONENT_VAR_DEFAULTS`.

### Tests (2)
- `test_skin_optional_annotations_match_python_defaults`
- `test_validate_skin_payload_clean_warnings_on_default_load`

---

## SKN-3 — `$primary-darken-3` shadows Textual built-in (HIGH)

### Problem
`hermes.tcss` declares `$primary-darken-3: …;` explicitly. Textual auto-derives `*-darken-N` variants from `$primary`; the explicit declaration shadows the derivation, so skins overriding `$primary` get inconsistent dark variants.

### Fix
Before removing: run `grep -n '\$primary-darken-3' hermes_cli/tui/hermes.tcss` to list every reference to `$primary-darken-3` (not just the declaration). For each reference site:
- If the site can use the auto-derived value, remove it; Textual will auto-derive from `$primary`.
- If the site requires a specific shade that differs from auto-derivation, replace the `$primary-darken-3` reference with a hardcoded hex at that site with a `/* skin-locked: rule-specific shade */` comment.

Then remove the `$primary-darken-3: #4a7aaa;` declaration at `hermes.tcss:103`. Per `reference_single_level_css_var.md`, leaving any reference after removal causes silent fallback to `#00d7ff`.

### Tests (1)
- `test_primary_darken_3_not_explicitly_declared`

---

## SKN-7 — Example skin typo `drawille-canvas-color` (HIGH)

### Problem
`docs/skins/example-skin.yaml` uses `drawille-canvas-color`. Canonical token is `drawbraille-canvas-color`. Users copying the example see no effect when setting this.

### Fix
- `s/drawille-canvas-color/drawbraille-canvas-color/g` in `docs/skins/example-skin.yaml`.
- Add a deprecation alias in `skin_loader.py` that warns and remaps `drawille-canvas-color` → `drawbraille-canvas-color` for one release cycle (so anyone with an old custom skin doesn't break).

### Tests (2)
- `test_example_skin_uses_canonical_token`
- `test_drawille_alias_remaps_with_deprecation_warning`

---

## SKN-8 — `running-indicator-hi-color` never registered (HIGH)

### Problem
Documented in `skin_engine.py` and `docs/skins/example-skin.yaml` but never added to `COMPONENT_VAR_DEFAULTS` nor declared in TCSS. Setting it does nothing.

### Fix
Either:
- (A) Register it: add to `COMPONENT_VAR_DEFAULTS` + declare in TCSS + apply at the actual indicator selector.
- (B) Remove from docs and example skin if no rule uses it.

Decision: (A) — the docs imply it's intended.

### Tests (2)
- `test_running_indicator_hi_color_registered`
- `test_running_indicator_uses_hi_color_in_active_state`

---

## Dead TCSS sweep (cross-cutting, LOW but valuable)

50+ `$var:` declarations in `hermes.tcss` are declared but unreferenced.

### Fix
Use regex-based extraction (TCSS is not standard CSS; do not use a CSS parser):
- Extract declarations: `re.findall(r'^\s*\$([a-z0-9-]+)\s*:', tcss, re.MULTILINE)`
- Extract references: `re.findall(r'\$([a-z0-9-]+)', tcss)` (all `$name` occurrences)
- Dead = declared but not referenced elsewhere in the file

For each dead variable:
- Remove if no consumer in Python f-strings (also grep `hermes_cli/tui/*.py` for the name).
- Keep with comment `/* skin-public: documented in DESIGN.md for skin authors */` if it's part of the public skin contract.

Capture removals in a single commit with the full list in the commit message.

### Tests (1)
- `test_no_dead_tcss_variables` — use the same regex approach; build allow-list for documented skin-public vars; assert declared ⊆ (referenced ∪ allow-listed).

---

## DESIGN.md alignment check (related to SKN-9 from audit, MED)

### Problem
`hermes/DESIGN.md` (if present at repo root or per memory) has `'{colors.ui-accent}'` brace-templates. Will fail `_validate_hex` if loaded without prior template expansion.

### Fix
Either:
- Add template expansion pass in `build_skin_vars.py` before validation.
- OR expand templates by hand and remove the brace syntax.

Confirm via `find . -name DESIGN.md -not -path '*/node_modules/*'`; only one DESIGN.md should exist as the canonical skin source.

### Tests (1)
- `test_design_md_loads_through_validation`

---

## Files Changed

**Modified:**
- `hermes_cli/tui/hermes.tcss` — SKN-1 (add TCSS declarations), SKN-3 (remove $primary-darken-3 + inline references), SKN-8 (add running-indicator-hi-color rule), SKN-2 (annotation sweep), Dead TCSS sweep
- `hermes_cli/tui/theme_manager.py` — SKN-2 (Optional[str] for skin-optional vars), SKN-8 (register running-indicator-hi-color if not via VarSpec already)
- `hermes_cli/tui/skin_loader.py` — SKN-7 (deprecation alias for drawille-canvas-color)
- `hermes_cli/skin_engine.py` — SKN-8 (wire running-indicator-hi-color to indicator selector)
- `docs/skins/example-skin.yaml` — SKN-7 (fix typo), SKN-1 (add sub-agent vars), SKN-8 (add running-indicator-hi-color)
- `docs/project_skin_palette_spec.md` — SKN-1 (document new vars)

**New:**
- `tests/tui/test_skin_theme_cleanup.py` — 12 tests
- 1 deprecation-warning test added to existing `tests/tui/test_skin_loader.py`

---

## Implementation order

1. SKN-1 (undeclared vars — silent crash risk; small).
2. SKN-3 (built-in shadow — one-line removal).
3. SKN-8 (register or remove — small).
4. SKN-7 (typo + alias — small).
5. SKN-2 (annotation sweep — medium).
6. Dead-TCSS sweep (last — depends on knowing what's actually used after the above).

---

## Test file layout

```python
# tests/tui/test_skin_theme_cleanup.py
class TestTCSSVarDeclaration: ...      # 2 (SKN-1)
class TestSkinOptionalMatch: ...       # 2 (SKN-2)
class TestPrimaryDarkenShadow: ...     # 1 (SKN-3)
class TestExampleSkinTokens: ...       # 2 (SKN-7)
class TestRunningIndicatorHi: ...      # 2 (SKN-8)
class TestNoDeadTCSSVars: ...          # 1 (cross-cutting)
class TestDesignMdValidation: ...      # 1 (SKN-9)
# Plus 1 deprecation-warning test in existing test_skin_loader.py
# Total: 12
```

---

## Post-implementation

Delete `~/.cache/hermes/{tte,banner_geo,banner_data}` (per memory `feedback_delete_startup_cache.md`) — skin token changes invalidate startup caches.
