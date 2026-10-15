# Banner — Layout & Composition Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** Startup screen audit HIGH-1, HIGH-2, LOW-9, LOW-10
**Test file:** `tests/tui/test_banner_layout.py`
**Estimated tests:** 16

---

## Summary

The startup banner allocates ~25% of viewport to the `HERMES-AGENT` logo and leaves the caduceus sigil floating with ~400px of dead space beside the tools/skills column. The summary stat (`30 tools · 126 skills`) is buried at the bottom of the right column instead of sitting near the version line where it belongs. Reflow the banner so the logo is bounded, the sigil is vertically aligned to the content it pairs with, and top-of-frame metadata is consolidated.

---

## BL-1 — Bound logo height to viewport rows

### Problem

`hermes_cli/banner.py:748-751`:

```python
if print_logo and term_width >= 95:
    markup_logo, _ = resolve_banner_logo_assets()
    console.print(Align.center(render_banner_logo_text(markup_logo)))
    console.print()
```

Logo block is fixed-height (~9 rows of large block characters) and consumes ~25% of viewport on a typical 40-row terminal. There is no upper-bound check on `term_rows`.

### Fix

Hoist `agent_name` and `title_color` resolution above the logo block (currently at lines 735-736), then gate the multi-row logo on **both** width and rows. Below the row threshold (`term_rows < 32`), fall back to a single-line wordmark.

```python
# banner.py — at the top of build_welcome_banner's terminal-output section,
# BEFORE the print_logo block (which is currently around lines 746-751):
agent_name = _skin_branding("agent_name", "Hermes Agent")
title_color = _skin_color("banner_title", "#FFD700")
border_color = _skin_color("banner_border", "#CD7F32")

console.print()
term_size = shutil.get_terminal_size()
term_width = term_size.columns
term_rows = term_size.lines
if print_logo and term_width >= 95:
    if term_rows >= 32:
        markup_logo, _ = resolve_banner_logo_assets()
        console.print(Align.center(render_banner_logo_text(markup_logo)))
    else:
        wordmark = f"[bold {title_color}]{agent_name.upper()}[/]"
        console.print(Align.center(Text.from_markup(wordmark)))
    console.print()
```

Then DELETE the existing resolutions of `agent_name`, `title_color`, `border_color` at lines 735-737, since they're now resolved earlier and reused for the panel construction.

### Behavior table

| `print_logo` | `term_width` | `term_rows` | Output |
|--------------|--------------|-------------|--------|
| any          | any          | any         | (when `print_logo=False`) entire logo block skipped, no row check fires |
| True         | < 95         | any         | no logo (existing behavior) |
| True         | >= 95        | < 32        | single-line wordmark, centered |
| True         | >= 95        | >= 32       | full multi-row block art (existing behavior) |

### Tests (5)

- `test_logo_skipped_when_narrow` — `term_width=80, term_rows=40` → no logo glyphs, no wordmark
- `test_wordmark_when_short_terminal` — `term_width=120, term_rows=24` → centered single-line `HERMES-AGENT` (uppercase agent_name), no block-art rows
- `test_full_logo_when_tall_terminal` — `term_width=120, term_rows=40` → block-art rendered (asserts on multiple rows containing logo characters)
- `test_wordmark_uses_title_color` — capture banner output via `Console(record=True)` then `console.export_text(styles=True)`; assert the captured text contains the resolved hex value of `title_color` (e.g. `#FFD700`) — NOT raw ANSI escapes (Rich's `record` exports markup-styled text, not terminal escapes)
- `test_print_logo_false_skips_row_check` — `print_logo=False, term_rows=24` → neither logo nor wordmark printed (the `print_logo` gate wraps the whole block)

---

## BL-2 — Vertically center sigil against right column

### Problem

`banner.py:580-603` builds `left_renderables` as a fixed sequence: `[blank, hero, blank, model line, cwd line, session line]`. The right column (`right_lines`) is always taller (Tools + Skills + summary). The sigil sits at the top of its column with the model/cwd/session lines stacked directly below; the bottom half of the left column is empty whitespace beside Skills.

### Fix

Reorder so the meta lines (model, cwd, session) pin to the bottom and a stretch of blank rows pads between the hero and the meta block. Compute padding after `right_lines` is finalized, since left depends on right height.

**Placement:** the padding computation must run AFTER all `right_lines` appends complete (Tools, MCP, Skills, Profile, update warning) and immediately BEFORE `right_content = "\n".join(right_lines)` at line 732. Putting it earlier would compute `right_row_count` against a partial list and under-pad.

```python
# Build left WITHOUT meta lines first
left_top: list = []
if hero_renderable is not None:
    left_top.extend([Text(""), hero_renderable, Text("")])
elif hero_text:
    left_top.extend([Text(""), render_banner_hero_text(hero_text), Text("")])
elif print_hero:
    try:
        from hermes_cli.skin_engine import get_active_skin
        _bskin = get_active_skin()
        _hero = _bskin.banner_hero if hasattr(_bskin, 'banner_hero') and _bskin.banner_hero else HERMES_CADUCEUS
    except Exception:
        logger.debug("hero resolution failed", exc_info=True)
        _hero = HERMES_CADUCEUS
    left_top.extend([Text(""), render_banner_hero_text(_hero), Text("")])

left_meta: list = []
left_meta.append(Text.from_markup(f"[{accent}]{model_short}[/]{ctx_str} ..."))
left_meta.append(Text.from_markup(f"[dim {dim}]{cwd}[/]"))
if session_id:
    left_meta.append(Text.from_markup(f"[dim {session_color}]Session: {session_id}[/]"))

# Now (after right_lines is fully built):
right_row_count = len(right_lines)  # each entry renders as one row, no embedded \n
left_row_count = _count_visual_rows(left_top) + len(left_meta)
pad = max(0, right_row_count - left_row_count)
left_renderables = left_top + [Text("")] * pad + left_meta
left_content = Group(*left_renderables)
```

Add helper module-level:

```python
def _count_visual_rows(renderables: list) -> int:
    """Count visual rows: Text counts \n+1; other renderables (Group, custom) count 1."""
    n = 0
    for r in renderables:
        if isinstance(r, Text):
            n += r.plain.count("\n") + 1
        else:
            n += 1  # conservative; renderable-with-multiple-rows handled by Rich at render time
    return n
```

### Behavior table

| right rows | left rows (top + meta) | pad blanks | left_renderables order |
|------------|------------------------|------------|------------------------|
| 25         | 12                     | 13         | top, 13× blank, meta   |
| 10         | 12                     | 0          | top, meta              |
| equal      | equal                  | 0          | top, meta              |

### Tests (4)

- `test_left_column_padded_to_right_height` — when right has 25 rows and left has 12, padding adds 13 blanks
- `test_no_padding_when_left_already_taller` — short right column doesn't trim left, pad=0
- `test_meta_lines_pinned_to_bottom` — last 1-3 entries of `left_renderables` are the meta lines
- `test_hero_remains_at_top` — first non-blank renderable is the hero

---

## BL-3 — Promote summary stat to top metadata line

### Problem

`banner.py:699-714` puts `30 tools · 126 skills · /help for commands` as the last entry of `right_lines`. The user reads top-down; by the time they reach the summary they've already scanned everything it summarizes.

### Fix

Hoist all dependencies (`mcp_status`, `mcp_connected`, `total_skills`) above the right-column build, then build summary as the **first** line of `right_lines`. Remove the duplicate summary append at the bottom.

Restructure order:

```python
# 1. Compute MCP status (move from current line ~665-669 to here)
try:
    from tools.mcp_tool import get_mcp_status
    mcp_status = get_mcp_status()
except Exception:
    logger.debug("get_mcp_status failed", exc_info=True)  # required by project exception rule (CLAUDE.md)
    mcp_status = []
mcp_connected = sum(1 for s in mcp_status if s["connected"]) if mcp_status else 0

# 2. Compute skills (move from current line ~688 to here)
skills_by_category = get_available_skills()
total_skills = sum(len(s) for s in skills_by_category.values())

# 3. Build summary FIRST in right_lines
summary_parts = [f"{len(tools)} tools", f"{total_skills} skills"]
if mcp_connected:
    summary_parts.append(f"{mcp_connected} MCP servers")
summary_parts.append("/help for commands")
right_lines = [
    f"[dim {dim}]{' · '.join(summary_parts)}[/]",
    "",
    f"[bold {accent}]Available Tools[/]",
]

# 4. Continue with existing Tools loop, then MCP block (now uses pre-computed mcp_status),
#    then Skills block (uses pre-computed skills_by_category), then update warning.
# 5. DELETE the late summary append (current lines 699-714 the right_lines.append(...))
```

**Note on `len(tools)` semantics:** `len(tools)` counts items in the `tools` parameter (callable-tool definitions passed in by the caller). It does NOT count tools surfaced only via `unavailable_toolsets` (lazy/disabled). This matches the existing summary semantics at line 701 — preserved unchanged.

**Profile-name block preservation.** The existing source at lines 706-712 appends a `Profile: <name>` line when an active non-default profile is set:

```python
try:
    from hermes_cli.profiles import get_active_profile_name
    _profile_name = get_active_profile_name()
    if _profile_name and _profile_name != "default":
        right_lines.append(f"[bold {accent}]Profile:[/] [{text}]{_profile_name}[/]")
except Exception:
    logger.debug("get_active_profile_name failed", exc_info=True)  # required by project exception rule
```

This block must remain in place. After BL-3's restructuring the order should be: summary → blank → Tools → (MCP) → Skills → Profile (if set) → update warning. The Profile append happens AFTER the Skills block and BEFORE the update-warning block — matching the existing order. The bare `except Exception: pass` in the source must be replaced with `logger.debug(..., exc_info=True)` per project exception rules (CLAUDE.md).

### Tests (3)

- `test_summary_appears_before_tools_header` — using substring search (not index): the index of the substring `f"{len(tools)} tools"` in the joined `right_lines` is less than the index of `Available Tools`
- `test_summary_not_duplicated` — substring `f"{len(tools)} tools"` appears exactly once in joined `right_lines`
- `test_mcp_count_in_summary_when_present` — with mocked `mcp_status` returning 2 connected, joined `right_lines` contains `2 MCP servers` exactly once and within the first 3 entries
- `test_profile_name_present_when_non_default` — patch `hermes_cli.profiles.get_active_profile_name` to return `"work"`; assert `right_lines` contains a `Profile:` entry with `work`. With profile name `"default"` or empty, no `Profile:` entry appears.
- `test_profile_block_logs_on_failure` — patch `get_active_profile_name` to raise `RuntimeError`; capture logger output; assert `logger.debug` was called with `exc_info=True` (regression guard against the prior bare `except: pass` swallow). `right_lines` still renders without crashing.

---

## BL-4 — Sigil density consistency via gradient

### Problem

`HERMES_CADUCEUS` ASCII art has dense top half (~70% fill) and sparse bottom half (~25% fill). Visually it reads as half-finished. Express decay as opacity gradient.

**Scope note:** the bundled `HERMES_CADUCEUS` constant is plain ASCII (no Rich markup), so it falls into the gradient path below. Skin-provided heroes (e.g. `banner_hero` in `skin_engine.py:741`) use embedded `[#color]` markup — those have `Text.spans` set after `Text.from_markup`, hit the early-return, and remain unchanged. The gradient applies to plain-ASCII heroes only (the default sigil and any plain-text skin override).

### Fix

`render_banner_hero_text(markup_hero: str) -> Text` (banner.py:160-170) currently early-returns when the parsed `Text` has any spans/style:

```python
def render_banner_hero_text(markup_hero: str) -> Text:
    try:
        hero_text = Text.from_markup(markup_hero)
    except Exception:
        hero_text = Text(markup_hero)
    if hero_text.style or hero_text.spans:
        return hero_text  # skin-provided markup wins; gradient does not apply
    hero_color = _skin_color("banner_text", "#FFF8DC")
    return Text(hero_text.plain, style=hero_color)
```

Replace the **plain-text fallback path only** (after the `if hero_text.style or hero_text.spans` early return) with a per-third gradient. Skin-provided markup heroes are unchanged.

```python
def render_banner_hero_text(markup_hero: str) -> Text:
    try:
        hero_text = Text.from_markup(markup_hero)
    except Exception:
        hero_text = Text(markup_hero)
    if hero_text.style or hero_text.spans:
        return hero_text
    # Plain-text path: apply top→bottom three-tone gradient
    accent = _skin_color("banner_accent", "#FFBF00")
    text = _skin_color("banner_text", "#FFF8DC")
    dim = _skin_color("banner_dim", "#B8860B")
    lines = hero_text.plain.splitlines() or [""]
    n = len(lines)
    # Even thirds; short input (n < 3) all gets accent
    out = Text()
    for i, line in enumerate(lines):
        if n < 3:
            color = accent
        elif i < n // 3:
            color = accent
        elif i < 2 * (n // 3):
            color = text
        else:
            color = dim
        out.append(line + ("\n" if i < n - 1 else ""), style=color)
    return out
```

### Behavior table

| Input | Output spans |
|-------|--------------|
| Markup with spans (skin override) | Unchanged — early return |
| Plain text, < 3 lines             | All lines styled `banner_accent` |
| Plain text, 3+ lines              | First third `banner_accent`, middle third `banner_text`, last third `banner_dim` |

### Tests (2)

- `test_hero_gradient_three_tones_for_plain_text` — pass plain ASCII with 9 lines; rendered Text has three style runs covering 3 lines each, colors equal accent / text / dim resolutions
- `test_hero_gradient_skips_markup_input` — pass markup `"[red]X[/]"`; output preserves the `red` span, no gradient applied

---

## Implementation order

1. **BL-3** first — pure data reordering, smallest blast radius
2. **BL-1** — uses `agent_name` / `title_color` hoisted variables (independent of BL-3 but easier after BL-3 lands)
3. **BL-2** — reads `len(right_lines)` after BL-3 finalizes structure
4. **BL-4** — cosmetic; verify it still looks right after BL-2 padding lands

---

## Test file layout

```python
# tests/tui/test_banner_layout.py

class TestBL1LogoBound:        ...   # 5 tests
class TestBL2SigilAlignment:   ...   # 4 tests
class TestBL3SummaryPromotion: ...   # 5 tests (3 summary + 2 profile-name)
class TestBL4SigilGradient:    ...   # 2 tests
# Total: 16 tests
```

All tests use `Console(record=True, width=120)`, capture banner output, assert against rendered text or extract `right_lines` via test-only entry point. Mock `get_terminal_size` via `monkeypatch` for BL-1.
