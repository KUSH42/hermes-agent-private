# TUI Mechanical Sweep D — CSS / Skin Hardening

**Status:** IMPLEMENTED 2026-04-25
**Implemented:** feb51eeca
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit §6 (`docs/audit_tui_full_2026-04-25.md`)
**Test file:** `tests/tui/test_mech_sweep_css_skin.py`
**Estimated tests:** 14

---

## Codebase facts (verified 2026-04-25)

- **Skin format & location:** Bundled skins are **DESIGN.md files** at
  `skins/<name>/DESIGN.md` (catppuccin, matrix, solarized-dark, tokyo-night)
  with YAML frontmatter parsed by `load_design_md_payload()`. There is **no**
  `hermes_cli/tui/skins/*.yaml` directory — the YAML-based skin layout was
  superseded by the DESIGN.md skin rework (see memory entry
  `project_design_md_skin_rework.md`, IMPLEMENTED 2026-04-25). All references
  in this spec target the DESIGN.md frontmatter, **not** legacy `.yaml` files.
  **Stale-file warning:** `skins/<name>.yaml` files still exist at the
  top level (siblings to the per-skin folders) as relics of the prior
  layout (verified 2026-04-25: `skins/catppuccin.yaml`,
  `skins/matrix.yaml`, `skins/solarized-dark.yaml`,
  `skins/tokyo-night.yaml`). They are **not** loaded by the runtime —
  only `skins/<name>/DESIGN.md` is read — but a misled `--fill-skin`
  invocation could write to the stale YAML and silently no-op. Implementer
  must explicitly target the DESIGN.md path. Cleanup of the stale YAMLs
  is out of scope for this spec.
- **Defaults registry:** `COMPONENT_VAR_DEFAULTS` lives in
  `hermes_cli/tui/theme_manager.py` (line 227). `_NON_HEX_COMPONENT_VARS`
  (line 154) carries non-colour vars like `tool-header-max-gap`,
  `syntax-theme`, `syntax-scheme`.
- **Sweep tool:** `hermes_cli/tui/build_skin_vars.py` (`SKINS_DIR = repo /
  "skins"`) walks DESIGN.md files; `--fill-skin <path>` accepts a DESIGN.md
  path. Confirm `--fill-skin` semantics for DESIGN.md frontmatter before
  invoking; if the tool still expects `.yaml` files in a stale path,
  hand-edit the YAML frontmatter blocks instead.
- **TCSS `$var` declaration rule:** Per
  `reference_tcss_variable_gotcha.md`, every `$var-name` referenced in
  `hermes.tcss` MUST be declared literally at the top of the file (not just
  added to `COMPONENT_VAR_DEFAULTS`). The declaration block sits at lines
  25–~125 today.

## Summary

Tighten the skin contract by removing hardcoded hex colours from production
code paths and TCSS, registering missing component vars where genuinely
absent, and fixing a wrong-key fallback in the HTML export path. Also add a
comment block to `hermes.tcss` documenting which `$vars` are Textual
built-ins (so maintainers don't think they need to declare them).

No visible behaviour change for default skins; bundled DESIGN.md skins gain
explicit declarations matching their current effective values where missing.

---

## CSS-1 — Replace hardcoded `#9b59b6` in `hermes.tcss` with `$tool-mcp-accent`

### Problem

`hermes_cli/tui/hermes.tcss` (around line 755):

```tcss
ToolPanel.category-mcp.tool-panel--accent {
    border-left: vkey #9b59b6 80%;
}
```

Hardcoded hex breaks the skin override capability for the MCP category accent.

### Fix

`tool-mcp-accent` is in `COMPONENT_VAR_DEFAULTS` (theme_manager.py:291,
value `#9b59b6`) and is referenced in skin frontmatter (e.g.
`skins/catppuccin/DESIGN.md:120`). It is **also** the `accent_var` field
on `CategoryDefaults("tool-mcp-accent", …)` at `tool_category.py:58`
(consumed by Python at runtime as a `get_css_variables()` key). It is
**not** declared as `$tool-mcp-accent` at the top of `hermes.tcss`
(verified 2026-04-25 — only `$tool-vision-accent` is declared at line 38
in the same family), so the TCSS MCP accent rule has to hardcode
`#9b59b6` today. CSS-1 closes that gap; the Python read path already
works.

1. Add a literal declaration to `hermes.tcss` adjacent to
   `$tool-vision-accent` (~line 38):

   ```tcss
   $tool-mcp-accent: #9b59b6;
   ```

   This is **mandatory**, not conditional — without it the rewritten rule
   below will fail to parse (per `reference_tcss_variable_gotcha.md`).

2. Replace the hardcoded MCP rule at line 755:

   ```tcss
   ToolPanel.category-mcp.tool-panel--accent {
       border-left: vkey $tool-mcp-accent 80%;
   }
   ```

### Tests (2)

- `test_mcp_accent_uses_var` — read `hermes.tcss`; assert no `#9b59b6` and
  `$tool-mcp-accent` present in MCP rule.
- `test_mcp_accent_default_resolves` — load default skin; assert
  `app.get_css_variables()["tool-mcp-accent"]` equals `#9b59b6`.

---

## CSS-2 — Replace hardcoded `"#888888"` in `completion_list.py`

### Problem

`hermes_cli/tui/completion_list.py:398`:

```python
suffix = Text(s, style=Style(dim=True, color="#888888"))
```

Path-completion suffix bypasses the skin layer; cannot be overridden by skins.

### Fix

`text-muted` is a Textual built-in (no entry in `COMPONENT_VAR_DEFAULTS`).
`get_css_variables()` returns Textual built-ins under their bare key (no
leading `$`), so `"text-muted"` is correct.

```python
muted = self.app.get_css_variables().get("text-muted", "#888888")
suffix = Text(s, style=Style(dim=True, color=muted))
```

**Cross-spec coordination (PERF-1):** Mechanical Sweep C (PERF-1) caches
`Style()` instances in `completion_list.py` to avoid per-row recreation at
60 fps and explicitly touches `completion_list.py:355,381,398`. If C lands
first, integrate inside `refresh_theme()`:

```python
self._style_path_suffix = Style(dim=True, color=self._resolve_text_muted())
```

If this spec lands first, PERF-1 must update its cache to read the
already-substituted `text-muted` variable rather than the hardcoded
`#888888`. Either order is acceptable; document the dependency in the PR
description.

### Tests (2)

- `test_path_suffix_uses_text_muted_var` — patch `get_css_variables` to
  return `{"text-muted": "#abcdef"}`; render path-completion row; assert
  rendered style.color hex matches `#abcdef`.
- `test_path_suffix_falls_back_to_default_when_var_missing` — patch
  `get_css_variables` to return `{}`; assert fallback `#888888` used.
  Silent fallback is correct here: `text-muted` is a Textual built-in
  and is always present at runtime (its absence implies a corrupted
  theme, not a recoverable state). No debug log required; an inline
  comment at the callsite explaining "silent fallback because Textual
  built-in always present" is sufficient.

---

## CSS-3 — Add `overlay-selection-bg` var; replace `"bold on #333399"` in tools overlay

### Problem

`hermes_cli/tui/tools_overlay.py:216`:

```python
row.stylize("bold on #333399", 0, len(row))
```

Hardcoded selection background; no skin var exists for overlay selection.

### Fix

The current visual default in production is `#333399` (deep indigo). The
existing similar var `cursor-selection-bg` is `#3A5A8C` (theme_manager.py:235).
This spec **preserves the current visual default `#333399`** to avoid an
incidental colour change; skins may override.

1. Add to `COMPONENT_VAR_DEFAULTS` in
   `hermes_cli/tui/theme_manager.py` (alongside other selection vars near
   line 235):

   ```python
   "overlay-selection-bg": "#333399",  # tools_overlay row selection bg
   ```

2. TCSS declaration is **not required** for this var: only Python
   reads it (via `get_css_variables()` in `tools_overlay.py`). TCSS only
   needs `$var` declarations when a `.tcss` rule references the var.
   If a future TCSS rule comes to reference `$overlay-selection-bg`,
   add `$overlay-selection-bg: #333399;` adjacent to
   `$cursor-selection-bg` in `hermes.tcss` at that time.

3. Wire callsite at `tools_overlay.py:216`:

   ```python
   bg = self.app.get_css_variables().get("overlay-selection-bg", "#333399")
   row.stylize(f"bold on {bg}", 0, len(row))
   ```

4. Add the var to all 4 bundled DESIGN.md skins (see CSS-4).

### Tests (2)

- `test_overlay_selection_bg_default_present` — assert
  `COMPONENT_VAR_DEFAULTS["overlay-selection-bg"] == "#333399"`.
- `test_overlay_uses_var_for_selection` — patch `get_css_variables` to
  return `{"overlay-selection-bg": "#deadbe"}`; render selected row; assert
  rendered style includes `#deadbe`.

---

## CSS-4 — Refill bundled DESIGN.md skins with newly added vars

### Problem

All 4 bundled DESIGN.md skins live at `skins/<name>/DESIGN.md`
(catppuccin, matrix, solarized-dark, tokyo-night). After CSS-3 lands,
their `component_vars` frontmatter blocks will be missing
`overlay-selection-bg`. The validator (theme_manager.py:200-219) emits
`UserWarning` for each bundled skin until they declare the var.

`tool-header-max-gap` is **also** missing from bundled skins today.
Although the var is in `_NON_HEX_COMPONENT_VARS` (theme_manager.py:154),
that frozenset only suppresses *hex-format* validation; the missing-key
warning loop (lines 195-219) treats `tool-header-max-gap` like any
other required var because its `COMPONENT_VAR_DEFAULTS` entry is a
plain string `"8"` (not a `VarSpec(..., optional_in_skin=True)`).
Therefore include `tool-header-max-gap` in the refill.

Implementer note: if instead the right call is to mark
`tool-header-max-gap` as `VarSpec(default="8", optional_in_skin=True)`
in `COMPONENT_VAR_DEFAULTS` (cleaner — non-colour layout knobs really
should be optional in skins), do that **instead** of refilling all 4
skins, and drop `tool-header-max-gap` from the test below. Pick one
path; document the chosen path in the PR.

Pre-implementation grep:

```bash
grep -L "overlay-selection-bg" skins/*/DESIGN.md
grep -L "tool-header-max-gap"  skins/*/DESIGN.md
```

### Fix

For each missing var, hand-edit the DESIGN.md frontmatter
`component_vars` block (the `--fill-skin` script may pre-date the
DESIGN.md migration; verify first with `python -m
hermes_cli.tui.build_skin_vars --help` and the source of `--fill-skin`).

Example DESIGN.md frontmatter snippet (path A — refill):

```yaml
---
component_vars:
  # … existing vars …
  overlay-selection-bg: "#333399"   # default; skin may pick accent-shaded
  tool-header-max-gap:  "8"         # cell count, not hex
---
```

Path B (mark optional) — edit `theme_manager.py`:

```python
"tool-header-max-gap": VarSpec(default="8", optional_in_skin=True,
                               description="Tool header label→stats max gap"),
```

Skin-appropriate values for `overlay-selection-bg`:

| Skin           | Suggested value      | Rationale                       |
| -------------- | -------------------- | ------------------------------- |
| catppuccin     | `"{colors.accent-dim}"` or `"#45475a"` | dim surface |
| matrix         | `"#003300"`          | green-tinted dark               |
| solarized-dark | `"#073642"`          | base02                          |
| tokyo-night    | `"#3d4863"`          | selection                       |

When uncertain, use `#333399` (the production default).

### Tests (1)

- `test_bundled_skins_declare_overlay_selection_bg` — for each
  `skins/*/DESIGN.md`, parse YAML frontmatter; assert
  `overlay-selection-bg` is present in `component_vars`. If the
  implementer chose path A for `tool-header-max-gap`, also assert it
  is present; if path B, assert
  `COMPONENT_VAR_DEFAULTS["tool-header-max-gap"]` is a `VarSpec` with
  `optional_in_skin=True`.

---

## CSS-5 — Re-audit "unused" component vars (audit list is stale)

### Problem

The companion audit (`audit_tui_full_2026-04-25.md` §6 / T7) lists 21 vars
as "never read by any renderer". Verification on 2026-04-25 shows the
audit's "unread" definition is too narrow — it only checked Python
`get_css_variables().get("X")` calls, missing:

1. TCSS `$var` references in `hermes.tcss` (referenced via TCSS rules,
   not Python lookups).
2. `skin_engine.py` palette declarations (legacy YAML emitter still
   referenced by tooling).
3. Indirect lookups via constants (e.g. `tool_category.py` uses var
   names as string keys).

Concrete counter-examples from the audit's list:

| Var | Actually used at | Status |
| --- | ---------------- | ------ |
| `pane-border` / `pane-divider` / `pane-title-fg` / `pane-border-focused` | TCSS `$var` decls at `hermes.tcss:29-32`; consumed by panel rules | USED |
| `cite-chip-bg` / `cite-chip-fg` | `widgets/status_bar.py:923-928` (TCSS-in-DEFAULT_CSS) | USED |
| `chevron-rev-search` / `chevron-completion` / `chevron-locked` | `input/widget.py:45-47` (var-name table consumed by chevron renderer) | USED |
| `footnote-ref-color` | `response_flow.py:1147` `_skin_vars.get(...)` | USED |
| `status-context-color` | `widgets/status_bar.py:721` `css_vars.get(...)` | USED |
| `error-{auth,critical,network,timeout}` | `tool_result_parse.py:1103-1108` (`_ERROR_DISPLAY` table) + TCSS:44-53 | USED |
| `tool-glyph-mcp` | `tool_category.py:58` (CategoryDefaults table) + TCSS:37 | USED |
| `nameplate-decrypt-color` | `hermes.tcss:922` `$var` decl | USED (TCSS-only) |
| `running-indicator-hi-color` / `rule-accent-dim-color` | `skin_engine.py:156,162` palette emit | USED |
| `info` | `body_renderers/_grammar.py` `SkinColors.info` field consumed by renderers | USED |
| `tool-mcp-accent` | `tool_category.py:58` `CategoryDefaults("tool-mcp-accent", …)` (Python) **and** declared in skins; not yet referenced from TCSS | USED (Python only); CSS-1 adds the missing TCSS reference |

After the verification pass, every var on the audit's T7 list is
referenced through at least one channel (Python, TCSS, or skin
frontmatter). The audit's "DROP" recommendation is unsafe and CSS-5
collapses to documentation + regression tests.

### Fix

This issue collapses to a documentation/tooling fix:

1. **Do not drop any vars.** The audit's "DROP" list would delete vars
   that bundled skins already populate and that downstream code reads via
   non-Python channels.
2. Update `build_skin_vars.py`'s "unused" reporter (if any) to scan:
   - Python `get_css_variables().get("X")` and `_skin_vars.get("X")` calls.
   - TCSS `$X` references in `hermes.tcss` and any `DEFAULT_CSS = """ … """`
     literals across `hermes_cli/tui/widgets/*.py`.
   - String-literal var-name tables (e.g. `tool_category.py`,
     `tool_result_parse.py`, `input/widget.py`).
   If the `--matrix` mode does not perform this multi-channel scan today,
   add it; otherwise document the limitation in the script docstring.
3. Add a regression test that asserts each bundled DESIGN.md skin's
   `component_vars` keys are all known to `COMPONENT_VAR_DEFAULTS` and
   that `COMPONENT_VAR_DEFAULTS` keys actually appear somewhere in
   either Python code, TCSS, or skin frontmatter.

### Tests (2)

- `test_audit_unused_var_list_is_stale` — for each var name in the
  audit's T7 list, grep `hermes_cli/` plus `skins/*/DESIGN.md` for the
  literal string; assert every var matches at least once outside
  `theme_manager.py` and `build_skin_vars.py`. (`tool-mcp-accent`
  satisfies this via `tool_category.py:58`; CSS-1 additionally adds a
  TCSS reference. No vars are excused from the test.) Documents the
  audit result and prevents regression if anyone tries the drop again.
- `test_component_var_defaults_all_referenced` — walk every key in
  `COMPONENT_VAR_DEFAULTS`; assert literal occurrence in any of:
  `hermes_cli/**/*.py`, `hermes_cli/tui/hermes.tcss`,
  `skins/*/DESIGN.md`. No allow-list — the implementation order
  schedules CSS-1 before this test runs, so `tool-mcp-accent`'s TCSS
  reference is already in place by the time the test exists.

---

## CSS-6 — Fix `"base"` → `"app-bg"` fallback key in HTML export

### Problem

`hermes_cli/tui/tool_panel/_actions.py:304–306`:

```python
bg_hex = self.app.get_css_variables().get("base", "#1e1e2e")
```

`"base"` is not a declared CSS var; this always falls back to `#1e1e2e`.

### Fix

`app-bg` is the canonical Hermes app-background var (theme_manager.py:231,
default `#1E1E1E`). `background` is the Textual built-in (returned by
`get_css_variables()` under its bare key). The chain prefers the
Hermes-specific override, then the Textual built-in, then the legacy
hardcoded fallback:

```python
css = self.app.get_css_variables()
bg_hex = css.get("app-bg") or css.get("background") or "#1e1e2e"
```

Cache the dict access in a single call to avoid two `get_css_variables()`
invocations (each can be expensive on cache miss).

### Tests (1)

- `test_html_export_uses_app_bg_var` — patch `get_css_variables` to return
  `{"app-bg": "#abcdef"}`; trigger HTML export; assert
  `<body bgcolor="#abcdef">` (or equivalent) in output.

---

## CSS-7 — Document Textual built-in `$vars` in `hermes.tcss`

### Problem

`hermes.tcss` references 16 Textual built-in vars (`$primary`, `$accent`,
`$error`, `$success`, `$warning`, `$text`, `$text-muted`, …) without
declaration. New maintainers may think the file is broken or try to add
declarations.

### Fix

Pre-implementation: at impl time, run

```bash
# Strip comments first so words like "$var" inside /* … */ blocks
# don't become false positives. Hermes.tcss uses /* … */ comments only.
sed -e ':a;N;$!ba;s|/\*[^*]*\*\+\([^/*][^*]*\*\+\)*/||g' \
    hermes_cli/tui/hermes.tcss > /tmp/hermes.nocomment.tcss

grep -oE '\$[a-z][a-z0-9-]+' /tmp/hermes.nocomment.tcss \
  | sort -u > /tmp/all_refs.txt
grep -oE '^\$[a-z][a-z0-9-]+' /tmp/hermes.nocomment.tcss \
  | sort -u > /tmp/local_decls.txt
comm -23 /tmp/all_refs.txt /tmp/local_decls.txt
```

The output is the candidate list of built-ins to enumerate in the
comment block. Then **cross-check every name against
`build_skin_vars.py::TEXTUAL_BUILTIN_VARS_FALLBACK`**:

- If the name is in `TEXTUAL_BUILTIN_VARS_FALLBACK` → enumerate in the
  comment block.
- If the name is **not** in `TEXTUAL_BUILTIN_VARS_FALLBACK` → it is
  either an undeclared Hermes-specific var that needs a literal
  declaration added (treat as a CSS-1-style fix) **or** a Textual
  colour-modifier suffix like `$panel-lighten-1` /
  `$surface-darken-1`. Modifier suffixes are valid built-ins; verify
  against the live `App.get_css_variables()` output for a default-theme
  app, not just the fallback frozenset.

Do **not** include `$boost` (Textual percentage constant, not a var)
even if it survives the comment strip. Include the literal sentinel
string `Textual built-in CSS variables used` at the top of the doc
block so the regression test below can match.

```tcss
/*
 * Textual built-in CSS variables used (no declaration needed):
 *   <names produced by the comm command above, one per line or grouped>
 *
 * The authoritative built-in list lives in
 * hermes_cli/tui/build_skin_vars.py::TEXTUAL_BUILTIN_VARS_FALLBACK.
 *
 * Hermes-specific component vars are declared in
 * hermes_cli/tui/theme_manager.py::COMPONENT_VAR_DEFAULTS and resolved
 * at app boot via App.get_css_variables(). They are also re-declared
 * literally in this file (top of file) so Textual can resolve $var
 * references at parse time — see reference_tcss_variable_gotcha.md.
 */
```

### Tests (1)

- `test_tcss_has_builtin_var_doc` — read `hermes.tcss`; assert the
  top-of-file comment contains the sentinel string `Textual built-in
  CSS variables used`. Then compute
  `expected = (all $X refs in hermes.tcss) − (all top-of-file $X:
  declarations) − {"$boost"}` and assert every name in `expected`
  appears as a substring inside the comment block. (Substring-not-
  equality so authors may format names in groups, on multiple lines,
  or with prose without breaking the test.)

---

## CSS-8 — Audit `SkinColors.default()` fallback alignment

### Problem

`hermes_cli/tui/body_renderers/_grammar.py:90-104` —
`SkinColors.default()` returns hardcoded hexes used when no app context
is available. Some already align with `COMPONENT_VAR_DEFAULTS`; verify
each before changing:

| Field | Current default | Var to check | Notes |
| ----- | --------------- | ------------ | ----- |
| `accent` | `"#0178D4"` | Textual `$primary` (dark theme) | currently matches Textual built-in dark `$primary`; may be intentional |
| `muted` | `"#888888"` | Textual `$text-muted` | check Textual default; likely matches |
| `success` | `"#4CAF50"` | Textual `$success` or `chevron-done` (`#4CAF50`) | matches `chevron-done` |
| `error` | `"#E06C75"` | matches `chevron-error` (`#E06C75`) | aligned |
| `warning` | `"#FEA62B"` | check Textual `$warning` | verify |
| `info` | `"#58A6FF"` | matches `info` var (`#58A6FF`) | aligned |
| `diff_add_bg` | `"#0e2a16"` | `diff-add-bg` (`#1a3a1a`) | **mismatch** — pick one |
| `diff_del_bg` | `"#2a0e0e"` | `diff-del-bg` (`#3a1a1a`) | **mismatch** — pick one |
| `syntax_theme` | `"ansi_dark"` | `syntax-theme` non-hex | non-colour |
| `syntax_scheme` | `"hermes"` | `syntax-scheme` non-hex | non-colour |

### Fix

1. Pre-implementation: build a per-field reconciliation table using the
   real values from `COMPONENT_VAR_DEFAULTS` and the Textual default
   theme (`App._theme.colors.X`). For Textual built-ins, query
   `get_css_variables()` against a freshly-instantiated `App` with the
   default theme rather than reading docs.
2. For each `SkinColors.default()` field whose hex does **not** match
   the corresponding var default, update the hardcoded value to match.
   Document any deliberate divergence inline (e.g. `# intentionally
   darker than $primary because …`).
3. Highest-confidence mismatches today: `diff_add_bg` and `diff_del_bg`
   (clearly drift from `diff-add-bg` / `diff-del-bg` defaults). Resolve
   to whichever is the production-correct shade — check git blame on
   both to find which was added later.

### Tests (3)

- `test_skin_colors_default_diff_bgs_match_palette` — assert
  `SkinColors.default().diff_add_bg == COMPONENT_VAR_DEFAULTS["diff-add-bg"]`
  and `diff_del_bg == COMPONENT_VAR_DEFAULTS["diff-del-bg"]` (after the
  reconciliation picks the canonical shade).
- `test_skin_colors_default_aligned_fields_unchanged` — for the
  fields already aligned today (`error`, `info`, `success`, `muted`),
  assert they still match their respective var defaults; prevents
  regression while CSS-8 reconciles the others.
- `test_skin_colors_default_textual_builtin_alignment` — instantiate
  a default-theme `App`, capture `get_css_variables()`, and assert
  `accent` / `warning` either match the resolved Textual built-in or
  have an inline comment in `_grammar.py` explaining the deliberate
  divergence (test reads source for the comment marker).

---

## Implementation order

1. **CSS-7** — comment-only; no risk; sets context for the rest.
2. **CSS-1** — wires `tool-mcp-accent`; required so CSS-5's
   `test_component_var_defaults_all_referenced` can pass without an
   allow-list entry.
3. **CSS-3** — adds new var (`overlay-selection-bg`); enables CSS-4 to
   declare it.
4. **CSS-5** — re-audit / regression tests; documents that the audit's
   T7 list is stale and pins the expected coverage.
5. **CSS-4** — refill bundled DESIGN.md skins with `overlay-selection-bg`.
6. **CSS-2** — `completion_list` path suffix; coordinate with PERF-1 if
   both land in the same window (see CSS-2 cross-spec note).
7. **CSS-6** — `"base"` → `"app-bg"` fallback fix.
8. **CSS-8** — `SkinColors.default()` alignment.

---

## Test file layout

```python
# tests/tui/test_mech_sweep_css_skin.py

class TestCSS1MCPAccent: ...         # 2 tests (var decl + value resolves)
class TestCSS2PathSuffix: ...        # 2 tests (var path + fallback)
class TestCSS3OverlaySelection: ...  # 2 tests (default present + var read)
class TestCSS4BundledSkins: ...      # 1 test (DESIGN.md frontmatter check)
class TestCSS5StaleAuditList: ...    # 2 tests (audit list + cov registry)
class TestCSS6HTMLExportBg: ...      # 1 test (app-bg → background → fb)
class TestCSS7TCSSDoc: ...           # 1 test (top-of-file marker)
class TestCSS8SkinColorsDefault: ... # 3 tests (one per confirmed mismatch
                                     #          + one for aligned fields)
# Total: 14 tests
```

All tests use file reads and patched `get_css_variables`; no full pilot.
