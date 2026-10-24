# Spec DA-D — Skin token discipline (declaration-source gate)

Status: **IMPLEMENTED**
Owner: theming / body_renderers
Audit issues: C8, H28, H29, M18, M20, L7, L8, L10

## Problem

Three parallel sources of truth for the palette
(`COMPONENT_VAR_DEFAULTS`, `hermes.tcss`, `SkinColors.default()` /
`_grammar.py` dataclass field defaults) and four classes of drift:

1. **Lookup-without-declaration.** `tool-tier-exec-accent`,
   `tool-tier-query-accent`, `icon-dim`, `separator-dim` are consumed via
   `css_vars.get(...)` but **declared nowhere**. Skins cannot override them
   (`body_renderers/_grammar.py:87, 189-190, 206, 221-222`). Two of four tier
   accents silently collapse to `accent`.
2. **Lazy-import policy not gated.** `streaming_microcopy.py:13-20` top-imports
   from `body_renderers` + `tool_blocks` — only saved from circular crash by
   lazy imports inside `tool_blocks/_streaming.py:694, 930`. No invariant.
3. **SK-8 hex gate scope too narrow.** Gate covers 7 files; `widgets/thinking.py`
   (many parallel hex defaults), `sdf_splash.py`, `body_renderers/_grammar.py`
   palette body, `anim_engines/*`, `widgets/fps_counter.py` are excluded.
4. **Triple palette duplication.** `SkinColors` class-level field defaults
   (`_grammar.py:129-135`), `SkinColors.default()` body (213-231), and
   `from_app` fallback chain — drift across the three is silent.

Additional: `drawbraille-fg` (theme_manager.py:351) has no TCSS `$var:` and is
whitelisted under `_PYTHON_ONLY_COMPONENT_VARS`; future TCSS reference falls
back to `#00d7ff`.

## Acceptance criteria

1. Add `tool-tier-exec-accent`, `tool-tier-query-accent`, `icon-dim`,
   `separator-dim` to `COMPONENT_VAR_DEFAULTS` (bare hex per
   `reference_single_level_css_var.md`) **and** to `hermes.tcss` `$var:` block
   **and** to DESIGN.md `component_vars` (per
   `feedback_skin_design_md_overrides_tcss.md`).
2. New invariant gate `test_invariants.py::test_skin_lookup_declared`:
   - AST sweep of `body_renderers/`, `widgets/`, `tool_blocks/`, `overlays/`
     for `css_vars.get("<key>", …)` and `app.get_css_variables()[…]` calls.
   - Every key string must appear in **at least one** declaration source
     (`COMPONENT_VAR_DEFAULTS` keys, `hermes.tcss` `$var:` lines, or DESIGN.md
     `component_vars`).
   - Whitelist: keys explicitly tagged `# il-skin-1-exempt: <reason>`.
3. New invariant gate `test_invariants.py::test_no_circular_top_imports`:
   - `streaming_microcopy.py` must NOT top-import from `tool_blocks` or
     `body_renderers`.
   - `body_renderers/__init__.py` must NOT top-import from `tool_blocks`.
   - Use AST walk; lazy imports inside functions are allowed.
4. SK-8 hex gate widened to cover **all Python files under `hermes_cli/tui/`**
   except an explicit allowlist. Allowlist entries: files in `hermes_cli/skins/`
   that hold palette-declaration dicts (DESIGN-driven hex values are legitimate).
   Note: `hermes_cli/skins/` contains no Python files today, so no allowlist
   entries are needed in practice. All other hex literals must be migrated to
   token lookups or exempted with an `# il-hex-1-exempt: <reason>` comment.
   Concretely, migrate literals in `widgets/thinking.py`, `widgets/fps_counter.py`,
   `body_renderers/_grammar.py` palette body, `sdf_splash.py`, `anim_engines/*`
   or add justified exemptions.
5. `SkinColors` collapses to single source of truth. `SkinColors` has 12 required
   fields (no defaults): accent, muted, success, error, warning, info, icon_dim,
   separator_dim, diff_add_bg, diff_del_bg, syntax_theme, syntax_scheme.
   Replace every `SkinColors.default()` call site with `SkinColors(<same 12 values
   .default() provides>)`. Then delete the `default()` classmethod.
   `from_app` fallback chain updated to match.
6. `drawbraille-fg` gets a TCSS `$var:` declaration to match the Python default;
   remove from `_PYTHON_ONLY_COMPONENT_VARS` after adding to TCSS.

## Files Changed

**Modified:**
- `hermes_cli/tui/theme_manager.py` — add 4 new keys to `COMPONENT_VAR_DEFAULTS`
- `hermes_cli/tui/build_skin_vars.py` — remove `drawbraille-fg` from
  `_PYTHON_ONLY_COMPONENT_VARS` (defined at line ~549 of this file, not theme_manager)
- `hermes_cli/tui/hermes.tcss` — add `$tool-tier-exec-accent`, `$tool-tier-query-accent`,
  `$icon-dim`, `$separator-dim`, `$drawbraille-fg` declarations
- `hermes_cli/tui/body_renderers/_grammar.py` — collapse `SkinColors.default()`,
  migrate palette hex literals to tokens
- `hermes_cli/tui/widgets/thinking.py` — migrate hex literals to tokens or exempt
- `hermes_cli/tui/widgets/fps_counter.py` — migrate hex literals to tokens or exempt
- `hermes_cli/tui/sdf_splash.py` — migrate hex literals or exempt
- `hermes_cli/tui/streaming_microcopy.py` — convert top-level body_renderers/tool_blocks
  imports to lazy (inside functions)
- `tests/tui/test_invariants.py` — add two new gates + widen SK-8 gate

**Modified (anim_engines):**
- `hermes_cli/tui/anim_engines/*.py` — migrate hex literals to tokens or exempt

**Modified (DESIGN / skin):**
- `hermes_cli/skins/*/DESIGN.md` — add `component_vars:` section (currently absent
  in all bundled skins) with entries for the 4 new token keys per skin

## Implementation Plan

1. **Add 4 missing tokens** to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`:
   `tool-tier-exec-accent`, `tool-tier-query-accent`, `icon-dim`, `separator-dim`.
   Use bare hex values matching the current hardcoded fallbacks in `_grammar.py`.

2. **Add TCSS `$var:` declarations** in `hermes.tcss` for all 4 new tokens plus
   `drawbraille-fg`. Values must match `COMPONENT_VAR_DEFAULTS` (single-level,
   bare hex only).

3. **Update `hermes_cli/skins/*/DESIGN.md`** — add a `component_vars:` section
   (absent in all bundled skins today) with entries for the 4 new token keys.
   Use the same bare hex defaults as COMPONENT_VAR_DEFAULTS.

4. **Remove `drawbraille-fg`** from `_PYTHON_ONLY_COMPONENT_VARS` in
   `build_skin_vars.py` (line ~549) now that it has a TCSS declaration.

5. **Collapse `SkinColors.default()`** in `_grammar.py`:
   - `SkinColors` has 12 required fields (no defaults): accent, muted, success,
     error, warning, info, icon_dim, separator_dim, diff_add_bg, diff_del_bg,
     syntax_theme, syntax_scheme. The remaining fields already use dataclass defaults.
   - Replace every `SkinColors.default()` call site with `SkinColors(<same 12 values
     that .default() currently provides>)` — values are not changing, just inlining.
   - Delete the `default()` classmethod after all call sites are updated.
   - Update `from_app` fallback chain to match.

6. **Fix `streaming_microcopy.py` imports**: convert lines 13-20 top-level
   body_renderers/tool_blocks imports to lazy (move inside the functions that use
   them).

7. **Widen SK-8 hex gate** in `test_invariants.py`:
   - Change the gate to walk all `.py` files under `hermes_cli/tui/`.
   - Add explicit allowlist for skin palette files under `hermes_cli/skins/`
     (no `.py` files exist there currently — allowlist is a safety net for future).
   - Run gate; for each new failing file, either migrate hex to token or add
     `# il-hex-1-exempt: <reason>` comment.

8. **Add `test_skin_lookup_declared` gate** in `test_invariants.py`:
   AST sweep for `css_vars.get(key)` and `app.get_css_variables()[key]`; assert
   every key appears in at least one declaration source.

9. **Add `test_no_circular_top_imports` gate** in `test_invariants.py`:
   AST walk `streaming_microcopy.py` and `body_renderers/__init__.py`; assert no
   top-level imports from the prohibited modules.

10. **Write parametrised test**: every tier name + dim/separator key produces a
    unique resolved colour when set in a test skin; `SkinColors()` field defaults
    match former `.default()` output.

## Test plan

- New invariant gates from #8 and #9.
- Parametrised: every tier name + every dim/separator key → produces a unique
  resolved colour when set in a test skin.
- `SkinColors()` produces same palette as former `SkinColors.default()` call.
- Lazy-import policy test: `import streaming_microcopy` from a fresh interpreter
  succeeds without importing `tool_blocks` first.
