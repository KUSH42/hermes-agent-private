# Tool Pipeline — Spec A: Header Tail Consolidation & Grammar

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** tool-pipeline-audit.md — issues A-1 through A-8
**Test file:** `tests/tui/test_header_tail_spec_a.py`
**Estimated tests:** 27

---

## Summary

The tool-call header renders a 10-segment tail in a fixed drop order that loses the exit code before the chevron on narrow terminals, uses double `$` for shell tools, applies no separator between segments (defeating the `·` grammar defined in `_grammar.py`), styles the primary-hero string green (duplicating the success icon), always paints the completed icon the same success-green regardless of category, and hard-codes nine category accents where only four functional tiers exist at the display layer. This spec fixes all eight issues in `_header.py` and `tool_category.py`, with two quick-win icon hygiene fixes.

---

## A-1 [HIGH] — `_DROP_ORDER` must keep `exit` last

### Problem

`_header.py:34`:
```python
_DROP_ORDER: list[str] = [
    "linecount", "duration", "chip", "hero", "diff",
    "stderrwarn", "remediation", "exit", "chevron", "flash"
]
```

On narrow terminals `exit` drops before `chevron`, so an error header shows `▸` with no exit code. `linecount` drops first — the most-wanted "what size?" signal. In the current order `flash` is last to drop, which wastes width budget on an ephemeral (~0.5 s) segment.

### Fix

Reorder so the least-informative segments drop first, keeping `exit` last:

```python
_DROP_ORDER: list[str] = [
    "flash", "remediation", "stderrwarn", "chip",
    "linecount", "duration", "diff", "hero",
    "chevron", "exit",
]
```

Rationale per slot:
- `flash` — ephemeral (≤1.2 s); safe to lose  
- `remediation` — full text in footer; header hint is redundant  
- `stderrwarn` — indicated by icon color; footer has the block  
- `chip` — already removed from header in A2 pass; kept here for forward safety  
- `linecount` — nice-to-have; diff counts or hero cover this  
- `duration` — secondary; footer has it  
- `diff` — footer has +/- counts  
- `hero` — summary text; readable from footer on open  
- `chevron` — toggle affordance; less critical than identity  
- `exit` — **drops last**; at typical terminal widths (≥60 cols) budget never reaches it; this is sufficient — a hard pin would require excluding it from the loop entirely  

### Tests (5)

- `test_exit_survives_narrow` — budget=15; `exit` segment present in result, `linecount` absent
- `test_flash_drops_first` — budget=20 with flash+exit+chevron; flash absent, exit+chevron present
- `test_remediation_drops_before_stderrwarn` — budget causes one of the two to drop; remediation goes first
- `test_chevron_drops_before_exit` — sub-chevron budget; chevron absent, exit present
- `test_all_fit_normal_width` — budget=60; all segments present in original order

---

## A-2 [HIGH] — Kill double `$` in shell header

### Problem

`_header.py:241-244`: for SHELL category tools, the code appends both the nerd-font shell icon (``) **and** a styled `$` prompt glyph:

```python
if spec.primary_arg == "command" and spec.category == ToolCategory.SHELL:
    accent = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
    t.append(" $", style=f"bold {accent}")
    shell_prompt_w = 2
```

Left-to-right the user sees: `[gutter]  $ git status` — the icon is the shell glyph and `$` is a second prompt indicator. On ASCII mode (no nerd font) `$` is both the icon fallback **and** the prompt, so the user sees `$ $ git status`. `shell_prompt_w` is also added to `FIXED_PREFIX_W`, which skews the label budget.

### Fix

Delete the shell-prompt `$` append entirely. The icon already conveys "shell". Remove the now-dead `shell_prompt_w` variable and update `FIXED_PREFIX_W`:

```python
# Delete these lines (hermes_cli/tui/tool_blocks/_header.py:240-244):
# shell_prompt_w = 0
# if spec.primary_arg == "command" and spec.category == ToolCategory.SHELL:
#     accent = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
#     t.append(" $", style=f"bold {accent}")
#     shell_prompt_w = 2

# Update FIXED_PREFIX_W (~line 371) — remove + shell_prompt_w term:
FIXED_PREFIX_W = gutter_w + icon_cell_w + space_after_icon
```

### Behavior table

| Icon mode   | Before        | After      |
|-------------|---------------|------------|
| nerd-font   | ` $ git …`   | ` git …`  |
| emoji       | `🐚 $ git …`  | `🐚 git …` |
| ASCII       | `$ $ git …`   | `$ git …`  |

### Tests (3)

- `test_shell_no_double_dollar_nerd` — render SHELL header with nerd-font icon and label `"git status"` (no `$` in command); plain text must not contain `$`
- `test_shell_no_double_dollar_ascii` — ASCII fallback (HERMES_ICON_MODE=ascii), label `"git status"`; rendered text contains exactly one `$` (the icon character), not two
- `test_fixed_prefix_excludes_shell_prompt` — `FIXED_PREFIX_W` for SHELL == `FIXED_PREFIX_W` for FILE (icon+gutter+space); `shell_prompt_w` no longer a term

---

## A-3 [MEDIUM] — Apply `·` grammar separator between tail segments

### Problem

`_header.py:374-376`: the tail-build loop appends segments back-to-back:

```python
tail = Text()
for _, seg in tail_segments:
    tail.append_text(seg)
```

Every segment already carries `"  "` leading whitespace. The result is `  hero  42L  ▸  ok  1.2s` — plain double-space padding with no visual rhythm. `GLYPH_META_SEP = "·"` is defined in `_grammar.py:15` and used in body renderers, but never in the header tail.

### Fix

Import `GLYPH_META_SEP` (or `glyph()` for accessibility) and interleave between segments:

```python
from hermes_cli.tui.body_renderers._grammar import GLYPH_META_SEP, glyph as _glyph

_sep = Text(f" {_glyph(GLYPH_META_SEP)} ", style="dim #555555")
tail = Text()
for i, (_, seg) in enumerate(tail_segments):
    if i > 0:
        tail.append_text(_sep)
    # Strip the leading "  " each segment carries — separator replaces it
    stripped = Text(seg.plain.lstrip(), spans=_remap_spans(seg))
    tail.append_text(stripped)
```

`_remap_spans` shifts all span offsets leftward to account for stripped leading whitespace:

```python
def _remap_spans(seg: Text) -> list:
    strip_n = len(seg.plain) - len(seg.plain.lstrip())
    return [
        Span(max(0, s.start - strip_n), max(0, s.end - strip_n), s.style)
        for s in seg._spans
        if s.end > strip_n
    ]
```

(`Span` is `rich.text.Span`, already imported wherever `Text` is used.)

Since every segment currently starts with `"  "`, strip those two chars and replace with ` · `. Segments with single-space leads (`flash`, `stderrwarn`) need the same treatment — strip all leading whitespace.

### Tests (4)

- `test_separator_between_two_segments` — two segments in tail; rendered text contains `·`
- `test_no_separator_single_segment` — one segment; no `·` in rendered text
- `test_separator_accessibility_ascii` — `HERMES_ACCESSIBLE=1`; separator is `-` not `·`
- `test_separator_not_doubled` — three segments; exactly 2 `·` glyphs in rendered text

---

## A-4 [MEDIUM] — Hero text: muted, not `dim green`

### Problem

`_header.py:282`:
```python
tail_segments.append(("hero", Text(f"  {self._primary_hero}", style="dim green")))
```

For a successful `read_file` returning `"Read 120 lines"`, the green string duplicates the icon's success signal and competes visually with diff `+N` counts (also green). Success is already communicated by the icon; the hero is supplementary metadata.

Error hero is handled separately (bold red / kind-icon) and is unaffected.

### Fix

Change non-error hero style to plain dim:

```python
# line 282 — non-error branch:
tail_segments.append(("hero", Text(f"  {self._primary_hero}", style="dim")))
```

Error hero paths at lines ~269-280 are unchanged (bold red / `_ek_hex`).

### Tests (3)

- `test_hero_not_green_on_success` — `_tool_icon_error=False`; hero segment style does not contain `"green"`
- `test_hero_dim_on_success` — hero segment style is exactly `"dim"` (no color name, no `#` hex, no `bold`); assert `style == "dim"`
- `test_error_hero_still_red` — `_tool_icon_error=True`; hero style contains `"red"` or a `#`-prefixed hex color from `_ek_hex`

---

## A-5 [LOW → merged] — Always-visible exit code (drop `is_collapsed` guard)

### Problem

`_header.py:350-358`:
```python
is_collapsed = _safe_collapsed(self)
if is_collapsed and self._is_complete:
    code = getattr(self, "_exit_code", None)
    ...
```

On an expanded error panel the exit code is invisible in the header — the user must scroll to footer chips. For a panel with 200 lines, that can mean scrolling past the entire output.

### Fix

Remove the `is_collapsed` guard. Render exit code whenever `_is_complete`:

```python
if self._is_complete:
    code = getattr(self, "_exit_code", None)
    if code is not None:
        if code == 0:
            if not self._primary_hero:
                tail_segments.append(("exit", Text("  ok", style="dim green")))
        else:
            tail_segments.append(("exit", Text(f"  exit {code}", style="bold red")))
```

The `remediation` segment (which follows) already guards on `self._tool_icon_error`, so error-only signals remain conditional. The `ok` chip is suppressed when `_primary_hero` is present (avoids redundancy with e.g. "Read 120 lines · ok").

### Tests (3)

- `test_exit_ok_visible_expanded` — `is_collapsed=False`, `_exit_code=0`, no hero; `"ok"` in tail
- `test_exit_N_visible_expanded` — `is_collapsed=False`, `_exit_code=2`; `"exit 2"` in tail
- `test_exit_ok_suppressed_when_hero` — `_exit_code=0`, `_primary_hero="Read 120 lines"` (non-empty); no `"ok"` segment in tail

---

## A-6 [MEDIUM] — 4 display tiers for category visual identity

### Problem

`tool_category.py:50-60` declares 9 `tool-{cat}-accent` CSS vars. At the user-facing level, functional distinctions are only ~4:

| Tier    | Categories                       | Meaning                     |
|---------|----------------------------------|-----------------------------|
| `file`  | FILE                             | read/write artefacts        |
| `exec`  | SHELL, CODE                      | run something, wait for it  |
| `query` | SEARCH, WEB, MCP                 | external lookup, results    |
| `agent` | AGENT, VISION, UNKNOWN           | reasoning/image/fallback    |

Nine independent accent colors produce noise, not signal. The taxonomy is preserved internally for routing; only the display layer collapses to 4 tiers.

### Fix

**`tool_category.py`** — add a `_DISPLAY_TIER` mapping and `display_tier_for()`:

```python
# After _CATEGORY_DEFAULTS:
_DISPLAY_TIER: dict[ToolCategory, str] = {
    ToolCategory.FILE:    "file",   # read/write artefacts
    ToolCategory.SHELL:   "exec",   # run something, wait for it
    ToolCategory.CODE:    "exec",
    ToolCategory.SEARCH:  "query",  # external lookup, returns results
    ToolCategory.WEB:     "query",
    ToolCategory.MCP:     "query",
    ToolCategory.AGENT:   "agent",  # reasoning / image / fallback
    ToolCategory.VISION:  "agent",
    ToolCategory.UNKNOWN: "agent",
}

def display_tier_for(cat: ToolCategory) -> str:
    """Return the 4-tier display-layer identifier for a category."""
    return _DISPLAY_TIER[cat]
```

Add `display_tier_for` to `__all__`.

**`hermes.tcss`** — add 4 tier accent vars alongside the existing 9 (the 9 stay for skin compatibility). Naming convention is `tool-tier-{tier}-accent` where `{tier}` is the string returned by `display_tier_for()`. These are defaults; skin files can override them via `build_skin_vars()`:

```css
/* 4 display tiers — used for post-completion icon tinting (A-7) */
/* Skins may override via build_skin_vars() using the same var names */
$tool-tier-file-accent:  #4DB6AC;
$tool-tier-exec-accent:  #81C784;
$tool-tier-query-accent: #64B5F6;
$tool-tier-agent-accent: #CE93D8;
```

### Tests (3)

- `test_file_tier` — `display_tier_for(ToolCategory.FILE) == "file"`
- `test_exec_tier` — SHELL and CODE both map to `"exec"`
- `test_query_tier` — SEARCH, WEB, MCP all map to `"query"`

---

## A-7 [MEDIUM] — Post-completion icon tinted with tier accent

### Problem

`_header.py:232-236`:
```python
elif self._is_complete or self._duration:
    ok_color = getattr(self, "_diff_add_color", _DIFF_ADD_FALLBACK)
    icon_style = f"bold {ok_color}"
```

Every completed tool icon is the same `diff_add_color` (success green). A completed FILE, SHELL, and AGENT panel are visually identical at the icon level. Category is invisible once streaming stops.

### Fix

Resolve the tier accent on completion; fall back to `ok_color` if CSS vars unavailable.

Add module-level import in `_header.py` (avoid circular import — `tool_category` imports from `_header` indirectly via `tool_blocks/__init__`, so defer to local scope):

```python
elif self._is_complete or self._duration:
    ok_color = getattr(self, "_diff_add_color", _DIFF_ADD_FALLBACK)
    _cat_accent = ok_color  # default
    try:
        # Local import: tool_category → tool_blocks/__init__ → _header circular chain
        from hermes_cli.tui.tool_category import spec_for, display_tier_for
        _s = spec_for(self._tool_name or "")
        _tier = display_tier_for(_s.category)
        _cv = self.app.get_css_variables()
        _cat_accent = _cv.get(f"tool-tier-{_tier}-accent") or ok_color
    except Exception:  # CSS vars or app context unavailable pre-mount; ok_color fallback is correct
        pass
    icon_style = f"bold {_cat_accent}"
```

Error path (`_tool_icon_error`) is unaffected — stays red.
Streaming path (`_spinner_char is not None`) is unaffected — stays lerp-animated.

### Tests (4)

- `test_file_icon_uses_tier_accent` — mock `app.get_css_variables()` to return `{"tool-tier-file-accent": "#4DB6AC"}`; `_tool_name="read_file"`, `_is_complete=True`; assert icon style contains `"#4DB6AC"`
- `test_exec_icon_uses_tier_accent` — mock `app.get_css_variables()` to return `{"tool-tier-exec-accent": "#81C784"}`; `_tool_name="bash"`, `_is_complete=True`; assert icon style contains `"#81C784"`
- `test_error_icon_still_red` — `_tool_icon_error=True`, `_is_complete=True`; icon style contains `_diff_del_color` value (error icon uses `_diff_del_color`; `_ek_hex` is used only for hero text — unrelated path)
- `test_streaming_icon_lerp_unaffected` — `_spinner_char="⠸"`; icon style contains lerp result, not tier accent

---

## A-8 [LOW] — Fix emoji icon bias and ASCII fallback collisions

### Problem (emoji)

`tool_category.py:300-309`, `_EMOJI_ICONS`:
- CODE: `🐍` — Python-biased; `execute_code` supports any language
- VISION: `👁` — renders as tofu box in Consolas/Cascadia; `🖼` (U+1F5BC) is a safe alternative with wider Noto/Segoe coverage but should be spot-checked in the target terminal before shipping
- MCP: `🔌` — "plug" metaphor obscure

### Fix (emoji)

```python
_EMOJI_ICONS: dict[ToolCategory, str] = {
    ToolCategory.FILE:    "📄",
    ToolCategory.SHELL:   "🐚",
    ToolCategory.CODE:    "💻",   # was 🐍
    ToolCategory.SEARCH:  "🔍",
    ToolCategory.WEB:     "🌐",
    ToolCategory.AGENT:   "🤖",
    ToolCategory.VISION:  "🖼",   # was 👁
    ToolCategory.MCP:     "🧩",   # was 🔌
    ToolCategory.UNKNOWN: "❓",
}
```

### Problem (ASCII fallback)

`tool_category.py:54,59`: SEARCH and UNKNOWN both have ASCII fallback `"?"`:
```python
ToolCategory.SEARCH:  CategoryDefaults(..., ascii_fallback="?", ...),
ToolCategory.UNKNOWN: CategoryDefaults(..., ascii_fallback="?", ...),
```

In a panel list two different categories are visually identical in ASCII mode.

### Fix (ASCII)

```python
ToolCategory.SEARCH:  CategoryDefaults(..., ascii_fallback=">", ...),   # was ?
ToolCategory.UNKNOWN: CategoryDefaults(..., ascii_fallback=".", ...),   # was ?; "·" (U+00B7) is non-ASCII
```

### Tests (2)

- `test_code_emoji_is_laptop` — `_EMOJI_ICONS[ToolCategory.CODE] == "💻"`
- `test_ascii_fallback_no_collision` — assert: (a) all fallback chars are unique (`len(set(...)) == len(_CATEGORY_DEFAULTS)`), (b) every fallback is a single character (`len(fb) == 1`), (c) every fallback is true ASCII (`ord(fb) < 128`); enumerate `_CATEGORY_DEFAULTS.values()` explicitly to catch any future category omission

---

## Implementation order

1. **A-2** — kill double `$` first; simplifies `FIXED_PREFIX_W` for all subsequent tests
2. **A-1** — reprioritize `_DROP_ORDER`; no dependencies
3. **A-5** — remove `is_collapsed` guard on exit chip; no dependencies
4. **A-4** — hero styling; no dependencies
5. **A-6** — add `_DISPLAY_TIER` + `display_tier_for()` + TCSS tier vars; A-7 depends on this
6. **A-7** — post-completion icon tinting; depends on A-6
7. **A-3** — grammar `·` separator; depends on nothing, but changes all tail rendering — do last to avoid test conflicts with A-1/A-5/A-4
8. **A-8** — emoji + ASCII; trivially independent, do with A-3

---

## Test file layout

```python
# tests/tui/test_header_tail_spec_a.py

class TestDropOrder:           # 5 tests  — A-1
class TestDoubleShellDollar:   # 3 tests  — A-2
class TestGrammarSeparator:    # 4 tests  — A-3
class TestHeroStyling:         # 3 tests  — A-4
class TestAlwaysVisibleExit:   # 3 tests  — A-5
class TestDisplayTierMapping:  # 3 tests  — A-6
class TestCompletionIconTint:  # 4 tests  — A-7
class TestIconHygiene:         # 2 tests  — A-8
# Total: 27 tests
```

All tests are unit-level: instantiate `ToolHeader` or call `_trim_tail_segments` / `display_tier_for()` directly. No full Textual app mount required. Use `types.SimpleNamespace` to mock `spec` and `app.get_css_variables()` where needed.
