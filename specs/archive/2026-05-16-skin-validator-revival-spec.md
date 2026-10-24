# validate_skin_payload dead-gate revival + missing keys Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Skin audit dead-gate + M5 (slash-cmd-color); L7 (doc drift)
**Test file:** `tests/tui/test_skin_validator_revival.py`
**Estimated tests:** 5

---

## Summary

`validate_skin_payload(warn_missing=True)` checks `VarSpec(optional_in_skin=True)` to suppress UserWarning on optional tokens. But COMPONENT_VAR_DEFAULTS stores bare strings — `optional_in_skin` defaults to False — the suppression never fires. The gate is effectively dead. This spec promotes COMPONENT_VAR_DEFAULTS entries to a `VarSpec` shape so the gate works, adds the missing `slash-cmd-color` key, and resolves the documented `$reasoning-accent` drift.

---

## SKV-1 — Promote COMPONENT_VAR_DEFAULTS to VarSpec dict

### Problem
`hermes_cli/tui/theme_manager.py:260-263` suppresses `warn_missing` for `VarSpec(optional_in_skin=True)`. COMPONENT_VAR_DEFAULTS values are bare strings — no VarSpec wrapping, so the suppression never fires.

### VarSpec shape (existing — do not redefine)
`VarSpec` is already defined at `theme_manager.py:106-119` as a frozen dataclass:
```python
@dataclass(frozen=True)
class VarSpec:
    default: str
    description: str = ""
    since: str | None = None
    optional_in_skin: bool = False
    category: str = "misc"
```
Use keyword arguments when constructing: `VarSpec(default="#hex", optional_in_skin=True, description="...")`.

The existing unwrap helper is `_default_of(x: str | VarSpec) -> str` (`theme_manager.py:122`). Do **not** introduce a new `_resolve_default` name. All sites that need unwrapping must use `_default_of`.

### Fix
Convert `COMPONENT_VAR_DEFAULTS` type annotation from `dict[str, str]` to `dict[str, str | VarSpec]` during migration (the dict already contains mixed types), then progressively promote entries. The long-term target is `dict[str, VarSpec]`; the migration shim in `_default_of` handles both during transition.

Mark the following specific keys `optional_in_skin=True`:

**tooltip group** (3 keys):
`tooltip-bg`, `tooltip-fg`, `tooltip-border`

**fps-hud group** (3 keys):
`fps-hud-bg`, `fps-hud-fg`, `fps-hud-fg-dim`

**cite-chip group** (2 keys):
`cite-chip-bg`, `cite-chip-fg`

**attachment-chip group** (5 keys):
`attachment-chip-fg`, `attachment-chip-bg`, `attachment-chip-shimmer-dim`, `attachment-chip-shimmer-peak`, `attachment-chip-remove-fg`

**browse group** (6 keys):
`browse-turn`, `browse-code`, `browse-tool`, `browse-diff`, `browse-media`, `browse-subagent`

**dim-variant group** (7 keys):
`shimmer-dim`, `spinner-shimmer-dim`, `thinking-spinner-dim`, `error-dim`, `success-dim`, `warning-dim`, `text-muted-dim`

**Note on `thinking-hue-shift-speed`:** this key is registered in `_NON_HEX_TYPES` (not a hex color) and lives only in `COMPONENT_VAR_DEFAULTS` as a string. Do **not** wrap it in `VarSpec` — leave it as a bare string. The non-hex path in `validate_skin_payload` (`theme_manager.py:212-213`) already handles it correctly.

All other keys remain `optional_in_skin=False` (the default) and are required in skin files.

### Back-compat caller audit
Promoting values from `str` to `VarSpec` breaks any site that uses the value directly without routing through `_default_of`. Every such site must be migrated in the **same commit** as the promotion. Known sites:

| File | Line | Access | Required fix |
|---|---|---|---|
| `completion_list.py` | 144 | `_CVARS["completion-empty-bg"]` | Wrap: `_default_of(_CVARS["completion-empty-bg"])` |
| `completion_list.py` | 172 | `_CVARS["completion-empty-bg"]` (as fallback) | Wrap: `_default_of(_CVARS["completion-empty-bg"])` |
| `color_utils.py` | 14 | Already routes through `_default_of_var` | No change needed |
| `build_skin_vars.py` | 526 | Already routes through `_default_of(defaults[name])` | No change needed |

### Tests
- `test_optional_keys_suppress_warnings` — call `validate_skin_payload(warn_missing=True)` with a skin dict that omits `tooltip-bg`; use `warnings.catch_warnings(record=True)` with `warnings.simplefilter("always")` and assert no recorded warning has a message containing "tooltip-bg". (Do not use `pytest.warns(None)` — deprecated since pytest 7.)
- `test_required_keys_emit_warnings` — call `validate_skin_payload(warn_missing=True)` with a skin dict that omits `accent-interactive`; assert `pytest.warns(UserWarning)` context catches exactly one warning whose message contains "accent-interactive".

---

## SKV-2 — Add `slash-cmd-color` to COMPONENT_VAR_DEFAULTS

### Problem
`hermes_cli/tui/widgets/input_legend_bar.py:57` reads `slash-cmd-color` via `.get("slash-cmd-color", ...)` chain. The key is not in COMPONENT_VAR_DEFAULTS, so the typo gate doesn't cover it and skin authors get no documentation that this key exists.

### Fix
Add to COMPONENT_VAR_DEFAULTS in `theme_manager.py`:
```python
"slash-cmd-color": VarSpec(
    default="#5f87d7",
    optional_in_skin=True,
    description="Slash-command suggestion foreground color in InputLegendBar",
    category="input",
),
```

Also add `slash-cmd-color` to the `component_vars:` section of all bundled skin DESIGN.md files (`skin_engine.py:810` loads these as the fallback bundled skin source). None currently have a `component_vars:` section, so create the section in each:

```yaml
component_vars:
  slash-cmd-color: "<skin-appropriate hex>"
```

Files to update (use the skin's existing `accent` color value from its `colors:` block, or `#5f87d7` if no distinct slash-command accent is present):
- `hermes_cli/skins/hermes/DESIGN.md` — use `#FFBF00` (hermes gold accent)
- `hermes_cli/skins/tokyo-night/DESIGN.md` — use `#7aa2f7` (tokyo-night blue accent)
- `hermes_cli/skins/mono/DESIGN.md` — use `#5f87d7`
- `hermes_cli/skins/poseidon/DESIGN.md` — use poseidon accent color
- `hermes_cli/skins/slate/DESIGN.md` — use slate accent color
- `hermes_cli/skins/matrix/DESIGN.md` — use matrix accent color
- Also update any other bundled skin DESIGN.md files that exist under `hermes_cli/skins/`

### Tests
- `test_slash_cmd_color_resolves_from_cvars` — assert `"slash-cmd-color" in COMPONENT_VAR_DEFAULTS` and `_default_of(COMPONENT_VAR_DEFAULTS["slash-cmd-color"]) == "#5f87d7"`.

---

## SKV-3 — Resolve `$reasoning-accent` doc drift

### Problem
`docs/reference_tcss_variable_gotcha.md:70` cites `$reasoning-accent` as an active TCSS rule used in `border-left`. Neither `hermes.tcss` nor `COMPONENT_VAR_DEFAULTS` declares this variable — it has no live consumer.

(`docs/reference_concept_docs.md` does **not** contain a reference to `$reasoning-accent`; only `reference_tcss_variable_gotcha.md:70` needs editing.)

### Fix
In `docs/reference_tcss_variable_gotcha.md`, edit line 70 to remove `$reasoning-accent` from the list of vars named as using `border-left`. Replace the current sentence fragment that includes `$reasoning-accent` with the list minus that var:

Before (current line 70 excerpt):
> `hermes.tcss` currently uses `$reasoning-accent`, `$tool-mcp-accent`, `$tool-vision-accent`, `$tool-unknown-accent`, `$sub-agent-border`, and the `$browse-*` palette vars in `border-left: vkey ...` rules without error.

After:
> `hermes.tcss` currently uses `$tool-mcp-accent`, `$tool-vision-accent`, `$tool-unknown-accent`, `$sub-agent-border`, and the `$browse-*` palette vars in `border-left: vkey ...` rules without error. (`$reasoning-accent` was removed — any future consumer must add the var to both `COMPONENT_VAR_DEFAULTS` and `hermes.tcss` in the same commit.)

No changes to any other doc file.

### Tests
- None (doc edit only).

---

## SKV-4 — Widen typo gate to Python `.get()` calls

### Problem
`build_skin_vars._scan_tcss_var_usage_typos` scans `hermes.tcss` only. Python skin-var lookups bypass the gate entirely.

### Patterns the gate must cover
The AST scan must match **string-literal arguments** in the following call shapes across `hermes_cli/tui/**/*.py`:

1. `<expr>.get_css_variables().get("key", ...)` — e.g. `self.app.get_css_variables().get("slash-cmd-color", ...)`
2. `<dict_var>.get("key", ...)` where `<dict_var>` is the result of `get_css_variables()` stored in a local (e.g. `css = self.app.get_css_variables(); css.get("key", ...)`)
3. `COMPONENT_VAR_DEFAULTS["key"]` or `_CVARS["key"]` — direct subscript access with a string literal key

Excluded from the gate (not scanned):
- `response_flow.py` entirely — `_skin_vars` is a merged dict that includes skin-file `vars:` section keys, not limited to COMPONENT_VAR_DEFAULTS
- Calls without a string-literal key (e.g. `css_vars.get(var_name, "")` — dynamic key, not visible to AST)
- Iteration calls (`.items()`, `.values()`) — no key to check

### Gate allowlists
Each found key is checked against three allowlists. Only if the key is absent from all three is an error reported:

1. **CVARS** — `set(COMPONENT_VAR_DEFAULTS.keys())`
2. **Textual built-ins** — `_TEXTUAL_BUILTIN_VARS` (hardcoded frozenset in `build_skin_vars.py`): `{"accent", "primary", "secondary", "surface", "panel", "background", "foreground", "error", "success", "warning", "boost", "primary-darken-1", "primary-darken-2", "primary-darken-3", "primary-lighten-1", "primary-lighten-2", "primary-lighten-3", "accent-darken-1", "accent-darken-2", "accent-darken-3"}` (extend as discovered)
3. **Skin vars-section keys** — `_SKIN_VARS_SECTION_KEYS` (hardcoded frozenset): `{"preview-syntax-theme", "syntax-theme", "syntax-scheme"}`. These live in the skin's top-level `vars:` dict (not `component_vars:`) and are not CVARS keys by design.

**Dynamic-key note:** `color_utils.py:106` does `css_vars.get(var_name, "")` where `var_name` is a function parameter — not a string literal. The AST scan will not flag it. No action needed.

### Newly-flagged sites (pre-migration enumeration)
Per `feedback_hygiene_pass_silent_deletions.md`, all sites the widened gate would flag before migration must be addressed in the **same commit** as the gate is added:

| File | Line | Key | Status after gate |
|---|---|---|---|
| `widgets/input_legend_bar.py` | 57 | `slash-cmd-color` | Fixed by SKV-2 — gate passes |
| `completion_list.py` | 144 | `completion-empty-bg` | In CVARS — gate passes |
| `completion_list.py` | 172 | `completion-empty-bg` | In CVARS — gate passes |
| `browse_minimap.py` | 65, 82 | `app-bg` | In CVARS — gate passes |
| `browse_minimap.py` | 94, 103 | `accent` | Textual built-in exclusion list — gate passes |
| `sub_agent_panel.py` | 65 | `status-warn-color` | In CVARS — gate passes |
| `tool_panel/_footer.py` | 638 | `accent-interactive` | In CVARS — gate passes |
| `tool_panel/_footer.py` | 639 | `primary` | Textual built-in exclusion list — gate passes |
| `skill_picker.py` | 159 | `primary` | Textual built-in exclusion list — gate passes |
| `execute_code_block.py` | 306 | `preview-syntax-theme` | Skin vars-section key — add to `_SKIN_VARS_SECTION_KEYS` |
| `execute_code_block.py` | 377 | `preview-syntax-theme` | Skin vars-section key — add to `_SKIN_VARS_SECTION_KEYS` |
| `execute_code_block.py` | 378 | `app-bg` | In CVARS — gate passes |
| `preview_panel.py` | 128 | `preview-syntax-theme` | Skin vars-section key — add to `_SKIN_VARS_SECTION_KEYS` |
| `preview_panel.py` | 129 | `app-bg` | In CVARS — gate passes |
| `color_utils.py` | 106 | `var_name` (dynamic) | Not a string literal — not scanned |

All sites accounted for. After SKV-2 lands, the gate should find zero errors on HEAD.

Implementer must run `_scan_python_skin_var_lookups(TUI_ROOT)` manually before merging to confirm zero errors.

### Fix
Add a new function `_scan_python_skin_var_lookups(root: Path) -> list[str]` in `build_skin_vars.py`. It uses `ast.parse` + `ast.walk` to extract string literals from the call patterns above, then returns a list of `"file:line: key 'X' not in COMPONENT_VAR_DEFAULTS"` errors. Integrate into the existing gate test or as a companion gate.

### Tests
- `test_python_skin_var_lookups_in_cvars` — call `_scan_python_skin_var_lookups(TUI_ROOT)` against the real codebase; assert the result is empty (no unflagged keys). This is the live gate.
- `test_typo_lookup_caught` — write a tmp `.py` file containing `app.get_css_variables().get("nonexistent-zzz-key", "#000")` and pass its parent dir to `_scan_python_skin_var_lookups`; assert the result contains `"nonexistent-zzz-key"`.

---

## Implementation order
1. SKV-1 — VarSpec promotion in `theme_manager.py`; fix `completion_list.py:144,172` in the same commit.
2. SKV-2 — Add `slash-cmd-color` to COMPONENT_VAR_DEFAULTS + all bundled skin DESIGN.md files (all dirs under `hermes_cli/skins/`) in the same commit.
3. SKV-4 — Add `_scan_python_skin_var_lookups` + gate tests; resolve all newly-flagged sites in the same commit (dependency: SKV-2 must be merged first so `slash-cmd-color` is in CVARS before the gate runs).
4. SKV-3 — Doc cleanup (no code dependency; can be done in any order).

## Test file layout
```python
# tests/tui/test_skin_validator_revival.py
class TestSKV1VarSpec: ... # 2 tests
class TestSKV2SlashCmd: ... # 1 test
class TestSKV4GateExtension: ... # 2 tests
# Total: 5
```

## Notes
- Per `feedback_skin_design_md_overrides_tcss.md`: any new CVARS key must land with DESIGN.md `component_vars` entry in the same commit. SKV-2 fix instructions enumerate all bundled skin DESIGN.md files and specify the `component_vars:` section format to create.
- `_resolve_default` is not a new helper. Use the existing `_default_of` in `theme_manager.py:122`.
- After merge, clear `~/.cache/hermes/{tte,banner_geo,banner_data}`.
