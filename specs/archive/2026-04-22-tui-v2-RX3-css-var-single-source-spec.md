# RX3 — CSS variable single-source-of-truth + lint

**Status:** IMPLEMENTED

**Date:** 2026-04-22
**Parent:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` (Hermes TUI Redesign v2 — Audit & Ranked Proposal)
**Tier:** Strategic, cross-cutting. Not in original R1–R14 list; added on review as infrastructural prerequisite for Phase 1 (R4 mixin-to-services + R14 splits) and Phase 3 surface work (new component vars will land).
**Severity:** H (ship-blocker for v2 skin stability). **Effort:** ~3 days spread across 4 phases.
**Spec only. No code.**

---

## 1. Problem

The skin system is the "one over-engineered thing that pays off" (parent proposal §5). The *authoring* surface of that system is not: adding a new component CSS variable requires three coordinated edits, and missing one produces a silent render glitch with no friendly error.

### 1.1 Current three-places contract

Adding a new `$var-name` today requires:

1. **`COMPONENT_VAR_DEFAULTS`** — dict in `hermes_cli/tui/theme_manager.py`. Provides the Python fallback default.
2. **`$var-name: <default>;` declaration** — in `hermes_cli/tui/hermes.tcss` under the `/* Component Part variables */` comment block. Required at Textual TCSS parse time; `get_css_variables()` alone is insufficient because Textual 8.x parses widget `DEFAULT_CSS` at class-definition time (before any skin has been applied).
3. **`component_vars:` docstring** — in `hermes_cli/skin_engine.py` module docstring. Documents the key for skin authors.

Bundled skins (`hermes_cli/skins/*.yaml`) and user skins (`~/.hermes/skins/*.yaml`) may also provide `component_vars:` entries; missing entries silently fall back to the Python default.

### 1.2 Recurring failure modes (evidence)

- **full2 audit finding B1** — `$panel-border` referenced in `SourcesBar.DEFAULT_CSS` but never declared in `hermes.tcss` and never added to `COMPONENT_VAR_DEFAULTS`. TCSS parser treated it as empty. Symptom: invisible panel border. Detected by humans by-eye, not by CI.
- **Memory index entry** `reference_tcss_variable_gotcha.md` — "recurring gotcha; new `$var-name` must be declared in .tcss file, `get_css_variables()` alone insufficient at parse time". This memory exists *because the bug has been hit more than once*.
- **Skin audit (commit `fdff67c7`)** — `skins/matrix.yaml` was 29/47 keys complete. 18 component vars added in Passes 5–10 were never back-ported to matrix. User-shipped skin silently displayed default values for 18 fields. No test caught it.
- **Passes 5–10 review** — every pass added 1–4 new component vars; every pass produced at least one "forgot to declare in .tcss" or "forgot to add to matrix" follow-up commit.

### 1.3 Why the gotcha persists

- Drift is silent. Textual 8.x `DEFAULT_CSS` parse raises `StylesheetParseError` on some missing-variable shapes but passes others through as empty strings — so tests that just mount a widget pass, and visual diff is the only signal.
- The three edit sites are in three different files in two different packages (`hermes_cli/tui/` and `hermes_cli/`). No file cross-references the others.
- Skin authors (users, not Hermes developers) cannot see the canonical list of keys without reading three source files.
- Pydantic/dataclass validation exists for nothing in the skin pipeline. `ThemeManager.load_dict()` accepts any dict.

### 1.4 Cost of doing nothing

- Every R-item in the parent proposal that lands a new widget (R1 plan panel, R6 diff queue, R7 session strip, R9 cost HUD in StatusBar, R11 browse badge, R13 reasoning pane split) will add 2–6 component vars each. At the current drift rate, expect 1–3 skin-drift bugs per R-item.
- The TUI skill file already carries ~3 gotchas about this pattern; each one costs junior contributors ~30 min to discover.
- User-authored skins will break silently on Hermes upgrades.

---

## 2. Goals

- **G1** A new developer adding a component var touches **one** file (`COMPONENT_VAR_DEFAULTS`). Optionally updates bundled skins.
- **G2** CI fails loudly on any drift between the three current sites.
- **G3** User-authored skins with missing keys produce a single warning at load, with the full list of missing keys and their defaults — no silent fallback in debug/dev mode.
- **G4** Existing `feat/textual-migration` semantics preserved: `load_dict()` does NOT apply overrides (live-preview contract); `load()` does. Two-layer architecture (legacy `skin_engine.py` ANSI/banner layer + `theme_manager.py` CSS layer) preserved.

### 2.1 Non-goals

- **N1** Not changing the skin YAML/JSON file format.
- **N2** Not adding a GUI skin editor.
- **N3** Not touching the legacy `SkinEngine` ANSI/banner layer (colors/spinner/branding/diff). That layer has its own schema in `skin_engine.py`; it is orthogonal to the Textual CSS variable layer this spec covers.
- **N4** Not rewriting the `vars:` (raw Textual CSS override) or semantic keys (`fg`/`bg`/`accent`/…) layers. Those are stable.
- **N5** Not replacing `ThemeManager` or `skin_loader.py`.

---

## 3. Current state audit (must be produced as part of Phase 1)

Phase 1 ships a scanner that prints a matrix. The matrix is the first deliverable and the document against which all later cleanup is measured.

### 3.1 Inputs to enumerate

- **A — TCSS-referenced vars.** Every `$var-name` token in `hermes_cli/tui/hermes.tcss`. Regex: `\$[a-z][a-z0-9-]+`. Textual built-ins (below) excluded.
- **B — Widget-referenced vars.** Every `$var-name` token inside any `DEFAULT_CSS = """..."""` block across `hermes_cli/tui/**/*.py`. Grep target: `DEFAULT_CSS\s*=`.
- **C — Python defaults.** Every key in `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`.
- **D — TCSS declarations.** Every `$var-name: <value>;` declaration line in `hermes.tcss` (distinct from *references*).
- **E — Docstring keys.** Every `component_vars:` key in `skin_engine.py` module docstring.
- **F — Bundled skin keys.** For each `hermes_cli/skins/*.yaml` (currently `matrix.yaml`, `catppuccin.yaml`, `solarized-dark.yaml`, `tokyo-night.yaml`, plus any added by the tabbed-skin-picker spec), every key under `component_vars:`.
- **G — User skin keys.** For each `~/.hermes/skins/*.yaml|json`, every key under `component_vars:` (dev convenience only; not a CI gate).

### 3.2 Textual built-in var allowlist

Textual built-ins MUST NOT be required in `COMPONENT_VAR_DEFAULTS`. The lint tool treats them as an always-valid allowlist.

**Source of truth is Textual itself, not a hand-maintained list.** At test import time the lint module calls `App().get_css_variables()` on a bare `App` subclass (no custom skin applied) and freezes the returned key set into `TEXTUAL_BUILTIN_VARS`. This automatically covers every base color (`$primary`/`$secondary`/`$accent`/`$success`/`$warning`/`$error`/`$foreground`/`$background`/`$surface`/`$panel`/`$boost`), every `-lighten-1/2/3` and `-darken-1/2/3` variant, auto-contrast text variants (`$text-primary`, `$text-accent`, `$text-success`, `$text-warning`, `$text-error`, `$text-secondary`), scrollbar family (`$scrollbar`, `$scrollbar-background`, `$scrollbar-hover`, `$scrollbar-active`, `$scrollbar-corner-color`), widget-specific built-ins (`$block-cursor-*`, `$input-selection-background`, `$footer-background`, `$link-color`, `$link-background`, `$link-hover-*`), plus `$text`, `$text-muted`, `$text-disabled`.

**Version-pin safeguard.** The lint module asserts `textual.__version__` starts with a pinned major/minor (currently `"8."`) and raises on mismatch, printing the newly-introspected set so the maintainer can bump the pin intentionally. This avoids silent drift when Textual renames or drops a built-in.

Hand-enumerated fallback: if `App().get_css_variables()` cannot be called (import-time error path), the module falls back to the full enumerated set embedded in `TEXTUAL_BUILTIN_VARS_FALLBACK`. This is machine-generated once and checked in; no glob patterns.

### 3.3 Output matrix shape

Row per unique var name; columns:

| var | in-tcss-decl (D) | in-py-default (C) | in-docstring (E) | matrix.yaml (F) | catppuccin.yaml | solarized-dark.yaml | tokyo-night.yaml | referenced (A∪B) |
|-----|------------------|-------------------|------------------|-----------------|-----------------|---------------------|------------------|------------------|

Each cell: `✓` / `—` / `(textual builtin)`.

A healthy row has all of D, C, E, F… populated *or* is marked textual-builtin. Any row with a mix of ✓/— is drift.

Expected findings at time of spec:
- At least one reference in A∪B missing from C (reproduces the `$panel-border` B1 class of bug; after the post-full2 fix, this list may be empty — lint must still guard regressions).
- Non-trivial number of C keys missing from F (matrix.yaml drift was 18 keys at one point; post-fix it is 0, but the next R-item could re-introduce drift).
- E (docstring) drifts more than any other column because no one reads it during reviews.

---

## 4. Single-source-of-truth choice

### 4.1 Options considered

**(a) Python dict is source.** `COMPONENT_VAR_DEFAULTS` is canonical. A build step *generates* the TCSS declaration block in `hermes.tcss` and *generates* the `component_vars:` section of the `skin_engine.py` docstring. Skin YAML remains hand-maintained but validated.

**(b) TCSS is source.** Parse declarations from `hermes.tcss` into a Python dict at import time. Drop `COMPONENT_VAR_DEFAULTS`. Docstring generated from parsed values.

**(c) New registry file.** A `hermes_cli/tui/component_vars.yaml` (or `.toml`) that drives all three outputs.

### 4.2 Recommendation: **(a) — Python dict as source.**

Rationale:

1. **Python dict is already the defaults layer.** `ThemeManager.css_variables` already returns `{**_css_vars, **_component_vars}` with `COMPONENT_VAR_DEFAULTS` as the fallback seed. Making it canonical formalises what is already true.
2. **Description comments are typed.** Python dict can grow into `dict[str, VarSpec]` where `VarSpec` is a dataclass carrying `default`, `description`, `since_version`, `optional_in_skin` flags. The TCSS comment block and docstring are then derivatives. YAML and TOML cannot carry typed per-entry metadata as naturally.
3. **Import-time stability.** (b) requires parsing TCSS at import to populate Python defaults — chicken-and-egg with the widget classes that load `DEFAULT_CSS` at class-definition time. The import order becomes subtle. (a) has no such coupling: Python dict exists first, TCSS is generated offline.
4. **Single PR per change.** A new var = one commit editing `theme_manager.py`; pre-commit regenerates TCSS and docstring. No three-file PRs.
5. **No new file type.** (c) adds a registry file that humans would have to learn to edit. The team already edits `theme_manager.py`.

### 4.3 What stays hand-written

- **Selectors and rules in `hermes.tcss`** — 100% untouched by generation. Generation only writes the variable declaration block.
- **`skin_engine.py` module docstring prose** — only the `component_vars:` key list inside the docstring is generated; everything around it is preserved.
- **Skin YAML files** — fully hand-written. Generator does NOT rewrite skin files. (It may offer an opt-in `--fill-skin` mode in a later phase; not part of the initial spec.)

---

## 5. `VarSpec` dataclass (design; not code)

`COMPONENT_VAR_DEFAULTS` evolves from `dict[str, str]` to `dict[str, VarSpec]` with fields:

- `default: str` — hex or color string. Current value.
- `description: str` — short line used in TCSS generated comment + skin_engine.py docstring.
- `since: str | None` — first Hermes version that needed this var. Optional; nice for audits.
- `optional_in_skin: bool = False` — if `True`, T3 skin-coverage test treats absence as a warning, not an error. Use for experimental / preview-only vars.
- `category: str | None` — freeform group tag (e.g. `"input"`, `"status"`, `"tool"`, `"rule"`, `"browse"`, `"nameplate"`, `"spinner"`) used by the generator to emit grouped comment blocks in TCSS + docstring. Matches the categorisation already latent in skin-reference.md.

Backwards compatibility: during migration, entries may be either `str` (treated as `VarSpec(default=value)`) or `VarSpec`. Phase 4 removes the `str` shortcut.

### 5.1 Migration shim — call-site matrix

The existing codebase has four sites that read `COMPONENT_VAR_DEFAULTS`. All must route through the unwrap helper during the mixed-type window:

```python
def _default_of(x: str | VarSpec) -> str:
    return x if isinstance(x, str) else x.default

def _defaults_as_strs() -> dict[str, str]:
    return {k: _default_of(v) for k, v in COMPONENT_VAR_DEFAULTS.items()}
```

Call-site matrix (paths relative to repo root):

| # | File | Current shape | Post-shim |
|---|------|---------------|-----------|
| 1 | `hermes_cli/tui/theme_manager.py` — `ThemeManager.__init__` | `self._component_vars = dict(COMPONENT_VAR_DEFAULTS)` | `self._component_vars = _defaults_as_strs()` |
| 2 | `hermes_cli/tui/theme_manager.py` — `_apply_overrides` path | merges into `self._component_vars: dict[str, str]` | unchanged (already str-valued after shim) |
| 3 | `hermes_cli/tui/theme_manager.py` — `css_variables` property | returns `{**_css_vars, **_component_vars}` | unchanged |
| 4 | `tests/tui/test_theme_manager.py` (and any skin test asserting defaults) | `COMPONENT_VAR_DEFAULTS["cursor-color"] == "#FFF8DC"` | `_default_of(COMPONENT_VAR_DEFAULTS["cursor-color"]) == "#FFF8DC"` |

The shim is landed in Phase 3 (before the VarSpec migration in Phase 4) so that Phase 4 is a pure type-promotion of the dict values with zero call-site changes. T8 (new) asserts no call site consumes `COMPONENT_VAR_DEFAULTS` values without `_default_of` — grep test.

---

## 6. Generation pipeline

### 6.1 Entry points

- `python -m hermes_cli.tui.build_skin_vars` — regenerate TCSS block + docstring. Exits 0 on success, non-zero on conflict.
- `python -m hermes_cli.tui.build_skin_vars --check` — compare current file contents against what generation would produce; exit non-zero if drift. Used in CI.
- Pre-commit hook (`.pre-commit-config.yaml`) — runs `--check`, prints unified diff of the would-be change, fails the commit.

### 6.2 TCSS generation — BEGIN/END markers

The generator writes (and the `--check` mode reads) a fenced block inside `hermes.tcss`:

```
/* ====== GENERATED: component-vars BEGIN (do not edit; see COMPONENT_VAR_DEFAULTS) ====== */
/* hash: sha256:<hex>                                                                     */
/* category: input                                                                         */
$cursor-color: #FFF8DC;           /* HermesInput cursor glyph/block */
$cursor-selection-bg: #3A5A8C;    /* Text selection highlight */
...
/* category: status */
$status-running-color: #FFBF00;
...
/* ====== GENERATED: component-vars END ==================================================== */
```

Rules:

- The block must appear exactly once in `hermes.tcss`. A missing or duplicated marker is a hard failure.
- Everything outside the markers is never touched by the generator.
- Category sub-headings (`/* category: <name> */`) are emitted in stable alphabetical order on the category name, then alphabetical on var name within a category. Deterministic output is required for `--check`.
- The `hash:` line is `sha256` over the full `VarSpec` tuple: `(category, name, default, description, since, optional_in_skin)`. `--check` recomputes hash; mismatch means someone hand-edited the block OR a description/flag changed without regeneration. Including `description` catches drift between the TCSS comment and the Python source (otherwise description-only edits slip past).
- **Alphabetical order from run #1** (final choice). Earlier drafts proposed preserving hand-written order on the first run, but this creates a hidden reorder diff on the *second* regeneration — any R-branch rebased between run #1 and run #2 hits the full alpha-sort conflict anyway, and `--check` locally passes on a partially-sorted tree that the next real run will rewrite. Cleaner to accept the one-time alpha-sort reorder inside the Phase 4 PR itself and never again. Phase 4's freeze-window protocol (§9) handles the concurrent-branch risk explicitly; ordering heuristics would only defer the problem. Within a category, ordering is strict ASCII on `name`.

### 6.3 Docstring generation

Same marker pattern in `skin_engine.py` module docstring:

```
# ── Component Part variables (injected by ThemeManager) ─────────────────
# BEGIN:generated-component-vars  (do not edit; run build_skin_vars)
component_vars:
  cursor-color:       "#FFF8DC"   # HermesInput cursor glyph/block
  ...
# END:generated-component-vars
```

Same deterministic ordering and hash rules.

### 6.4 Conflict detection

Generator refuses to run and reports clearly when:

- Any `$var-name: <value>;` declaration appears OUTSIDE the generated block in `hermes.tcss` for a name that IS in `COMPONENT_VAR_DEFAULTS`. (Developer tried to hand-declare a var that's already managed.)
- Any var inside the generated block is NOT in `COMPONENT_VAR_DEFAULTS` (block hand-edited; hash mismatch catches this too).
- Either marker missing or out of order.
- More than one block per file.

### 6.5 Where generation does NOT run

- Not at runtime. `build_skin_vars` is a developer/CI tool.
- Not on `pip install`. End users never regenerate.
- Not as a Textual lazy import. Keeps import graph simple.

---

## 7. Lint / validation tests

All tests live in `tests/tui/test_css_var_single_source.py`. Pytest only, no subprocess shell-outs — the lint logic is importable and tested directly.

### 7.1 T1 — every referenced var exists or is built-in

**Scan:**
- All `$var-name` in `hermes_cli/tui/hermes.tcss` outside of declarations (i.e. references in selectors/rules).
- All `$var-name` in every `DEFAULT_CSS = """..."""` block found in `hermes_cli/tui/**/*.py` and `hermes_cli/tui/widgets/**/*.py`.

**Assert:** each name is in `COMPONENT_VAR_DEFAULTS` OR in `TEXTUAL_BUILTIN_VARS`.

**Failure message:** per-var, list the first 3 source locations that reference it. Reminds the developer where to look.

### 7.2 T2 — every COMPONENT_VAR_DEFAULTS key is declared in TCSS

**Scan:** parse the generated block in `hermes.tcss`; extract declared names.

**Assert:** set-equal with `COMPONENT_VAR_DEFAULTS.keys()`.

**Failure message:** bi-directional diff ("in Python, missing from TCSS: [...]; in TCSS, missing from Python: [...]") and the single-line remedy ("run `python -m hermes_cli.tui.build_skin_vars`").

### 7.3 T3 — every bundled skin covers all keys

**Scope:** T3 scans **bundled skins only** (`hermes_cli/skins/*.yaml`). User-authored skins (`~/.hermes/skins/*.yaml`) get warning-only treatment at runtime per §8.3. This split keeps T3 a strict CI gate on what Hermes ships while leaving user skins tolerant of Hermes upgrades.

**Scan:** for each `hermes_cli/skins/*.yaml`, load via `yaml.safe_load`, extract `component_vars` keys.

**Assert:** for each skin, missing keys (in `COMPONENT_VAR_DEFAULTS` but not in skin) are empty, EXCEPT keys marked `optional_in_skin=True`.

**Failure modes:**
- Missing required key → test fails with `AssertionError`, listing missing keys per skin.
- Missing optional key → warning via `warnings.warn()`; test passes. CI surfaces warnings via `-W error::UserWarning` gated at job level, not at the test level.

**Unknown keys:** a skin with `component_vars:` key *not* in `COMPONENT_VAR_DEFAULTS` is a warning (skin was written against a newer Hermes, or has a typo). Not a failure.

### 7.4 T4 — no orphan TCSS declarations

**Scan:** all `$var-name: <value>;` declarations anywhere in `hermes.tcss`.

**Assert:** every such name is either (a) inside the generated block AND present in `COMPONENT_VAR_DEFAULTS`, or (b) outside the generated block (hand-written) and NOT a name used by `COMPONENT_VAR_DEFAULTS` (allowed for hand-written utility vars, if any — none exist today).

### 7.5 T5 — generator round-trip

**Run:** invoke `build_skin_vars` in `--check` mode against the current tree.

**Assert:** exit code 0 and no diff. If this test fails, the tree has drifted from the source dict — run the generator.

### 7.6 T6 — skin validator rejects malformed files

**Feed:** synthetic YAML with bad types (`component_vars: "not a dict"`), bad color strings, unknown top-level keys.

**Assert:** the Pydantic/dataclass validator (see §8) raises with a helpful message.

### 7.7 T7 — `load_dict()` still does NOT call `_apply_overrides()`

**Regression guard.** Critical invariant from the tabbed-skin-picker spec (skin-reference.md §"Override persistence layer"). Mock `_apply_overrides`, call `load_dict({"accent": "#fff"})`, assert mock not called.

Test exists today in some form; this spec formalises it as part of the RX3 suite.

### 7.7b T6b — validator runs on merged (skin ⊕ skin_overrides) output

**Regression guard for §8.4.** Feed a valid bundled skin plus a bad-hex override in `display.skin_overrides` (e.g. `component_vars.cursor-color: "not-a-hex"`). Assert `ValueError` is raised AND the error message names `skin_overrides.component_vars.cursor-color` as the offending path (not just the merged skin name). Ensures users can locate the config.yaml typo.

### 7.7c T8 — no call site consumes raw `COMPONENT_VAR_DEFAULTS` values

**Regression guard for §5.1 shim.** Grep test: `rg -n "COMPONENT_VAR_DEFAULTS\[" hermes_cli/ tests/` — every hit must be inside a `_default_of(...)` call or be the definition itself. Prevents a caller from reintroducing `COMPONENT_VAR_DEFAULTS["cursor-color"]` as a raw string access after the VarSpec migration lands in Phase 4.

### 7.8 Test budget

~45 new test cases (T1–T8 + T6b, with sub-cases). Runtime budget: **<5 s** for the whole file — T1 walks every `DEFAULT_CSS` block across `hermes_cli/tui/**/*.py` and T3 parses all bundled skin YAMLs, so the earlier 2 s estimate was optimistic. All are static-scan tests; no app mount. Fits cheaply under the `tests/tui/` targeted-file guideline (memory: feedback_tui_test_scope).

---

## 8. Skin file schema validator

### 8.1 Where it runs

- **Always** inside `ThemeManager.load([path])` — end of loader, before `_apply_overrides()`.
- **Always** inside `ThemeManager.load_dict(d)` — beginning; coerces dict to the validated model.
- **SkinPickerOverlay preview** — when user cursors onto a skin, preview path also runs through `load()` which already triggers validation.

### 8.2 Model shape

A `SkinFile` dataclass. **Decision**: Python dataclass + `re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", value)` for hex regex — NOT Pydantic. Confirmed via `rg "^import pydantic|^from pydantic" hermes_cli/ tests/` (no hits in TUI bootstrap path; Pydantic is a heavy optional dep, not imported on startup). Dataclass path avoids adding ~50 ms import cost and a new required top-level dep. Fields:

- Semantic keys (`fg`, `bg`, `accent`, …) — optional strings, each a hex color regex.
- Glass keys (`glass-tint`, `glass-border`, `glass-edge`) — optional.
- `vars: dict[str, str]` — freeform, but known keys (`primary`, `preview-syntax-theme`, `preview-syntax-bold`) type-checked.
- `component_vars: dict[str, str]` — keys validated against `COMPONENT_VAR_DEFAULTS`; values are hex color regex (except for explicitly-non-color vars, e.g. hypothetical future `spinner-interval`).
- Legacy `skin_engine` fields (`colors`, `branding`, `spinner`, `diff`, `syntax_scheme`, `markdown`) — passed through to the legacy layer with light type checks.

### 8.3 Error policy

- **Missing required component_vars keys** — `UserWarning` with full list. Skin still loads; defaults fill gaps. Matches current behavior, now visible.
- **Unknown component_vars key** — `UserWarning`. Skin loads; unknown key ignored.
- **Bad hex value** — `ValueError`. Skin fails to load. `SkinPickerOverlay` displays the error in-overlay and keeps the previous skin active. `apply_skin` from config at startup falls back to `"default"` with a printed warning.
- **Structural type error** (e.g. `component_vars: "string"`) — `ValueError`. Same handling as bad hex.

### 8.4 Interaction with `display.skin_overrides`

Validator runs on the merged output of `(skin file) ⊕ display.skin_overrides`. Overrides therefore also get validated; a user typo in `config.yaml` fails loud.

---

## 9. Migration plan — 4 shippable phases

### Phase 1 — observation (1 day)

- Implement the scanner for §3 matrix. Output as a pytest warning-only report: `test_css_var_audit_report` that never fails but `warnings.warn`s with the full matrix.
- Add T1–T4 as `xfail(strict=False)` tests — they may fail; they do not gate CI.
- Ship the matrix to the team via the PR description.

**Gate:** scanner runs, matrix readable. No code changes to `theme_manager.py` or `hermes.tcss`.

### Phase 2 — drift cleanup (1 day)

- Using the Phase 1 matrix, fix every drift row by hand:
  - Add missing `COMPONENT_VAR_DEFAULTS` entries for any `$var-name` referenced but undefined.
  - Declare missing vars in `hermes.tcss`.
  - Back-fill bundled skins (`matrix.yaml`, etc.) to 100% coverage.
  - Sync `skin_engine.py` docstring.
- Re-run the matrix; confirm all rows green.

**Gate:** Phase 1 matrix is clean. No tests flipped to errors yet.

### Phase 3 — flip to errors + validator + migration shim (1 day)

- Remove `xfail` from T1–T4; tests gate CI.
- Land the `SkinFile` validator (dataclass + regex per §8.2) and wire it into `ThemeManager.load()` / `load_dict()`. Include the 3-step fallback chain (§11.4).
- Land the `_default_of` shim and `_defaults_as_strs()` helper per §5.1 with all four call-site edits (verify against current `theme_manager.py` HEAD — expand matrix if additional sites exist).
- Land T6, T6b, T7, T8 tests.

**Gate:** CI green on a clean tree; validator emits warnings for any user skin that was passing silently before. Every `COMPONENT_VAR_DEFAULTS[...]` consumer routes through `_default_of`. No code generation yet. Budget raised from 0.5 to 1 day to absorb shim + call-site edits + A6b fallback test.

### Phase 4 — generator + pre-commit (1 day)

**Freeze-window protocol.** Phase 4 lands on a day with **zero open PRs touching `hermes.tcss` declarations or `skin_engine.py` docstring**. The PR author posts a go-ahead message 24 h in advance on `feat/textual-migration` so active R-branch maintainers can merge, rebase, or pause. The generator emits declarations in strict alphabetical order from the first run (§6.2); the Phase 4 diff therefore contains a one-time reorder of existing declarations plus marker comment additions. There is no hidden second-regeneration surprise.

**Rebase guide for R-branches** (published with the PR description):
1. `git fetch origin && git rebase origin/feat/textual-migration`
2. Conflicts in `hermes.tcss` declaration block: always take `ours` (your branch's declarations); the generator will reabsorb them on next `build_skin_vars` run.
3. Add new vars to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` instead of hand-declaring in TCSS; run `python -m hermes_cli.tui.build_skin_vars`.

**Steps:**
- Convert `COMPONENT_VAR_DEFAULTS: dict[str, str]` to `dict[str, VarSpec]` (the §5.1 shim was already landed in Phase 3, so this is a pure value-type promotion).
- Land `hermes_cli/tui/build_skin_vars.py` with `run`, `--check`, and **`--fill-skin <path>`** modes. `--fill-skin` adds missing `component_vars` keys to a skin YAML with their defaults, preserving formatting and existing entries. Ships in the same PR; not deferred.
- Replace the hand-written `/* Component Part variables */` block in `hermes.tcss` with the generated BEGIN/END-marker block (one commit: run the generator, commit its output). The first generated output is strictly alphabetical per §6.2; the diff therefore contains a one-time reorder of existing declarations alongside marker comment additions.
- Replace the hand-written docstring `component_vars:` section in `skin_engine.py` similarly.
- Add T5 round-trip test.
- Add `.pre-commit-config.yaml` entry for `--check` mode.

**Gate:** a dry-run developer adds a new var by editing only `theme_manager.py`, runs `python -m hermes_cli.tui.build_skin_vars`, and commits. Pre-commit `--check` passes. No TCSS or docstring edits required.

Each phase is independently shippable. Phase 1 and 2 can ship in the same week as R1/R4 scaffolding; Phase 3 gates Phase 2 fixes from regressing; Phase 4 is the long-term payoff.

---

## 10. Developer ergonomics — the new workflow

### 10.1 Adding a new component var

1. Open `hermes_cli/tui/theme_manager.py`.
2. Add an entry to `COMPONENT_VAR_DEFAULTS`:
   ```
   "new-thing-color": VarSpec(
       default="#AABBCC",
       description="What this controls.",
       category="tool",
   ),
   ```
3. Reference `$new-thing-color` in your widget's `DEFAULT_CSS` or in a `hermes.tcss` selector.
4. Run `python -m hermes_cli.tui.build_skin_vars`. This rewrites the generated blocks in `hermes.tcss` and `skin_engine.py`. (Running step 4 before step 3 is safe but emits an orphan declaration until the reference lands.)
5. Add the key to each bundled skin YAML with a skin-appropriate value. T3 fails in CI until this is done; use `python -m hermes_cli.tui.build_skin_vars --fill-skin hermes_cli/skins/matrix.yaml` to auto-scaffold defaults, then hand-tune colors per skin.
6. Commit. Pre-commit `--check` confirms generated blocks are up to date.

No other files touched.

### 10.2 Removing a component var

1. Delete the entry from `COMPONENT_VAR_DEFAULTS`.
2. Run the generator. TCSS + docstring blocks regenerate without the entry.
3. T1 now fails if any code still references `$name`. Fix the references.
4. T3 warns that bundled skins now have an unknown key. Remove from skins.

### 10.3 Deprecating a var (keep it working while migrating)

1. Mark `VarSpec(optional_in_skin=True, ...)` — T3 stops warning on absence.
2. Add a comment to `description` noting the deprecation and replacement.
3. In a later release, delete entirely (§10.2).

### 10.4 User adding a skin (external contributor)

- Copy `hermes_cli/skins/default.yaml` (or a documented template) to `~/.hermes/skins/mytheme.yaml`.
- Edit values.
- `/skin` in TUI previews it; validator reports missing required keys as a warning panel in `TabbedSkinOverlay`.
- User never needs to know about `COMPONENT_VAR_DEFAULTS` or `hermes.tcss`.

---

## 11. Risks and mitigations

### 11.1 Generated-block corruption by formatters

- **Risk:** `prettier`, `stylelint`, or editor auto-format strips or reorders lines inside the block, breaking the hash.
- **Mitigation:** the BEGIN/END markers are plain TCSS comments; no known TCSS formatter targets this repo. `ruff` and `black` do not touch `.tcss`. Add the block's line range to `.editorconfig` with `insert_final_newline = false` if needed. Document in `CONTRIBUTING.md`.

### 11.2 Pre-commit loop — developer edits generated block directly

- **Risk:** a developer ignores the "do not edit" comment, edits TCSS declarations, commits. Pre-commit `--check` catches the hash mismatch.
- **Mitigation:** `--check` prints the exact command to fix (`run python -m hermes_cli.tui.build_skin_vars`) and the minimal diff. The hash in the comment makes the mismatch unambiguous.

### 11.3 Generator flakes on unusual file endings

- **Risk:** CRLF vs LF, trailing-newline policy, BOM.
- **Mitigation:** generator reads/writes bytes with explicit `encoding="utf-8"`, `newline="\n"`. Normalises on write. Hash computed over normalised form only.

### 11.4 Validator blocks startup on broken user skin — 3-step fallback chain

- **Risk:** user has a malformed `~/.hermes/skins/mine.yaml` set active in `config.yaml`; Hermes won't start. Falling back to `"default"` is insufficient if a Hermes regression shipped a broken `default.yaml`.
- **Mitigation:** `ThemeManager.load()` implements a three-step fallback chain, each wrapped in `try/except ValueError`:
  1. **Configured skin** (`config.yaml` → `display.skin`). If validator fails, log `SKIN_LOAD_FAILED: <path>: <err>` to stderr and fall through.
  2. **Bundled `default.yaml`** at `hermes_cli/skins/default.yaml`. If validator fails (should never happen on main because T3 gates the bundled skin set; covers regressions during `pip install` of a stale wheel), log `SKIN_DEFAULT_FAILED: <err>` and fall through.
  3. **Emergency `COMPONENT_VAR_DEFAULTS`-only path.** Bypass YAML entirely; call `_apply_overrides(skin_overrides)` against the unwrapped Python defaults; log `SKIN_EMERGENCY_FALLBACK`. TUI always starts.
- Each step clears `_css_vars`/`_component_vars` before retrying so partial state from the failed attempt cannot leak.
- StatusBar flashes an error chip linking to a help overlay showing which step succeeded and the underlying error message.
- Acceptance criterion A6b (new) exercises the full chain: configured skin + bundled default BOTH fail in a test harness, assert TUI starts with emergency defaults and logs all three failure messages.

### 11.5 Pydantic adds import cost

- **Risk:** Pydantic v2 costs ~50 ms at import. Hermes already uses it elsewhere (confirm); if not, prefer a dataclass + manual regex. Do NOT add a new top-level dep for this alone.
- **Mitigation:** Spec leaves "dataclass OR Pydantic" as an implementation choice; either meets the validator contract. Dataclass is default unless Pydantic is already imported in the TUI bootstrap path.

### 11.6 Two-layer confusion

- **Risk:** Developers conflate the legacy `SkinEngine` (`colors`, `branding`, `spinner`, `diff`) with `COMPONENT_VAR_DEFAULTS` and try to add TTE/ANSI keys to the generator.
- **Mitigation:** Generator scope is explicitly "Textual CSS variable layer only". A comment at the top of `COMPONENT_VAR_DEFAULTS` says so. `skin_engine.py` docstring generation covers only the `component_vars:` section, not `colors:` / `branding:` / `spinner:` — those stay hand-written.

---

## 12. Textual 8.x gotchas (must stay respected)

From the TUI skill file and memory index:

- **G1 — Parse-time binding.** Widget `DEFAULT_CSS = """..."""` is parsed at class-definition time. A missing `$var-name` is sometimes a `StylesheetParseError`, sometimes a silent empty-string. Either way, generation-time guarantees are the only robust fix.
- **G2 — `get_css_variables()` insufficient.** Returning a value from `get_css_variables()` does NOT make `$var-name` parseable in `DEFAULT_CSS` at class-definition time. The declaration must exist literally in `.tcss`.
- **G3 — `load_dict` vs `load` precedence.** `load_dict()` intentionally does NOT call `_apply_overrides()`. T7 guards this. RX3 does not change it.
- **G4 — `vars:` block wins over semantic fan-out.** `skin_loader.py` Pass 1 > Pass 2. Validator runs on the *output* of both passes merged; must not re-order them.
- **G5 — `apply_skin(dict)` bypasses override merge by design.** Live-preview correctness depends on this (TabbedSkinOverlay spec). Validator runs; override merge does not.
- **G6 — TCSS doesn't support `var()` fallback syntax.** `$var-name` with no declaration cannot fall back via CSS — only via Python default at runtime. Reinforces why T2 exists.
- **G7 — Literal hex required in some TCSS contexts.** `border-left: vkey $text-muted` has failed in practice; some border/outline shorthands demand literal hex. Generation does not affect this, but validator must not reject `"#RRGGBB"` with alpha segments.

---

## 13. Acceptance criteria

A reviewer approves this work when:

- **A1** `tests/tui/test_css_var_single_source.py` runs in <5 s and contains T1–T8 plus T6b.
- **A2** `python -m hermes_cli.tui.build_skin_vars --check` exits 0 on `main` after Phase 4.
- **A3** The Phase 1 matrix is 100% green (no drift rows).
- **A4** A demonstration PR adds a dummy `test-only-color` var by editing only `theme_manager.py`, runs the generator, and CI passes without any TCSS or docstring edits. The dummy is then removed in a follow-up commit.
- **A5** Loading a synthetic skin with 5 missing component_vars keys produces 1 warning listing all 5 keys, and the TUI starts with defaults filled in.
- **A6** Loading a synthetic skin with a bad hex value (`component_vars: {cursor-color: "not-a-color"}`) fails to apply; TUI continues with the previous skin; user sees a visible error.
- **A6b** 3-step fallback chain (§11.4): with configured user skin AND bundled `default.yaml` both deliberately broken, TUI starts on emergency `COMPONENT_VAR_DEFAULTS`-only path, and stderr contains all three log tags (`SKIN_LOAD_FAILED`, `SKIN_DEFAULT_FAILED`, `SKIN_EMERGENCY_FALLBACK`).
- **A7** T3 skin-coverage test catches a hand-deleted key in `matrix.yaml` (inject error, confirm test fails, revert).
- **A8** Pre-commit `--check` hook blocks a commit that hand-edits a variable inside the generated TCSS block.
- **A9** `--fill-skin` mode adds missing keys to a skin YAML, preserving existing entries and YAML formatting (comments, ordering, indentation of pre-existing keys). Round-trip: `--fill-skin` then hand-edit values then `--check` all pass.
- **A10** `TEXTUAL_BUILTIN_VARS` is introspected from `App().get_css_variables()` at import time; the Textual version pin assertion fires when the installed Textual differs from the declared major/minor.

---

## 14. Dependencies on other R-items

- **R4 (mixin → services).** Independent. Land RX3 first or in parallel; it only touches `theme_manager.py`, `hermes.tcss`, `skin_engine.py`, tests, new `build_skin_vars.py`. No mixin changes.
- **R3 (overlay consolidation).** Benefits from RX3 because merged overlays may introduce new component vars for unified styling; having the single-source enforcement in place avoids drift.
- **R8 (quiet mode).** Benefits: `quiet` vs `standard` vs `rich` TCSS presets can share the same variable set; RX3 guarantees declarations exist.
- **R1 / R6 / R7 / R9 (new surfaces).** Each will add vars. RX3 makes those adds cheap.
- **R13 (reasoning pane separation).** Adds variables for the split border / background contrast. RX3 prerequisite.

No R-item blocks RX3. RX3 unblocks every R-item that touches visuals.

---

## 15. What this spec does NOT do

- Does not rewrite `theme_manager.py` beyond the dict→dict[str, VarSpec] migration.
- Does not alter `skin_loader.py` semantics (Pass 1 / Pass 2 / override merge order unchanged).
- Does not add a new dep if Pydantic isn't already in play — dataclass fallback is explicit.
- Does not change the user-facing skin YAML format. `component_vars:` stays a flat string map.
- Does not touch the `vars:` block, semantic keys, glass keys, or legacy `skin_engine` layer.
- Does not add a GUI skin editor. `TabbedSkinOverlay` gains a tiny error panel for validator failures; that is the entire UI surface area.
- Does not ship a runtime hot-regeneration. The generator is a developer tool.

---

## 16. Open questions for approver

1. ~~**Pydantic vs dataclass** for `SkinFile`.~~ **Resolved** (§8.2): dataclass + manual regex. Pydantic not present in TUI bootstrap.
2. **`VarSpec.category` taxonomy.** Bootstrap list proposed: `input`, `status`, `tool`, `rule`, `browse`, `nameplate`, `spinner`, `media`, `diff`, `cite`, `misc`. Bikeshed as needed; the generator is fine with any string.
3. **Pre-commit hook scope.** Fail on check-only, or also auto-run generator and stage the diff? Default: check-only (safer; developer stays in control).
4. **Runtime warning channel.** `warnings.warn(UserWarning)` vs a dedicated logger? `UserWarning` is standard and already surfaces in dev; switch to logger only if it proves noisy in user sessions.
5. **Deprecation cadence.** When a var is marked `optional_in_skin=True`, how many minor releases before removal? Suggest 2.

---

## 17. Estimated timeline

- **Phase 1** — 1 day (scanner + matrix + xfail tests).
- **Phase 2** — 1 day (drift cleanup; 18-ish skin keys, plus any current TCSS decl gaps).
- **Phase 3** — 1 day (flip tests + validator + fallback chain + `_default_of` shim + T6/T6b/T7/T8).
- **Phase 4** — 1 day (generator + VarSpec migration + `--fill-skin` + pre-commit).

**Total: ~4 developer-days.** Fits inside the parent proposal's Phase 1 week (§4 of redesign-v2.md). Ships as 4 PRs, each independently revertable.

---

*End of RX3 spec. Spec only; no code written. Ready to implement on explicit approval.*
