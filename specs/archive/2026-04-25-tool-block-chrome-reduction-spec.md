# Tool Blocks — Chrome Reduction Spec

**Status:** DRAFT
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issues #1, #2, #3, #6, #7, #10 (tool-call-system UX audit, 2026-04-25)
**Test file:** `tests/tui/test_tool_block_chrome.py`
**Estimated tests:** 28

---

## Summary

Today a single completed `read` tool occupies six vertical lines (header + args + `completed 1m ago` + size + filename + footer chips) for content that is fully expressed by the header tail (`✓ 11.8kb · 1.3s`). The footer action strip renders at column 0 instead of inheriting the tool's gutter indent, breaking the visual frame. Empty-body tools still advertise `[c] copy body`. This spec collapses the default block to **header + (optional) one-line summary + (optional) footer**, gutter-aligns the footer to the tool indent, suppresses chip rows that target nothing, and normalizes the bracket-key case.

Goal: median tool block drops from ~6 lines → 2–3 lines without losing any data the header tail doesn't already carry.

---

## CHROME-1 — Drop `completed Ns ago` from default body

### Problem

`hermes_cli/tui/tool_panel/_footer.py:21-26` defines `_format_age()` and the body renderer prints it as a top-level body line on every completed tool. The tool header's right-tail already shows the duration (`1.3s`). The age string repeats this information in noisier prose.

```python
def _format_age(elapsed_s: int) -> str:
    if elapsed_s < 60:
        return f"completed {elapsed_s}s ago"
    if elapsed_s < 3600:
        return f"completed {elapsed_s // 60}m ago"
    return f"completed {elapsed_s // 3600}h ago"
```

Visible in screenshots 05-26-11, 05-28-31, 05-28-41 — every tool block shows it.

### Fix

- Remove `_format_age` calls from the default body composition path.
- Keep `_format_age` exported (it stays useful for hover tooltip / accessibility text).
- Add a tooltip on the duration tail segment that uses `_format_age(now - completed_at)` so the absolute age is still discoverable on hover.

### Behavior table

| State | Duration in tail | Body line | Tail tooltip |
|-------|------------------|-----------|--------------|
| Just completed (<5s) | `1.3s` | none | `completed 1s ago` |
| Older completed (>1m) | `1.3s` | none | `completed 4m ago` |
| Still running | spinner | none | `running for 12s` |

### Tests (4)

- `test_completed_tool_omits_age_body_line` — body has no `completed Ns ago` text
- `test_duration_tail_tooltip_shows_age` — hover/focus tooltip exposes `_format_age` string
- `test_running_tool_has_no_age_line` — sanity: pre-existing case still passes
- `test_format_age_helper_unchanged` — pure-function regression for tooltip consumers

---

## CHROME-2 — Hoist redundant size/filename rows into the header label

### Problem

For file-scoped tools (read, write, edit), the body currently prints:

```
offset: 685  limit: 250
completed 1m ago         ← removed by CHROME-1
11.8kb                   ← duplicates tail "✓ 11.8kb"
📄 __init__.py           ← duplicates header label scope
```

Three of the four lines duplicate header data. Source: `body_renderers/{read,write}.py` — these renderers add `size_kb` and a clickable filename row even though the header already names the tool target.

### Fix

For categories `FILE` and the read/write/edit subset:

1. **Hoist the filename into the header label** when the tool has a single primary path. Header becomes `📄 read  __init__.py  · offset 685` (label = `read`, primary = filename, args = `offset 685`).
2. **Drop the size body row** — the tail already shows `11.8kb`. If size is missing from the tail (extreme narrow width drop), let it stay dropped; the focused state can re-expand.
3. **Keep the args line** (`offset: 685  limit: 250`) only when args are present and not already in the label.

Implementation: each affected body renderer adds a class constant `HOIST_PATH_TO_HEADER = True`; `_block.py` build path reads it before composing default body lines. Writes through existing `_header.set_primary(path)` API.

### Behavior table

| Tool | Header label (after) | Body lines (after) |
|------|----------------------|---------------------|
| `read offset=685 limit=250 path=__init__.py` | `📄 read  __init__.py` | `offset: 685  limit: 250` |
| `read path=__init__.py` (no args) | `📄 read  __init__.py` | (none) |
| `read` (no path, error) | `📄 read` | error body |
| `write path=foo.py` | `✏ write  foo.py` | (none) |
| `grep pattern=X path=Y` | `🔍 grep` | `pattern: X  path: Y` (no hoist; multi-target) |

### Tests (8)

- `test_read_with_path_hoists_filename_into_header`
- `test_read_without_path_falls_back_to_label_only`
- `test_read_args_render_when_present`
- `test_read_args_omitted_when_only_path`
- `test_write_with_path_hoists`
- `test_grep_does_not_hoist_multi_target` — pattern + path both stay in args row
- `test_size_row_removed_from_body`
- `test_filename_clickable_in_header_when_hoisted` — `set_primary` wires the open action

---

## CHROME-3 — Gutter-align footer action strip to header indent

### Problem

`tool_panel/_footer.py` action chips (`[o] open first  [c] copy body`) render at column 0, while the tool header icon sits ~8 cells indented. Visually the footer reads as orphan UI, not as part of the tool block above. Confirmed in all three screenshots.

### Fix

- Wrap the footer Horizontal in a container with `padding-left` matching `ToolBlock.GUTTER_WIDTH` (compute once from the existing header's icon column, not hardcoded).
- Add a TCSS rule `ToolBlock > FooterPane { padding-left: var(--tool-block-gutter); }`. Define `--tool-block-gutter` once in `_grammar.py` SkinColors / theme constants based on icon column width.
- Optional: render a 1-cell left border (`│` dim) from header to footer to physically join the block. Behind a config flag `display.tool_block_frame: bool = false` (default off; opt-in for users who want stronger framing).

### Behavior table

| Width | Footer left edge | Notes |
|-------|------------------|-------|
| ≥80 | aligned to header icon col | normal case |
| <80 | aligned to header icon col | indent preserved; chips wrap if needed |
| frame flag on | 1-cell `│` from header to footer | opt-in only |

### Tests (5)

- `test_footer_left_padding_matches_gutter_width`
- `test_footer_alignment_consistent_across_widths` — 60/80/120 cols
- `test_frame_flag_default_off`
- `test_frame_flag_renders_left_border_when_on`
- `test_gutter_width_constant_single_source` — value comes from `_grammar.py`, not duplicated

---

## CHROME-4 — Suppress footer when no chip targets real content

### Problem

Search rows with empty body still render `[c] copy body` (screenshot 05-26-11). Read rows on a deleted file would show `[o] open first` with no openable target. The chip is rendered, the user clicks, nothing happens — silent no-op.

`_footer.py:_rebuild_action_buttons` filters by `_IMPLEMENTED_ACTIONS` but does not check whether the action's *target* actually exists.

### Fix

Each action gains a per-instance `is_actionable(panel)` check before being added to the footer:

| Action | `is_actionable` predicate |
|--------|---------------------------|
| `copy_body` | `panel.body_text` is not empty/whitespace |
| `open_first` | `panel.primary_path` is set and (path exists OR is URL) |
| `copy_paths` | at least one path in result |
| `copy_err` | stderr is non-empty |
| `copy_invocation` | full command/invocation is reconstructable |
| `copy_urls` | at least one URL in body |
| `edit_cmd` | category is SHELL and command is editable |
| `open_url` | at least one URL in body |
| `retry` | tool has a retry handler (always true for SHELL/CODE; false for AGENT) |

If after filtering the footer has zero chips, **the entire FooterPane is not mounted** (or is set to `display: none`). No empty footer row.

### Behavior table

| State | Footer rendered | Chips |
|-------|-----------------|-------|
| Search returns 1 line, body shown | yes | `[y] copy` only |
| Search returns 0 results | no | — |
| Read of existing file | yes | `[o] open  [y] copy` |
| Read failed (file gone) | yes | `[r] retry  [e] err` (no `[o]`) |
| Tool errored, no stderr | yes | `[r] retry` only |

### Tests (6)

- `test_empty_body_suppresses_copy_body_chip`
- `test_missing_path_suppresses_open_first_chip`
- `test_no_stderr_suppresses_copy_err_chip`
- `test_zero_actionable_chips_unmounts_footer`
- `test_search_zero_results_no_footer`
- `test_action_predicate_called_per_chip` — extension point regression

---

## CHROME-5 — Normalize chip key bracket case

### Problem

Action labels mix `[o]`, `[c]`, `[p]`, `[y]` (lowercase) with `[E] edit cmd` (uppercase). No semantic reason; collides with `[e] err` from the collapsed strip. Inconsistent scan target.

### Fix

- All bracketed keys lowercase by default.
- Reserve uppercase **only** for shifted/destructive variants (e.g. `[Y]` = yank with confirm). None exist today, so this is purely a normalization pass.
- Update `_COLLAPSED_ACTIONS` and `_IMPLEMENTED_ACTIONS` chip labels.
- Resolve the `[e] err` vs `[E] edit cmd` collision: rename `edit_cmd` chip to `[c] cmd` for SHELL category (shell has no `[c] copy body` since the body IS the command output — copy-body is wired to a different binding there, and shell footer uses `[y]` for yank instead).

Audit: search the codebase for any uppercase key chips and downcase them. Update tests that asserted the old strings.

### Tests (3)

- `test_all_chip_keys_lowercase`
- `test_no_key_collision_per_category` — for each category, all chip keys distinct
- `test_edit_cmd_renamed_to_c_cmd_for_shell`

---

## CHROME-6 — Empty-body fallback rendering for single-line search results

### Problem

Search tool with `1 line` result shows an empty body in screenshot 05-26-11. Either the body is suppressed by an over-eager `_should_collapse` heuristic, or the result is dim-on-dark and invisible. Either way, the user sees zero output for a tool that returned data.

### Fix

- `body_renderers/search.py`: when the result set has 1–3 lines, **always render inline** in the body (no collapse, no virtual list).
- For `0 results`, hoist the count into the header label as a chip: `🔍 search · 0 results` (warning tone) and skip body entirely.
- For `≥4 results`, existing VirtualSearchList behavior unchanged.

### Behavior table

| Result count | Header chip | Body |
|--------------|-------------|------|
| 0 | `· 0 results` (warning tone) | none |
| 1–3 | `· N results` | inline render (no virtual list) |
| ≥4 | `· N results` | VirtualSearchList |

### Tests (4)

- `test_search_zero_results_warning_chip`
- `test_search_zero_results_no_body`
- `test_search_one_result_inline_body`
- `test_search_threshold_four_uses_virtual_list`

---

## Implementation order

1. **CHROME-1** first — independent, smallest blast radius, removes the worst noise immediately.
2. **CHROME-2** — depends on header `set_primary` API existing; no other dependencies.
3. **CHROME-4** — depends on action predicate hooks being clean; touches the same file as CHROME-3.
4. **CHROME-3** — gutter alignment; safest after CHROME-4 reduces footer churn.
5. **CHROME-5** — pure label rename; do last to avoid test churn during the structural changes.
6. **CHROME-6** — independent, can ship in parallel with any of the above.

---

## Test file layout

```python
# tests/tui/test_tool_block_chrome.py

class TestChrome1AgeRemoval: ...           # 4 tests
class TestChrome2HeaderHoist: ...          # 8 tests
class TestChrome3FooterAlignment: ...      # 5 tests
class TestChrome4ActionablePredicates: ... # 6 tests
class TestChrome5KeyCaseNormalization: ... # 3 tests
class TestChrome6SearchFallback: ...       # 4 tests
# Total: 30 tests
```

All tests use the existing `_FakeToolPanel` / SimpleNamespace fixtures from `tests/tui/test_tool_panel.py`. No full app runs except for CHROME-3 alignment tests which need a mounted DOM to measure padding (use `Pilot` with the smallest possible app shell).
