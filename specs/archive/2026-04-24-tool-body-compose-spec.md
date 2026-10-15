# Tool Rendering — Body Compose Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** B1 (naked action chips), B2 (full-width stderr bg), B3 (5-row chrome duplication), B4 (orange filename tint), B5 (truncation prose in body), B6 (markdown HR inside tool body), B7 (empty body padding), B8 (file icon rendered twice)
**Test file:** `tests/tui/test_tool_body_compose.py`
**Estimated tests:** 28

---

## Summary

Post-nuclear-pass (rails removed) the tool panel still shows chrome noise. Header already carries path, size, duration, status — the body repeats all of it in three additional rows (`ToolBodyContainer` microcopy + `FooterPane` chip/artifact rows), markdown HR patterns leak into tool body logs, and a raw `[Hint: Results truncated...]` prose string sits inside search results. Additionally, the static `ToolBlock` path has no action chips and never activates the stderr tail slot. This spec adds `ActionChipsRow` to `tool_blocks/_block.py`, wires `ResultSummaryV4` into `ToolBlock`, deletes dead `BodyFooter` code, activates the existing stderr slot for static blocks, suppresses duplicate chrome in `FooterPane`, and intercepts the truncation hint in `tool_result_parse.py`.

---

## B1 — Static ToolBlock has no action chips; BodyFooter is dead code

### Problem

Two distinct gaps in the current codebase:

**Gap 1 — Static `ToolBlock` shows no action chips.**
The static `ToolBlock` path (non-streaming blocks in `tool_blocks/_block.py`) mounts **no action
chips at all**. `ToolBlock.__init__` has no `summary` parameter and no `ResultSummaryV4` is wired
to it, so the actions from parsed results are silently dropped for static blocks.

**Gap 2 — `BodyFooter` is dead code that should be removed.**
`BodyFooter` is defined at `body_renderers/_grammar.py:328` and referenced as a type hint in
`_frame.py:47`. However, **no body renderer currently uses it** — every `build_widget` call in
`search.py`, `code.py`, `shell.py`, `log.py`, `diff.py`, etc. passes `footer=None` to `BodyFrame`.
`BodyFooter` is unreachable in production. Keeping it creates a misleading API surface.

Note: action chips for the streaming/completed path are already rendered as styled `Button` widgets
by `FooterPane._rebuild_action_buttons` (`tool_panel/_footer.py:622`) via `format_chip()`. B1 does
**not** replace that system — `FooterPane` remains the action chip renderer for streaming blocks.

### Fix

**Part A — Add `ActionChipsRow` to `tool_blocks/_block.py`** (for static `ToolBlock` use only):

```python
# tool_blocks/_block.py — new widget
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Label
from hermes_cli.tui.tool_result_parse import Action

def _action_class(kind: str) -> str:
    if kind.startswith("copy") and kind != "copy_err":
        return "copy"
    if kind in ("retry", "reconnect"):
        return "retry"
    if kind == "copy_err":
        return "error"
    return ""  # neutral: edit_cmd, open_first, open_url — no tinted class added

class ActionChipsRow(Horizontal):
    DEFAULT_CSS = """
    ActionChipsRow { height: 1; margin-top: 1; }
    ActionChipsRow > Label {
        background: $surface 80%;
        color: $text-muted;
        padding: 0 1;
        margin-right: 1;
    }
    ActionChipsRow > Label.-copy   { background: $accent 20%; color: $accent; }
    ActionChipsRow > Label.-retry  { background: $warning 20%; color: $warning; }
    ActionChipsRow > Label.-error  { background: $error 20%; color: $error; }
    """

    def __init__(self, actions: tuple[Action, ...]) -> None:
        super().__init__()
        self._actions = actions

    def compose(self) -> ComposeResult:
        for a in self._actions:
            cls = _action_class(a.kind)
            lbl = Label(f" [{a.hotkey}] {a.label} ", classes=f"-{cls}" if cls else "")
            lbl.tooltip = a.payload[:80] if a.payload else None
            yield lbl
```

`_action_class(kind)` returns `""` for neutral kinds (edit_cmd, open_first, open_url); in that case no modifier class is added (the label uses the base `ActionChipsRow > Label` style only).

**Part B — Wire `ResultSummaryV4` into `ToolBlock` and mount `ActionChipsRow`.**

Add an optional `summary` parameter to `ToolBlock.__init__`. Add a `TYPE_CHECKING` import for
`ResultSummaryV4` since `_block.py` does not currently import it:

```python
# _block.py — add to existing TYPE_CHECKING block
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4
```

```python
# _block.py — ToolBlock.__init__ signature change
def __init__(
    self,
    label: str,
    lines: list[str],
    plain_lines: list[str],
    tool_name: str | None = None,
    rerender_fn: Callable[[], tuple[list[str], list[str]]] | None = None,
    header_stats: ToolHeaderStats | None = None,
    summary: "ResultSummaryV4 | None" = None,   # NEW
    **kwargs: Any,
) -> None:
    ...
    self._summary: "ResultSummaryV4 | None" = summary
```

In `ToolBlock.on_mount`, after `_render_body()`, mount `ActionChipsRow` if summary has actions:

```python
def on_mount(self) -> None:
    self._render_body()
    if self._summary is not None and self._summary.actions:
        self._body.mount(ActionChipsRow(self._summary.actions))
    if not self._header.collapsed:
        self._body.add_class("expanded")
```

**Part C — Delete dead `BodyFooter`.**

1. Delete the `BodyFooter` class and its DEFAULT_CSS block from `body_renderers/_grammar.py:328`.
2. Remove the `BodyFooter` TYPE_CHECKING import and the `footer: "BodyFooter | None"` annotation
   from `body_renderers/_frame.py:12,47`. Update `BodyFrame.footer` type to `Widget | None`
   (or just `None` since all callers already pass `None`).
3. No other call sites exist — `BodyFooter` is not imported or used outside these two files.

### Behavior table

| Action.kind   | class       | bg                   | fg           |
|---------------|-------------|----------------------|--------------|
| copy_body     | -copy       | $accent 20%          | $accent      |
| copy_paths    | -copy       | $accent 20%          | $accent      |
| copy_json     | -copy       | $accent 20%          | $accent      |
| retry         | -retry      | $warning 20%         | $warning     |
| reconnect     | -retry      | $warning 20%         | $warning     |
| copy_err      | -error      | $error 20%           | $error       |
| edit_cmd      | (none)      | $surface 80%         | $text-muted  |
| open_first    | (none)      | $surface 80%         | $text-muted  |
| open_url      | (none)      | $surface 80%         | $text-muted  |

### Tests (4)

- `test_action_chip_row_mounts_one_label_per_action` — 3 actions → 3 Labels
- `test_action_chip_copy_body_has_copy_class` — Label for `copy_body` carries `-copy`
- `test_action_chip_copy_err_has_error_class` — Label for `copy_err` carries `-error`
- `test_action_chip_text_format` — Label text == `" [c] copy body "` (bracketed hotkey, space, label, padded)

---

## B2 — Static ToolBlock never activates existing stderr slot; left-border absent

### Problem

`ToolBodyContainer` (`_header.py:883`) already provides a dedicated stderr slot:
- `Static("", classes="--stderr-tail")` yielded in `compose()` (line 921)
- `set_stderr_tail(tail)` method (line 984) that activates/deactivates the slot
- DEFAULT_CSS (lines 893-900): `.--stderr-tail { color: $error 80%; padding: 0 2; display: none; }`

The **streaming/completion path** (`_completion.py:521-524`) already calls
`body.set_stderr_tail(summary.stderr_tail or None)` when a result arrives.

The **static `ToolBlock`** path (`_block.py`) never calls `set_stderr_tail()` on `self._body` —
even when `self._summary.stderr_tail` is non-empty. The slot exists in the DOM but is never
activated, so stderr is silently dropped for static blocks.

Additionally, the `.--stderr-tail` CSS has no left-border indicator — only `color: $error 80%`.

### Fix

**Part A — Call `set_stderr_tail` in `ToolBlock.on_mount`** (`tool_blocks/_block.py`).

No new widget class needed. In `ToolBlock.on_mount`, after `_render_body()`, delegate to the
existing slot (combined with B1's ActionChipsRow mounting):

```python
def on_mount(self) -> None:
    self._render_body()
    if self._summary is not None:
        self._body.set_stderr_tail(self._summary.stderr_tail or None)
        if self._summary.actions:
            self._body.mount(ActionChipsRow(self._summary.actions))
    if not self._header.collapsed:
        self._body.add_class("expanded")
```

**Part B — Add left-border to `.--stderr-tail` CSS** (`_header.py:893`, `ToolBodyContainer.DEFAULT_CSS`).

Update the existing rule in `ToolBodyContainer.DEFAULT_CSS`:

```tcss
/* _header.py — ToolBodyContainer.DEFAULT_CSS, replace .--stderr-tail rule */
ToolBodyContainer .--stderr-tail {
    height: auto;
    max-height: 8;
    display: none;
    color: $error 80%;
    border-left: thick $error 60%;
    padding: 0 1;   /* was: 0 2 — narrowed to seat flush after border */
}
```

No `hermes.tcss` change needed — this CSS lives in `ToolBodyContainer.DEFAULT_CSS` only.

### Behavior table

| content                   | mechanism                      | visual                                     |
|---------------------------|--------------------------------|--------------------------------------------|
| stdout / normal output    | CopyableRichLog                | no background                              |
| stderr tail (static path) | `set_stderr_tail()` on `_body` | $error 80% text + left-border after Part B |
| stderr tail (streaming)   | existing `_completion.py` call | same (both share ToolBodyContainer slot)   |
| error chip in header      | (header, unchanged)            | inline chip                                |

### Tests (3)

- `test_stderr_tail_activated_when_summary_has_stderr` — `summary.stderr_tail="boom"` → `ToolBodyContainer .--stderr-tail` has class `--active`
- `test_stderr_tail_not_activated_when_empty` — `summary.stderr_tail=""` → `--stderr-tail` widget lacks `--active`
- `test_no_stderr_call_when_no_summary` — `ToolBlock` without `summary=` → `set_stderr_tail` never called (assert via mock)

---

## B3 — Collapsed body duplicates header info in five rows

### Problem

For a successful `read_file`, the panel currently renders:

```
📄 /home/xush/.../thinking.py   √ 23.0kb   0.9s     ← ToolHeader (row 0)
completed 10s ago                                   ← ToolBodyContainer .--microcopy (row 1)
23.0kb                                              ← FooterPane._content chip display (row 2)
📄 thinking.py                                      ← FooterPane._artifact_row (row 3)
[o] open first  [c] copy body                       ← FooterPane._action_row (row 4)
```

Sources of each duplicate row:
- **Row 1** ("completed Ns ago"): `StreamingToolBlock.set_age_microcopy` (`_streaming.py:618`),
  called by `ToolPanel._tick_age` (`_completion.py:140`). Updates the `--microcopy` `Static` in
  `ToolBodyContainer` every 10/60/300 s after completion.
- **Row 2** ("23.0kb"): `FooterPane._render_footer` reading `ResultSummaryV4.chips` and rendering
  each chip as a styled text span in `FooterPane._content` `Static`. The header already carries
  `size_str` in `_primary_hero`; rendering it again as a chip is redundant.
- **Row 3** ("📄 thinking.py"): `FooterPane._rebuild_artifact_buttons` mounting
  `_ArtifactButton(label=basename)` in `FooterPane._artifact_row`. The header already shows the
  full path.
- **Row 4** (actions): `FooterPane._rebuild_action_buttons` (`_footer.py:622`) — these are already
  rendered as styled `Button` chips via `format_chip()`. They are NOT replaced by B1.
  `ActionChipsRow` (B1) adds action display only to the **static `ToolBlock`** path, which currently
  has none. The `FooterPane` action system remains unchanged.

Rows 1–3 are pure chrome. Header already carries path, size, duration, status glyph.

### Fix

Delete body rows that duplicate header. Body should contain **only**:

1. Secondary args row (if present) — currently from `_secondary_args_text`
2. Actual content (diff hunks / search results / shell output / etc.)
3. Stderr block (B2)
4. Action chips row (B1)
5. OmissionBar (if truncated)

Targeted fixes per source:

**Row 1 — Delete age microcopy** (`tool_blocks/_streaming.py` + `tool_panel/_completion.py`):

```python
# _streaming.py — remove set_age_microcopy entirely (actual: line 1037)
# Before:
def set_age_microcopy(self, text: str) -> None:
    if not self._completed:
        return
    ...  # entire method deleted

# _completion.py — remove the tick_age body microcopy update (actual: lines 155–157):
# Before:
if hasattr(block, "set_age_microcopy"):
    from ._footer import _format_age
    block.set_age_microcopy(_format_age(elapsed))
# After: remove these 3 lines; the _tick_age method itself can remain for future use
```

**Row 2 — Suppress size chip duplication** (`tool_panel/_footer.py:_render_footer`):

In `FooterPane._render_footer`, skip chips whose text already appears in
`header._primary_hero`. Simplest guard: if `summary.primary` starts with `"✓"` and a chip's text
is a substring of that primary string, mark it as promoted (already shown). Pass the matched
chip texts in `promoted_chip_texts` to `update_summary_v4`.

```python
# _completion.py:set_result_summary — compute promoted set before passing to footer
promoted = frozenset()
if summary.primary:
    promoted = frozenset(
        c.text for c in summary.chips if c.text in summary.primary
    )
self._footer_pane.update_summary_v4(summary, promoted_chip_texts=promoted)
```

**Row 3 — Suppress artifact row when header shows path** (`tool_panel/_footer.py`):

In `FooterPane._rebuild_artifact_buttons`, if `summary.artifacts` has exactly one file artifact
AND `header._full_path` matches its `path_or_url`, skip mounting artifact buttons (header already
links the file).

```python
# _footer.py:_rebuild_artifact_buttons — guard
block = getattr(getattr(self, "parent", None), "_block", None)
header = getattr(block, "_header", None)
header_path = getattr(header, "_full_path", None)
if (
    header_path
    and len(summary.artifacts) == 1
    and summary.artifacts[0].kind == "file"
    and summary.artifacts[0].path_or_url == header_path
):
    self.remove_class("has-artifacts")
    return
```

Rationale: if the user wanted this level of detail, they would expand. Collapsed == signal only.

### Behavior table

Note: `ToolBodyContainer` has `display: none` by default and `display: block` only when
class `.expanded` is applied. "Body visible" = `.expanded` class present.

| state                          | body visible | rows in ToolBodyContainer when expanded             |
|--------------------------------|--------------|-----------------------------------------------------|
| collapsed (body hidden)        | no           | n/a — body not in layout                            |
| expanded, no content (read)    | yes          | action chips row only (from ActionChipsRow — B1)    |
| expanded, with content         | yes          | content log + action chips                          |
| expanded, with error           | yes          | content log + stderr block + action chips           |
| expanded, secondary args       | yes          | args row + content + chips                          |

### Tests (5)

- `test_body_omits_completed_ago_row` — read_file panel → no widget with text matching `"completed"`
- `test_body_omits_duplicate_size_row` — header shows `23.0kb` → no separate size Static in body
- `test_body_omits_duplicate_basename_row` — header shows path → no basename-only Static in body
- `test_body_renders_args_row_when_present` — tool with secondary args → args row present
- `test_body_renders_stderr_and_actions_on_error` — error panel → stderr block + actions, no chrome dup

---

## B4 — Filename in body colored $warning (orange), misreads as warning

### Problem

**Verification required before implementation.** The `header_label_v4` function in `_shared.py`
(PATH branch, lines 384–408) currently uses `style="bold underline"` for basename — no explicit
color token. The static `ToolBlock._block.py` body has no separate filename row (B3 already
eliminates it). However, the following may still produce an orange tint:

- A skin file declaring `$tool-fname` or `$file-title` mapped to `$warning`/amber
- A body renderer writing the filename with a `$warning` Rich style before it reaches the log

**Action: before implementing, grep skins and body renderers:**
```
grep -r "tool-fname\|file-title\|warning.*fname\|fname.*warning" ~/.hermes/hermes-agent/hermes_cli/tui/skins/
grep -rn "warning" hermes_cli/tui/body_renderers/ | grep -i "path\|fname\|file"
```

### Fix

If any skin ships a `$tool-fname` / `$file-title` var mapped to `$warning`, retint to `$text`:

```tcss
/* hermes.tcss — if variable exists */
$tool-fname: $text;          /* was: $warning */
```

If no such variable exists, this fix is a no-op (no change needed). Still write the guard tests
to prevent regression if a skin adds it later.

Error-state filename is handled separately (header flash style already uses `$error`).

### Behavior table

| tool state     | basename color       |
|----------------|----------------------|
| running        | $text                |
| success        | $text                |
| error          | $error               |
| focused        | bold $accent         |

### Tests (2)

- `test_filename_default_text_color` — build a success-state `ToolBlock` for a FILE tool; call
  `app.get_css_variables()["text"]` to get the resolved `$text` color; inspect the `Rich` `Style`
  on the basename segment of `ToolHeader._header_label.render()` and assert its `color` matches
  the resolved `$text` value (i.e., no `$warning` or amber token leaking in).
- `test_filename_error_uses_error_color` — same but set tool state to `ERROR`; assert basename
  segment `color` matches resolved `$error`.

---

## B5 — `[Hint: Results truncated...]` prose in body

### Problem

`search_result_v4` / grep tool output contains the literal string:

```
[Hint: Results truncated. Use offset=50 to see more, or narrow with a more specific pattern or file_glob.]
```

Dumped as a prose line inside the tool body. 90+ chars of raw English. Should be OmissionBar or a `truncated` chip.

### Fix

**1. Detect the hint at parse time in `tool_result_parse.py` search/generic parsers.**

```python
_TRUNC_HINT_RE = re.compile(
    r"\[Hint:\s*Results truncated\.\s*Use offset=(\d+)\s*to see more[^\]]*\]",
    # No re.DOTALL: the hint is always a single line. [^\]]* avoids cross-bracket
    # over-matching if two [...] blocks appear on separate lines in the same output.
)

def _strip_truncation_hint(text: str) -> tuple[str, int | None]:
    m = _TRUNC_HINT_RE.search(text)
    if not m:
        return text, None
    offset = int(m.group(1))
    cleaned = _TRUNC_HINT_RE.sub("", text).rstrip()
    return cleaned, offset
```

**2. In `search_result_v4` (and `generic_result_v4` for defence-in-depth):**

After the existing `raw = _raw_str(ctx.complete.raw_result)` line, add hint extraction:

```python
raw = _raw_str(ctx.complete.raw_result)
raw, trunc_offset = _strip_truncation_hint(raw)
chips: list[Chip] = []
if trunc_offset is not None:
    chips.append(Chip(f"+{trunc_offset} more", "count", "warning"))
```

(`ParseContext` has no `output_raw` field — access raw via `_raw_str(ctx.complete.raw_result)`.)

**3. Add an "offset" action so the user can re-query:**

```python
if trunc_offset is not None:
    actions.append(Action(
        label=f"load +{trunc_offset}",
        hotkey="m",
        kind="retry",
        payload=str(trunc_offset),
    ))
```

(`"m"` for "more"; `m` is NOT currently bound in `ToolPanel.BINDINGS` in `tool_panel/_core.py`
— confirmed safe. Check the full list: enter, y, Y, c, C, H, I, u, o, e, p, +, -, *, r, E, O,
f, j, k, J, K, <, >, f1, P, x, ?.)

### Behavior table

| raw output                        | parsed body         | chip emitted       | action emitted      |
|-----------------------------------|---------------------|--------------------|---------------------|
| output + `[Hint: ... offset=50]`  | output (no hint)    | `+50 more` warning | `load +50` hotkey m |
| output without hint               | output              | none               | none                |
| hint only, no preceding output    | empty body          | `+50 more`         | `load +50`          |

### Tests (4)

- `test_strip_truncation_hint_extracts_offset` — regex returns `(cleaned, 50)` for sample
- `test_strip_truncation_hint_no_match` — no hint → `(text, None)`
- `test_search_parser_emits_truncated_chip` — input with hint → `ResultSummaryV4.chips` includes `("+50 more", "count", "warning")`
- `test_search_parser_emits_more_action` — input with hint → Action with hotkey `"m"`, kind `"retry"`, payload `"50"`

---

## B6 — Markdown HR (underscores) leaks into tool body

### Problem

Between search body and `2 matches` footer, a row of `____________________...` appears. The source
depends on the rendering path — see mechanism clarification below.

### Fix

**Mechanism clarification:** `CopyableRichLog` in `ToolBodyContainer` already sets
`markup=False, highlight=False, wrap=False` (`_header.py:687`), so Rich markup cannot produce HRs
via the log widget itself. If HRs appear, they come from one of:

- ANSI escape codes generated by `agent.rich_output.apply_block_line` before content is written
  to the log. The `StreamingBlockBuffer` in `response_flow.py` calls `apply_block_line` for prose
  lines. If tool body text passes through `ResponseFlowEngine.process_line` instead of being
  written directly, setext `___` / `---` patterns are converted to ANSI-styled rules.
- The `body_renderers/search.py` `build_rule()` call (`_grammar.py:140`) which renders
  `─ ─ ─` dividers between search groups. These look like HRs but are intentional separators.

**Fix:**

**1. For the accidental HR path** (tool output routed through `apply_block_line`): verify tool
result content does NOT go through `ResponseFlowEngine.process_line`. In `_streaming.py`, lines
are written directly via `append_line` → `CopyableRichLog.write_with_source`. This path is safe.
In the static `ToolBlock` path, lines come pre-rendered from the caller — confirm the rendering
pipeline does not call `apply_block_line` on tool body content.

**2. For the search renderer separators**: these are intentional and should be kept. However,
if `build_rule()` emits `___`-style ASCII instead of `─` Unicode, update it to always use the
Unicode horizontal rule glyph so it doesn't visually bleed with content underscores.

**3. As a defensive catch-all**, strip setext HR patterns (`^_{3,}\s*$` and `^-{3,}\s*$`) from
`plain_lines` before they reach `CopyableRichLog.write_with_source` in `_render_body()`:

```python
# _block.py:_render_body — strip HR patterns from plain content
import re
_HR_RE = re.compile(r'^[-_]{3,}\s*$')

for styled, plain in zip(self._lines, self._plain_lines):
    if _HR_RE.match(plain.strip()):
        continue  # suppress bare HR lines in tool body
    rl.write_with_source(Text.from_ansi(styled), plain)
```

**Scope caveat:** `---` and `___` suppression applies only in `_render_body()` (the static `ToolBlock`
path). Tool output occasionally contains these as YAML front-matter separators or CLI help
decorators. Suppression is acceptable here because: (a) tool body logs are informational summaries,
not raw file viewers; (b) the StreamingBlockBuffer / prose path is NOT touched by this regex, so
YAML content shown via `process_line` is unaffected. If a tool is specifically a YAML/markdown
viewer, the body renderer for that tool type (if any) would bypass `_render_body` entirely.

### Behavior table

| input line in tool body | rendered                        |
|-------------------------|---------------------------------|
| `___________________`   | literal underscores (no HR)     |
| `---`                   | literal dashes (no HR)          |
| regular content         | unchanged                       |

### Tests (3)

- `test_tool_body_underscores_not_rendered_as_hr` — body contains `"___________"` → log output contains same literal text, no block HR
- `test_tool_body_dashes_not_rendered_as_hr` — body contains `"---"` → literal
- `test_response_flow_prose_hr_still_works` — outside tool body, `"---"` still produces HR (regression guard)

---

## B7 — Empty body padding inside search panel

### Problem

`searched · 2 patterns` panel body shows two blank rows between content and `[e] edit cmd` action. Excess `margin-top` / blank static / post-content separator.

### Fix

Audit `_block.py` body compose for:

- `Static("")` or `Static(" ")` used as spacer
- `margin-top` on the action chips row (B1 sets `margin-top: 1`; if compose also adds a blank row, remove one)
- Trailing blank line in `CopyableRichLog` from the parser (strip trailing whitespace from `output_raw` in parser)

Target: max one blank row between content and action chips.

Strip trailing blank lines before writing to the log in `_block.py:_render_body`:

```python
# _block.py:_render_body — trim trailing blank plain_lines
while self._plain_lines and not self._plain_lines[-1].strip():
    self._plain_lines.pop()
    if self._lines:
        self._lines.pop()
# then proceed with the existing for loop
```

`self._plain_lines` and `self._lines` are `list` (assigned via `list(...)` in `__init__`), so
`.pop()` is safe. **Important:** `_render_body` permanently truncates the backing lists via `pop()`.
It is called from two sites: (1) `on_mount` — on the original lists; (2) `refresh_skin()` (`_block.py:382`)
— which reassigns `self._lines = list(lines)` and `self._plain_lines = list(plain_lines)` before
calling `_render_body`, so the pop operates on freshly-assigned lists each time. No corruption risk
from either call site. After the pop, `copy_content()` (`_block.py:344`) falls back to
`"\n".join(self._plain_lines)` when `_rendered_plain_text` is empty (the default for non-swapped
blocks), so the trimmed list is what gets copied — stripping trailing blanks from copy output is
correct and expected.

TCSS: `ActionChipsRow` has `margin-top: 1`; no extra padding row needed beyond that.

### Behavior table

| body state                  | rows between content and action chips |
|-----------------------------|----------------------------------------|
| content ending with `\n\n`  | 1                                      |
| content with trailing data  | 1                                      |
| empty content, actions only | 0 (no content log mounted)             |

### Tests (3)

- `test_no_double_blank_before_actions` — content ending `"...foo\n\n\n"` → exactly 1 row gap
- `test_empty_content_no_log_mounted` — no body content → `CopyableRichLog` not mounted
- `test_trailing_newlines_stripped` — content `"a\nb\n\n"` → log contains `"a\nb"` only

---

## B8 — File icon rendered twice per panel

### Problem

FILE-category panels show the file icon in two places:

1. Header: `📄 /home/.../thinking.py` (left of path)
2. Body: `📄 thinking.py` (standalone basename row)

B3 deletes the basename row, which removes the second icon. This item is effectively a sub-consequence of B3; kept in the spec for test coverage.

### Fix

Covered by B3 body-row deletion. Add explicit test below.

### Tests (2)

- `test_file_icon_rendered_once_per_panel` — construct a `ToolBlock` for a FILE tool; after mount,
  assert `panel.query_one(ToolHeader)._tool_icon == "📄"` (icon present in header); then walk
  `panel.query_one(ToolBodyContainer).query("*")` and assert no descendant's
  `str(widget.render())` contains `"📄"` (icon absent from body).
- `test_file_icon_in_header_not_body` — same setup; `icon = panel.query_one(ToolHeader)._tool_icon`;
  assert `icon != ""`; iterate `panel.query_one(ToolBodyContainer).query(Static)` and assert
  `str(w.render()).count(icon) == 0` for all `w`.

---

## B9 — TCSS + parser regressions

### Guard tests (2)

- `test_action_chip_hotkey_uniqueness_post_m` — import `ToolPanel.BINDINGS` from `tool_panel/_core.py`; assert `"m"` not in `{b.key for b in ToolPanel.BINDINGS}`; also assert no collision among `search_result_v4` actions (c, o, p, e, m) and no duplicate hotkeys within the returned action tuple.
- `test_header_label_contract_unchanged` — construct a minimal `spec` object (using `SimpleNamespace` or a real `ToolSpec` instance) and an `args` dict for `tool_name="read_file"`, then call `header_label_v4(spec, args, full_label="/tmp/foo.py", full_path="/tmp/foo.py", available=80)`; serialize the returned `Text` object to `str(result)` and assert it equals a hardcoded expected string literal embedded in the test. This is a plain string-equality assertion, not a snapshot framework. The expected string is written once at test authoring time and re-verified on every run. `header_label_v4` is defined in `tool_blocks/_shared.py:370`.

---

## Implementation order

1. **B5 first** — parser-level hint extraction in `tool_result_parse.py`. Pure data change; no UI
   dependencies. Lands chips + action data that B1 will consume.
2. **B6** — HR suppression in `_block.py:_render_body`. Defensive; verify ANSI pipeline first then
   add the `_HR_RE` guard. No cross-fix dependencies.
3. **B3a — age microcopy** — delete `set_age_microcopy` from `_streaming.py` + remove the 3-line
   call in `_completion.py:_tick_age`. Small, isolated, no dependencies.
4. **B2 — stderr activation** — call `set_stderr_tail()` in `ToolBlock.on_mount`; update
   `ToolBodyContainer .--stderr-tail` DEFAULT_CSS to add left-border. Both changes are in
   `_header.py`; no `hermes.tcss` edit needed.
5. **B1 — action chips** — add `ActionChipsRow` to `_block.py`; replace `BodyFooter` in all body
   renderers. Depends on nothing; B5's `load +N` action is consumed here.
6. **B3b — chip/artifact suppression** — promote-chip logic in `_completion.py`; single-artifact
   guard in `_footer.py`. Depends on understanding the header `_full_path` field.
7. **B7 (blank-row cleanup)** — after B1-B3 land, audit spacing; `rstrip` content before write,
   tune `margin-top`.
8. **B4 (filename color)** — run grep to confirm or deny issue; apply TCSS fix only if variable
   exists. Depends on B3 having removed the body basename row.
9. **B8** — regression tests; land with B3b.
10. **B9** — guard tests; land last after all other fixes are in.

---

## Test file layout

```python
# tests/tui/test_tool_body_compose.py

class TestB1ActionChipsRow: ...          # 4 tests
class TestB2StderrTailActivation: ...    # 3 tests
class TestB3BodyDeduplication: ...       # 5 tests
class TestB4FilenameColor: ...           # 2 tests
class TestB5TruncationHintExtraction: ...# 4 tests
class TestB6MarkdownHRSuppression: ...   # 3 tests
class TestB7BlankRowCleanup: ...         # 3 tests
class TestB8FileIconSingleton: ...       # 2 tests
class TestB9Regressions: ...             # 2 tests
# Total: 28 tests
```

All tests use targeted mocks + `run_test` / `Pilot` for the widget-compose tests. Use `app.pilot.pause()` only where mount-time assertions require DOM settling. No full app boot.

---

## Out of scope

- Overall skin palette retuning — handled in `project_skin_palette_spec.md` and hermes-skin skill.
- Accent bar rail reintroduction — deleted deliberately in nuclear pass; this spec does not revive it.
- Header layout — only B4 (filename color) touches the header; label format and chips are owned by `_header.py` and not in scope here.
- ToolGroup header — `GroupHeader` composition is covered by HIGH/MEDIUM specs; body compose fixes apply only to individual `ToolBlock`.
