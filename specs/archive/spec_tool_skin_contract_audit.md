# Tool Call — Skin Contract Audit Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit M1, L10 (hardcoded colors; tool-tier accent bypasses SkinColors dataclass)
**Test file:** `tests/tui/test_skin_contract_audit.py`
**Estimated tests:** ~23

---

## Summary

DESIGN.md is the source of truth for skin variables. Several render paths
bypass it with hardcoded color literals or ad-hoc `css_vars` lookups. Result:
high-contrast and light themes break unpredictably. This spec audits every
hardcoded color in the tool-call render path, replaces it with a SkinColors
field, and adds a meta-test that asserts no `Style("dim red")`,
`"bold green"`, etc. literal tones in production code.

---

## SC-1 — Hardcoded colors in `_header.py`

### Problem

`hermes_cli/tui/tool_blocks/_header.py`:

- accessible-mode `[!]` rendered `bold red` (literal). Locate via `grep "[!].*bold red"`.
- accessible-mode `[✓]` rendered `bold green`. Locate via `grep "bold green"`.
- exit-code OK rendered `dim green`. Locate via `grep "dim green"`.
- exit-code error rendered `bold red` (same exit-chip expression as above).
- remediation hint rendered `dim yellow`. Locate via `grep "dim yellow"`.

(Line numbers are omitted — they rot. Use grep patterns above to locate each
site during implementation.)

These should resolve through `SkinColors.error / .success / .warning` (or
their `_dim` variants).

### Fix

Add to `SkinColors` dataclass (`_grammar.py`):

```python
error_dim: str        # for dim-red contexts
success_dim: str      # for dim-green contexts
warning_dim: str      # for dim-yellow contexts
```

**Pre-condition:** verify whether `SkinColors` is `@dataclass(frozen=True)`.
If frozen, all new fields must be default-valued or assigned via
`object.__setattr__` in `__post_init__`; plain assignment will raise
`FrozenInstanceError`. Document the frozen status in the commit message.

All resolve from skin vars `$error-dim`, `$success-dim`, `$warning-dim` (add
to DESIGN.md spec; see DESIGN.md changes section for baseline hex defaults).
Replace literals:

```python
# before
Text("[!]", style="bold red")
# after
Text("[!]", style=f"bold {colors.error}")
```

```python
# before
Text("[✓]", style="bold green")
# after
Text("[✓]", style=f"bold {colors.success}")
```

```python
# before (remediation hint)
Text(hint, style="dim yellow")
# after
Text(hint, style=colors.warning_dim)
```

```python
# before
Text(exit_chip, style="dim green" if ok else "bold red")
# after
Text(exit_chip, style=colors.success_dim if ok else f"bold {colors.error}")
```

### Tests (6)

- `test_accessible_marker_uses_error_skin_var`
- `test_accessible_marker_uses_success_skin_var`
- `test_exit_code_ok_uses_success_dim`
- `test_exit_code_error_uses_error_skin_var`
- `test_remediation_hint_uses_warning_dim`
- `test_high_contrast_skin_overrides_propagate`

---

## SC-2 — `tool-tier-{tier}-accent` bypass

### Problem

`_header.py` (icon-on-completion, locate via `grep "tool-tier.*accent"`) reads:

```python
accent = self.app.css_vars.get(f"tool-tier-{tier}-accent", fallback)
```

Bypasses `SkinColors` dataclass. No type contract. If a skin doesn't define
`tool-tier-accent`, fallback path runs at every render.

(Line number omitted — use grep pattern above.)

### Fix

Add to `SkinColors`:

```python
tier_accents: MappingProxyType[str, str]  # built by from_app(app) factory
```

`SkinColors` does not store `app`; use the `from_app(app)` factory (or
equivalent construction site) to build `tier_accents` at load time:

```python
tier_accents = MappingProxyType({
    k: app.css_vars.get(f"tool-tier-{k}-accent", base_accent)
    for k in TIER_KEYS
})
# then pass tier_accents= to SkinColors(...)
```

`base_accent` is whatever the constructed instance's `.accent` field resolves
to (read it before constructing, or use the same css_var lookup pattern as the
existing accent field).

Used everywhere via `colors.tier_accents.get(tier, colors.accent)`.

Document the full set of valid tier keys in `_grammar.py` as a frozen
constant:

```python
TIER_KEYS: Final[frozenset[str]] = frozenset({
    "read", "write", "exec", "search", "shell", "browse", "mcp",
    # pseudo-tiers: not tool categories but rendered as tier-accented blocks
    "thinking",  # ReasoningPanel / extended-thinking blocks
    "tooling",   # meta/sub-agent call blocks
})
```

`hermes-skin` skill SKILL.md updates accordingly.

### Tests (5)

- `test_skin_colors_loads_all_tier_accents`
- `test_unknown_tier_falls_back_to_accent`
- `test_tier_accents_dict_immutable_after_load` (frozen via `MappingProxyType`)
- `test_tier_keys_documented_in_grammar`
- `test_skin_payload_includes_all_tier_accents`

---

## SC-3 — Hardcoded `dim` in body renderers

### Problem

- `body_renderers/json.py`: parse-fail hint rendered `"dim"` (literal, no
  SkinColors lookup). Locate via `grep -n '"dim"' body_renderers/json.py`.
- `body_renderers/log.py`: log levels mapped to `colors.info / .warning /
  .error` (correct), but a fallback path uses `"dim"` literal. Locate via
  `grep -n '"dim"' body_renderers/log.py`.
- `body_renderers/shell.py`: cwd-rule uses `muted` via `build_rule` (correct),
  but inline error message uses `"dim red"`. Locate via `grep -n '"dim red"'
  body_renderers/shell.py`.

### Fix

Sweep all `body_renderers/*.py` for `style="dim ..."`, `style="bold red"`,
etc. Replace with `style=f"{colors.text_muted}"`, `style=f"bold
{colors.error}"`. Verify each renderer's `build_widget` (or equivalent entry
point) includes a `colors: SkinColors` parameter; add it if missing.

Add a `text_muted_dim: str` field to `SkinColors` for the `dim text-muted`
pattern that appears in chevrons and meta-separators.

### Tests (4)

- `test_json_parse_fail_uses_text_muted`
- `test_log_fallback_uses_text_muted`
- `test_shell_inline_error_uses_error_skin_var`
- `test_text_muted_dim_field_in_skin_colors`

(The static "no literal dim in body_renderers" enforcement is covered by SC-5's
AST meta-test; no additional AST test needed here.)

---

## SC-4 — `accent-interactive` overloaded as gutter color

### Problem

`_header.py`, method `_focused_gutter_color` (locate via `grep "_focused_gutter_color"`), resolves from
`accent-interactive` → `primary` → `#FFD700` fallback.

DESIGN.md uses `accent-interactive` for **pane borders** (see DESIGN.md skin spec, `accent-interactive` entry).
Reusing it for the focused-tool-block gutter is a contract violation; the two
should be independently themable.

### Fix

Add to DESIGN.md spec:

```yaml
tool-header-gutter-color:
  type: color
  default: $accent-interactive  # backward-compatible default
  description: Border-left gutter color for focused ToolPanel.
```

Add to `SkinColors`:

```python
tool_header_gutter: str  # resolves $tool-header-gutter-color
```

`_header.py`, `_focused_gutter_color` reads from `colors.tool_header_gutter`
(locate via `grep "_focused_gutter_color"`). The existing `#FFD700` hardcoded
fallback is removed; the DESIGN.md default (`$accent-interactive`) is the
sole fallback. No visual regression for skins that don't override.

### Tests (4)

- `test_tool_header_gutter_field_present`
- `test_default_cascades_from_accent_interactive`
- `test_skin_can_override_gutter_independently`
- `test_focused_tool_block_uses_gutter_var`

---

## SC-5 — Meta-test forbids hardcoded color tones

### Problem

The above are isolated grep finds. Without an enforcement test, future code
will reintroduce hardcoded tones.

### Fix

Add `tests/tui/test_skin_contract_audit.py::TestSC5MetaTest::test_no_color_literals_in_render_paths`:

AST-walk the following modules and assert no `Constant` string with value
matching regex `r"\b(red|green|yellow|blue|magenta|cyan|orange)\b"` inside
`Style(...)`, `Text(..., style=...)`, or markup-tag positions:

- `hermes_cli/tui/tool_blocks/*.py`
- `hermes_cli/tui/body_renderers/*.py`
- `hermes_cli/tui/tool_panel/*.py`

Allowlist (Python's AST has no `Comment` node — comments are stripped before
parsing, so filtering is done by source line):

- `ast.Constant` nodes that are children of `ast.Expr` (module-level or
  function-body docstrings / standalone string expressions).
- String literals whose source line contains `# noqa-skin:` as a suffix
  comment (match by line number from `node.lineno`).
- String literals passed as the first argument to `open()`, `Path()`, or
  `os.path.*` calls (detect by parent `ast.Call` with appropriate `func`).

### Tests (4)

- `test_no_red_literal_in_render_paths`
- `test_no_green_literal_in_render_paths`
- `test_no_yellow_literal_in_render_paths`
- `test_noqa_skin_comment_allowlist_works`

---

## Implementation order

1. **SC-1** — add new fields to `SkinColors`, add skin vars to DESIGN.md.
2. **SC-2** — add `tier_accents` field, migrate `_header.py` icon-on-completion site (locate via `grep "tool-tier.*accent"`).
3. **SC-3** — sweep body renderers.
4. **SC-4** — add `tool-header-gutter-color`, migrate.
5. **SC-5** — meta-test (LAST — easier to add after fields exist).

---

## DESIGN.md changes required

```yaml
# Add to skin spec
# Note: DESIGN.md loader does not support derive(); use explicit hex defaults
# matching the Hermes Dark baseline. Override in high-contrast / light skins.
error-dim:   { type: color, default: "#8B2020" }   # desaturated dim-red
success-dim: { type: color, default: "#1E5C1E" }   # desaturated dim-green
warning-dim: { type: color, default: "#5C4A00" }   # desaturated dim-yellow
text-muted-dim: { type: color, default: "#3A3A3A" } # double-dim muted

tool-header-gutter-color: { type: color, default: $accent-interactive }

# One concrete entry per TIER_KEY (not a template):
tool-tier-read-accent:    { type: color, default: $accent }
tool-tier-write-accent:   { type: color, default: $accent }
tool-tier-exec-accent:    { type: color, default: $accent }
tool-tier-search-accent:  { type: color, default: $accent }
tool-tier-shell-accent:   { type: color, default: $accent }
tool-tier-browse-accent:  { type: color, default: $accent }
tool-tier-mcp-accent:     { type: color, default: $accent }
tool-tier-thinking-accent: { type: color, default: $accent }   # pseudo-tier: reasoning blocks
tool-tier-tooling-accent:  { type: color, default: $accent }   # pseudo-tier: meta/sub-agent calls
```

Hot-reload watcher already covers DESIGN.md per project_design_md_skin_rework
spec — no plumbing changes.

---

## Test file layout

```python
# tests/tui/test_skin_contract_audit.py

class TestSC1HeaderColors: ...      # 6 tests
class TestSC2TierAccents: ...       # 5 tests
class TestSC3BodyRenderers: ...     # 4 tests
class TestSC4Gutter: ...            # 4 tests
class TestSC5MetaTest: ...          # 4 tests
# Total: 23 tests
```
