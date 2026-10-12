# Skin Registry V2 — Single Source of Truth (SPEC-SKN2)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** SKN-H1, SKN-H2, SKN-H3, SKN-H4, SKN-H5 (HIGH), SKN-M1..M10 (MED)
**Test file:** `tests/tui/test_skin_registry_v2.py`
**Estimated tests:** ~14
**Audit:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`

This spec is complementary to (not replacing) the existing DRAFTs `spec_dsr_design_system_registry.md`, `spec_tok_token_taxonomy.md`, `spec_skn_skin_completeness.md`, `spec_css_skin_var_diagnostics.md` — those define the future registry shape; this spec closes today's concrete regressions and gets `_check_drift()` to **0 entries** on `main`.

---

## Today's drift gate state

`hermes_cli/tui/build_skin_vars.py::_check_drift()` returns **113 entries**. Breakdown (from audit):

- ~14 from SKN-H2 (orphan TCSS declarations)
- ~96 from SKN-H3 (unknown component-vars in shipped skins, × 11 skins)
- ~3 from SKN-H4 (Python↔TCSS hex literal mismatch)
- ~6 from SKN-L2 (`syntax-theme`/`syntax-scheme` flagged — note: `_NON_HEX_COMPONENT_VARS` is already unioned in `_check_drift()` at L703; these entries may reflect a runtime vs. static-analysis gap)

After this spec lands, drift count must be 0 and the gate must fail CI on drift.

---

## SKN2-1 (HIGH) — De-duplicate `COMPONENT_VAR_DEFAULTS` keys

### Problem

`hermes_cli/tui/theme_manager.py`. Python dict literal silently overwrites earlier values:
- L290 `"running-indicator-dim-color": "#6e6e6e"` (intended pulse-trough)
- L353 `"running-indicator-dim-color": "#555555"` (deprecated alias)
- L348 `"shimmer-dim": "#555555"` (canonical entry)
- L350 `"spinner-shimmer-dim": "#555555"` (deprecated alias — same value masked the bug)

Effect: the intended pulse-trough colour never reaches Textual.

### Fix

1. Delete L353 (deprecated `"running-indicator-dim-color": "#555555"`) — the late duplicate that overwrites the intended L290 value. Keep L290 (`#6e6e6e`).
2. `spinner-shimmer-dim` (L350) and `shimmer-dim` (L348) are DIFFERENT keys — no dict-duplicate bug. Confirm whether L350 `spinner-shimmer-dim` is a needed alias or dead weight; remove if unused by any TCSS `$var` ref.
3. Add an AST/lint test that asserts no duplicate keys in `COMPONENT_VAR_DEFAULTS` declaration.

### Tests

- `test_component_var_defaults_no_duplicate_keys` (parses the source AST, fails if any key appears twice).
- `test_running_indicator_dim_color_is_6e6e6e`
- `test_spinner_shimmer_dim_matches_shimmer_dim`

---

## SKN2-2 (HIGH) — Add Python defaults for 14 orphan TCSS vars

### Problem

`hermes_cli/tui/hermes.tcss` declares 14 `$var` references with no `COMPONENT_VAR_DEFAULTS` entry: `fps-hud-fg`, `fps-hud-fg-dim`, `reasoning-accent`, `tooltip-bg`, `tooltip-fg`, `tooltip-border`, `yolo-fg`, 7× `tool-tier-{browse,read,search,shell,thinking,tooling,write}-accent`. Skin overrides for these via `component-vars:` are silently ignored.

### Fix

For each of the 14 vars, choose canonical Python defaults:
- `fps-hud-fg`, `fps-hud-fg-dim`: copy current TCSS literals.
- `reasoning-accent`: alias to `$tool-tier-agent-accent` resolved value (currently TCSS-only at L81).
- `tooltip-{bg,fg,border}`: copy current TCSS literals.
- `yolo-fg`: copy current TCSS literal.
- 7× `tool-tier-*-accent` aliases: SKN2-M1 deals with these (see below).

Update `_check_drift()` to fail on any future orphan.

### Tests

- `test_no_orphan_tcss_vars` — parses `hermes.tcss` for `$var` refs, asserts each appears in `COMPONENT_VAR_DEFAULTS` or `_NON_HEX_COMPONENT_VARS`.
- `test_tooltip_bg_skin_override_takes_effect` (smoke: set in DESIGN.md, assert runtime CSS).

---

## SKN2-3 (HIGH) — Wire or delete the 8 shipped-but-unknown component-vars

### Problem

Every shipped skin sets these 8 keys in `component-vars:` — none has a `COMPONENT_VAR_DEFAULTS` entry, so overrides are silently dropped:
- `attachment-chip-{bg,fg,remove-fg,shimmer-dim,shimmer-peak}` (×5)
- `plan-now-fg`, `plan-pending-fg` (×2)
- `reasoning-accent` (×1 — handled separately by SKN2-2)

Today the 7 non-reasoning vars "work" only via hardcoded hex literals in widget-scoped `DEFAULT_CSS`:
- `widgets/status_bar.py` uses a Python dict `_ATTACHMENT_CSS_DEFAULTS` (L1215-1221) whose values back the widget's CSS `$var` references — but these values are never injected into Textual's CSS variable table from the skin registry.
- `widgets/plan_panel.py` hardcodes hex literals directly in `DEFAULT_CSS` (e.g. `color: #ffb454;` at L158 for `plan-now-fg`).

Skin overrides for these vars therefore never reach the widget.

### Fix

**Option (a, preferred):** Promote the 7 non-reasoning-accent widget-scoped vars to the app-level registry. Add each to `COMPONENT_VAR_DEFAULTS` with the same default value currently hardcoded in the widget. Update `status_bar.py::_ATTACHMENT_CSS_DEFAULTS` and `plan_panel.py::DEFAULT_CSS` to derive their values from `$var` references instead of hex literals. `reasoning-accent` is excluded — SKN2-2 handles it via the `$tool-tier-agent-accent` alias.

**Option (b):** Keep widget-scoped but document loudly that overrides won't propagate. Add per-skin lint warnings.

Recommend (a) — the contract should be: every component-var in any shipped skin must be a known registry entry that participates in hot-reload.

### Tests

- `test_attachment_chip_bg_skin_override_propagates_to_widget`
- `test_plan_now_fg_skin_override_propagates_to_plan_panel`
- `test_check_drift_zero_for_shipped_skin_component_vars`

---

## SKN2-4 (HIGH) — Resolve Python↔TCSS hex literal drift

### Problem

3 Python defaults disagree with TCSS literals:
| Var | Python | TCSS |
|---|---|---|
| `status-running-color` | `#FFBF00` | `$accent` |
| `running-indicator-dim-color` | `#555555` (after SKN2-1: `#6e6e6e`) | `$shimmer-dim` |
| `spinner-shimmer-dim` | `#555555` | (alias) |

### Fix

Adopt the rule **"TCSS literals only; Python pushes via `get_css_variables()`"**. Convert the three TCSS `$var` references to bare hex matching the Python defaults. Drift gate then succeeds.

Tests: `test_no_python_tcss_hex_drift`.

---

## SKN2-5 (HIGH) — Bump muted-text contrast on all 11 skins to ≥4.5:1

### Problem

WCAG AA body text requires 4.5:1. Today:
```
ares 2.24 · catppuccin 2.46 · charizard 2.24 · hermes 2.24 · matrix 1.88 ·
mono 2.24 · poseidon 2.24 · sisyphus 2.86 · slate 2.24 · solarized-dark 2.79 · tokyo-night 2.76
```
**None reach AA.** `matrix` at 1.88 fails AA-Large (3:1). `muted` drives `text-muted`, citation chips, footnotes, secondary args — all carry essential text.

### Fix

Two options, not mutually exclusive:

**(a)** Bump each skin's `muted` token until ratio ≥ 4.5:1 against its background. Authoring helper script: `tools/audit_skin_contrast.py`. Document new values in each `DESIGN.md`.

**(b)** Designate `muted` as decorative-only (rename to `accent-dim` or `border-dim`), and introduce a new `text-secondary` token that must clear AA. Update every consumer that currently reads `muted` to choose between the two.

Recommend (a) as the immediate fix; (b) as a follow-up if (a) introduces visual collisions.

### Tests

- `test_skin_muted_contrast_meets_aa` (parametric across all 11 skins).
- `test_skin_fg_bg_contrast_meets_aa` (regression — solarized-dark only just clears today).

---

## SKN2-6 (MED) — Either ship or delete `tool-tier-{browse,read,search,shell,thinking,tooling,write}` aliases

`hermes_cli/tui/hermes.tcss:74-82` marks them DEPRECATED. Only `ares` ships distinct values. Choices:
- Delete the deprecation comment, keep the aliases, ship them in all skins consistently.
- Delete the aliases, migrate `ares` to the 4 canonical tiers (`file/exec/query/agent`), update every consumer.

Recommend deletion + `ares` migration: simpler taxonomy, fewer dead overrides.

Tests: `test_no_deprecated_tool_tier_aliases_in_tcss`.

---

## SKN2-7..10 (MED)

| ID | Source | Fix |
|---|---|---|
| **SKN2-7** (M2) | All 11 skins | Add canonical `shimmer-dim` token to every `DESIGN.md` (paired with the value the skin uses for `spinner-shimmer-dim`/`running-indicator-dim-color`). Drift gate enforces presence post-fix. |
| **SKN2-8** (M3) | All 11 skins | Add `tool-unknown-accent` to every `DESIGN.md` (use the existing default-cyan, or a per-skin neutral). |
| **SKN2-9** (M4) | `color_utils._resolve_color` + `_rich_to_hex` | Invalidate the `_rich_to_hex` lru_cache on `ThemeManager.css_variables` change, not just on the animation `register_skin_consumer` callback. Add a global invalidation hook keyed on skin reload. |
| **SKN2-10** (M5) | `theme_manager._load_path` | ~~Read the file once via `Path.read_bytes()`~~ **Already implemented**: `_load_path` at L838-850 already calls `path.read_bytes()` and passes bytes to `load_skin_full`. No code change needed — verify and close. |

---

## SKN2-11..14 (MED)

| ID | Source | Fix |
|---|---|---|
| **SKN2-11** (M6) | `theme_manager._apply_overrides` | Take a lock around `_component_vars` while applying overrides. Watcher thread reads the same dict — currently unsynchronised. |
| **SKN2-12** (M7) | `_resolve_color` + `_validate_hex` | When `component-var` hex is 8-digit (alpha), either reject in validator or emit a warning that downstream drawbraille will drop the alpha. Recommend rejection — no current consumer honours alpha. |
| **SKN2-13** (M8) | `app.has_class("reduced-motion")` ↔ `MotionService._reduced_motion` | Consolidate. Make `MotionService.set_reduced_motion(bool)` the canonical setter; have it both toggle the CSS class via `self.app.add_class/remove_class("reduced-motion")` AND post a `ReducedMotionChanged` message that CSS-listening watchers consume. Delete any direct `add_class("reduced-motion")` call elsewhere. |
| **SKN2-14** (M9) | `theme_manager.py:814` + `app.py:2481` | Extract the `tool-glyph-*` exclusion predicate into a single helper `is_runtime_css_var(name)` and call from both sites. |
| **SKN2-15** (M10) | `build_skin_vars._GLYPH_HEX_RE` | Tighten to `#[0-9a-fA-F]{6,8}` (rejecting 3/4-char hex). 3-char hex propagating to Pygments as a theme name is the latent bug. |

---

## SKN2-Drift-Gate — `_check_drift()` returns 0 + CI gate

`hermes_cli/tui/build_skin_vars.py::_check_drift`:

1. ~~Union `_NON_HEX_COMPONENT_VARS` into the `known` set~~ **Already done** at `build_skin_vars.py:703` — `_NON_HEX_COMPONENT_VARS` is imported and used in `_check_drift()`. No code change needed here; the 6 `syntax-theme`/`syntax-scheme` false-positives are already excluded.
2. After all HIGH fixes land, drift must be 0.
3. Add a CI step that runs `_check_drift()` and fails on non-zero output. Today the gate exists but is not in CI.

Tests: `test_check_drift_returns_zero_on_main`, `test_check_drift_unions_non_hex_component_vars`.

---

## Files Changed

| File | Fixes |
|---|---|
| `hermes_cli/tui/theme_manager.py` | SKN2-1, SKN2-3, SKN2-4, SKN2-11, SKN2-14 |
| `hermes_cli/tui/build_skin_vars.py` | SKN2-2 (drift gate update), SKN2-Drift-Gate |
| `hermes_cli/tui/hermes.tcss` | SKN2-4 (convert `$var` refs to hex), SKN2-6 (delete deprecated aliases) |
| `hermes_cli/tui/widgets/status_bar.py` | SKN2-3 (promote `_ATTACHMENT_CSS_DEFAULTS` vars to registry) |
| `hermes_cli/tui/widgets/plan_panel.py` | SKN2-3 (replace hex literals with `$var` refs) |
| `hermes_cli/tui/color_utils.py` | SKN2-9 (`_rich_to_hex` cache invalidation hook) |
| `hermes_cli/tui/app.py` | SKN2-14 (`is_runtime_css_var` helper call) |
| `hermes_cli/skins/{ares,catppuccin,charizard,hermes,matrix,mono,poseidon,sisyphus,slate,solarized-dark,tokyo-night}/DESIGN.md` | SKN2-5 (muted contrast), SKN2-7 (`shimmer-dim` token), SKN2-8 (`tool-unknown-accent` token) |
| `tests/tui/test_skin_registry_v2.py` | new test file |

---

## Implementation Plan

1. **SKN2-1** — Delete the duplicate `running-indicator-dim-color` entry at L353 (the later entry that overwrites L290). Keep L290 (`#6e6e6e`). Separately, confirm whether L350 `spinner-shimmer-dim` is referenced in TCSS; remove if dead.
2. **SKN2-2** — Add the 14 orphan TCSS vars to `COMPONENT_VAR_DEFAULTS` with canonical defaults; update `_check_drift()` to include them in the known set.
3. **SKN2-3** — Add the 7 non-reasoning-accent vars to `COMPONENT_VAR_DEFAULTS`; update `status_bar.py` and `plan_panel.py` to use `$var` refs.
4. **SKN2-4** — Convert the three `$var` TCSS refs to bare hex literals matching Python defaults; verify drift gate passes.
5. **SKN2-5** — Bump `muted` in all 11 `DESIGN.md` files to achieve ≥4.5:1 contrast.
6. **SKN2-6** — Delete deprecated `tool-tier-*-accent` aliases from `hermes.tcss`; migrate `ares` skin to canonical 4-tier names.
7. **SKN2-7/8** — Add `shimmer-dim` and `tool-unknown-accent` tokens to all 11 `DESIGN.md` files.
8. **SKN2-9** — Add `_rich_to_hex` lru_cache invalidation on skin reload.
9. **SKN2-10** — Already implemented; no code change. Verify `_load_path` at L838-850 matches spec intent and close.
10. **SKN2-11** — Add lock around `_component_vars` dict in `_apply_overrides`.
11. **SKN2-12** — Add 8-digit hex rejection in `_validate_hex`.
12. **SKN2-13** — Consolidate `reduced-motion` CSS class toggle into `MotionService.set_reduced_motion`.
13. **SKN2-14** — Extract `is_runtime_css_var(name)` helper; call from both sites in `theme_manager.py` and `app.py`.
14. **SKN2-15** — Tighten `_GLYPH_HEX_RE` to reject 3/4-char hex.
15. **SKN2-Drift-Gate** — `_NON_HEX_COMPONENT_VARS` already unioned at L703 (no code change needed). Verify drift count = 0 after all HIGH fixes; add CI gate that fails on non-zero output.
16. Write all 14 tests in `tests/tui/test_skin_registry_v2.py`.

---

## Convergence

After landing this spec:
- Drift gate: 0 entries, CI-enforced.
- WCAG AA on every shipped skin for muted text + fg/bg.
- Single source of truth: every `$var` in TCSS has a `COMPONENT_VAR_DEFAULTS` entry, every shipped-skin `component-vars` key is a known registry entry.
- Reduced-motion has one canonical source via `MotionService`.

Stop: drift count 0 AND fresh-agent re-audit reports ≤2 MED + 0 HIGH on the skin surface.
