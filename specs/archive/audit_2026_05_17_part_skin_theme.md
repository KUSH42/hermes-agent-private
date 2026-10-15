# Skin + CSS + Theme Audit — 2026-05-17

Scope: `hermes_cli/tui/hermes.tcss`, `theme_manager.py`, `skin_loader.py`,
`services/theme.py`, `build_skin_vars.py`, `color_utils.py`, `ansi.py`,
`cwd_strip.py`, `docs/skins/example-skin.yaml`, all bundled
`hermes_cli/skins/*/DESIGN.md`.

Methodology: cross-checked TCSS declarations vs `COMPONENT_VAR_DEFAULTS` and
selector references using `scan_tcss_references()` / `scan_tcss_declarations()`,
grepped hex literals + `!important` + duplicate selectors, audited
DESIGN.md/example-skin.yaml for orphan keys, and verified the
`_strip_ansi_bg` FG-corruption fix.

---

## A. TCSS ↔ Python defaults divergence

### [HIGH] [SKN-1] `$sub-agent-reasoning-text-color` / `$sub-agent-response-text-color` referenced in TCSS but never declared
**File:** `hermes_cli/tui/hermes.tcss:1164, 1169`
**Problem:** Both selectors reference `$sub-agent-reasoning-text-color` and
`$sub-agent-response-text-color`. `scan_tcss_declarations()` shows neither
name has a `$var:` declaration anywhere in the file, and neither is a Textual
built-in. Per `docs/reference_tcss_variable_gotcha.md`, this throws
`UnresolvedVariableError` on first CSS parse unless `get_css_variables()`
happens to be populated before parsing. The defaults exist in
`COMPONENT_VAR_DEFAULTS` (theme_manager.py:434-435) so the runtime lookup
works, but the file is one Textual restart away from a hard crash.
**Fix:** Add the two `$sub-agent-reasoning-text-color: #888888;` and
`$sub-agent-response-text-color: #d8d8d8;` declarations to the parse-time
block at the top of hermes.tcss (mirror COMPONENT_VAR_DEFAULTS).

### [HIGH] [SKN-2] `@skin-optional` annotations contradict `COMPONENT_VAR_DEFAULTS` required status
**File:** `hermes_cli/tui/hermes.tcss:25-148` vs `theme_manager.py:287-458`
**Problem:** TCSS comments label `$tool-mcp-accent`, `$tool-vision-accent`,
`$tool-unknown-accent`, `$panel-border`, `$pane-border`,
`$pane-border-focused`, `$footnote-ref-color`, `$tool-tier-file-accent`,
`$tool-tier-agent-accent`, `$tool-header-gutter-color`, `$error-timeout`,
`$browse-*` and others as `@skin-optional`. But in
`COMPONENT_VAR_DEFAULTS` they are plain `str`, not
`VarSpec(optional_in_skin=True)`. `validate_skin_payload(warn_missing=True)`
will warn any skin author who omits these keys ("missing component_vars
keys"). The annotation lies.
**Fix:** Either promote the affected entries to
`VarSpec(default=..., optional_in_skin=True, ...)` in theme_manager.py, or
flip the TCSS annotation to `@skin-required`. Pick one source of truth.

### [HIGH] [SKN-3] `$primary-darken-3` shadows a Textual auto-derived built-in
**File:** `hermes_cli/tui/hermes.tcss:103`, `theme_manager.py:338`
**Problem:** Textual auto-derives `$primary-darken-1/2/3` from `$primary`.
Declaring `$primary-darken-3: #4a7aaa;` (a fixed value computed against the
default `$primary: #0178D4`) silently overrides the auto-derivation, so
skins that override `$primary` get a darken-3 that no longer relates to
their new primary. `renderers.py:899` and `theme_manager.py:333` already
have a dedicated `$rule-settled-color` for the only real consumer; the
shadow declaration is leftover.
**Fix:** Delete the `$primary-darken-3` declaration in hermes.tcss and the
`COMPONENT_VAR_DEFAULTS` entry. Confirm `_get_textual_builtins()` reports
`primary-darken-3` so callers fall through to the built-in.

### [MED] [SKN-4] `$thinking-hue-shift-speed: 0.15;` is not a TCSS-valid value
**File:** `hermes_cli/tui/hermes.tcss:120`
**Problem:** TCSS parsers expect colour/length/keyword values for
`$var: ...;` declarations. `0.15` is a bare float used only by Python
(via `get_css_variables().get("thinking-hue-shift-speed")`). The
`$thinking-hue-shift-speed` reference does not appear in any TCSS selector
(only in `_NON_HEX_COMPONENT_VARS`), so the declaration is dead. Textual
may currently accept it silently but the convention violates the gotcha
doc ("rhs must be a literal hex").
**Fix:** Remove the `$thinking-hue-shift-speed: 0.15;` line from hermes.tcss.
The value is consumed by Python via the `COMPONENT_VAR_DEFAULTS` runtime
dict only.

### [MED] [SKN-5] 50+ TCSS `$var: ...;` declarations are dead (never referenced in any selector)
**File:** `hermes_cli/tui/hermes.tcss:26-154`
**Problem:** `scan_tcss_references()` reports the following declared but
never referenced in a TCSS selector: `attachment-chip-*` (5),
`brand-glyph-color`, `chevron-completion`, `chevron-locked`,
`chevron-rev-search`, `cite-chip-bg`, `cite-chip-fg`, `diff-add-bg`,
`diff-del-bg`, `error-auth`, `error-critical`, `error-dim`,
`error-network`, `error-timeout`, `footnote-ref-color`, `fps-hud-fg`,
`fps-hud-fg-dim`, `fuzzy-match-color`, `info`, `overlay-selection-bg`,
`pane-border`, `pane-border-focused`, `plan-now-fg`, `plan-pending-fg`,
`rule-accent-*` (2), `rule-bg-color`, `rule-dim-color`,
`rule-settled-color`, `rule-streaming-color`, `running-indicator-dim-color`,
`shimmer-dim`, `spinner-shimmer-*` (2), `status-context-color`,
`status-running-color`, `status-warn-color`, `success-dim`,
`text-muted-dim`, `thinking-chroma-*` (2), `thinking-hue-shift-speed`,
`thinking-spinner-*` (2), `tool-header-gutter-color`,
`tool-tier-file-accent`, `tooltip-*` (3), `user-accent`, `warning-dim`,
`yolo-fg`. Per `docs/reference_tcss_variable_gotcha.md` the gate exists so
selectors can resolve `$var` at parse time; declarations without selector
references are stale and not load-bearing.
**Fix:** Audit each: if consumed only via `get_css_variables().get(...)`
in Python, add to `_PYTHON_ONLY_COMPONENT_VARS` in `build_skin_vars.py` and
delete the TCSS declaration. If consumed in a widget DEFAULT_CSS (e.g.
`$tooltip-*` in `tooltip.py`), keep the declaration only if the widget's
DEFAULT_CSS is parsed against the app stylesheet (verify per widget).

### [MED] [SKN-6] `$rule-bg-color: #1e1e1e` duplicates `$app-bg: #1e1e1e`
**File:** `hermes_cli/tui/hermes.tcss:78, 126`; `theme_manager.py:291, 329`
**Problem:** Two distinct variables exist with identical defaults and
identical semantic intent ("background the rule fades to"). `renderers.py:977`
falls back from one to the other: `v.get("rule-bg-color") or v.get("app-bg", ...)`.
Skin authors must remember to override both in lockstep or rules fade to
the wrong colour. The example skin documentation correctly notes
"rule-bg-color MUST match app-bg", but this is a contract that should be
enforced, not a footnote.
**Fix:** Remove `rule-bg-color` from `COMPONENT_VAR_DEFAULTS` and the TCSS
declaration. Update `renderers.py` to read `app-bg` directly. If a use case
exists for them to differ, document one concrete example; currently no
skin in `hermes_cli/skins/` sets them to different values.

---

## B. DESIGN.md ↔ TCSS / docstring divergence

### [HIGH] [SKN-7] `docs/skins/example-skin.yaml` uses unrecognized key `drawille-canvas-color`
**File:** `docs/skins/example-skin.yaml:269`
**Problem:** The commented example references `drawille-canvas-color` (old
spelling) but the canonical key is `drawbraille-canvas-color` (note the "b").
A user who uncomments the example to copy-paste will get an "unknown
component_vars keys (ignored)" warning and silent fallback to `#00d7ff`.
**Fix:** Rename the example key to `drawbraille-canvas-color`.

### [HIGH] [SKN-8] `running-indicator-hi-color` documented but not registered
**File:** `hermes_cli/skin_engine.py:159`, `docs/skins/example-skin.yaml:260`
**Problem:** Both the skin_engine.py docstring and example-skin.yaml
advertise a `running-indicator-hi-color` component var, but it does not
exist in `COMPONENT_VAR_DEFAULTS`. Setting it in a skin will trigger an
"unknown component_vars keys (ignored)" warning and be silently dropped.
**Fix:** Either add `"running-indicator-hi-color"` to
`COMPONENT_VAR_DEFAULTS` (theme_manager.py) and wire one consumer, or
delete the dangling docs/example entries.

### [MED] [SKN-9] `hermes/DESIGN.md` injects skin-template tokens via `'{colors.ui-accent}'`
**File:** `hermes_cli/skins/hermes/DESIGN.md:207, 211`
**Problem:** Two component-vars use brace-template strings:
`attachment-chip-fg: '{colors.ui-accent}'` and
`attachment-chip-remove-fg: '{colors.ui-error}'`. `validate_skin_payload`
calls `_validate_hex()` on every component_vars value (theme_manager.py:231).
The hex regex `^#[0-9a-fA-F]{6,8}$` will reject `'{colors.ui-accent}'` with
`SkinValidationError`, blocking skin load unless brace expansion happens
before validation. Verify whether `load_design_md_payload` expands these
templates pre-validation; if not, this is a load-time crash for the bundled
default skin.
**Fix:** Either expand `{colors.*}` references in
`load_design_md_payload.to_loader_tuple()` before they reach validation, or
replace the two values with literal hex in `hermes/DESIGN.md`.

### [LOW] [SKN-10] `hermes/DESIGN.md` overrides `primary-darken-3: #4a7aaa` redundantly
**File:** `hermes_cli/skins/hermes/DESIGN.md:190`
**Problem:** If SKN-3 is fixed by removing `primary-darken-3` from
`COMPONENT_VAR_DEFAULTS`, every bundled DESIGN.md that sets it
(check all 10 skins) will start failing the SK-M3 drift gate.
**Fix:** Coordinate with SKN-3 — either delete from every DESIGN.md or
keep both.

---

## C. CSS rule quality / duplicates / dead selectors

### [MED] [SKN-11] Density-compact padding rules are no-ops
**File:** `hermes_cli/tui/hermes.tcss:774-778`
**Problem:** `HermesApp.density-compact StatusBar { padding: 0 1; }`,
`HintBar`, `ImageBar`, `VoiceStatusBar` all set `padding: 0 1` — but the
base selectors at lines 309, 298, 482, 496 already declare `padding: 0 1`.
The density-compact rules add no visual change. They consume specificity
budget that may surprise future authors expecting compact-mode trimming.
**Fix:** Either bump compact padding to `padding: 0` (true compaction) or
delete the redundant rules.

### [LOW] [SKN-12] `AssistantNameplate` defines colour rules while always hidden
**File:** `hermes_cli/tui/hermes.tcss:788, 1078-1087`
**Problem:** Line 788 sets `AssistantNameplate { display: none; }` (always
hidden, per the comment "animation state drives TitledRule via
link_to_rule()"). Lines 1078-1087 then define `height: 1; padding: 0 1;
background: transparent;` and an `.--error` color rule. All dead — the
widget never renders. The density-compact variant at 789 is also a no-op
duplicate of 788.
**Fix:** Delete lines 789 and 1078-1087, or unhide the widget and remove
line 788. Pick one architecture.

### [LOW] [SKN-13] `SessionBar` uses `!important` while declared dead
**File:** `hermes_cli/tui/hermes.tcss:302`
**Problem:** `SessionBar { display: none !important; }` is the only
`!important` in the file. Comment says "indicator folded into StatusBar". If
the widget is truly dead, delete the rule and the widget class instead of
forcing visibility. `!important` is an escape hatch that future authors
will copy, normalising it.
**Fix:** Delete the `SessionBar` widget class if confirmed dead, and remove
the CSS rule. If kept for backwards compat, drop `!important` (an unstyled
DOM-orphan widget is invisible by default).

### [LOW] [SKN-14] `.--browse-focused` `border: tall` collides with `border-left: vkey` accents
**File:** `hermes_cli/tui/hermes.tcss:569-580`
**Problem:** Browse-focused selectors use `border: tall $accent 40%`
(shorthand sets all 4 sides). The same widgets carry `border-left: vkey
$category-accent` from the category rules at lines 873-885. CSS shorthand
on `border` resets every side including `border-left`, so the category gutter
disappears the moment a panel becomes browse-focused. If this is intentional
("focus eats the category gutter"), document it; if not, swap to
`outline: tall $accent 40%` to preserve the gutter.
**Fix:** Replace `border: tall` with `outline: tall` in the three
`--browse-focused` rules so the category accent stays visible.

### [LOW] [SKN-15] `_ContextSep` selector misuses `color` for a separator background
**File:** `hermes_cli/tui/hermes.tcss:670`
**Problem:** `ContextMenu > _ContextSep { color: $text-muted; }` styles
text colour, but separators typically don't render text — they render a
horizontal rule or padding. Verify whether `_ContextSep` actually emits a
glyph; if not, the rule is dead.
**Fix:** If `_ContextSep` is a 1-row divider, use `background: $text-muted
20%;` or delete the rule.

---

## D. Theme service / threading

### [MED] [SKN-16] `_skin_consumers` registry holds module-level callables strongly forever
**File:** `hermes_cli/tui/services/theme.py:40, 56-65`
**Problem:** `register_skin_consumer` stores `WeakMethod` only for bound
methods; module-level functions are stored strongly. Each test that
imports a module-level consumer permanently leaks the test's module into
`_skin_consumers`. There is no per-test reset hook visible in the file.
For long-running TUIs this is fine; for the 2900-test suite this can
shadow widgets across tests.
**Fix:** Add `_skin_consumers.clear()` exposure or a pytest fixture that
resets it. Document the leak in the docstring.

### [MED] [SKN-17] `_apply_overrides` updates two dicts but only one is guarded against partial reads from `css_variables`
**File:** `hermes_cli/tui/theme_manager.py:962-973`
**Problem:** `_apply_overrides` correctly takes the lock before
`self._css_vars.update(...)` and `self._component_vars.update(...)`, but
the docstring says it's called from `load()`. `load()`'s validation path
calls `_apply_overrides` after `validate_skin_payload`; the latter
re-acquires the lock inside the same critical section (lines 566-574,
"snapshot under lock before splat"). There is no recursive-lock guard.
Standard `threading.Lock` would deadlock on the same thread re-entering;
verify whether the code path always releases between calls.
**Fix:** Trace the call: lock at 566 (held briefly to snapshot), released
implicitly at `with` exit, validation runs without lock, then
`_apply_overrides` re-acquires at 971. Likely safe but the nested-lock
risk merits an inline comment.

### [LOW] [SKN-18] `ThemeService._do_refresh_runtime_skin_consumers` does manual fan-out instead of using `_skin_consumers`
**File:** `hermes_cli/tui/services/theme.py:145-215`
**Problem:** The method hard-codes calls to `StatusBar`, `ToolBlock`,
`StreamingCodeBlock`, `MessagePanel._response_engine.refresh_skin`,
`ReasoningPanel`, `ThinkingWidget`, `DrawbrailleOverlay._orchestrator`,
`PreviewPanel`, `VirtualCompletionList`. Adding a new theme-aware widget
requires editing this method — the `_skin_consumers` registry was
introduced to avoid exactly this. Every widget here that does not
already register itself is a future regression risk.
**Fix:** Migrate each widget to `register_skin_consumer` in its
`on_mount`/`on_unmount`, and delete the hard-coded fan-out.

---

## E. Hex literal hygiene

### [LOW] [SKN-19] `browse_minimap.py` has hard-coded `#7aa2f7` and `#1e2030` fallbacks
**File:** `hermes_cli/tui/browse_minimap.py:42, 46, 66, 83, 94`
**Problem:** Five literal hex strings (`#7aa2f7` for accent, `#1e2030` for
panel-darken-1) are inlined as cache initialisers and `.get(..., default)`
fallbacks. These appear to be tokyo-night palette values — they will
diverge from any other skin's accent. No `il-tok-1-exempt:` comment to
explain why.
**Fix:** Either add `il-tok-1-exempt:` justification comments or read the
defaults from `COMPONENT_VAR_DEFAULTS` at module import.

### [LOW] [SKN-20] `tool_panel/_actions.py` references `"base"` key not in COMPONENT_VAR_DEFAULTS
**File:** `hermes_cli/tui/tool_panel/_actions.py:484`
**Problem:** `get_css_variables().get("base", "#1e1e2e")` — `base` is the
Catppuccin theme's `$base` var, listed in
`_PYTHON_GATE_EXEMPT_KEYS` in build_skin_vars.py. For non-Catppuccin
skins the value `"#1e1e2e"` (a Catppuccin Mocha background) leaks
through. This is the only place `base` is read outside Catppuccin
contexts; other skins inherit the wrong fallback.
**Fix:** Replace with `get("app-bg", "#1e1e1e")` or use a chained
`get("base") or get("app-bg", ...)`.

### [LOW] [SKN-21] `drawbraille_overlay.py:335` hard-codes Matrix-green `#00ff41`
**File:** `hermes_cli/tui/drawbraille_overlay.py:335`
**Problem:** `"color": "#00ff41"` is the Matrix skin's accent baked into
the overlay default. Other skins (e.g. ares with copper accents) get a
green frame instead of their skin's accent. No exempt comment.
**Fix:** Resolve via `_resolve_color("$accent", app)` at render time.

---

## F. ANSI / cwd_strip

### [INFO] [SKN-22] ANSI bg-stripper FG fix is intact
**File:** `cli.py:228-234`
**Problem:** None — verified the 2026-05-09 fix from
`project_strip_ansi_bg_fg_corruption_fix.md` is still in place. The two
early branches for `38;2` and `38;5` FG sequences consume verbatim before
the bg-pattern match. `tests/cli/test_strip_ansi_bg.py` covers regressions.
(Note: the function lives in `cli.py` outside the TUI tree, so the
"production-code hex audit" of `hermes_cli/tui/` cannot catch a future
divergence — consider moving it under `hermes_cli/tui/ansi.py` for
gate coverage.)

### [LOW] [SKN-23] `cwd_strip._CWD_RE` uses `re.DOTALL` with non-greedy match — overmatch risk lingers
**File:** `hermes_cli/tui/cwd_strip.py:18-21`
**Problem:** The backreference `\1` is correctly used (per the comment
`STR-CWD-DOTALL-OVERMATCH`), but `re.DOTALL + .*?` still has worst-case
quadratic behaviour on pathological inputs (e.g. many unclosed
`__HERMES_CWD_xxx__` tags from a truncated stream). For TUI input this
is unlikely, but if a shell hook ever leaks an open tag the regex will
backtrack across the entire output buffer.
**Fix:** Bound the inner group: `r"__HERMES_CWD_([0-9a-f]{8,32})__([^_]{0,4096})__HERMES_CWD_\1__"`
(or similar) to cap backtracking.

---

## Notable strengths

1. **Single source of truth for ANSI regexes** (`hermes_cli/tui/ansi.py`)
   plus the `ILANSI-1` invariant gate prevents the historic
   strip-pattern divergence across modules.
2. **`_check_drift()` in `build_skin_vars.py`** is the strongest part of
   the system — forward + inverse + border-hex + DESIGN.md + var-usage-typo
   passes cover almost every drift vector.
3. **`ThemeManager._swap_source()`** correctly serialises the
   `(path, mtime_ns, digest)` triple under `_source_lock` so the watcher
   thread never observes a partial fingerprint — well-documented THR2-4.
4. **`validate_skin_payload`** rejects 8-digit-hex alpha values with a
   `UserWarning` rather than silently stripping, and treats glyph keys
   distinct from colour keys (`_GLYPH_HEX_RE`).
5. **`_DEFAULT_CSS_RE` border-hex scanner** (`build_skin_vars.py:592-617`)
   catches the most common "drift inside widget DEFAULT_CSS" footgun.
6. **`refresh_skin_consumers` with `WeakMethod`** for bound-method
   widgets prevents the obvious widget-leak that the old strong-ref
   registry would have caused.
7. **Snapshot-and-rollback in `ThemeManager.load()`** (SKN5-13) keeps
   the user on the previous skin when a typo crashes the loader.
