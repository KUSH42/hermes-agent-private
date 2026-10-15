# [KM] — KeymapOverlay Content & Architecture Refresh

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F1 overlay stale/missing bindings + maintainability
**Test file:** `tests/tui/test_keymap_overlay.py`
**Estimated tests:** 21

---

## Summary

The F1 (`KeymapOverlay`) help overlay is a pair of hardcoded Rich-markup strings
(`_CONTENT_WIDE` / `_CONTENT_NARROW`). It has drifted badly from the actual
registered bindings: 5+ stale/wrong entries actively mislead users, and 15+
real bindings are absent entirely. This spec:

1. Replaces the raw strings with a structured data source (`_KM_SECTIONS_WIDE` /
   `_KM_SECTIONS_NARROW`) + a renderer — making future updates a one-line edit
   instead of markup surgery.
2. Removes every stale or wrong entry.
3. Adds all missing real bindings, grouped logically.

The `ToolPanelHelpOverlay` (shown by `?` when tool panel has focus) is **out of
scope** — it is separately maintained and mostly accurate.

---

## KM-L1 — Replace raw markup strings with structured data + renderer

### Problem

`_CONTENT_WIDE` and `_CONTENT_NARROW` in
`hermes_cli/tui/widgets/overlays.py:289–361` are flat Rich-markup strings.
Adding a binding requires finding the right section, replicating the exact
`[dim]\\[…][/dim]` escape pattern, and re-checking column alignment by hand.
Every drift issue in this spec is a symptom of this structure.

### Fix

Replace both constants with typed section lists and a single renderer. No
behavior change to `_update_content()` or the overlay's CSS/lifecycle.

```python
# Type alias for one row: (description, key_display, ...)
# Keys are plain strings — renderer adds the [dim]\[…][/dim] markup.
_KMRow = tuple[str, ...]   # (description, key1[, key2, ...])
_KMSection = tuple[str, list[_KMRow]]  # (section_title, rows)

def _km_render_sections(
    sections: list[_KMSection],
    *,
    width: int,
) -> str:
    """Render section list to Rich markup string."""
    lines: list[str] = [
        f"[bold]Hermes  Keyboard Reference[/bold]"
        f"{'':>{width - 43}}[dim]\\[F1][/dim] close",
        "─" * min(width - 4, 61),
        "",
    ]
    for title, rows in sections:
        lines.append(f"[bold $text]{title}[/bold $text]")
        for row in rows:
            desc = row[0]
            keys = "  ".join(f"[dim]\\[{k}][/dim]" for k in row[1:]) if len(row) > 1 else ""
            lines.append(f"  {desc:<36}{keys}")
        lines.append("")
    return "\n".join(lines)
```

Delete `_CONTENT_WIDE` and `_CONTENT_NARROW`. In `_update_content()`, replace
their references with direct calls to `_km_render_sections`, passing
`_KM_SECTIONS_WIDE` or `_KM_SECTIONS_NARROW` and `width=self.size.width`. The
rest of `_update_content()` (layout switch at 80-column threshold, assignment to
the Static widget) stays identical.

> `_km_render_sections` is a module-level function (not a method) so it is
> trivially unit-testable without mounting any widgets.

### Tests (3)

- `test_render_sections_basic` — renderer returns Rich string containing each
  section title and each key wrapped in `[dim]\\[…][/dim]`
- `test_render_sections_no_keys_row` — row with description only (e.g. slash
  commands) renders correctly with no trailing brackets
- `test_render_sections_width_clamp` — ruler line capped at 61 chars regardless
  of width argument

---

## KM-H1 — Remove stale "Ctrl+G" from history search entry

### Problem

`_CONTENT_WIDE` line ~304:

```
"  Open history search             [dim]\\[Ctrl+F][/dim]  [dim]\\[Ctrl+G][/dim]\n"
```

`Ctrl+G` is not registered as `action_open_history_search` anywhere in app.py.
The only `ctrl+g`-adjacent binding is inside `HistorySearchOverlay.BINDINGS`
where it acts as a **dismiss** key (line ~472 in overlays.py). Showing it as
"open" is wrong.

### Fix

In `_KM_SECTIONS_WIDE`, the Navigation section row becomes:

```python
("Open history search", "Ctrl+F"),
```

Narrow layout: same — remove `Ctrl+G`.

### Tests (1)

- `test_content_no_ctrl_g_in_history_row` — assert `"Ctrl+G"` does not appear
  in the wide or narrow rendered output

---

## KM-H2 — Remove stale "Alt+Z — Undo last turn"

### Problem

`_CONTENT_WIDE` Panels section:

```
"  Undo last turn                  [dim]\\[Alt+Z][/dim]\n"
```

`alt+z` is not registered in `app.py` BINDINGS at all. The only `action_undo`
in the codebase is in `input/widget.py:972` — that is the **textarea** undo
(PromptToolkit internal), not a conversation-turn undo. The entry is spurious.

### Fix

Remove the row from both wide and narrow layouts.

### Tests (1)

- `test_content_no_alt_z` — assert `"Alt+Z"` does not appear in either
  rendered output

---

## KM-H3 — Remove stale "Space" from Tool Panel collapse row

### Problem

```
"  Toggle collapse                 [dim]\\[Enter][/dim]  [dim]\\[Space][/dim]\n"
```

`ToolPanel.BINDINGS` (tool_panel/_core.py ~180) contains `Binding("enter", …)`
but no `space` binding. The Space key is not routed to collapse.

### Fix

Row becomes:

```python
("Toggle collapse", "Enter"),
```

### Tests (1)

- `test_content_no_space_in_collapse_row` — assert `"Space"` does not appear
  adjacent to collapse description

---

## KM-H4 — Fix F9 description from "Plan panel" to "Cycle pane"

### Problem

```
"  Plan panel                      [dim]\\[F9][/dim]\n"
```

`app.py:302`: `Binding("f9", "cycle_pane_forward", …)`. F9 cycles panes; it is
not a "plan panel" toggle. No action named `show_plan` or similar exists.

### Fix

Row becomes:

```python
("Cycle pane forward / backward", "F9", "Shift+F9"),
```

(Shift+F9 is registered on line ~303.)

### Tests (1)

- `test_content_f9_description` — assert `"Cycle pane"` present and `"Plan panel"`
  absent in wide output

---

## KM-H5 — Fix "[?] Help overlay" in Tool Panel section

### Problem

```
"  Help overlay                    [dim]\\[?][/dim]\n"
```

In ToolPanel.BINDINGS `question_mark` maps to `action_show_context_menu`, not a
help overlay. The ToolPanelHelpOverlay is opened by `f1` (within ToolPanel
focus), not `?`. The row label is therefore doubly wrong: wrong action for `?`
and missing the F1 route.

### Fix

The consolidated final shape for these rows is defined in **KM-M3** (the
expanded Tool Panel section). The entry there is:

```python
("Context menu  ·  Help",  "?", "F1"),
```

KM-H5 only establishes the problem; do not create intermediate two-row state.
Implement directly to KM-M3's shape.

### Tests (1)

- `test_content_tool_panel_question_mark` — assert "Context menu" present in
  wide output paired with `?`, and `F1` also present on that same row; assert
  "Help overlay" does not appear verbatim in either wide or narrow output

---

## KM-M1 — Add missing View/Session bindings

### Problem

The following app.py BINDINGS have no entry in the overlay:

| Key | Action | Priority |
|-----|--------|----------|
| Ctrl+B | toggle_browse_mode | HIGH — prominently in status bar |
| F4 | toggle_workspace | MED |
| Ctrl+J | open_sessions | MED |
| F2 | show_usage | LOW |
| F3 | show_commands | LOW |
| Ctrl+Shift+A | open_anim_config | LOW |

### Fix

Add a **"Overlays & Modes"** section in `_KM_SECTIONS_WIDE` (after Input,
before Tool Panel):

```python
("Overlays & Modes", [
    ("Browse mode",           "Ctrl+B"),
    ("Sessions",              "Ctrl+J"),
    ("Workspace",             "F4"),
    ("Usage stats",           "F2"),
    ("Commands list",         "F3"),
    ("Animation config",      "Ctrl+Shift+A"),
]),
```

Narrow layout: keep Ctrl+B, Ctrl+J, and F4; omit F2/F3/Ctrl+Shift+A (these
overlays are less critical on narrow terminals).

### Tests (3)

- `test_content_ctrl_b_present` — `"Ctrl+B"` in wide output
- `test_content_f4_present` — `"F4"` in wide output with "Workspace"
- `test_content_ctrl_j_present` — `"Ctrl+J"` in wide output

---

## KM-M2 — Add missing pane navigation bindings

### Problem

The following pane-layout bindings are registered but absent:

| Key | Action |
|-----|--------|
| F5 / F6 / F7 | focus_left/center/right_pane |
| Ctrl+[ / Alt+[ | collapse_left_pane |
| Ctrl+] / Alt+] | collapse_right_pane |
| Ctrl+\ | toggle_center_split |
| o / i | focus_output / focus_input_from_output (browse mode) |
| Ctrl+Alt+↑/↓ | jump_subagent_prev/next |

### Fix

Add a **"Pane Layout"** section in `_KM_SECTIONS_WIDE` (after Overlays & Modes):

```python
("Pane Layout", [
    ("Focus left / center / right",   "F5", "F6", "F7"),
    ("Collapse left / right pane",    "Ctrl+[", "Ctrl+]"),
    ("Toggle center split",           "Ctrl+\\"),
    ("Focus output / input",          "o", "i"),
    ("Prev / next subagent",          "Ctrl+Alt+↑", "Ctrl+Alt+↓"),
]),
```

Narrow layout: omit this section entirely (space constraint).

> Pane Layout bindings apply when the composer or output pane has focus. When a
> ToolPanel has focus, some keys (`o`, `i`) are intercepted by ToolPanel bindings
> instead — see the Tool Panel section.

### Tests (3)

- `test_content_pane_keys_f5_f6_f7` — F5/F6/F7 appear in wide output
- `test_content_pane_collapse_keys` — `Ctrl+[` and `Ctrl+]` appear
- `test_content_subagent_nav` — `Ctrl+Alt+↑` and `Ctrl+Alt+↓` appear

---

## KM-M3 — Expand Tool Panel section with missing bindings

### Problem

Current Tool Panel section (4 rows) omits many registered bindings that users
discover only by reading source code:

| Missing | Action |
|---------|--------|
| Y | copy_input |
| I | copy_invocation |
| e | copy_err (stderr) |
| p | copy_paths |
| u | copy_urls |
| < / > | scroll_body_top / scroll_body_bottom |
| D / Shift+D | density_cycle / density_cycle_reverse |
| t / T | cycle_kind / kind_revert |
| E | edit_cmd |
| a | edit_args |
| f | toggle_tail_follow |
| P | copy_full_path |
| x | dismiss_error_banner |

### Fix

Expand `_KM_SECTIONS_WIDE` Tool Panel section. Group by function to keep it
scannable. Keep condensed note pointing to `?` for the full list:

```python
("Tool Panel  [dim](press ? for full menu)[/dim]", [
    ("Toggle collapse",              "Enter"),
    ("Scroll body  ·  top / end",   "j", "k", "J", "K", "<", ">"),
    ("Rerun tool",                   "r"),
    ("Copy: plain / +color / HTML",  "c", "C", "H"),
    ("Copy: input / invocation",     "Y", "I"),
    ("Copy: stderr / paths / URLs",  "e", "p", "u"),
    ("Copy: full path",              "P"),
    ("Density cycle ↓ / ↑",         "D", "Shift+D"),
    ("Render kind / revert",         "t", "T"),
    ("Edit cmd / args",              "E", "a"),
    ("Tail follow",                  "f"),
    ("Dismiss error banner",         "x"),
    ("Context menu  ·  Help",        "?", "F1"),
]),
```

Narrow layout: keep a 4-row condensed version — with the KM-H5 fix applied
(replace "Help overlay" with "Context menu"):

```python
("Tool Panel", [
    ("Toggle collapse",   "Enter"),
    ("Copy / Rerun",      "c", "r"),
    ("Context menu",      "?"),
    ("Help",              "F1"),
]),
```

> Section title with inline Rich markup is valid because `_km_render_sections`
> emits titles verbatim (they are already marked up by the caller). The
> parenthetical dim note requires the caller to embed markup in the title
> string. Add an inline comment at the `_KM_SECTIONS_WIDE` definition:
> `# Title may contain Rich markup (exception to plain-strings convention)`.

### Tests (4)

- `test_content_tool_panel_copy_variants` — Y, I, e, p all present in wide
- `test_content_tool_panel_density` — D, Shift+D present
- `test_content_tool_panel_scroll_top_end` — `<` and `>` present
- `test_content_tool_panel_edit_keys` — E, a present

---

## KM-M4 — Add missing Alt+↑/↓ turn navigation to narrow layout

### Problem

Narrow layout omits `Alt+↑` / `Alt+↓` (prev/next turn). These are the most
important navigation keys and fit in one line.

### Fix

In `_KM_SECTIONS_NARROW`, ensure Navigation section includes:

```python
("Prev / next turn",   "Alt+↑", "Alt+↓"),
```

### Tests (1)

- `test_narrow_content_alt_arrows` — `Alt+↑` and `Alt+↓` present in narrow output

---

## KM-H6 — Remove or qualify Ctrl+Q "Quit" entry

### Problem

```
"  Quit                            [dim]\\[Ctrl+Q][/dim]\n"
```

`Ctrl+Q` is not in `app.py` BINDINGS. It works only because Textual registers it
as a framework-level default (`App.BINDINGS` includes `ctrl+q → quit`). Showing
it as if it is an explicit Hermes binding is misleading. If it were removed from
Textual defaults it would silently break.

### Fix

Replace with:

```python
("Interrupt agent",   "Ctrl+C"),
```

Ctrl+C is not in `app.py` BINDINGS (same status as Ctrl+Q — both are Textual
framework defaults). However, Ctrl+C is universally expected as the interrupt
signal and is far more discoverable than Ctrl+Q, so it earns a place in the
reference card. Remove the Quit row. Both Textual defaults exist regardless of
whether they appear here.

In the narrow System line, remove `Quit  [dim]\\[Ctrl+Q][/dim]`.

### Tests (2)

- `test_content_no_ctrl_q` — `"Ctrl+Q"` absent from both wide and narrow
- `test_content_ctrl_c_interrupt` — `"Ctrl+C"` present under a System or Navigation
  section

---

## Implementation order

1. **KM-L1** — introduce data structure + renderer; populate with current
   (still-wrong) content translated verbatim, so all later issues are
   one-line edits in `_KM_SECTIONS_*`
2. **KM-H1 → KM-H6** — remove stale entries (order within this group doesn't
   matter). Exception: **KM-H5** is implemented inside KM-M3 in step 3 —
   skip it here.
3. **KM-M1 → KM-M3** — add missing bindings (order within this group doesn't
   matter)
4. **KM-M4** — narrow layout fix (depends on M1..M3 being finalized first so
   the narrow section list is already drafted)

---

## Non-goals / deferred

- **Fully dynamic binding discovery** (auto-reading `HermesApp.BINDINGS` at
  runtime) is explicitly deferred. The grouping, mouse-gesture prose, and
  slash-command notes require human curation; a fully dynamic renderer would
  lose these. The structured data source (KM-L1) achieves equivalent
  maintainability at far lower complexity.
- **ToolPanelHelpOverlay accuracy audit** — out of scope; filed as a separate
  potential spec.
- **Ctrl+W+N worktree session** — omitted intentionally (power user / advanced
  feature; clutters the reference card).
- **F12 debug_hooks_snapshot** — omitted intentionally (dev/debug; not
  user-facing).
