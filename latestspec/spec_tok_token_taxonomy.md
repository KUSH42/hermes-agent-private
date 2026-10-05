# Token Taxonomy + Skin Parity Contract (SPEC-TOK)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** DS-4, DS-5, DS-12, SKN-2, SKN-5, SKN-6, SKN-7, SKN-8, SKN-10, SKN-11
**Test file:** `tests/tui/test_token_taxonomy.py`
**Estimated tests:** ~22
**Concept doc:** `docs/project_skin_palette_spec.md` — expand the optional/required matrix.

---

## Summary

The token system advertises distinctions that don't render: 7-way `tool-tier-*-accent` collapses to two colors in the default skin; `user-accent` default is muted grey while every other actor rail is saturated. Skin DESIGN.md files omit several TCSS-defined tokens (`thinking-chroma-*`, `rule-streaming-color`, `rule-settled-color`, `sub-agent-border`, `user-accent`) — those tokens leak through theme swap, leaving stale colour on non-default skins. Tooltip and FPS HUD have partial token pairs (bg without fg) that render dark-on-dark when only one half is themed. Status running indicator aliases to warning hue in most bundled skins. YOLO stripe hard-codes `black` FG. `running-indicator-dim-color` and `spinner-shimmer-dim` are sibling tokens with no semantic distinction.

This spec consolidates the token taxonomy, makes every TCSS `$var` either *required-in-skin* or *optional-with-stable-default*, lints skin coverage, and fixes contrast at the source.

---

## TOK-1 — Collapse `tool-tier-*-accent` from 8 old-style tokens to 4 display tiers

### Problem

`hermes_cli/tui/hermes.tcss` lines 56–63 define:

```
$tool-tier-read-accent     #0178D4
$tool-tier-write-accent    #0178D4
$tool-tier-search-accent   #0178D4
$tool-tier-shell-accent    #81C784
$tool-tier-browse-accent   #0178D4
$tool-tier-thinking-accent #0178D4
$reasoning-accent          #0178D4
$tool-tier-tooling-accent  #0178D4
```

Eight old-style tokens for what is already a 4-tier display system. The 4 canonical display-tier tokens (`$tool-tier-{file,exec,query,agent}-accent`) already exist in `hermes.tcss` lines 43–46 and in `theme_manager.py::COMPONENT_VAR_DEFAULTS` lines 417–419. `tool_category.py::_DISPLAY_TIER` already maps every `ToolCategory` to one of `file / exec / query / agent`. The old tokens are redundant dead weight.

There is also a separate `$tool-tier-mcp-accent` at `hermes.tcss:123` used by the body renderer grammar — this is addressed in TOK-9.

### Consumers that must be updated

| Location | What to change |
|---|---|
| `hermes_cli/tui/hermes.tcss` lines 56–63 | Delete the 8 old-style token declarations |
| `hermes_cli/tui/hermes.tcss` line 244 | `border-left: vkey $reasoning-accent 60%` → `border-left: vkey $tool-tier-agent-accent 60%` (the one live TCSS consumer of `$reasoning-accent`) |
| `hermes_cli/tui/theme_manager.py::COMPONENT_VAR_DEFAULTS` lines 407–416 | Delete the 8 old-style entries; leave the 4 display-tier entries at lines 417–419 |
| `hermes_cli/tui/body_renderers/_grammar.py::TIER_KEYS` (lines 85–90) | Replace with `frozenset({"file","exec","query","agent"})` |
| `hermes_cli/tui/body_renderers/_grammar.py` line 209 | Remove the `| frozenset({"file","exec","query","agent"})` union — `TIER_KEYS` is now exactly those 4 |
| All 11 bundled skin `DESIGN.md` files | Remove old-style keys; they are already dead at runtime once TCSS and theme_manager entries are deleted |

### Deprecation rule

For one release cycle, re-declare each deleted TCSS token as an alias pointing to the matching 4-tier token:

```css
/* DEPRECATED: remove in next release — use $tool-tier-file-accent */
$tool-tier-read-accent: $tool-tier-file-accent;
```

Alias block lives immediately below the 4-tier declarations. After one release, delete the alias block.

### Deletion after alias period

**Explicit deletion instruction:** after one release, remove the alias block from `hermes.tcss` and the matching `COMPONENT_VAR_DEFAULTS` stubs from `theme_manager.py`. No further skin cleanup is needed (skins already updated in this PR).

### Mapping table

| Old token(s) | Display tier |
|---|---|
| `read`, `write` | `file` |
| `search`, `browse` | `query` |
| `shell` | `exec` |
| `thinking`, `reasoning`, `tooling` | `agent` |

### Tests

- `test_only_four_tier_tokens_in_tcss` — assert no `$tool-tier-{read,write,search,shell,browse,thinking,reasoning,tooling}-accent` in `hermes.tcss` (alias block excluded from search)
- `test_tool_category_maps_to_one_of_four` — `display_tier_for(cat)` returns one of `{"file","exec","query","agent"}` for every `ToolCategory` member
- `test_old_token_alias_still_resolves` — the deprecation alias block resolves to the 4-tier default via TCSS var substitution
- `test_tier_keys_frozenset_is_four` — assert `TIER_KEYS == frozenset({"file","exec","query","agent"})`

---

## TOK-2 — `$user-accent` default to warm identity colour

### Problem

`hermes_cli/tui/hermes.tcss:65` declares `$user-accent: #888888`. User's own rail is the lowest-contrast actor in the conversation. Brand reads "Hermes shouts; you whisper."

### Fix

Default `$user-accent: #D4A017` (mirrors `$browse-turn`, a "user-anchored entry" colour at line 68). Skins override; dark-only skins may keep dimmer.

### Tests

- `test_user_accent_default_passes_wcag_aa` — computed contrast of `#D4A017` against `$app-bg` (`#1e1e1e`) ≥ 4.5:1 (WCAG AA, normal text)
- `test_user_accent_distinguishable_from_dim` — contrast between `#D4A017` and `#888888` ≥ 2.0 (perceptibly distinct)

---

## TOK-3 — Required-in-skin contract + lint

### Problem

`$thinking-chroma-a/b`, `$rule-streaming-color`, `$rule-settled-color`, `$sub-agent-border`, `$user-accent` exist in `hermes.tcss` defaults but most skin `DESIGN.md` files omit them. Theme swap leaves stale colour from the previous skin.

There are **11 bundled skins** in `hermes_cli/skins/`: `ares`, `catppuccin`, `charizard`, `hermes`, `matrix`, `mono`, `poseidon`, `sisyphus`, `slate`, `solarized-dark`, `tokyo-night`. All 11 must be backfilled.

### Fix

Each TCSS `$var` gets a class:

- **`@skin-required`** — every skin DESIGN.md MUST define it. Adding a new `@skin-required` var requires a backfill PR covering all 11 skins.
- **`@skin-optional`** — TCSS default is the contract; skin override is optional.

Annotate in TCSS via inline comment immediately before the declaration:

```css
/* @skin-required */
$thinking-chroma-a: #7b68ee;
```

Add `tests/tui/test_skin_completeness.py::test_all_required_tokens_present_in_each_skin` that iterates `hermes_cli/skins/*/DESIGN.md` and checks coverage of every `@skin-required` token.

Backfill: every bundled skin gets the 6 currently-missing `@skin-required` tokens:

| Token | Matrix | Solarized | Tokyo-Night | Catppuccin | Others |
|---|---|---|---|---|---|
| `thinking-chroma-a` | phosphor green | blue | blue | accent | skin-appropriate cool |
| `thinking-chroma-b` | phosphor green-dim | cyan | teal | cyan | skin-appropriate |
| `rule-streaming-color` | `$accent` | blue | blue | accent | `$accent` |
| `rule-settled-color` | dim green | mid-blue | mid-blue | mid-accent | dim of above |
| `sub-agent-border` | dim green | grey | grey | overlay0 | mid-grey |
| `user-accent` | phosphor green | `#2aa198` | `#e0af68` | `#cba6f7` | per-skin warm |

### Ordering constraint

**TOK-3 must ship in PR 1, before TOK-1 (PR 2).** The lint gate (`test_all_required_tokens_present_in_each_skin`) will catch any regression introduced when TOK-1 cleans up skin files.

### Tests

- `test_all_required_tokens_in_every_skin` — iterates all 11 skins
- `test_new_required_token_fails_unbackfilled_skin` — mutates one skin, checks lint gate raises
- `test_optional_token_uses_tcss_default` — skin without optional token gets hermes.tcss value at runtime

---

## TOK-4 — `status-running-color` distinguishable from warning

### Problem

`hermes_cli/tui/hermes.tcss:103-104`:

```
$status-running-color: #FFBF00
$status-warn-color:    #FFA726
```

Visually indistinguishable amber/orange pair. Of the 11 bundled skins, 7 (`ares`, `charizard`, `hermes`, `mono`, `poseidon`, `sisyphus`, `slate`) set running to the same `#FFBF00` value as warning. Catppuccin uses `{colors.warning}` directly. Users cannot distinguish "thinking happily" from "warn".

### Fix

Default `$status-running-color: $accent` (semantic: activity, not danger). Skins re-tint independently from warn. The 7 identical-pair skins are updated in this PR to set a distinct hue for running.

### Tests

- `test_status_running_distinct_from_warn_default` — in hermes.tcss defaults, `$status-running-color` resolves to a different hue from `$status-warn-color`
- `test_status_running_distinct_from_warn_in_every_skin` — iterates all 11 skins, asserts running ≠ warn value

---

## TOK-5 — Dim contrast cap

### Problem

`hermes_cli/tui/widgets/status_bar.py` line 1012 reads `_run_dim = _vars.get("running-indicator-dim-color", "#6e6e6e")` and then passes this explicit dim hex as a style to `_append_status_segment` (e.g. line 1043 `f"dim {_run_dim}"`). Rich applies `dim` on top of an already-dim hex against `$app-bg` (`#1e1e1e`), yielding ≈3.2:1 — below WCAG AA 4.5:1 for normal text.

`_append_status_segment` is defined at line 601 and simply appends the style passed in; it does no contrast guard.

### Fix

Add `contrast_ratio(fg: str, bg: str) -> float` to `hermes_cli/tui/color_utils.py`. The function computes WCAG relative luminance from two `#rrggbb` hex strings and returns the ratio. `color_utils.py` already has `_hex_to_rgb` — implement on top of it.

In `_append_status_segment`, after constructing `final_style`, compute the effective FG hex. If both `dim` and an explicit dim hex are present in the style string and `contrast_ratio(dim_hex, app_bg) < 4.5`, drop the explicit dim hex from the style (keep Rich `dim` only). This ensures contrast never falls below threshold.

**Threshold is 4.5:1** (WCAG AA normal text). The threshold is not lowered to 4.0:1; that relaxed value was an error in the draft.

### Tests

- `test_contrast_ratio_computes_correctly` — known pair `("#6e6e6e", "#1e1e1e")` returns value < 4.5; known pair `("#aaaaaa", "#1e1e1e")` returns value ≥ 4.5
- `test_dim_segment_drops_dim_hex_when_below_threshold` — `_append_status_segment` with a low-contrast explicit hex + `dim` in style results in output text that does not include the explicit dim hex
- `test_dim_segment_preserves_dim_hex_when_above_threshold` — same function with a passing-contrast explicit hex retains it

---

## TOK-6 — Tooltip palette tokens

### Problem

`hermes_cli/tui/tooltip.py::Tooltip.DEFAULT_CSS` lines 19–29 hard-codes Textual built-ins `$surface / $text-muted / $accent 40%`. No skin override path. Illegible on Matrix (all-green) and Catppuccin (light pastel) skins.

### Fix

Add `$tooltip-bg`, `$tooltip-fg`, `$tooltip-border` to `hermes.tcss` with `@skin-optional` annotation. Defaults use `$panel` family for bg and high-contrast `$text` for fg. Update `tooltip.py` `DEFAULT_CSS` to reference the three new tokens:

```css
Tooltip {
    background: $tooltip-bg;
    color: $tooltip-fg;
    border: tall $tooltip-border;
    ...
}
```

Skins may override; default contrast must pass 4.5:1 AA against `$app-bg`.

### Tests

- `test_tooltip_tokens_exist` — all three tokens present in hermes.tcss
- `test_tooltip_default_contrast_above_aa` — `$tooltip-fg` against `$tooltip-bg` ≥ 4.5:1

---

## TOK-7 — FPS HUD fg token

### Problem

`hermes_cli/tui/widgets/fps_counter.py::FPSCounter.render` (lines 49–57) writes text with `bold` and `dim` styles, relying on the inherited `$text` colour. `hermes.tcss` declares `$fps-hud-bg: #1a1a2e` (dark navy) but no corresponding `$fps-hud-fg`. On Solarized, `$text` is a warm off-white that passes contrast against the default dark bg but can fail on custom `$fps-hud-bg` overrides.

### Fix

Add `$fps-hud-fg` and `$fps-hud-fg-dim` to `hermes.tcss` with `@skin-optional` annotation. Defaults: `$fps-hud-fg: #d8d8d8` (high-contrast on `#1a1a2e`), `$fps-hud-fg-dim: #888888`. Update `FPSCounter.DEFAULT_CSS` to set `color: $fps-hud-fg`. Update `render()` to use `$fps-hud-fg-dim` for the `dim` spans instead of inheriting `dim`.

Paired-default lint rule: if a skin defines `$fps-hud-bg` but not `$fps-hud-fg` (or vice versa), `test_fps_hud_pair_or_neither` flags it.

### Tests

- `test_fps_hud_fg_token_exists` — both `$fps-hud-fg` and `$fps-hud-fg-dim` declared in hermes.tcss
- `test_fps_hud_pair_or_neither` — skin defining only one of `{fps-hud-bg, fps-hud-fg}` fails

---

## TOK-8 — YOLO stripe FG token + auto-contrast

### Problem

`hermes_cli/tui/widgets/status_bar.py` line 928 hard-codes `bold black` FG on `_yolo_bg`:

```python
t.append(" ⚡ YOLO ", style=f"bold black on {_yolo_bg}")
```

`black` on a dark `_yolo_bg` fails for future light skins.

### Fix

Add `$yolo-fg` token to `hermes.tcss` (default `#000000`). At runtime in the YOLO stripe branch, resolve `$yolo-fg` from CSS vars. Compute `contrast_ratio($yolo-fg, $yolo-bg)`. If < 4.5, flip FG to `#ffffff`. Use the `contrast_ratio` helper added in TOK-5.

### Tests

- `test_yolo_fg_token_exists` — `$yolo-fg` declared in hermes.tcss
- `test_yolo_auto_contrast_on_low_bg` — when `$yolo-bg` is dark and `$yolo-fg` is black, the stripe uses white FG

---

## TOK-9 — Per-skin `tool-tier-mcp-accent` re-tinted

### Problem

`hermes_cli/tui/hermes.tcss:123` declares `$tool-tier-mcp-accent: #9b59b6` (purple). This token is **separate** from the 8 old-style tokens collapsed in TOK-1; it is actively consumed by `body_renderers/_grammar.py::TIER_KEYS` (via the `"mcp"` key that will be removed from `TIER_KEYS` in TOK-1). In `hermes_cli/skins/matrix/DESIGN.md` line 258, `tool-tier-mcp-accent` is set to `#9b59b6` (purple) on an all-green skin. Same incongruity on Solarized and Tokyo-Night.

After TOK-1 removes `"mcp"` from `TIER_KEYS`, `$tool-tier-mcp-accent` becomes orphaned unless explicitly routed. Decision: retain as an `@skin-optional` accent for any future MCP-specific chrome; update the three incongruous skins.

Bundled re-tints: Matrix → `$accent` (phosphor green); Solarized → `#2aa198` (cyan); Tokyo-Night → `#7aa2f7` (blue).

### Tests

- `test_mcp_accent_re_tinted_per_skin` — asserts matrix/solarized-dark/tokyo-night `tool-tier-mcp-accent` does not equal `#9b59b6`

---

## TOK-10 — Feature-named tokens moved out of global namespace

### Problem

`hermes_cli/tui/hermes.tcss` lines 27–28 declare `$plan-now-fg: #ffb454` and `$plan-pending-fg: #888888` as global CSS variables. These tokens are only consumed at lines 305 and 309 inside `PlanPanel _NowSection` and `PlanPanel _NextSection` selectors in `hermes.tcss`, and are registered in `theme_manager.py::COMPONENT_VAR_DEFAULTS` lines 384–385.

Feature-scoped names leak into the skin global namespace with no semantic relationship to the `tool-*` prefix convention.

### Fix

Choose option (a): move to `PlanPanel` widget-scoped CSS vars. Steps:

1. Remove `$plan-now-fg` and `$plan-pending-fg` from `hermes.tcss` global declarations (lines 27–28).
2. Remove from `theme_manager.py::COMPONENT_VAR_DEFAULTS` (lines 384–385).
3. Move the colour values into `hermes_cli/tui/widgets/plan_panel.py::PlanPanel.DEFAULT_CSS` as literal hex values (widget DEFAULT_CSS does not support `$var` references to runtime skin vars, so use hardcoded hex with a comment citing the original value).
4. The TCSS selectors at lines 305/309 (`color: $plan-now-fg`) become the literal: `color: #ffb454` / `color: #888888` or can be removed from `hermes.tcss` and placed in `PlanPanel.DEFAULT_CSS` if structural CSS belongs there.

**Note:** `plan_panel.py` lines 12–13 already document these colour values — step 3 collapses documentation and definition into one place.

### Tests

- `test_plan_tokens_not_in_global_namespace` — assert neither `plan-now-fg` nor `plan-pending-fg` appears in `COMPONENT_VAR_DEFAULTS` or in the global `$var` declarations of `hermes.tcss`

---

## TOK-11 — Collapse sibling dim tokens

### Problem

`hermes_cli/tui/hermes.tcss`:
- Line 107: `$running-indicator-dim-color: #6e6e6e`
- Line 108: `$spinner-shimmer-dim: #555555`

Three hex steps apart, no semantic distinction described anywhere. `status_bar.py` line 344 reads `spinner-shimmer-dim` for the shimmer helper; line 1012 reads `running-indicator-dim-color` for the indicator. Both serve the same role: the dark end of a shimmer gradient.

### Fix

Single token `$shimmer-dim` (value `#555555`). Both call sites updated:
- `status_bar.py` line 344: `v.get("spinner-shimmer-dim", "#6e6e6e")` → `v.get("shimmer-dim", "#555555")`
- `status_bar.py` line 1012: `_vars.get("running-indicator-dim-color", "#6e6e6e")` → `_vars.get("shimmer-dim", "#555555")`

Add one release of aliases in `hermes.tcss`:

```css
/* DEPRECATED: remove in next release */
$running-indicator-dim-color: $shimmer-dim;
$spinner-shimmer-dim: $shimmer-dim;
```

**Deletion instruction:** remove alias declarations and `COMPONENT_VAR_DEFAULTS` stubs for both old names after one release.

### Tests

- `test_shimmer_dim_single_token` — assert `shimmer-dim` in `COMPONENT_VAR_DEFAULTS`; assert neither `running-indicator-dim-color` nor `spinner-shimmer-dim` appears as a first-class entry (only as deprecated aliases)
- `test_consumers_reference_unified_token` — both call sites in `status_bar.py` reference `shimmer-dim`

---

## Out of scope

- Glyph registry (SPEC-DSR).
- Animation curves / lerp space (SPEC-MOT touches `lerp_color_oklab` separately).

## Rollout

**PR 1:** TOK-3 (annotation + lint) + TOK-4/5/11 (low-risk colour fixes). TOK-3 ships first so the lint gate is live before PR 2 touches skin files.

**PR 2:** TOK-1 (tier collapse) — aliases for one release; cleans all 11 skin DESIGN.md files of old keys; updates `TIER_KEYS` to the 4-tier frozenset.

**PR 3:** TOK-2/6/7/8/9/10 (token additions + per-skin tinting).
