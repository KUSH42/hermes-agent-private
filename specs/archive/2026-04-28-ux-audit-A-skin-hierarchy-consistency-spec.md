# UX Audit A — Skin / Visual Hierarchy / Consistency Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings F1, F2, F3, F14, F16, F17
**Test file:** `tests/tui/test_ux_audit_a_skin_hierarchy.py`
**Estimated tests:** 12

---

## Summary

Tightens the visual hierarchy and skin-token consistency across the bottom chrome,
ReasoningPanel, ToolPanel category accents, and error surfaces. Removes dead
animation parameters from `AssistantNameplate`, makes the input-chevron alpha
phase-responsive, normalizes tier/category accent opacities under a documented
rule, and routes the error banner through the theme `$error` token instead of a
hardcoded literal. Also verifies code/doc alignment on the density-tier name
(`DEFAULT`).

This spec only touches **skin tokens, TCSS, and one code constant rename**. No
state-machine, layout-resolver, or service changes. Concept doc is FROZEN — no
clauses added.

---

## A1 — Remove dead nameplate idle-animation parameters

### Problem

`hermes_cli/tui/app.py:674-681` configures `AssistantNameplate` with
`effects_enabled=True`, `idle_effect="breathe"`, `glitch_enabled=True`, but
`hermes.tcss:727` sets `AssistantNameplate { display: none; }`. The animation
machinery (timers, reactive watchers, idle phase scheduler) runs against an
invisible widget — wasted motion budget and wakeups, and a footgun if anyone
flips `display:` back on without re-evaluating the quiet-aesthetic contract.

The three kwargs are expressed as `getattr(self, "_nameplate_effects", True)` etc.
These app-instance attributes (`_nameplate_effects`, `_nameplate_idle_effect`,
`_nameplate_glitch`) are set ONLY in the one construction line with hardcoded
defaults and nowhere else in `app.py` — they are dead configuration.

### Fix

1. In `app.py` nameplate construction, drop `effects_enabled`, `idle_effect`,
   `glitch_enabled` kwargs. Construct with defaults only. No separate cleanup of
   `_nameplate_effects` / `_nameplate_idle_effect` / `_nameplate_glitch` is
   needed — the `getattr` forms with defaults are harmless dead code.

2. In `AssistantNameplate.on_mount`, add a display guard immediately **after**
   the CSS-variable setup block (lines 821–839) but **before** the animation
   setup block (the `_init_decrypt()` / `set_interval` calls). Replace the
   existing `if not self._effects_enabled: return` guard with the display check:

   ```python
   # ... CSS var setup block (must run regardless of display) ...

   if self.styles.display == "none":
       return  # hidden — skip animation setup
   # existing animation setup: _init_decrypt(), set_interval, watchers...
   ```

   Do NOT place the guard at the very top of `on_mount` — the CSS var block
   (`_accent_hex`, `_text_hex`, `_idle_color_hex`, etc.) must resolve even for
   hidden widgets so the widget is paint-ready if display is later restored.

   **One-shot caveat:** this guard fires only at mount time. If display changes
   post-mount (e.g., via a future CSS-class toggle), animation will not start
   automatically. Callers must invoke the animation startup sequence explicitly.
   The public API (`set_phase`, `flash`, `_enter_idle_timer`) is left intact for
   this purpose.

3. Leave the public API surface intact.

### Tests (3)

Tests use minimal `_App(App)` subclasses with explicit `CSS =` to control
display — do **not** use `HermesApp` (VarSpec crash):

- `test_nameplate_idle_timer_not_started_when_hidden` — mount in an app with
  `CSS = "AssistantNameplate { display: none; }"`;
  assert `app.query_one(AssistantNameplate)._timer is None` after
  `pilot.pause()`. (`_timer` is the main 30fps interval set directly in
  `on_mount` at line 843 — it is `None` only when the animation guard fires
  early. `_idle_beat_timer` would pass trivially here regardless of the fix.)

- `test_nameplate_idle_timer_started_when_visible` — mount in an app with no
  CSS override (default block); assert `_timer is not None` after
  `pilot.pause()`. (Same rationale: `_idle_beat_timer` is only set on IDLE
  state transition — never immediately at mount — so it cannot confirm
  animation started.)

- `test_app_construction_no_animation_kwargs` — AST-parse `app.py`; find the
  `AssistantNameplate(...)` call; assert `effects_enabled`, `idle_effect`,
  `glitch_enabled` are not present as keyword argument names.

---

## A2 — Phase-responsive chevron opacity

### Problem

`hermes.tcss:340-360` transitions `#input-chevron` color by phase (done/idle →
streaming → error) but alpha stays constant. Error chevron is solid red but no
heavier than idle gray, while the rest of the error surface (banner background
`$error`) does carry weight. Chevron should be max-contrast on error,
medium on active phases, dim on idle/done.

### Fix

The actual phase CSS classes applied to `#input-chevron` are (per
`app.py:_CHEVRON_PHASE_CLASSES`):
`--phase-file`, `--phase-stream`, `--phase-shell`, `--phase-done`, `--phase-error`.

Add `opacity` to the base rule and each per-phase rule in `hermes.tcss`:

```css
#input-chevron {
    opacity: 0.55;
    transition: color 200ms in_out_cubic, opacity 200ms in_out_cubic;
}
#input-chevron.--phase-done   { opacity: 0.55; }   /* idle / completed */
#input-chevron.--phase-stream { opacity: 0.85; }   /* active streaming */
#input-chevron.--phase-file   { opacity: 0.85; }   /* active file op */
#input-chevron.--phase-shell  { opacity: 0.85; }   /* active shell */
#input-chevron.--phase-error  { opacity: 1.0;  }   /* max contrast */
```

Keep existing `color` declarations — only `opacity` is added.

### Tests (2)

- `test_chevron_phase_classes_have_opacity_rule` — read `hermes.tcss` as text;
  for each actual phase class (`--phase-done`, `--phase-stream`, `--phase-file`,
  `--phase-shell`, `--phase-error`), assert the corresponding `#input-chevron`
  selector block contains an `opacity:` declaration.

- `test_chevron_error_opacity_is_one` — assert the `opacity` value in
  `#input-chevron.--phase-error { ... }` equals `1.0` (highest among all
  phase rules).

---

## A3 — ReasoningPanel gutter parity with ToolPanel

### Problem

`hermes.tcss:203-206` ReasoningPanel uses
`border-left: vkey $tool-tier-thinking-accent 40%` — both a hardcoded color
reference and a low opacity (40%). ToolPanel category accents use 60–80%
(`hermes.tcss:805-816`). User scans the left gutter to group related chunks;
the reasoning gutter is too quiet to participate in that scan.

### Fix

Add a new skin token `$reasoning-accent` (default = `#0178D4`, same value as
`$tool-tier-thinking-accent`, but a separately nameable token).

Implementation follows the **3-edit rule** for new CSS variables:

1. **`hermes_cli/tui/theme_manager.py`** — add to `COMPONENT_VAR_DEFAULTS`:
   ```python
   "reasoning-accent": "#0178D4",  # ReasoningPanel gutter (Primary tier)
   ```

2. **`hermes_cli/tui/hermes.tcss`** — declare the variable (required at TCSS
   parse time):
   ```css
   $reasoning-accent: #0178D4;
   ```
   Then update the ReasoningPanel rule:
   ```css
   /* 60% = Primary tier — see category accent opacity rule below */
   ReasoningPanel { border-left: vkey $reasoning-accent 60%; }
   ```

3. **All 4 bundled DESIGN.md skins** (`catppuccin`, `matrix`, `solarized-dark`,
   `tokyo-night`) — add `reasoning-accent` to their `x-hermes.component-vars:`
   block. Use the same default value `#0178D4` unless the skin's palette has a
   better match.

### Tests (2)

- `test_skin_exports_reasoning_accent_var` — assert:
  (a) `"reasoning-accent"` key exists in `COMPONENT_VAR_DEFAULTS` in
  `theme_manager.py`;
  (b) `hermes.tcss` contains a line matching `$reasoning-accent:`;
  (c) all 4 bundled DESIGN.md skins contain `reasoning-accent` in their
  `x-hermes.component-vars` block (load each YAML and check the key).

- `test_reasoning_panel_gutter_at_60pct` — read `hermes.tcss` as text; find the
  `ReasoningPanel` rule block; assert the `border-left` value references
  `$reasoning-accent` and includes `60%`.

---

## A4 — Documented opacity rule for category accents

### Problem

`hermes.tcss:805-816` category accents mix opacities without explanation.
Current state (pre-fix):

| Category | Opacity |
|----------|---------|
| file | 80% |
| shell | 80% |
| code | 80% |
| search | 60% |
| web | 80% |
| agent | 40% |
| mcp | 80% |
| vision | 80% |

No comment in the TCSS explains the rule, and `agent` at 40% looks broken next
to file/shell at 80%. Reviewers can't tell if a new category should be 60 or 80.

### Fix

1. Standardize all categories under a tiered rule:

| Tier | Categories | Opacity |
|------|------------|---------|
| Critical | file, shell, vision | 80% |
| Primary  | web, mcp, code      | 60% |
| Utility  | search, agent       | 40% |

   Notes:
   - `error` is NOT a ToolPanel category — it is a state class (`tool-panel--error`).
     Error visual treatment is handled by `ToolPanel.tool-panel--error` rules,
     independent of category. Do not add a `ToolPanel.category-error` selector.
   - `vision` is retained at 80% (Critical) matching its current value; future
     reclassification is out of scope for this spec.
   - `code` moves 80% → 60% (Primary: code edits have moderate blast radius).
   - `web` and `mcp` move 80% → 60% (Primary: queries, no destructive side
     effects by default).

2. Add a TCSS comment block immediately above the category-accent rules:

   ```css
   /*
    * Category accent opacity is tiered by user-action criticality:
    *   80%  Critical paths — file write/read, shell exec, vision
    *   60%  Primary work — web/mcp tool calls, code edits
    *   40%  Utility surfaces — search lookups, agent dispatches
    * Error state uses tool-panel--error (not a category). New category?
    * Match the action's blast radius, not its frequency.
    */
   ```

3. Apply the new opacity values to the affected rules in `hermes.tcss`.

### Tests (2)

- `test_category_accent_opacity_table` — read `hermes.tcss` as text; for each
  category in the canonical table (file/shell/vision → 80%;
  web/mcp/code → 60%; search/agent → 40%), find the corresponding
  `ToolPanel.category-{cat}.tool-panel--accent` rule and assert the opacity
  percentage matches the table. Do NOT check `category-error` — no such
  selector exists or should exist.

- `test_category_opacity_comment_present` — read `hermes.tcss`; assert
  `"Category accent opacity is tiered"` appears in the file.

---

## A5 — Error banner uses theme `$error` token

### Problem

`hermes.tcss` `.error-banner` uses hardcoded `#cc3333` in its `border-left`
rule. Other error surfaces use `$error`. If a user-installed theme overrides
`$error`, the banner is visually disjoint.

### Fix

```css
.error-banner {
    border-left: vkey $error 80%;
    background: $error 12%;
    color: $error;
}
```

Replace the literal `#cc3333` with `$error`. Keep other existing rules
(padding, height, max-height, overflow) unchanged.

### Tests (1)

- `test_error_banner_uses_theme_error_token` — read `hermes.tcss` as text;
  extract the `.error-banner { ... }` rule body; assert no literal hex
  (`#[0-9a-fA-F]{3,6}`) appears in it and that `$error` is referenced for
  all color properties.

---

## A6 — Density tier vocabulary alignment (`DEFAULT` everywhere)

### Status: pre-verified — no doc changes needed

As of 2026-04-28, `docs/concept.md` already uses `DEFAULT` exclusively —
no occurrences of `\bSTANDARD\b` (case-sensitive) exist as a tier name.
The code also uses `DensityTier.DEFAULT`. No edits required.

The two tests below act as regression guards against future accidental
reintroduction of the wrong term.

### Tests (2)

- `test_concept_doc_uses_default_not_standard` — read `docs/concept.md`;
  assert `re.search(r"\bSTANDARD\b", text)` returns no match.

- `test_concept_doc_default_tier_referenced` — assert the substring
  `"DEFAULT"` appears as a density tier name (e.g., `DensityTier.DEFAULT` or
  `"DEFAULT (T1)"`) at least once.

---

## Implementation order

1. **A6** — regression-guard tests only; no edits.
2. **A4** — opacity table + comment; blocks A3 (which uses the new tier labels).
3. **A3** — `$reasoning-accent` token (3-edit rule: theme_manager + hermes.tcss +
   4 skins); depends on A4's documented tiering.
4. **A5** — error banner token swap; independent.
5. **A2** — chevron opacity; independent.
6. **A1** — nameplate dead-anim cleanup; independent and reversible.

---

## Test file layout

```python
# tests/tui/test_ux_audit_a_skin_hierarchy.py

class TestA1NameplateAnimDeadCode: ...   # 3
class TestA2ChevronPhaseOpacity: ...     # 2
class TestA3ReasoningAccent: ...         # 2
class TestA4CategoryOpacityTable: ...    # 2
class TestA5ErrorBannerToken: ...        # 1
class TestA6DensityVocab: ...            # 2
# Total: 12 tests
```

Most tests read `hermes.tcss` or Python source as text — no app run, no
Textual pilot. The two A1 timer tests (`test_nameplate_idle_timer_*`) are the
exception: they use minimal `_App(App)` subclasses with explicit `CSS =` and
`async with app.run_test() as pilot: await pilot.pause()` (not HermesApp —
VarSpec crash). All other tests (A2–A6) require no running app. Skin token
tests assert against `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` and YAML
skin files directly.
