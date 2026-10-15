# DESIGN.md Skin Rework

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** DM-A..DM-K, plus SYN-1/SYN-2/SYN-3 (folded in)
**Supersedes:** `2026-04-24-skin-palette-spec.md`
**Child specs:** `2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md`, `2026-04-24-design-md-skin-rework-dm-j-export-spec.md`, `2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md`
**Test file(s):** `tests/tui/test_design_md_skin.py`, `tests/tui/test_skin_palette.py`, `tests/tui/test_css_var_single_source.py`
**Estimated tests:** 32 enumerated in issue sections (parent), plus ~8 phase-level parity/regression tests not tied to a specific DM-issue (Phase 0–4 add 12+10+4+8+6=40 across implementation; the delta covers parity fixtures and migration shims). 28 in child specs (DM-F: 9, DM-J: 10, DM-K: 9).

---

## Summary

Hermes skin identity moves from parallel YAML, Python default, and TCSS declaration
surfaces into per-skin `DESIGN.md` files as the canonical authored source. The
runtime still produces the same `SkinConfig`, `ThemeManager.css_variables`, and
`SkinColors` shapes during the migration window, but new identity data enters
through DESIGN.md YAML front matter plus a namespaced `x-hermes` extension for
Hermes-only fields such as syntax schemes, spinner glyphs, branding, markdown,
and diff styles.

---

## Split decision

This parent spec deliberately splits three axes before implementation because
the total work touches more than two independently reversible subsystems and
exceeds the local 35-test threshold from
`/home/xush/.hermes/hermes-agent/.claude/CLAUDE.md:29`.

| Axis | Decision | Reason | Child spec |
|---|---|---|---|
| DM-F | Split | TCSS generation rewrites the RX3 parse-time contract and may need independent rollback. | `2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md` |
| DM-J | Split | CI export creates new generated artifacts and Node CLI invocation policy. | `2026-04-24-design-md-skin-rework-dm-j-export-spec.md` |
| DM-K | Split | Legacy YAML removal is irreversible for users after the migration window. | `2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md` |

The parent spec remains the canonical architecture and approves the exact child
spec boundaries. The child specs listed above are written and approved; each one
still owns its own implementation and rollback details.

---

## DM-A — DESIGN.md schema extension for Hermes

### Problem

DESIGN.md defines machine tokens in YAML front matter with top-level `colors`,
`typography`, `rounded`, `spacing`, and `components` keys
(`/home/xush/.claude/skills/design-md/SKILL.md:36`,
`/home/xush/.claude/skills/design-md/SKILL.md:94`). Hermes skins currently place
identity in unrelated YAML keys: semantic `fg`/`bg`/`accent` keys in
`hermes_cli/tui/skin_loader.py:20`, Rich/banner fields in
`hermes_cli/skin_engine.py:18`, spinner and branding in
`hermes_cli/skin_engine.py:42` and `hermes_cli/skin_engine.py:58`, syntax and
diff fields in `hermes_cli/skin_engine.py:83` and
`hermes_cli/skin_engine.py:94`, and TCSS component variables in
`hermes_cli/skin_engine.py:136`. The DESIGN.md CLI accepts unknown token names
when their values have valid token types, but unknown component properties only
produce warnings (`/home/xush/.claude/skills/design-md/SKILL.md:122`), so Hermes
cannot put spinner arrays or Rich style strings inside `components.*` without
creating noisy warnings.

### Fix

Define the DESIGN.md front matter contract below. Core color identity uses
standard DESIGN.md token keys. Hermes-specific data lives under `x-hermes` only.
The loader must reject Hermes-specific fields outside `x-hermes` except the
standard `colors`, `components`, and `description` fields listed in the mapping
table.

```yaml
---
version: alpha
name: catppuccin
description: "Catppuccin Mocha - soft pastel dark theme with mauve accents"
colors:
  foreground: "#cdd6f4"
  background: "#1e1e2e"
  accent: "#cba6f7"
  accent-dim: "#7f57b4"
  success: "#a6e3a1"
  warning: "#f9e2af"
  error: "#f38ba8"
  muted: "#585b70"
  border: "#313244"
  selection: "#45475a"
  glass-tint: "#1e1e2e"
  glass-border: "#313244"
  glass-edge: "#cba6f7"
  banner-title: "{colors.accent}"
  banner-accent: "#f5c2e7"
  banner-dim: "{colors.accent-dim}"
  banner-border: "{colors.border}"
  banner-text: "{colors.foreground}"
components:
  app:
    backgroundColor: "{colors.background}"
    textColor: "{colors.foreground}"
  input-cursor:
    backgroundColor: "#f5c2e7"
    textColor: "#1e1e2e"
  completion-empty:
    backgroundColor: "{colors.border}"
    textColor: "{colors.foreground}"
x-hermes:
  schema: 1
  semantic:
    fg: "{colors.foreground}"
    bg: "{colors.background}"
    accent: "{colors.accent}"
    accent-dim: "{colors.accent-dim}"
    success: "{colors.success}"
    warning: "{colors.warning}"
    error: "{colors.error}"
    muted: "{colors.muted}"
    border: "{colors.border}"
    selection: "{colors.selection}"
    glass-tint: "{colors.glass-tint}"
    glass-border: "{colors.glass-border}"
    glass-edge: "{colors.glass-edge}"
  component-vars:
    app-bg: "{colors.background}"
    rule-bg-color: "{colors.background}"
    cursor-color: "#f5c2e7"
    cursor-selection-bg: "{colors.selection}"
    syntax-theme: "catppuccin"
    syntax-scheme: "catppuccin"
  syntax:
    scheme: "catppuccin"
    overrides: {}
  diff:
    deletion_bg: "#2a1420"
    addition_bg: "#142a1a"
    line_number: "#6c7086"
    hunk_header: "bold #cba6f7"
  markdown:
    link: "#89b4fa underline"
    code_span: "#cdd6f4"
  spinner:
    style: "dots"
    thinking_faces: ["(*)", "(*)"]
    waiting_faces: ["(.)", "(..)"]
    thinking_verbs: ["brewing", "pondering"]
    wings: []
  branding:
    agent_name: "Hermes"
    welcome: "Cozy and efficient."
    goodbye: "Farewell."
    response_label: " Hermes "
    prompt_symbol: "> "
    help_header: "(*) Commands"
  tool_prefix: "|"
  tool_icons: {}
  banner_logo: ""
  banner_hero: ""
---
```

Mapping is normative:

| DESIGN.md path | Current field | Notes |
|---|---|---|
| `name` | `SkinConfig.name` and legacy `name` | Required. |
| `description` | `SkinConfig.description` and legacy `description` | Required. |
| `colors.foreground` | `fg` semantic key | Fans out to `foreground` and `text`. |
| `colors.background` | `bg` semantic key | Fans out to `background`, `surface`, and `panel`. |
| `colors.accent` | `accent` semantic key | Fans out to `primary` and `accent`. |
| `colors.accent-dim` | `accent-dim` semantic key | Fans out to `primary-darken-2` and `primary-darken-3`. |
| `colors.success` / `warning` / `error` / `muted` / `border` / `selection` | Matching semantic keys | Preserve `_SEMANTIC_MAP` fan-out from `skin_loader.py:20`. |
| `colors.banner-*` | `SkinConfig.colors.banner_*` | Hyphenated DESIGN.md keys normalize to underscore skin keys. |
| `x-hermes.semantic.*` | Legacy semantic keys | Overrides standard `colors.*` mapping when present. |
| `x-hermes.component-vars.*` | `component_vars.*` | Token refs resolve before `ThemeManager` validation. |
| `x-hermes.syntax.scheme` | `SkinConfig.syntax_scheme` and `component_vars.syntax-scheme` | Folds SYN-2 and SYN-3. |
| `x-hermes.syntax.overrides` | `SkinConfig.syntax` | Rich style strings remain Hermes-only. |
| `x-hermes.diff` | `SkinConfig.diff` | Rich style strings remain Hermes-only. |
| `x-hermes.markdown` | `SkinConfig.markdown` | Lists and marker glyphs remain Hermes-only. |
| `x-hermes.spinner` | `SkinConfig.spinner` | Arrays remain outside DESIGN.md standard component tokens. |
| `x-hermes.branding` | `SkinConfig.branding` | Text-only identity fields. |
| `x-hermes.tool_prefix` / `tool_icons` / `banner_logo` / `banner_hero` | Matching `SkinConfig` fields | Preserves current Rich surfaces. |

### Behavior table

| Input | Condition | Expected |
|---|---|---|
| `components.app.backgroundColor: "{colors.background}"` | Valid DESIGN.md token ref | DESIGN.md lint passes and Hermes maps no additional field from it. |
| `x-hermes.component-vars.app-bg: "{colors.background}"` | Valid token ref | Hermes resolves to hex and emits `component_vars["app-bg"]`. |
| `x-hermes.component-vars.syntax-theme: "catppuccin"` | Non-hex string key | Hermes preserves the string and `validate_skin_payload` bypasses hex validation. |
| `components.spinner.frames: [...]` | Unknown component property | Upstream `npx @google/design.md lint` only warns, but Hermes' in-process `validate_design_md_payload` **rejects** it and tells the author to move it to `x-hermes.spinner`. |
| `x-hermes.unknown-key` | Unknown extension key | Upstream lint ignores `x-` namespaces; Hermes' in-process validator **rejects** with path `x-hermes.unknown-key`. |

### Tests (5)

- `TestDesignMdSchema.test_accepts_minimal_frontmatter` asserts a minimal
  DESIGN.md with `name`, `description`, `colors.foreground`,
  `colors.background`, and `colors.accent` normalizes to semantic `fg`, `bg`,
  and `accent`.
- `TestDesignMdSchema.test_resolves_token_refs_in_x_hermes_component_vars`
  asserts `{colors.background}` becomes the exact background hex in
  `component_vars["app-bg"]`.
- `TestDesignMdSchema.test_rejects_hermes_arrays_in_components` asserts spinner
  arrays under `components.*` raise `SkinError` with `components.spinner`.
- `TestDesignMdSchema.test_rejects_unknown_x_hermes_key` asserts the error names
  `x-hermes.unknown-key`.
- `TestDesignMdSchema.test_hyphenated_banner_colors_map_to_underscores` asserts
  `colors.banner-title` maps to `SkinConfig.colors["banner_title"]`.

---

## DM-B — Canonical file location

### Problem

User-authored skins are currently flat files under `get_hermes_home() / "skins"`
as `<name>.yaml` (`hermes_cli/skin_engine.py:1056`,
`hermes_cli/skin_engine.py:1195`). Bundled skins are flat files under repo
`skins/*.yaml`, as seen in `skins/catppuccin.yaml:1`,
`skins/matrix.yaml:133`, `skins/solarized-dark.yaml:1`, and
`skins/tokyo-night.yaml:1`. `list_skins()` scans only `*.yaml`
(`hermes_cli/skin_engine.py:1176`), so a DESIGN.md file would be invisible
without a location contract.

### Fix

Use a directory per skin:

| Skin source | Canonical DESIGN.md path | Legacy path during migration |
|---|---|---|
| Bundled | `skins/<name>/DESIGN.md` | `skins/<name>.yaml` |
| User | `<HERMES_HOME>/skins/<name>/DESIGN.md` | `<HERMES_HOME>/skins/<name>.yaml` |
| Temporary tests | Any `Path` ending in `DESIGN.md` | Existing JSON/YAML fixtures |

Precedence when both files exist is DESIGN.md first, then legacy YAML only if
DESIGN.md cannot be read. A malformed DESIGN.md is a load failure for that skin
and must not silently fall through to the adjacent legacy YAML. A missing
DESIGN.md with existing legacy YAML loads legacy YAML silently through Phase 3.
Starting at Phase 4 (and per DM-K1), YAML-only **user** skin loads emit a
`DeprecationWarning` tagged with the path; bundled YAML parity loads stay silent
until DM-K3 removal.

### Behavior table

| Files present | DESIGN.md valid? | Result |
|---|---|---|
| `skins/catppuccin/DESIGN.md` only | Yes | Load DESIGN.md. |
| `skins/catppuccin/DESIGN.md` and `skins/catppuccin.yaml` | Yes | Load DESIGN.md; ignore YAML. |
| `skins/catppuccin/DESIGN.md` and `skins/catppuccin.yaml` | No | Fail this skin; do not read YAML. |
| `skins/catppuccin.yaml` only | N/A | Load YAML; warning gated to Phase 4+ for user skins (see DM-K1). |
| Neither file | N/A | Existing default fallback path runs. |

### Tests (4)

- `TestDesignMdLocation.test_bundled_design_md_path_wins_over_yaml` creates both
  forms and asserts the DESIGN.md value wins.
- `TestDesignMdLocation.test_invalid_design_md_blocks_adjacent_yaml_fallback`
  asserts invalid DESIGN.md raises `SkinError` even when YAML is valid.
- `TestDesignMdLocation.test_yaml_only_load_silent_pre_phase4` asserts
  legacy YAML loads with **no** warning when the deprecation marker is unset
  (Phase 0–3 default). Warning behaviour after the marker flips is owned by
  DM-K1's `test_user_yaml_only_emits_deprecation_warning`.
- `TestDesignMdLocation.test_list_skins_includes_design_md_directories` asserts
  `list_skins()` returns directory skins with source `user` or `builtin`.

---

## DM-C — Loader rework

### Problem

`ThemeManager` imports `load_skin_full` from `hermes_cli.tui.skin_loader`
(`hermes_cli/tui/theme_manager.py:92`) and `_load_path()` expects a two-tuple of
`css_vars` and `component_vars` (`hermes_cli/tui/theme_manager.py:605`). The
skin loader currently reads JSON or YAML only (`hermes_cli/tui/skin_loader.py:113`)
and maps flat semantic keys to Textual CSS vars (`hermes_cli/tui/skin_loader.py:70`).
In parallel, `skin_engine.load_skin()` reads user YAML and built-in Python dicts
into `SkinConfig` (`hermes_cli/skin_engine.py:1192`), using a separate
`_build_skin_config()` path (`hermes_cli/skin_engine.py:1085`). This gives
DESIGN.md no single normalization point.

### Fix

Introduce `SkinPayload` in `hermes_cli/skin_engine.py` and route both loaders
through it:

```python
@dataclass(frozen=True)
class SkinPayload:
    name: str
    description: str
    css_vars: dict[str, str]
    component_vars: dict[str, str]
    colors: dict[str, str]
    spinner: dict[str, Any]
    branding: dict[str, str]
    syntax_scheme: str
    syntax: dict[str, str]
    diff: dict[str, str]
    markdown: dict[str, Any]
    tool_prefix: str
    tool_icons: dict[str, str]
    banner_logo: str
    banner_hero: str
```

Add these functions:

- `load_skin_payload(path: Path) -> SkinPayload`: detects `DESIGN.md`,
  `.yaml`, `.yml`, or `.json`.
- `load_design_md_payload(path: Path) -> SkinPayload`: parses YAML front matter,
  resolves token refs, validates `x-hermes`, and returns `SkinPayload`.
- `load_legacy_skin_payload(path: Path) -> SkinPayload`: wraps current
  `skin_loader.load_skin_full()` plus `_build_skin_config()` mapping.
- `load_skin_full(path: Path) -> tuple[dict[str, str], dict[str, str]]`: remains
  import-compatible from `hermes_cli.tui.skin_loader` and delegates to
  `load_skin_payload(path)`.

The legacy `skin_loader._SEMANTIC_MAP` mapping must move or be re-exported from
`skin_engine` so DESIGN.md and YAML share the same fan-out table.

### Behavior table

| Loader caller | Path | Returned shape |
|---|---|---|
| `ThemeManager._load_path()` | `skins/catppuccin/DESIGN.md` | Tuple extracted from `SkinPayload.css_vars` and `.component_vars`. |
| `ThemeManager._load_path()` | `skins/catppuccin.yaml` | Same tuple as before migration. |
| `skin_engine.load_skin("catppuccin")` | Directory DESIGN.md | `SkinConfig` built from `SkinPayload`. |
| `skin_engine.load_skin("catppuccin")` | Legacy YAML | Existing `SkinConfig` values preserved. |

### Tests (4)

- `TestDesignMdLoader.test_load_skin_full_design_md_returns_tuple` asserts
  `css_vars["primary"]` and `component_vars["app-bg"]` are populated.
- `TestDesignMdLoader.test_legacy_yaml_payload_matches_current_loader` asserts a
  simple legacy fixture returns identical tuple output before and after wrapper.
- `TestDesignMdLoader.test_skin_config_from_design_md_preserves_branding`
  asserts `SkinConfig.get_branding("agent_name")` reads `x-hermes.branding`.
- `TestDesignMdLoader.test_skin_config_from_design_md_preserves_syntax_styles`
  asserts `get_syntax_styles()` includes the selected named scheme plus
  `x-hermes.syntax.overrides`.

---

## DM-D — `SkinColors` and `SYNTAX_SCHEMES`

### Problem

`SYNTAX_SCHEMES` already contains named token palettes
(`hermes_cli/skin_engine.py:214`) and `SkinConfig.get_syntax_styles()` merges a
scheme with overrides (`hermes_cli/skin_engine.py:593`). `SkinColors` lacks the
scheme name and can only read a Pygments `syntax-theme`
(`hermes_cli/tui/body_renderers/_grammar.py:51`,
`hermes_cli/tui/body_renderers/_grammar.py:84`). The existing palette draft
captures the gap in SYN-2 (`/home/xush/.hermes/2026-04-24-skin-palette-spec.md:82`).

### Fix

Fold SYN-2 into the DESIGN.md shape:

- Add `syntax_scheme: str` to `SkinColors` after `syntax_theme`.
- Set `SkinColors.default().syntax_scheme` to `"hermes"`.
- Change `_get()` in `SkinColors.from_app()` so keys in
  `{"syntax-theme", "syntax-scheme"}` bypass hex validation. Color fields keep
  the existing hex fallback behavior.
- Read `syntax-scheme` from `app.get_css_variables()`.
- Add `resolve_syntax_palette(overrides: dict[str, str] | None = None) ->
  dict[str, str]` using `SYNTAX_SCHEMES.get(self.syntax_scheme, {})`.
- In DESIGN.md normalization, emit both `component_vars["syntax-scheme"]` and
  `SkinPayload.syntax_scheme` from `x-hermes.syntax.scheme`.

### Behavior table

| `x-hermes.syntax.scheme` | `component_vars.syntax-scheme` | `SkinColors.syntax_scheme` | Palette result |
|---|---|---|---|
| `catppuccin` | `catppuccin` | `catppuccin` | Copy of `SYNTAX_SCHEMES["catppuccin"]`. |
| `solarized-dark` | `solarized-dark` | `solarized-dark` | Copy of `SYNTAX_SCHEMES["solarized-dark"]`. |
| Missing | `hermes` | `hermes` | Copy of `SYNTAX_SCHEMES["hermes"]`. |
| Unknown | Unknown string | Unknown string | `{}` from `SkinColors`; `SkinConfig` logs and falls back to `hermes`. |

### Tests (5)

- `TestSkinColorsDesignMdSyntax.test_default_syntax_scheme_is_hermes` asserts
  `SkinColors.default().syntax_scheme == "hermes"`.
- `TestSkinColorsDesignMdSyntax.test_from_app_reads_syntax_scheme` asserts a
  mock app returning `{"syntax-scheme": "catppuccin"}` yields that scheme.
- `TestSkinColorsDesignMdSyntax.test_from_app_keeps_color_hex_validation`
  asserts `{"info": "not-hex", "syntax-scheme": "tokyo-night"}` falls back for
  `info` but not for `syntax_scheme`.
- `TestSkinColorsDesignMdSyntax.test_resolve_syntax_palette_with_overrides`
  asserts override values win and do not mutate `SYNTAX_SCHEMES`.
- `TestDesignMdSyntaxMapping.test_design_md_syntax_scheme_emits_component_var`
  asserts DESIGN.md `x-hermes.syntax.scheme` writes
  `component_vars["syntax-scheme"]`.

---

## DM-E — Validator unification

### Problem

`validate_skin_payload()` currently hex-validates every `component_vars` entry
(`hermes_cli/tui/theme_manager.py:174`), which rejects real bundled skin values
such as `syntax-theme: 'catppuccin'` in `skins/catppuccin.yaml:90`. The palette
draft records this as SYN-1
(`/home/xush/.hermes/2026-04-24-skin-palette-spec.md:18`). DESIGN.md lint adds
front-matter structure, token refs, and WCAG checks
(`/home/xush/.claude/skills/design-md/SKILL.md:139`), but `ThemeManager.load()`
must not invoke `npx` during normal TUI startup because network access and Node
availability are not runtime guarantees.

### Fix

Use two validator layers:

1. `validate_skin_payload(payload, source=..., warn_missing=...)` remains the
   in-process runtime gate for normalized `SkinPayload`. Add
   `_NON_HEX_COMPONENT_VARS = frozenset({"syntax-theme", "syntax-scheme"})`.
   Keys in the set skip `_validate_hex`; all other component vars keep existing
   hex validation.
2. `validate_design_md_payload(frontmatter, source=...)` is an in-process
   Hermes validator for `x-hermes` structure, token reference resolution, and
   extension key allowlists.
3. `npx -y @google/design.md lint --format json <path>` runs only in CI and in
   an explicit developer command, not in `ThemeManager.load()`.
4. If an explicit developer command invokes `npx`, it must use the existing
   `io_boundary.safe_run` wrapper from the RX2 boundary if that wrapper is
   available in this branch. If the branch lacks that wrapper, the child export
   spec must add a local `run_design_md_cli(args: Sequence[str], timeout_s=30)`
   helper that captures stdout, stderr, return code, and timeout without
   shell=True.

### Behavior table

| Validator | Trigger | Missing `npx` | Failure effect |
|---|---|---|---|
| `validate_skin_payload` | Every runtime load and merged override validation | Not relevant | Skin load fails or falls back through existing chain. |
| `validate_design_md_payload` | Every DESIGN.md runtime load | Not relevant | DESIGN.md load fails. |
| DESIGN.md lint CLI | CI and explicit developer command | CI fails with setup error; local test skips if marked | Reports structural errors and WCAG warnings. |
| DESIGN.md diff CLI | CI regression gate only | CI fails with setup error | Exit 1 means regression. |

### Tests (4)

- `TestRuntimeValidator.test_non_hex_component_allowlist_contains_syntax_keys`
  asserts both syntax keys are in `_NON_HEX_COMPONENT_VARS`.
- `TestRuntimeValidator.test_validate_allows_syntax_theme_and_scheme_strings`
  asserts both string keys pass runtime validation.
- `TestRuntimeValidator.test_validate_rejects_bad_hex_for_color_key` asserts
  `cursor-color: "not-hex"` still raises `SkinValidationError`.
- `TestDesignMdLintCommand.test_lint_command_is_ci_only_in_loader_tests` asserts
  `load_design_md_payload()` does not spawn subprocesses.

---

## DM-F — TCSS contract

### Problem

Textual requires `$var-name` declarations at TCSS parse time
(`/home/xush/.claude/projects/-home-xush--hermes-hermes-agent/memory/reference_tcss_variable_gotcha.md:19`).
`hermes.tcss` currently declares custom variables near the top
(`hermes_cli/tui/hermes.tcss:24`) and uses them throughout the file, for example
`$app-bg` at `hermes_cli/tui/hermes.tcss:77` and `$cursor-color` at
`hermes_cli/tui/hermes.tcss:348`. `COMPONENT_VAR_DEFAULTS` mirrors those values
(`hermes_cli/tui/theme_manager.py:214`), and RX3 still requires edits in
defaults, TCSS, docstring, and bundled skins
(`/home/xush/.claude/projects/-home-xush--hermes-hermes-agent/memory/project_rx3_css_var_sot.md:31`).

### Fix

Split TCSS generation into
`/home/xush/.hermes/2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md`. That
child spec must require:

- `COMPONENT_VAR_DEFAULTS` remains the parse-time default registry until Phase 4
  flips generated declarations on.
- `build_skin_vars.py` gains a DESIGN.md-aware source reader for
  `x-hermes.component-vars`, but `hermes.tcss` declarations still use literal
  hex defaults from `COMPONENT_VAR_DEFAULTS`. No TCSS declaration may use a token
  reference or another `$var` on the right-hand side, per the gotcha at
  `reference_tcss_variable_gotcha.md:53`.
- `syntax-theme` and `syntax-scheme` do not enter `COMPONENT_VAR_DEFAULTS` and
  do not get `$syntax-*` declarations because they are Python string config, not
  TCSS colors.
- The child spec owns the generated TCSS block marker, hash policy, and
  `--check` behavior.

### Behavior table

| Variable kind | Source of default | TCSS declaration | Runtime override |
|---|---|---|---|
| `$app-bg` color | `COMPONENT_VAR_DEFAULTS["app-bg"]` | Literal hex in generated block | `x-hermes.component-vars.app-bg`. |
| `$drawbraille-canvas-color` color | `COMPONENT_VAR_DEFAULTS` | Literal hex in generated block | `x-hermes.component-vars.drawbraille-canvas-color`. |
| `syntax-theme` string | No default registry entry | None | `x-hermes.component-vars.syntax-theme`. |
| `syntax-scheme` string | No default registry entry | None | `x-hermes.syntax.scheme`. |

### Tests (child spec, 8)

The child spec must own tests for generated TCSS declarations, orphan checks,
no `$` right-hand sides in declarations, and DESIGN.md component-var scan
coverage.

---

## DM-G — Bundled skins conversion

### Problem

The four requested bundled skins are flat YAML files with different `syntax_scheme`
values: `matrix` uses `monokai` (`skins/matrix.yaml:174`), `catppuccin` uses
`monokai` (`skins/catppuccin.yaml:55`), `solarized-dark` already uses
`solarized-dark` (`skins/solarized-dark.yaml:56`), and `tokyo-night` uses
`monokai` (`skins/tokyo-night.yaml:55`). Their `component_vars` include
Pygments `syntax-theme` strings (`skins/catppuccin.yaml:90`,
`skins/solarized-dark.yaml:91`, `skins/tokyo-night.yaml:90`,
`skins/matrix.yaml:84`) but lack `syntax-scheme`, which SYN-3 flags
(`/home/xush/.hermes/2026-04-24-skin-palette-spec.md:198`).

### Fix

Port exactly these files in the parent migration phases:

| Skin | Legacy YAML | Canonical DESIGN.md | `x-hermes.syntax.scheme` |
|---|---|---|---|
| `matrix` | `skins/matrix.yaml` | `skins/matrix/DESIGN.md` | `hermes` |
| `catppuccin` | `skins/catppuccin.yaml` | `skins/catppuccin/DESIGN.md` | `catppuccin` |
| `solarized-dark` | `skins/solarized-dark.yaml` | `skins/solarized-dark/DESIGN.md` | `solarized-dark` |
| `tokyo-night` | `skins/tokyo-night.yaml` | `skins/tokyo-night/DESIGN.md` | `tokyo-night` |

Per-skin mapping:

| Old YAML key | New DESIGN.md path |
|---|---|
| `fg`, `bg`, `accent`, `accent-dim`, `success`, `warning`, `error`, `muted`, `border`, `selection`, `glass-*` | `colors.*` plus `x-hermes.semantic.*` when exact legacy key preservation is needed. |
| `vars.preview-syntax-theme` | `x-hermes.vars.preview-syntax-theme`. |
| `colors.banner_*`, `colors.ui_*`, `colors.prompt`, `colors.input_rule`, `colors.response_border` | `colors.banner-*`, `colors.ui-*`, `colors.prompt`, `colors.input-rule`, `colors.response-border`. **Single fan-out rule:** DESIGN.md hyphen keys normalize to legacy underscore keys via `key.replace("-", "_")`. Authors MUST NOT also place these under `x-hermes.colors`; the DESIGN.md validator rejects duplicate keys across `colors.*` and `x-hermes.colors.*`. |
| `branding.*` | `x-hermes.branding.*`. |
| `spinner.*` | `x-hermes.spinner.*`. |
| `syntax_scheme` | `x-hermes.syntax.scheme`; values changed as in the table above for SYN-3. |
| `syntax.*` | `x-hermes.syntax.overrides.*`. |
| `diff.*` | `x-hermes.diff.*`. |
| `markdown.*` | `x-hermes.markdown.*`. |
| `component_vars.*` | `x-hermes.component-vars.*`; add `syntax-scheme`. |
| `stream_effect.*` | `x-hermes.stream_effect.*`. |
| `tool_icons.*` and `tool_prefix` | `x-hermes.tool_icons.*` and `x-hermes.tool_prefix`. |
| `banner_logo`, `banner_hero` | `x-hermes.banner_logo`, `x-hermes.banner_hero`. |

WCAG lint warnings from `npx @google/design.md lint` must be captured in a
checked-in markdown report at `skins/<name>/lint-report.md` during conversion.
Do not silently alter a palette to satisfy AA; any palette color change requires
a separate issue in the implementing PR.

### Behavior table

| Skin | Old scheme | New `x-hermes.syntax.scheme` | Expected keyword color |
|---|---|---|---|
| `matrix` | `monokai` | `hermes` | `"bold #E8A838"`. |
| `catppuccin` | `monokai` | `catppuccin` | `"bold #CBA6F7"`. |
| `solarized-dark` | `solarized-dark` | `solarized-dark` | `"bold #268BD2"`. |
| `tokyo-night` | `monokai` | `tokyo-night` | `"bold #BB9AF7"`. |

### Tests (5)

- `TestBundledDesignMdSkins.test_all_four_requested_skins_have_design_md`
  asserts the four `skins/<name>/DESIGN.md` files exist.
- `TestBundledDesignMdSkins.test_design_md_and_yaml_payloads_equivalent_except_scheme`
  asserts `SkinPayload` fields match legacy YAML except the intentional
  `syntax_scheme` and `syntax-scheme` changes.
- `TestBundledDesignMdSkins.test_all_bundled_design_md_schemes_are_known`
  asserts each scheme exists in `SYNTAX_SCHEMES`.
- `TestBundledDesignMdSkins.test_all_bundled_design_md_have_lint_reports`
  asserts `lint-report.md` exists for each ported skin.
- `TestBundledDesignMdSkins.test_syntax_scheme_not_in_component_defaults_or_tcss`
  asserts no default registry or TCSS declaration exists for `syntax-scheme`.

---

## DM-H — Hot reload

### Problem

`ThemeManager.start_hot_reload()` watches one source path and preserves an
approximately two-second reload contract (`hermes_cli/tui/theme_manager.py:467`,
`hermes_cli/tui/theme_manager.py:531`). The watcher currently loads exactly
`self._source_path` (`hermes_cli/tui/theme_manager.py:543`) and stores a single
mtime (`hermes_cli/tui/theme_manager.py:340`). A skin directory with
`DESIGN.md` plus generated lint/export artifacts would either miss changes or
reload on irrelevant artifact writes unless the watched files are explicit.

### Fix

Keep one active source file. When loading a skin directory, set `_source_path`
to `<skin-dir>/DESIGN.md`. Do not watch `lint-report.md`, DTCG export output,
or legacy YAML next to DESIGN.md. When loading legacy YAML, keep the current
single-file watch. Preserve the existing `poll_interval_s` default and the
existing `< 2 s` latency target.

### Behavior table

| Loaded path | Watched path | Change that reloads | Change ignored |
|---|---|---|---|
| `skins/catppuccin/DESIGN.md` | Same file | Edit DESIGN.md front matter or body | Edit `skins/catppuccin.yaml`. |
| `skins/catppuccin/` | `skins/catppuccin/DESIGN.md` | Edit DESIGN.md | Edit `lint-report.md`. |
| `skins/catppuccin.yaml` | Same file | Edit YAML | Create adjacent DESIGN.md after load. |
| `load_dict()` | None | None | All file edits. |

### Tests (3)

- `TestDesignMdHotReload.test_directory_load_watches_design_md_only` asserts
  `_source_path.name == "DESIGN.md"`.
- `TestDesignMdHotReload.test_design_md_mtime_change_reloads` asserts
  `check_for_changes()` reloads after rewriting DESIGN.md.
- `TestDesignMdHotReload.test_lint_report_mtime_change_does_not_reload` asserts
  changing `lint-report.md` leaves `refresh_css` uncalled.

---

## DM-I — Skill and authoring UX

### Problem

The Hermes skin skill instructs authors to create
`~/.hermes/skins/<name>.yaml` (`/home/xush/.claude/skills/hermes-skin/SKILL.md:26`)
and lists YAML component variables directly
(`/home/xush/.claude/skills/hermes-skin/SKILL.md:106`). Memory also says the
skin skill and `skin-reference.md` are the canonical authoring references
(`/home/xush/.claude/projects/-home-xush--hermes-hermes-agent/memory/reference_hermes_skin_skill.md:7`)
and records the old five-step component-var checklist
(`/home/xush/.claude/projects/-home-xush--hermes-hermes-agent/memory/reference_hermes_skin_skill.md:15`).

### Fix

After Phase 3 conversion, update:

- `/home/xush/.claude/skills/hermes-skin/SKILL.md`
- `/home/xush/.claude/skills/tui-development/skin-reference.md`
- `/home/xush/.hermes/hermes-agent/skills/tui-development/SKILL.md` only if the
  repo-local TUI skill has a matching skin section

New primary authoring flow:

1. Create `~/.hermes/skins/<name>/DESIGN.md`.
2. Put standard palette values in `colors.*`.
3. Put Hermes-only settings in `x-hermes.*`.
4. Run `npx -y @google/design.md lint ~/.hermes/skins/<name>/DESIGN.md`.
5. Activate with `/skin <name>`.

New component-var checklist:

1. Add the variable to `COMPONENT_VAR_DEFAULTS` with `VarSpec` metadata.
2. Add or regenerate the TCSS declaration through the DM-F generator.
3. Add the user-facing description to the DESIGN.md `x-hermes.component-vars`
   reference table.
4. Add conversion tests for all bundled DESIGN.md files.

Legacy YAML authoring remains documented under "Migration window only" and must
name the planned removal phase.

### Behavior table

| Author task | Pre-migration instruction | Post-migration instruction |
|---|---|---|
| New skin | Write `<name>.yaml`. | Write `<name>/DESIGN.md`. |
| New component var | Edit defaults, TCSS, docstring, bundled YAML, skill table. | Edit defaults, regenerate TCSS, update DESIGN.md reference table, convert bundled DESIGN.md. |
| Syntax palette | Set `syntax_scheme` or none. | Set `x-hermes.syntax.scheme`. |
| Pygments theme | Set `vars.preview-syntax-theme` or `component_vars.syntax-theme`. | Set `x-hermes.vars.preview-syntax-theme` and `x-hermes.component-vars.syntax-theme`. |

### Tests (2)

- `TestSkinAuthoringDocs.test_hermes_skin_skill_mentions_design_md_primary_path`
  asserts the skill contains `~/.hermes/skins/<name>/DESIGN.md`.
- `TestSkinAuthoringDocs.test_skin_reference_lists_x_hermes_component_vars`
  asserts `skin-reference.md` documents `x-hermes.component-vars`.

---

## DM-J — Export pipeline

### Problem

DESIGN.md can export Tailwind or W3C DTCG JSON
(`/home/xush/.claude/skills/design-md/SKILL.md:139`), but no current Hermes
consumer reads generated token JSON. Adding generated outputs to the main
runtime path would mix CI artifact policy with TUI startup behavior.

### Fix

Split export details into
`/home/xush/.hermes/2026-04-24-design-md-skin-rework-dm-j-export-spec.md`. That
child spec must require:

- CI runs `npx -y @google/design.md lint --format json skins/<name>/DESIGN.md`
  for each bundled DESIGN.md.
- CI runs `npx -y @google/design.md export --format dtcg skins/<name>/DESIGN.md`
  and writes deterministic output under `skins/<name>/tokens.dtcg.json`.
- Runtime never imports `tokens.dtcg.json`.
- Downstream docs or future TUIs may read the export, but that read path must be
  introduced in a later spec after the artifact exists.
- Tests that invoke `npx` use `pytest.mark.requires_npx` and skip when the
  binary is absent.

### Behavior table

| Consumer | Reads DESIGN.md | Reads DTCG export |
|---|---|---|
| Hermes TUI runtime | Yes | No. |
| CI lint | Yes | No. |
| CI export check | Yes | Writes and diffs output. |
| Docs site future work | Not in this spec | Deferred to later spec. |

### Tests (child spec, 8)

The child spec owns lint invocation, DTCG determinism, skip behavior without
`npx`, and artifact path checks.

---

## DM-K — Rollout and deprecation

### Problem

Removing legacy YAML loaders immediately would break user skins in
`<HERMES_HOME>/skins/*.yaml` and bundled fallbacks scanned by `list_skins()`
(`hermes_cli/skin_engine.py:1174`). The same removal would also break tests that
exercise YAML parity (`tests/tui/test_theme_manager.py:77`) before the DESIGN.md
fixtures exist.

### Fix

Split final deprecation into
`/home/xush/.hermes/2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md`.
This parent spec approves only the migration window:

- Legacy YAML remains readable through Phase 5.
- DESIGN.md wins when both formats exist and DESIGN.md is valid.
- YAML-only loads emit a `DeprecationWarning` after Phase 4.
- Removal of YAML loading, YAML tests, and YAML docs requires the DM-K child spec
  to be approved after at least one release with warnings.

### Behavior table

| Phase | Legacy YAML readable | Warning | DESIGN.md precedence |
|---|---|---|---|
| Phase 0 | Yes | No | Not present. |
| Phase 1 | Yes | No | DESIGN.md wins when explicitly loaded. |
| Phase 2-3 | Yes | No for bundled parity loads | DESIGN.md wins for ported skins. |
| Phase 4 | Yes | Yes for user YAML-only skins | DESIGN.md wins. |
| Phase 5 child spec | TBD by child spec | TBD by child spec | DESIGN.md only if removal is approved. |

### Tests (child spec, 8)

The child spec owns warning timing, user migration messages, removal gates, and
legacy test deletion.

---

## Implementation order

1. DM-E first for SYN-1. Runtime validation must accept `syntax-theme` and
   `syntax-scheme` before any bundled skin conversion can load.
2. DM-D second for SYN-2. `SkinColors` must expose `syntax_scheme` before
   DESIGN.md can feed token palettes to body renderers.
3. DM-A third. The extension schema needs the validator and syntax target from
   DM-D/DM-E.
4. DM-C fourth. Loader normalization depends on the schema contract.
5. DM-B fifth. File discovery can route to the new loader only after DM-C
   exists.
6. DM-H sixth. Hot reload depends on canonical file resolution from DM-B.
7. DM-G seventh. Bundled conversion depends on loader parity and syntax scheme
   semantics.
8. DM-I eighth. Authoring docs update after bundled DESIGN.md examples exist.
9. DM-F child spec then implementation. It can revert independently to the RX3
   manual TCSS contract.
10. DM-J child spec then implementation. It can revert by removing generated
    artifacts and CI job entries.
11. DM-K child spec last. It must not remove YAML until one warning release has
    shipped.

---

## Roadmap and phases

### Phase 0 — Fold SYN-1/SYN-2/SYN-3 foundations

Scope: Add `_NON_HEX_COMPONENT_VARS`, `SkinColors.syntax_scheme`,
`resolve_syntax_palette()`, and legacy YAML `syntax-scheme` values for the four
requested bundled skins. This phase changes legacy YAML shape only.

Files touched: `hermes_cli/tui/theme_manager.py`,
`hermes_cli/tui/body_renderers/_grammar.py`, `skins/{matrix,catppuccin,solarized-dark,tokyo-night}.yaml`,
and `tests/tui/test_skin_palette.py`.

Test estimate: 12. Rollback boundary: revert the phase without touching
DESIGN.md loader code. Exit criterion: legacy YAML skins load and resolve the
expected syntax palette.

### Phase 1 — Read-only DESIGN.md loader behind a feature flag

Scope: Add `SkinPayload`, DESIGN.md front-matter parser, `x-hermes` validator,
and `HERMES_DESIGN_MD_SKINS=1` gate for directory discovery. Direct
`load_skin_full(Path(".../DESIGN.md"))` works without the flag for tests.

Files touched: `hermes_cli/skin_engine.py`, `hermes_cli/tui/skin_loader.py`,
`hermes_cli/tui/theme_manager.py`, and `tests/tui/test_design_md_skin.py`.

Test estimate: 10. Rollback boundary: disable the flag and keep legacy YAML.
Exit criterion: DESIGN.md fixtures normalize to `SkinPayload` while existing
YAML tests still pass.

### Phase 2 — Port `catppuccin`

Scope: Add `skins/catppuccin/DESIGN.md` and compare it against
`skins/catppuccin.yaml` for byte-equivalent normalized payload fields except the
intentional syntax-scheme change.

Files touched: `skins/catppuccin/DESIGN.md`,
`skins/catppuccin/lint-report.md`, and `tests/tui/test_design_md_skin.py`.

Test estimate: 4. Rollback boundary: remove the directory and keep YAML.
Exit criterion: `catppuccin` DESIGN.md loads through `ThemeManager` and
`SkinConfig`.

### Phase 3 — Port remaining requested bundled skins and authoring references

Scope: Add DESIGN.md directories for `matrix`, `solarized-dark`, and
`tokyo-night`; update `hermes-skin` and skin reference docs.

Files touched: three `skins/<name>/DESIGN.md` files, three lint reports,
`/home/xush/.claude/skills/hermes-skin/SKILL.md`,
`/home/xush/.claude/skills/tui-development/skin-reference.md`, and relevant
repo-local TUI skill files if they contain skin authoring text.

Test estimate: 8. Rollback boundary: remove the new directories and docs edits.
Exit criterion: all four requested skins have DESIGN.md files and parity tests.

### Phase 4 — Flip primary authoring path to DESIGN.md

Scope: Enable DESIGN.md directory discovery by default. Legacy YAML remains
readable and emits user-facing deprecation warnings for user-authored YAML-only
skins.

Files touched: `hermes_cli/skin_engine.py`, `hermes_cli/tui/skin_loader.py`,
and docs/skill references.

Test estimate: 6. Rollback boundary: restore the feature flag default to off.
Exit criterion: `/skin` lists DESIGN.md directory skins first and YAML-only user
skins still load.

### Phase 5 — Child-spec implementations

Scope: Implement DM-F TCSS generation, DM-J export CI, and later DM-K
deprecation only after each child spec is approved.

Files touched: defined in child specs.

Test estimate: 24 across child specs. Rollback boundary: each child spec
contains its own revert plan. Exit criterion: child specs reach `IMPLEMENTED`.

---

## Test plan

All parent tests are targeted pure-unit tests unless noted. Do not run
`python -m pytest tests/tui/`; run only the named files.

```python
# tests/tui/test_design_md_skin.py

class TestDesignMdSchema:              # 5 tests, DM-A
class TestDesignMdLocation:            # 4 tests, DM-B
class TestDesignMdLoader:              # 4 tests, DM-C
class TestDesignMdSyntaxMapping:       # 1 test, DM-D
class TestDesignMdLintCommand:         # 1 test, DM-E
class TestBundledDesignMdSkins:        # 5 tests, DM-G
class TestDesignMdHotReload:           # 3 tests, DM-H
class TestSkinAuthoringDocs:           # 2 tests, DM-I

# tests/tui/test_skin_palette.py

class TestSkinColorsDesignMdSyntax:    # 4 tests, DM-D
class TestRuntimeValidator:            # 3 tests, DM-E

# tests/tui/test_css_var_single_source.py

Extend existing RX3 tests only where DM-F child spec requires it.

# Parent enumerated total: 32 tests across DM-A..DM-I issue sections
# Phase implementation adds ~8 parity/regression tests (40 total across phases)
```

`pytest.mark.requires_npx` is reserved for DM-J child spec tests only. Parent
tests must not require `npx` and must not call the network. The discovery run
for implementation must be:

```bash
source venv/bin/activate
python -m pytest tests/tui/test_design_md_skin.py tests/tui/test_skin_palette.py -q
```

After fixes, use targeted single-test runs for individual failures, then repeat
the same command once as verification.

---

## Open questions

- Should `x-hermes.vars.preview-syntax-theme` remain separate from
  `x-hermes.component-vars.syntax-theme` long term?
- Should `matrix` use `hermes` or a new `matrix` syntax scheme after the first
  migration lands?
- Should user-authored DESIGN.md files require checked-in `lint-report.md`, or
  only bundled skins?
- Should non-hex Rich style strings in `x-hermes.diff` get a stricter local
  style parser later?

---

## Internal review log

### Review pass 1

Findings:

- HIGH: Initial draft needed child specs because scope exceeded split criteria.
  Fixed by adding the split decision and moving DM-F, DM-J, and DM-K details to
  child-spec boundaries.
- HIGH: Initial draft risked runtime `npx` invocation. Fixed by making DESIGN.md
  CLI CI-only and preserving in-process validators for TUI startup.
- MEDIUM: Initial draft did not specify malformed DESIGN.md versus adjacent YAML
  fallback. Fixed in DM-B.
- MEDIUM: Initial draft did not preserve `syntax-theme` and `syntax-scheme` as
  non-hex string config. Fixed in DM-D and DM-E.
- LOW: Initial draft lacked a lint warning artifact policy. Fixed in DM-G.

### Review pass 2

Findings:

- MEDIUM: DM-C needed an import-compatible `load_skin_full` wrapper so existing
  `ThemeManager` imports keep working. Fixed in DM-C.
- MEDIUM: DM-H needed to avoid reload churn from generated artifacts. Fixed by
  watching only the active DESIGN.md file.
- LOW: Test plan needed an explicit no-`npx` parent-test rule. Fixed in the test
  plan.

### Review pass 3

Findings: 0 HIGH, 0 MEDIUM, 0 LOW.

Score: 10/10 for precision, completeness, test coverage, and implementation
order clarity.

### Review pass 4

Findings: 0 HIGH, 0 MEDIUM, 0 LOW.

Score: 10/10 after creating approved child specs for DM-F, DM-J, and DM-K and
confirming the parent header is `APPROVED`.

### Review pass 5 (post-implementation pre-flight)

External reviewer findings before Phase 0 kickoff:

- MED — DM-C `SkinPayload.ui_ext` field had no source in mapping table. Fixed
  by removing the field.
- MED — DM-A behaviour table conflated upstream `npx lint` warning behaviour
  with Hermes' in-process validator rejection. Fixed by splitting both rows
  to call out CLI vs Hermes distinctly.
- MED — DM-G banner namespace fan-out had ambiguous `colors.ui_*` vs
  `x-hermes.colors.*` placement. Fixed by pinning a single
  `replace("-", "_")` rule and adding a duplicate-key reject in DESIGN.md
  validator.
- LOW — DM-B DeprecationWarning timing contradicted DM-K1 (warning gated to
  Phase 4+). Fixed by phase-gating the DM-B fallback warning and renaming the
  DM-B test to assert silence in Phase 0–3.
- LOW — header test count (34) did not match phase totals (40). Fixed by
  enumerating 32 issue-tied tests + ~8 phase-only parity/regression tests.

Findings: 0 HIGH, 0 MEDIUM, 0 LOW after fixes.

Score: 10/10. Header remains `APPROVED`. Child-spec corrections in their own
review log entries.
