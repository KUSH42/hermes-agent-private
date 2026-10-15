# UX Audit E — Error / Edge States Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings F18, F19, F23, F24
**Test file:** `tests/tui/test_ux_audit_e_error_edge.py`
**Estimated tests:** 11

---

## Summary

Four fixes across errors/edges and key-symbol consistency: an empty-result
header is visually indistinguishable from a dimmed status line so users can't
tell "no output" from "muted info"; a minified ToolPanel hides the ERR cell
and remediation hint that the concept's ER-cell-rule says must always be
visible on errored blocks; the HintBar `minimal` variant for the error phase
shows only `^Z` (undo), omitting `^C` (new prompt) — leaves users stuck if
undo is unavailable; and status/hint key notations are inconsistent (`^C` vs
`↵` vs `⇥`), making the chrome confusing to newcomers.

Touches `hermes.tcss`, `tool_blocks/_header.py`,
`widgets/status_bar.py` / `widgets/hint_bar.py`. No state-machine, service,
or skin-token changes.

---

## E1 — Empty-result header visually distinct

### Problem

`hermes_cli/tui/hermes.tcss:857` :
`ToolHeader.result-empty { color: $text-muted; }`. Empty stdout renders the
same as any other dimmed status text. Users can't scan for "this tool ran
but returned nothing" vs. "this is a hint / metadata line".

### Fix

1. Add an italic + leading glyph for empty results:

   ```css
   ToolHeader.result-empty {
       color: $text-muted 70%;
       text-style: italic;
   }
   ```

2. In `_render_v4` (`tool_blocks/_header.py`), two edits are required:

   **Edit A** — in the tail section, the empty-result branch already exists
   around line 378:
   ```python
   elif self._is_complete and not self._tool_icon_error and not self._line_count:
       tail_segments.append(("hero", Text("  —", style="dim")))
   ```
   Extend this branch to also add the CSS class:
   ```python
   elif self._is_complete and not self._tool_icon_error and not self._line_count:
       self.add_class("result-empty")
       tail_segments.append(("hero", Text("  —", style="dim")))
   ```

   **Edit B** — after the conditional block that assigns `label_text` (either
   from `_label_rich` at line ~522, OR from `header_label_v4` at line ~527 —
   both assign the same variable name), and **before** `t.append_text(label_text)`,
   insert:
   ```python
   if self.has_class("result-empty"):
       label_text = Text(f"○ {label_text.plain}", style="italic")
   ```
   Place it once, after the entire `if self._label_rich is not None: ... else: ...`
   block closes, so it covers both assignment paths.

   Note: field is `self._label` (set in `__init__` at line ~115). No new field
   on `ToolCallViewState` is needed — the condition is header-local.

3. The `○` character is in the basic mathematical-symbols block — broadly
   supported, no emoji concerns. If terminal lacks it, `text-style: italic`
   alone still differentiates from non-italic dim text.

### Behavior table

| Phase | is_error | is_empty_result | Style |
|-------|----------|-----------------|-------|
| DONE  | False    | False           | normal |
| DONE  | False    | True            | italic dim 70% with `○` prefix |
| ERR   | True     | any             | error red (unchanged) |

### Tests (3)

Tests use `ToolHeader.__new__(ToolHeader)` with `_classes = set()`,
`_is_complete = True`, `_tool_icon_error = False`, `_line_count = 0|N`.
Patch `type(header).app` with `PropertyMock` and `type(header).size` with
`PropertyMock` to satisfy `_render_v4` property reads. Assert via
`has_class("result-empty")` or inspect the returned `Text.plain`.

- `test_empty_result_class_applied_when_empty` — `_line_count=0`, DONE, no
  error; assert `header.has_class("result-empty")` after `_render_v4()`.
- `test_empty_result_label_has_circle_prefix` — same; assert returned label
  `Text.plain.startswith("○ ")`.
- `test_non_empty_result_no_circle_prefix` — `_line_count=5`; assert
  `"result-empty"` not in classes and label does not start with `"○ "`.

---

## E2 — Minified ToolPanel forces error blocks to expand

### Problem

`hermes_cli/tui/hermes.tcss:874-878`:
`ToolPanel.--minified { height: 1; }` collapses every block to one line,
hiding footer + ERR cell + remediation hint. Concept §ER-cell-rule:
"errors must earn visible ERR + remediation". Minified mode silently
violates this.

### Fix

Add an override that wins over the minified rule:

```css
ToolPanel.--minified.tool-panel--error {
    height: auto;
    /* keeps minified styling on neighbors, but errored blocks expand
       enough to show ERR cell + remediation hint */
}
```

The expanded errored block should still show only the header (with ERR cell
visible from C1 of Spec C) + the remediation hint row — not the full body.
This is achieved because `tool-panel--error` already has its body collapsed
unless `--expanded` class is also present; minified errored blocks remain
header-only but the header is now full-height.

### Behavior table

| Class set                           | Block height |
|-------------------------------------|--------------|
| `--minified`                        | 1            |
| `--minified --error`                | auto (header only, errors visible) |
| `--minified --error --expanded`     | auto (header + body) |
| `--error` (no minified)             | auto (header only) |
| `--error --expanded` (no minified)  | auto (header + body) |

The CSS rule must be inserted in `hermes.tcss` **after** line 897 (after the
`.--minified .hint-row { display: none; }` rule), so the more-specific
compound selector overrides the `height: 1`:

```css
ToolPanel.--minified.tool-panel--error {
    height: auto;
    /* overrides height:1 for this panel only; neighbor non-errored
       minified panels are unaffected (different class set) */
}
ToolPanel.--minified.tool-panel--error .--focus-hint { display: block; }
/* overrides the parent .--minified .hint-row display:none for the
   focus-hint descendant inside errored minified blocks */
```

Note: The TCSS at line 897 uses `.hint-row` but the actual focus-hint widget
uses class `--focus-hint` (`_core.py:267`: `Static("", classes="--focus-hint")`).
The second CSS rule must use `.--focus-hint`, not `.hint-row`, to match the
real DOM element.

### Tests (3)

Tests 1 and 2 are CSS-class unit tests (no running App needed — just assert
class presence); test 3 requires an async `run_test` and depends on
Spec C's C1 (remediation hint rendering) already being merged. If Spec C
has not landed, skip test 3 with `pytest.mark.skipif`.

- `test_minified_no_error_height_one` — set only `--minified`; assert
  `panel.has_class("--minified")` and not `tool-panel--error`.
- `test_minified_error_height_auto` — set both `--minified` and
  `tool-panel--error`; use a minimal `App(App)` with `run_test`; assert
  CSS class combo is present (functional assertion; pixel height is
  layout-engine-dependent and not testable in Pilot).
- `test_minified_error_renders_remediation` — minified + error +
  remediation hint in header; assert `.hint-row` does not have
  `display: none` (use `query_one(".hint-row").styles.display != "none"`).

---

## E3 — Error-phase HintBar `minimal` includes `^C`

### Problem

`hermes_cli/tui/widgets/status_bar.py:123-133` (or hint_bar.py):
error-phase `minimal` variant ends with `f"[bold {k}]^Z[/]"` (undo only).
If undo unavailable (post-irreversible action), user has no clear path to
"new prompt".

### Fix

Add `^C` after `^Z` with the standard `_SEP`:

```python
# error phase, minimal variant:
minimal = (
    f"[bold {k}]^Z[/] undo"
    f"{_SEP}[bold {k}]^C[/] new"
)
```

(Match the wording style used in idle phase's `^C` hint — "new" not "new
prompt", per token economy.)

**Test gotcha**: `_hints_for()` caches results in the module-level `_hint_cache`
dict. Tests that call `_build_hints` (or `_hints_for`) must clear it before
each call: import `_hint_cache` from `hermes_cli.tui.widgets.status_bar` and
call `_hint_cache.clear()` in a `setup_method` or `autouse` fixture.
`_build_streaming_hint` does NOT use `_hint_cache` (it builds fresh each call),
so no cache clearing is required for tests that only call `_build_streaming_hint`.

### Tests (3)

- `test_error_minimal_contains_ctrl_z` — clear cache; call
  `_build_hints("error", "#ff0000")`; assert `"^Z"` in `result["minimal"]`.
  (After E4 this becomes `"⌃Z"` — test will need updating then.)
- `test_error_minimal_contains_ctrl_c` — same; assert `"^C"` in
  `result["minimal"]`. (After E4: `"⌃C"`.)
- `test_error_default_variant_unchanged` — call `_build_hints("error", k)`;
  assert `"^Z"` and `"^C"` both in `result["long"]` (regression guard).

---

## E4 — StatusBar / HintBar key-symbol consistency

*(Moved from Spec F, F1 — same modules as E3.)*

### Problem

`hermes_cli/tui/widgets/status_bar.py:92-127` (the `_build_hints` function,
which also composes `HintBar` content — there is no separate `hint_bar.py`;
`HintBar` lives in `status_bar.py`) mixes key notations:

| Symbol form | Examples |
|-------------|----------|
| Glyph       | `↑↓`, `↵`, `⇥`, `␣` |
| ASCII label | `^C`, `^F`, `^Z`, `Esc` |

No rule. `^C` is opaque to novices; `↵` is opaque to anyone without glyph
font. E3 already adds `^C`/`^Z` to the error-phase hint — this issue
standardizes those and all other key symbols in the same pass.

### Fix

Standardize on **labels with `⌃` prefix for Ctrl** (Unicode U+2303, CONTROL):

| Old      | New       |
|----------|-----------|
| `↑↓`     | `↑↓` (kept — universal arrow glyphs) |
| `↵`      | `Enter`   |
| `⇥`      | `Tab`     |
| `␣`      | `Space`   |
| `^C`     | `⌃C`      |
| `^F`     | `⌃F`      |
| `^Z`     | `⌃Z`      |
| `Esc`    | `Esc` (kept) |

`^F` appears in the `idle` phase long/medium/short variants (line ~93 in
`_build_hints`) and must be migrated along with the others.

`_build_streaming_hint` (a separate function in `status_bar.py`) also uses
`badge("^C", "interrupt")`. This must also be migrated to `KEY_CTRL_C`.

Define module-level constants in `status_bar.py` **only** (all hint logic
lives there, including `HintBar`; no second file needed):

```python
KEY_ENTER   = "Enter"
KEY_TAB     = "Tab"
KEY_SPACE   = "Space"
KEY_ESC     = "Esc"
KEY_UP      = "↑"
KEY_DOWN    = "↓"
KEY_CTRL_C  = "⌃C"
KEY_CTRL_F  = "⌃F"
KEY_CTRL_Z  = "⌃Z"
```

Replace all caret-form string literals in **three** sites:
1. `_build_hints` — `^C`, `^F`, `^Z`, `↵`, `⇥`, `␣`
2. `_build_streaming_hint` — `badge("^C", "interrupt")` at line ~162
3. `HintBar.render()` — inline fallback streaming hint at line ~373
   (`f"[bold {k}]^C[/] [dim]interrupt[/dim] ..."`); replace with `KEY_CTRL_C`

The glyph forms (`↵`, `⇥`, `␣`) only appear in `_build_hints`; the other
two sites don't use them.

### Tests (2)

Clear `_hint_cache` before iterating. Known phases for the full sweep:
`"idle"`, `"typing"`, `"stream"`, `"file"`, `"browse"`, `"overlay"`,
`"voice"`, `"error"`, and the fallback (any unrecognised string).

- `test_no_caret_ctrl_notation_in_hints` — collect `_build_hints(phase, k)`
  for all 8 known phases + 1 fallback; also call `_build_streaming_hint(k)`
  which returns `tuple[Text, list]` — extract the hint text via `[0].plain`;
  join all variant strings + the streaming hint plain; assert no `"^C"`,
  `"^Z"`, or `"^F"` substrings anywhere.
- `test_no_glyph_enter_tab_space` — same `_build_hints` sweep (not streaming
  hint); assert no `"↵"`, `"⇥"`, `"␣"` substrings.

---

## Implementation order

1. **E3** first — adds `^Z`/`^C` to error-phase minimal using raw string.
2. **E4** — define `KEY_*` constants in `status_bar.py`, sweep all literals
   in three locations: `_build_hints` (including `^F`, `↵`, `⇥`, `␣`),
   `_build_streaming_hint` (`^C` at line ~162), and the inline f-string in
   `HintBar.render()` (`^C` at line ~373). Clear `_hint_cache` at end of E4
   so tests pick up fresh values.
3. **E1** — TCSS + `_render_v4` branch extension; isolated from E3/E4.
4. **E2** — TCSS override (two rules). Tests 1 and 2 are independent.
   Test 3 (`test_minified_error_renders_remediation`) requires Spec C C1;
   mark with `pytest.mark.skipif(not _SPEC_C_LANDED, reason="requires Spec C C1")`
   or confirm Spec C is merged before running that test.

---

## Test file layout

```python
# tests/tui/test_ux_audit_e_error_edge.py

class TestE1EmptyResultStyling: ...   # 3
class TestE2MinifiedErrorExpand: ...  # 3
class TestE3ErrorMinimalHint: ...     # 3
class TestE4KeySymbolConsistency: ... # 2
# Total: 11 tests
```

E2 tests use `App(App)` mounted ToolPanel with class manipulation; E1 tests
construct ToolHeader directly with `_FakeViewState`; E3/E4 tests call
hint-composer method directly.
