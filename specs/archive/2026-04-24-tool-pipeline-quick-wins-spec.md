# Tool Pipeline — Quick Wins Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** 12 quick wins from `/home/xush/.hermes/tool-pipeline-audit.md` § "Quick Wins"
**Test file:** `tests/tui/test_tool_pipeline_quick_wins.py`
**Estimated tests:** 48

---

## Summary

Batch-land the 12 <20-line fixes called out as "quick wins" in the tool-pipeline audit. These are cosmetic, glyph, drop-order, and single-line binding changes that require no architectural decision and no coordination with the seven larger spec groups (A–G). Every item here is independently revertable. Anything requiring a new widget, CSS rule, or cross-module protocol change is explicitly out of scope and deferred to its parent spec.

Out of scope: body settle transitions (Spec B), error-surface dedup (Spec C), BodyFooter/strip consolidation (Spec D), binding-count reduction beyond the one duplicate (Spec E), streaming progress unification (Spec F), age row relocation (Spec G).

---

## QW-01 — Kill double `$` in shell header

### Problem

`hermes_cli/tui/tool_blocks/_header.py:241-244`. SHELL tools render both the category icon (`$`) AND an additional bold accent `$` as a "shell prompt" glyph, giving a visually duplicated `$ $` prefix before the label.

```python
shell_prompt_w = 0
if spec.primary_arg == "command" and spec.category == ToolCategory.SHELL:
    accent = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
    t.append(" $", style=f"bold {accent}")
    shell_prompt_w = 2
```

### Fix

Delete the shell-prompt append block (the `if spec.primary_arg == "command"` block at lines 242–244). The category icon (`$`) already carries the SHELL affordance; the second `$` is pure redundancy.

`shell_prompt_w` is a **local variable** only; it is not an instance attribute. After the deletion `shell_prompt_w = 0` remains and the tail-width math downstream is unaffected.

If `ToolHeader.__init__` also sets a `self._shell_prompt` instance attribute (separate from `shell_prompt_w`), keep that attribute initialisation — only delete the render block inside the conditional, not the attribute declaration.

```python
shell_prompt_w = 0  # retained for tail-width math; glyph suppressed (QW-01)
# (deleted: shell-prompt $ append — category icon already carries "$")
```

### Tests (3)

- `test_shell_header_renders_single_dollar` — SHELL tool header text contains exactly one `$` cell in the prefix.
- `test_non_shell_header_unchanged` — FILE/CODE/SEARCH headers unchanged.
- `test_shell_prompt_w_is_zero` — `shell_prompt_w` evaluates to 0 even when category is SHELL.

---

## QW-02 — Always show exit-code chip

### Problem

`hermes_cli/tui/tool_blocks/_header.py:~351`. Exit chip (`ok` / `exit N`) only appends when `is_collapsed=True`. On an expanded error body the exit code is absent from the header, forcing users to scroll to the footer to confirm the failure code.

```python
is_collapsed = _safe_collapsed(self)
if is_collapsed and self._is_complete:
    code = getattr(self, "_exit_code", None)
    if code is not None:
        ...
```

### Fix

Drop the `is_collapsed` conjunct. Render the exit segment whenever the block is complete and has an exit code.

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

Remediation-hint block (directly below) keeps its `is_collapsed` guard — that's Spec C territory.

### Tests (4)

- `test_exit_chip_visible_when_expanded_success` — `ok` appears in tail when `collapsed=False` and exit=0.
- `test_exit_chip_visible_when_expanded_error` — `exit 2` appears when `collapsed=False` and exit=2.
- `test_exit_chip_hidden_while_streaming` — no chip before `_is_complete` flips.
- `test_exit_chip_suppressed_when_primary_hero_success` — `_primary_hero` (a bool attribute set when the block has a primary "hero" summary widget that already makes the `ok` state obvious) carve-out on exit=0 still wins. Set `header._primary_hero = True` before triggering the render assert.

---

## QW-03 — Show collapsed action strip whenever collapsed

### Problem

`hermes_cli/tui/tool_panel/_completion.py:_refresh_collapsed_strip` gates visibility on `has_focus AND collapsed`. A user who has not focused the panel sees no hint that hotkeys exist. Tab-navigation users see it; mouse users and scroll-through-readers do not.

```python
if not self.has_focus or not self.collapsed:
    strip.remove_class("--visible")
    return
```

### Fix

Drop the `has_focus` guard. Strip becomes visible whenever collapsed. Use CSS to dim when unfocused and brighten on focus (brightness handled by existing `ToolPanel.--focused` selector — only the visibility predicate changes in Python).

```python
if not self.collapsed:
    strip.remove_class("--visible")
    return
```

Add a TCSS rule so unfocused strips are dimmer. In Textual, the CSS type selector for a widget class is the Python class name **converted to kebab-case** (e.g. `CollapsedActionStrip` → `CollapsedActionStrip` in Textual ≥0.70, or the snake-case form `_collapsed-action-strip` in older versions). Before writing the rule, verify the exact selector by searching `hermes.tcss` for any existing reference to this widget, or running `grep -r "_CollapsedActionStrip\|collapsed-action-strip" hermes_cli/tui/` to confirm the canonical form used elsewhere. Use that confirmed form below:

```css
/* replace <CollapsedActionStrip-selector> with the confirmed selector */
<CollapsedActionStrip-selector> { color: $text-muted 50%; }
ToolPanel.--focused <CollapsedActionStrip-selector> { color: $text-muted 85%; }
```

(Keep existing `display: none` / `.--visible { display: block; }` rules unchanged.)

### Tests (4)

- `test_strip_visible_when_collapsed_unfocused` — `has_focus=False, collapsed=True` → `--visible` present.
- `test_strip_visible_when_collapsed_focused` — still visible when focused.
- `test_strip_hidden_when_expanded` — expanded panels never show the strip.
- `test_strip_hidden_in_deterministic_mode` — `HERMES_DETERMINISTIC` env still suppresses (existing contract).

---

## QW-04 — Remove duplicate `c` binding

### Problem

`hermes_cli/tui/tool_panel/_core.py:70-72`. `y` and `c` both bind `action_copy_body`. The collapsed strip for FILE surfaces both (`[y] copy [c] copy`) which reads as a bug.

```python
Binding("y",     "copy_body",         "Copy output",      show=False),
Binding("Y",     "copy_input",        "Copy input",       show=False),
Binding("c",     "copy_body",        "Copy output",      show=False),
```

### Fix

Delete the `c` binding line. Update `_COLLAPSED_ACTIONS[FILE]` in `_footer.py` to drop the `("c", "copy")` entry (keep `("y", "copy")`).

```python
Binding("y",     "copy_body",         "Copy output",      show=False),
Binding("Y",     "copy_input",        "Copy input",       show=False),
# c binding removed — y is canonical copy-body (QW-04)
```

```python
ToolCategory.FILE:   [("o", "open"), ("y", "copy"), ("?", "keys")],
```

BodyFooter text is rewritten in QW-06, so no work there.

### Tests (3)

- `test_c_binding_absent` — `ToolPanel.BINDINGS` contains no Binding with key `c`.
- `test_y_binding_still_copies_body` — `y` still triggers `action_copy_body`.
- `test_file_collapsed_strip_has_single_copy_entry` — no duplicate "copy" label in FILE strip output.

---

## QW-05 — Reprioritize `_DROP_ORDER` so `exit` drops last

### Problem

`hermes_cli/tui/tool_blocks/_header.py:34`.

```python
_DROP_ORDER: list[str] = ["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "remediation", "exit", "chevron", "flash"]
```

On narrow terminals, segments are removed left-to-right. `exit` drops before `chevron` and `flash`, so an error header on an 80-col terminal can show a chevron+flash but no exit code — the single most load-bearing signal.

### Fix

Reorder so the load-bearing segments survive longest. `exit` moves to the end; `flash`, `remediation`, `stderrwarn`, `chip` drop first.

```python
_DROP_ORDER: list[str] = [
    "flash",         # ephemeral visual, losing it is fine
    "remediation",   # long hint text; tolerable loss at narrow widths
    "stderrwarn",    # redundant with exit when present
    "chip",          # browse-badge, lowest-signal
    "linecount",     # size context, nice-to-have
    "duration",      # often available via age microcopy
    "hero",          # primary summary; preferable to linecount
    "diff",          # structural, preserve
    "chevron",       # collapse hint; preserve
    "exit",          # highest-signal: always keep
]
```

### Tests (4)

- `test_narrow_terminal_keeps_exit` — with tail budget = exit.cell_len + 2 only, tail contains `exit`.
- `test_flash_drops_first_under_pressure` — flash is removed before linecount.
- `test_remediation_drops_before_exit` — budget that can fit one of the two retains `exit`.
- `test_full_width_all_segments_present` — no reordering when budget allows everything.

---

## QW-06 — Fix BodyFooter text (remove misleading `open in $EDITOR`)

### Problem

`hermes_cli/tui/body_renderers/_grammar.py:204-212`. BodyFooter advertises `[c] copy · [o] open in $EDITOR`. Reality: `o` is bound to `action_open_primary` which uses `xdg-open` or the browser for URLs; `$EDITOR` is only consulted for the `E` binding on SHELL tools. For a WEB tool, `o` opens the browser — the opposite of "$EDITOR". QW-04 also removes the `c` binding.

```python
t.append("[c]", style=Style(color=colors.muted, bold=True))
t.append(f" copy {sep} ", style=Style(color=colors.muted))
t.append("[o]", style=Style(color=colors.muted, bold=True))
t.append(" open in $EDITOR", style=Style(color=colors.muted))
```

### Fix

Render only `[y] copy`. `[o] open` is re-introduced dynamically by Spec D; quick-win scope keeps BodyFooter minimal and truthful.

```python
t.append("[y]", style=Style(color=colors.muted, bold=True))
t.append(" copy", style=Style(color=colors.muted))
```

### Tests (2)

- `test_body_footer_advertises_y_copy_only` — rendered text equals exactly `[y] copy`.
- `test_body_footer_no_editor_string` — "$EDITOR" and "open" substrings absent.

---

## QW-07 — Delete `_hide_duration` carve-out

### Problem

`hermes_cli/tui/tool_blocks/_block.py:106-108`. `read_file` and `search_files` unconditionally hide their duration. A 2.5 s `read_file` on a slow FS thus shows no timing. No user-facing explanation, inconsistent with every other tool.

```python
if tool_name in ("read_file", "search_files"):
    self._header._hide_duration = True
```

### Fix

Delete those two lines. Leave the `_hide_duration` attribute in place on `ToolHeader` (defaults to False) to avoid breaking any external reader; simply never set it to True. The existing `_format_duration_v4` threshold (≥50 ms) already suppresses uninteresting sub-50-ms timings.

### Tests (3)

- `test_read_file_duration_visible` — completed read_file with >50 ms shows a duration segment.
- `test_search_files_duration_visible` — same for search_files.
- `test_sub_threshold_still_suppressed` — 10 ms duration still not appended (behavior unchanged at threshold).

---

## QW-08 — Unify emoji: CODE uses `💻` instead of `🐍`

### Problem

`hermes_cli/tui/tool_category.py:303`. `_EMOJI_ICONS[CODE] = "🐍"` carries a Python bias. `execute_code` can run JS/Rust/Go; the snake icon misrepresents.

```python
_EMOJI_ICONS: dict[ToolCategory, str] = {
    ToolCategory.CODE:    "🐍",
    ...
}
```

### Fix

Swap to `💻` (language-neutral laptop). Only this one line changes.

```python
ToolCategory.CODE:    "💻",
```

### Tests (1)

- `test_emoji_icon_code_is_laptop` — `get_emoji_icon(ToolSpec(category=CODE))` returns `"💻"`.

---

## QW-09 — Dedupe `?` ASCII fallback glyphs

### Problem

`hermes_cli/tui/tool_category.py:53-59`. Both SEARCH and UNKNOWN map to `?` ASCII fallback. In no-nerdfont terminals, a search call and an unclassified tool look identical.

```python
ToolCategory.SEARCH:  CategoryDefaults(..., "?", ...),
ToolCategory.UNKNOWN: CategoryDefaults(..., "?", ...),
```

### Fix

SEARCH → `>` (keyboard-prompt suggestion of query input). UNKNOWN → `·` (anonymous dot).

**Note:** `·` (U+00B7 middle dot) also appears as the tail separator in QW-11. The two uses are visually distinguishable by context (category icon in the gutter vs. inter-segment separator in the tail), but if this causes confusion in testing, consider using `?` for UNKNOWN and reserving `·` exclusively for QW-11.

```python
ToolCategory.SEARCH:  CategoryDefaults(..., ">", ...),
ToolCategory.UNKNOWN: CategoryDefaults(..., "·", ...),
```

### Tests (2)

- `test_search_ascii_fallback_is_angle_bracket` — ASCII icon for SEARCH == `">"`.
- `test_unknown_ascii_fallback_is_middle_dot` — ASCII icon for UNKNOWN == `"·"`.

---

## QW-10 — Keyboard dismiss for ToolTail

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:46-76`. `ToolTail` (the "↓ N new lines" scroll-lock badge) is dismissible only by clicking the badge itself. No keyboard affordance.

### Fix

In `hermes_cli/tui/tool_panel/_actions.py`, at the top of the existing `action_toggle_collapse` handler, intercept Enter when the tail badge is showing:

```python
def action_toggle_collapse(self) -> None:
    block = getattr(self, "_block", None)
    tail = getattr(block, "_tail", None) if block is not None else None
    if tail is not None and tail.has_class("--visible"):
        tail.remove_class("--visible")
        if hasattr(tail, "dismiss"):
            tail.dismiss()
        return
    # existing behaviour ...
```

**`ToolTail.dismiss()` contract:** check `hermes_cli/tui/tool_blocks/_streaming.py` for the `ToolTail` class.

- If `dismiss()` already exists: call it (it must also remove `--visible`); verify that in its body.
- If `dismiss()` does not exist: add it to `ToolTail`:
  ```python
  def dismiss(self) -> None:
      self.remove_class("--visible")
  ```
- In either case, `ToolTail.update_count` / the show path must add `--visible` and the hide/dismiss path must remove it. Confirm or add the toggle in those methods before writing tests.

### Tests (3)

- `test_enter_dismisses_visible_tail` — when tail visible, Enter calls `tail.dismiss()` and does not toggle collapse.
- `test_enter_toggles_collapse_when_tail_hidden` — normal Enter behavior preserved.
- `test_dismissed_tail_removes_visible_class` — after dismiss, `--visible` class gone.

---

## QW-11 — Add `·` grammar separator between header tail segments

### Problem

`hermes_cli/tui/tool_blocks/_header.py:~374-376`. Tail segments are joined with raw double-spaces (`"  "` prepended inside each segment). The grammar module defines `GLYPH_META_SEP = "·"` but never applies it to the tail, yielding a visually un-rhythmed strip.

```python
tail = Text()
for _, seg in tail_segments:
    tail.append_text(seg)
```

### Fix

Interleave a dim `·` between segments. Do not prepend/append — only between. Segments already carry their own leading double-space; keep that convention but insert the separator between neighbors.

```python
tail = Text()
for idx, (_, seg) in enumerate(tail_segments):
    if idx > 0:
        tail.append(" ·", style="dim #666666")
    tail.append_text(seg)
```

The separators add `2 * (len(tail_segments) - 1)` cells to the rendered width. The trimmer in `_trim_tail_segments` operates on the segment list pre-join, so the budget must be reduced before trimming:

```python
# Inside _trim_tail_segments (or its caller), before the trim loop:
separator_overhead = max(0, 2 * (len(tail_segments) - 1))
effective_budget = tail_budget - separator_overhead
```

Use `effective_budget` in place of `tail_budget` for the trim loop. The existing `-2` safety margin is insufficient at narrow widths once more than one separator is present.

### Tests (4)

- `test_separator_between_two_segments` — rendered tail contains the substring `" ·"` (space then middle-dot) exactly once for a 2-segment tail. (The fix appends `" ·"` before each non-first segment, so the dot is preceded by a space, not followed.)
- `test_no_leading_separator` — rendered tail does not start with `·`.
- `test_no_trailing_separator` — rendered tail does not end with `·`.
- `test_separator_dim_styled` — separator span style is dim.

---

## QW-12 — Per-category discovery-hint gating

### Problem

`hermes_cli/tui/tool_panel/_completion.py:13, 105`. `_DISCOVERY_GLOBAL_SHOWN` is a module-level boolean — the "[?] or F1 → tool keys" hint fires once for the first tool panel of the session and never again. A user who learns the SHELL hotkeys never gets any prompt that FILE has a different action set.

```python
_DISCOVERY_GLOBAL_SHOWN: bool = False
...
def _maybe_show_discovery_hint(self) -> None:
    global _DISCOVERY_GLOBAL_SHOWN
    if _DISCOVERY_GLOBAL_SHOWN or self._discovery_shown or accessibility_mode():
        return
```

### Fix

Replace the bool with a `set[ToolCategory]`. Hint fires first time each distinct category appears.

```python
_DISCOVERY_SHOWN_CATEGORIES: "set[ToolCategory]" = set()
...
def _maybe_show_discovery_hint(self) -> None:
    global _DISCOVERY_SHOWN_CATEGORIES
    cat = getattr(self, "_category", None)
    if cat in _DISCOVERY_SHOWN_CATEGORIES or self._discovery_shown or accessibility_mode():
        return
    if self._result_summary_v4 is None:
        return
    self._discovery_shown = True
    _DISCOVERY_SHOWN_CATEGORIES.add(cat)
    # existing flash ...
```

Also update the test-reset hook: in `tests/tui/test_tool_pipeline_quick_wins.py` (and any other test file that references `_DISCOVERY_GLOBAL_SHOWN`), replace `_DISCOVERY_GLOBAL_SHOWN = False` assignments with `_DISCOVERY_SHOWN_CATEGORIES.clear()`. Import the module directly to mutate the set: `import hermes_cli.tui.tool_panel._completion as _comp; _comp._DISCOVERY_SHOWN_CATEGORIES.clear()`.

### Tests (5)

- `test_first_shell_panel_fires_hint` — SHELL category not in set → hint fires, category added.
- `test_second_shell_panel_skips_hint` — SHELL already in set → hint does not fire.
- `test_first_file_panel_fires_hint_after_shell` — FILE not yet in set, even though SHELL was → fires.
- `test_accessibility_mode_suppresses_all` — hint does not fire regardless of set state.
- `test_reset_helper_clears_set` — test helper clears the set between tests.

---

## Behavior matrix (global effects)

| Quick win | Visible to user immediately | Requires focus | Requires complete state |
|-----------|----------------------------|----------------|-------------------------|
| QW-01 shell single-$ | yes (all SHELL) | no | no |
| QW-02 always-exit | yes (all completed) | no | yes |
| QW-03 strip-unfocused | yes (all collapsed) | no | after completion |
| QW-04 no dup c | silent | n/a | n/a |
| QW-05 drop-order | narrow terminals only | no | no |
| QW-06 body-footer text | all non-streaming | no | no |
| QW-07 always-duration | `read_file`/`search_files` | no | yes |
| QW-08 CODE emoji | emoji icon mode only | no | no |
| QW-09 ASCII glyphs | ASCII mode only | no | no |
| QW-10 Enter-dismiss tail | when tail visible | yes | no |
| QW-11 · separator | all multi-segment tails | no | no |
| QW-12 per-category discovery | new-category panels | no | after first result |

---

## Implementation order

1. **QW-04** first — delete duplicate binding before any test touches FILE strip output.
2. **QW-08, QW-09** — pure data-table edits, no interactions with other items.
3. **QW-07** — pure deletion, independent.
4. **QW-01** — pure deletion (shell-prompt block), independent.
5. **QW-05** — `_DROP_ORDER` list reorder; must land before QW-02 tests run because QW-02 depends on `exit` no longer being an early-drop candidate.
6. **QW-02** — exit chip guard removal.
7. **QW-06** — BodyFooter text rewrite; depends on QW-04 (no more `c`).
8. **QW-11** — header tail separator; must land after QW-02 so the exit chip is present in expanded headers before separator tests run (the separator budget formula accounts for `n` segments — segment count must be stable first). Also land after QW-05 so the confirmed drop-order is in place before narrow-terminal separator tests fire.
9. **QW-03** — collapsed strip always-visible.
10. **QW-10** — Enter-dismiss tail; touches `_actions.py`, independent.
11. **QW-12** — discovery gating; module-level global swap plus test-reset helper.

---

## Test file layout

```python
# tests/tui/test_tool_pipeline_quick_wins.py

class TestQW01ShellDoubleDollar: ...          # 3 tests
class TestQW02AlwaysExitChip: ...             # 4 tests
class TestQW03StripUnfocusedVisible: ...      # 4 tests
class TestQW04NoDuplicateCopyBinding: ...     # 3 tests
class TestQW05DropOrderKeepsExit: ...         # 4 tests
class TestQW06BodyFooterText: ...             # 2 tests
class TestQW07DeleteHideDuration: ...         # 3 tests
class TestQW08CodeEmoji: ...                  # 1 test
class TestQW09AsciiFallbackDedup: ...         # 2 tests
class TestQW10EnterDismissesTail: ...         # 3 tests
class TestQW11GrammarSeparator: ...           # 4 tests
class TestQW12PerCategoryDiscovery: ...       # 5 tests
# Total: 48 tests
```

All tests construct a minimal `ToolPanel` / `ToolHeader` via existing fixtures (`make_tool_panel`, `_FakeInput`, direct instantiation with `types.SimpleNamespace` specs). No full-app runs. Discovery tests use the module-level set-reset helper added in QW-12.

---

## Out of scope (deferred)

- Body-settle transition / dead `--completing` class → **Spec B**.
- Full error-surface dedup → **Spec C**.
- BodyFooter + hint-row + strip consolidation → **Spec D**.
- Binding-count reduction below 27 → **Spec E**.
- Streaming microcopy unification → **Spec F**.
- Age microcopy relocation → **Spec G**.
- Per-category collapsed action rationalization beyond the FILE `c` removal → **Spec D**.
