# Banner — Hierarchy & Tone Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** Startup screen audit HIGH-3, MED-4, MED-6
**Test file:** `tests/tui/test_banner_hierarchy.py`
**Estimated tests:** 13

---

## Summary

Tools and Skills sections render with identical color, weight, and indentation, so the eye cannot separate them at a glance. The `⚠ N commits behind` warning uses `bold yellow`, the same family as the brand `#FFBF00` accent that dominates the rest of the banner — so the warning loses signal. The dismiss-key hint `(press u to dismiss)` is inline dim text rather than the badge style used by the bottom bar's `^C interrupt` / `Esc dismiss`. Three fixes, all in `hermes_cli/banner.py` and `hermes_cli/skin_engine.py`.

---

## BH-1 — Visual separator between sections

### Problem

`banner.py` inserts a single blank line between MCP/Tools and Skills (currently around line 1046):

```python
right_lines.append("")
right_lines.append(f"[bold {accent}]Available Skills[/]")
```

Both `Available Tools` and `Available Skills` headers use `[bold {accent}]` — same color, same weight. The two sections look like one continuous list to the eye. MCP section (when present) has the same problem.

### Fix

Insert a horizontal rule above the Skills header AND above the MCP Servers header (when MCP is present). The rule uses `dim` color so it reads as structure, not content. Width adapts to column.

Add module-level helper near `_format_skill_list`:

```python
def _section_break(dim_color: str, width: int = 30) -> list[str]:
    """Two-element block: blank row + horizontal rule. Use between right-column sections."""
    return ["", f"[dim {dim_color}]{'─' * max(8, width)}[/]"]
```

Apply at every section transition above the headers. **Critical:** the MCP `_section_break` call must be INSIDE the `if mcp_status:` guard, not before it — otherwise the rule fires when MCP is empty and no header follows, leaving an orphan rule.

```python
# Before MCP header — INSIDE the if mcp_status: guard (replace the existing
# single blank append at line 672, which is also inside the guard):
if mcp_status:
    right_lines.extend(_section_break(dim))   # rule + blank, only when MCP will render content
    right_lines.append(f"[bold {accent}]MCP Servers[/]")
    # ... rest of MCP block (loops over mcp_status entries)

# Before Skills header — unconditional (Skills always emits header + content
# OR header + "No skills installed", never empty). Replace the single blank
# at line 686-687.
right_lines.extend(_section_break(dim))
right_lines.append(f"[bold {accent}]Available Skills[/]")
```

Tools section is the **first** section (after the summary line from BL-3 spec), so it does NOT get a leading break. The `_section_break` helper does NOT check whether the following section will emit content — the call site is responsible for placing it correctly:

- **Skills** always emits header + content (real categories OR `No skills installed` placeholder), so the call is unconditional.
- **MCP** has no placeholder — when `mcp_status` is empty, the entire block is skipped. The `_section_break` call MUST live inside the `if mcp_status:` guard so it shares the same condition as the header it precedes. Orphan rule risk if placed outside the guard.

The width-30 rule is acceptable on narrow terminals (full bleed) and reads as a "tab divider" on wide terminals (deliberately short). No dynamic width.

### Tests (5)

- `test_rule_between_tools_and_skills` — `right_lines` contains a `─` line between the last Tools entry and `Available Skills` header
- `test_rule_between_tools_and_mcp_when_mcp_present` — with mocked MCP, rule precedes `MCP Servers` header
- `test_no_orphan_rule_at_tail` — when `get_available_skills()` returns `{}` AND no MCP, the final element of `right_lines` is the `No skills installed` placeholder line (or the update-warning row if present), NOT the `─` rule. This confirms the unconditional Skills rule+header pair is safe with empty Skills.
- `test_no_orphan_rule_when_mcp_empty` — with `get_mcp_status()` returning `[]` (no MCP servers configured), `right_lines` does NOT contain a `─` rule between Tools and Skills (the MCP `_section_break` is inside the `if mcp_status:` guard and does not fire). The Skills rule is still present.
- `test_no_rule_when_tools_empty` — when `tools=[]` and no `unavailable_toolsets`, Tools header still appears with no rule directly below the header
- `test_rule_uses_dim_color` — rule line markup contains `dim` style and the resolved `dim` color

---

## BH-2 — Warning uses error tone, not brand accent family

### Problem

`banner.py` (currently around line 1074):

```python
right_lines.append(
    f"[bold yellow]⚠ {behind} {commits_word} behind[/]"
    f"[dim yellow] — run [bold]{recommended_update_command()}[/bold] to update"
    f" [dim](press u to dismiss)[/dim][/]"
)
```

`yellow` and the brand accent `#FFBF00` are perceptually adjacent. The warning blends with section headers and the version title.

### Fix

Resolve dedicated warning colors from skin via `_skin_color()` (fallback `#FF8C00` orange-red, distinguishable from brand `#FFBF00`):

```python
update_cmd = recommended_update_command()
warn_color = _skin_color("banner_warning", "#FF8C00")
warn_dim = _skin_color("banner_warning_dim", "#CD6500")
right_lines.append(
    f"[bold {warn_color}]⚠ {behind} {commits_word} behind[/]"
    f"[{warn_dim}] — run [bold]{update_cmd}[/bold] to update[/]"
)
```

Note: `recommended_update_command()` is called once and stored in `update_cmd` — used in both this line AND the dismiss-badge row added in BH-3. The `(press u to dismiss)` portion is removed here; BH-3 owns it.

**Skin token registration.** Banner colors are registered in `hermes_cli/skin_engine.py`. Add `banner_warning` and `banner_warning_dim` to:

1. The DESIGN.md schema doc block at the top of `skin_engine.py` (around lines 20-27, near `banner_text` — these are documentation, not runtime defaults). **Already done** — both keys plus `banner_key` are present in the schema doc block as of this spec.
2. **Every bundled skin's DESIGN.md file.** There are ELEVEN bundled skins, each defined in `hermes_cli/skins/<name>/DESIGN.md` (hermes, ares, mono, slate, poseidon, sisyphus, charizard, matrix, catppuccin, solarized-dark, tokyo-night). The loader at `skin_engine.py:1465` normalizes hyphenated DESIGN.md keys to underscores at runtime, so use **kebab-case** in the DESIGN.md `colors:` section: `banner-warning`, `banner-warning-dim`. Of the 11 skins, **7 already have these tokens** (hermes, ares, mono, slate, poseidon, sisyphus, charizard). Add to the **4 missing skins**: catppuccin, matrix, solarized-dark, tokyo-night.

No separate fallback dict needs editing. `_skin_color(key, fallback)` (in `banner.py:57-63`) calls `get_active_skin().get_color(key, fallback)` — the per-call `fallback` arg IS the fallback. So `_skin_color("banner_warning", "#FF8C00")` returns `#FF8C00` automatically when a skin omits the key. The skin-block additions in step 2 only matter for skins that want to override the default.

Default values per-skin:

| Skin                  | banner_warning | banner_warning_dim |
|-----------------------|----------------|---------------------|
| All 11 bundled skins  | `#FF8C00`      | `#CD6500`           |

Skin authors can tune these values in their DESIGN.md for better color harmony.

### Tests (3)

- `test_warning_uses_warning_color_not_yellow` — with default skin, warning markup contains `#FF8C00` and not literal `yellow`
- `test_warning_color_is_distinct_from_accent` — resolved `banner_warning` value != resolved `banner_accent` value
- `test_skin_override_respected` — patch `hermes_cli.banner._skin_color` so `_skin_color("banner_warning", ...)` returns `"#FF0000"`; warning markup contains `#FF0000`

---

## BH-3 — Dismiss-key hint as badge, not inline text

### Problem

`(press u to dismiss)` is inline dim text at the end of the warning. The bottom-bar action keys (`^C interrupt`, `Esc dismiss` at `status_bar.py` around lines 178-180) render as bracketed/highlighted key badges via the `badge(key, label, sep=True)` helper. Same affordance, two visual treatments.

### Fix

Add `banner_key` skin token (default `#FFD700`) registered the same way as BH-2 tokens — add `banner-key` (kebab-case) to the `colors:` section of each missing bundled-skin DESIGN.md in `hermes_cli/skins/`. As with BH-2, 7 skins already have it; add to the 4 missing ones (catppuccin, matrix, solarized-dark, tokyo-night). Per-call fallback in `_skin_color("banner_key", "#FFD700")` covers skins that don't override. The `banner_key` key is already present in the schema doc block in `skin_engine.py`.

After the warning line (above), append a second line containing two badges (dismiss-key + install-command-key) styled to match the bottom-bar pattern:

```python
key_color = _skin_color("banner_key", "#FFD700")
right_lines.append(
    f"  [bold {key_color}]u[/] [dim {dim}]dismiss[/]   "
    f"[dim {dim}]run[/] [{text}]{update_cmd}[/] [dim {dim}]to install[/]"
)
```

Two-space leading indent aligns under the warning glyph. Three-space gap between the dismiss-key badge and the install-command segment.

**Style rationale:** only `u` is a single-character key press — it gets the bold key-color treatment that matches the bottom-bar `badge(key: str, desc: str, sep: bool = False)` helper at `status_bar.py:171`. `update_cmd` (a multi-word shell command like `pip install --upgrade hermes`) is NOT a key press, so it renders in `text` color (medium emphasis, no bold) flanked by dim helper words. This avoids misrepresenting a shell command as a keypress badge.

`update_cmd` is the same variable resolved once in BH-2.

`text` color is `_skin_color("banner_text", "#FFF8DC")` — already resolved near the top of `build_welcome_banner` as the `text` variable.

### Behavior table

| State | Output rows |
|-------|-------------|
| `behind == 0` | no warning, no badge row |
| `behind > 0`, ack file matches (`_should_show_update_banner` returns False) | no warning, no badge row |
| `behind > 0`, not acked | 2 lines: warning, then badge row |

### Tests (4)

- `test_dismiss_badge_on_separate_line` — when warning fires, the `right_lines` entry containing `⚠` does NOT contain `dismiss`; the next entry contains `dismiss`
- `test_dismiss_badge_format` — badge row contains `u` styled with `key_color` and `dismiss` styled with `dim`
- `test_install_command_in_badge_row` — badge row contains the result of `recommended_update_command()` styled with `text` color (NOT `key_color`), preceded by `run` and followed by `to install`, both styled `dim`
- `test_no_badge_when_no_warning` — with `behind=0`, no `right_lines` entry contains the substring `dismiss`

---

## Implementation order

1. **BH-2** first — adds skin tokens (`banner_warning`, `banner_warning_dim`) which BH-3 depends on
2. **BH-3** — adds `banner_key` token in the same `skin_engine.py` edits; depends on BH-2's `update_cmd` variable
3. **BH-1** — independent; can land in any order

---

## Test file layout

```python
# tests/tui/test_banner_hierarchy.py

class TestBH1SectionBreak:    ...   # 6 tests
class TestBH2WarningTone:     ...   # 3 tests
class TestBH3DismissBadge:    ...   # 4 tests
# Total: 13 tests
```

All tests build the banner with mocked `get_update_result`, `get_mcp_status`, `get_available_skills`, and capture the in-memory `right_lines` list (via test-only seam or by parsing the `Group` output) to assert structure independently of width-dependent rendering. BH-2 `test_skin_override_respected` patches `hermes_cli.banner._skin_color` directly with `monkeypatch.setattr`.
