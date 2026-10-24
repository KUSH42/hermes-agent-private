# TUI Footnotes & Source Citations

**Status:** Spec v2
**Priority:** P2
**Branch:** `feat/textual-migration`
**Depends on:** response_flow.py (existing), agent/rich_output.py (existing)
**Blocks:** nothing
**Tests targeted:** ~22

---

## 1. Problem

The model frequently uses Pandoc-style footnotes in structured answers
(`[^1]` inline + `[^1]: definition` block). Currently:

- `[^1]` references are passed through as literal text — looks like broken markup.
- `[^1]: text` definition lines are also passed through literally, polluting the output.
- Web-search responses include URLs in tool results but no formatted citation section.

Both degrade the reading experience without being clearly wrong.

---

## 2. Goals

1. Render `[^N]` inline references as Unicode superscripts (`¹`, `²`, etc.).
2. Suppress footnote definition lines from the main text stream.
3. Render a clean "Footnotes" section at end-of-turn when definitions exist.
4. URLs inside footnote defs are hyperlinked via existing URL detection.
5. Streaming-safe: inline markers render immediately; definitions are collected.
6. Plain-text copy includes footnote section (for clipboard).

Out of scope (Phase B):
- Alphanumeric labels `[^label]` — only numeric labels for now.
- Citation chips from tool results — see Phase B notes in §8.
- Hover/inline popup to preview footnote text.
- Bidirectional back-links from footnote def to reference site.

---

## 3. Architecture

```
agent/rich_output.py
  apply_inline_markdown()           ← detect [^N] refs → superscript text
  _FOOTNOTE_REF_RE                  ← new module-level compiled regex
  _SUP_TABLE, _to_superscript()     ← digit → Unicode superscript

hermes_cli/tui/response_flow.py
  _FOOTNOTE_DEF_RE                  ← module-level regex (used only here)
  ResponseFlowEngine.__init__       ← _footnote_defs, _footnote_order, _footnote_def_open
  ResponseFlowEngine.process_line() ← swallow [^N]: definition lines (NORMAL state only)
  ResponseFlowEngine.flush()        ← render footnote section at end-of-turn
  ResponseFlowEngine._render_footnote_section()  ← format + write the section
  ReasoningFlowEngine.__init__      ← must also init the three footnote attrs
  ReasoningFlowEngine._render_footnote_section() ← no-op override (no footnotes in reasoning)

hermes_cli/tui/theme_manager.py
  COMPONENT_VAR_DEFAULTS            ← add "footnote-ref-color": "#888888"

hermes_cli/tui/hermes.tcss
  $footnote-ref-color               ← new TCSS variable declaration
```

No widget changes. No new files. All changes are in the existing render pipeline.

---

## 4. Superscript Conversion

**File:** `agent/rich_output.py` (near the top, alongside other module-level constants)

```python
# Footnote inline reference regex — used in apply_inline_markdown
_FOOTNOTE_REF_RE = re.compile(r'\[\^(\d{1,4})\]')

_SUP_TABLE = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _to_superscript(n: str) -> str:
    """'12' → '¹²'  (each digit mapped individually)."""
    return n.translate(_SUP_TABLE)
```

`_FOOTNOTE_DEF_RE` is NOT defined here — it is only used in `response_flow.py`
and should be defined there at module level (see §6).

Limit to 4-digit labels to avoid false positives like `[^10000]`. In practice
the model never generates 5-digit footnote numbers.

---

## 5. Inline Reference Rendering

**File:** `agent/rich_output.py`, `apply_inline_markdown()`

`apply_inline_markdown` returns `str` (ANSI-decorated string). The function
already starts with an early-exit guard:

```python
if "\x1b" in line:
    return line
```

Add the footnote substitution **before this guard** so it also fires on
heading lines that `apply_block_line` has already ANSI-decorated. The
substitution is a pure character replacement (`[^1]` → `¹`) that is safe to
apply regardless of existing ANSI codes:

```python
def apply_inline_markdown(line: str, reset_suffix: str = "", ref_map=None) -> str:
    # Footnote references: must run before the \x1b early-exit guard so that
    # refs inside ANSI-decorated headings are also converted.  Safe because
    # [^N] never appears inside ANSI CSI sequences.
    line = _FOOTNOTE_REF_RE.sub(
        lambda m: _to_superscript(m.group(1)),
        line,
    )

    if "\x1b" in line:
        return line

    # ... existing passes (Step 0 HTML wrappers, Step 1 code protect, etc.) ...
```

Since `_to_superscript` converts the entire `[^N]` token (bracket+caret+digits)
to plain Unicode superscripts, later passes — including the link regex
`_MD_LINK_RE` — never see the `[^1]` token. This prevents any risk of the
link parser treating `[^1]` as a broken `[text](url)` reference.

**Plain-text:** Superscript characters are already Unicode plain text.
No special handling needed for the clipboard copy path.

---

## 6. Definition Line Detection and Suppression

**File:** `hermes_cli/tui/response_flow.py`

### 6.0 Module-level constant (new)

Add alongside other module-level regexes at the top of the file:

```python
# Footnote definition line — detected and suppressed in NORMAL state
_FOOTNOTE_DEF_RE = re.compile(r'^\s*\[\^(\d{1,4})\]:\s*(.*)')
```

### 6.1 State added to `ResponseFlowEngine.__init__`

```python
# Footnote collection — populated during streaming; rendered at end-of-turn.
self._footnote_defs: dict[str, str] = {}   # label → definition text
self._footnote_order: list[str] = []       # labels in order of first definition
self._footnote_def_open: str | None = None  # label of continuation-in-progress
```

### 6.2 Detection in `process_line()`

The existing `process_line` uses a state machine with `self._state` ∈
`{"NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"}`. Footnote
definition detection only applies in `NORMAL` state — code blocks pass through
verbatim via the existing `IN_CODE` branch, which already returns before
reaching any NORMAL-state logic.

Insert the footnote check as the **first sub-check** inside the
`if self._state == "NORMAL":` block, before the existing
`was_pending_code_intro` / `intro_candidate` / fence-detection logic:

```python
if self._state == "NORMAL":
    # --- Footnote definition detection (first, before all other NORMAL checks) ---
    m = _FOOTNOTE_DEF_RE.match(raw)
    if m:
        label, body = m.group(1), m.group(2).strip()
        if label not in self._footnote_defs:
            self._footnote_order.append(label)
        self._footnote_defs[label] = body  # last definition wins for duplicates
        self._footnote_def_open = label
        return  # do not render this line

    # Multi-line continuation (4-space or tab indent after an open def):
    if self._footnote_def_open and (raw.startswith("    ") or raw.startswith("\t")):
        self._footnote_defs[self._footnote_def_open] += " " + raw.strip()
        return
    # Any other non-continuation line closes the open def:
    self._footnote_def_open = None

    # ... existing NORMAL-state logic (intro_candidate, was_pending_code_intro,
    #     fence detection, indented code, source-like lines, etc.) ...
```

Rationale for "last definition wins": consistent with how reference links work
in the existing code (`ref_map` is built top-to-bottom).

### 6.3 Multi-line definitions

CommonMark allows continuation lines indented by 4+ spaces:
```
[^1]: First line
    Continuation line.
```

This is handled by the `_footnote_def_open` flag shown in §6.2 above.
A continuation is only recognized when:
1. The previous def-detection or continuation check set `_footnote_def_open`.
2. The current line starts with 4 spaces or a tab.
3. We are still in `NORMAL` state (any code fence automatically closes the
   open def since `IN_CODE` lines never reach this code).

---

## 7. End-of-Turn Footnote Section

**File:** `hermes_cli/tui/response_flow.py`, `ResponseFlowEngine.flush()`

Call `_render_footnote_section()` at the **end** of `flush()`, after
`_flush_block_buf()` has emitted all pending prose:

```python
def flush(self) -> None:
    # ... existing flush logic (code-block close, pending_source_line,
    #     _flush_block_buf) — unchanged ...
    self._render_footnote_section()
    self._footnote_defs.clear()
    self._footnote_order.clear()
    self._footnote_def_open = None
```

### 7.1 Section renderer

```python
def _render_footnote_section(self) -> None:
    from agent.rich_output import apply_inline_markdown, _to_superscript
    if not self._footnote_defs:
        return

    self._sync_prose_log()  # ensure _prose_log points to current section

    # Thin separator — same dim style used by _emit_rule for HR lines
    sep = Text("─" * 40, style="dim")
    self._prose_log.write_with_source(sep, "─" * 40)

    ref_style = self._skin_vars.get("footnote-ref-color", "dim")

    for label in self._footnote_order:
        body = self._footnote_defs.get(label, "")
        sup = _to_superscript(label)
        # apply_inline_markdown returns an ANSI str; convert to Rich Text
        styled_body = Text.from_ansi(apply_inline_markdown(body))
        line = Text()
        line.append(sup + " ", style=ref_style)
        line.append_text(styled_body)
        plain = sup + " " + body  # plain text for clipboard copy
        self._prose_log.write_with_source(line, plain)
```

Key points:
- `apply_inline_markdown` returns `str`, not `Rich.Text`; `Text.from_ansi()`
  converts it before `append_text()`.
- `self._skin_vars.get("footnote-ref-color", "dim")` looks up the registered
  component variable (see §7.2); falls back to `"dim"` if skin doesn't set it.
- Both separator and footnote lines go through `write_with_source` so they
  appear in `_plain_lines` and are included in clipboard copy.
- `_sync_prose_log()` is called first — same pattern as `_emit_rule()` — so
  the section always lands in the current prose section, not a stale one.

### 7.2 Skin variable

Two places must be updated for the new color variable:

**`hermes_cli/tui/theme_manager.py`** — add to `COMPONENT_VAR_DEFAULTS`:
```python
# Footnote superscript marker color (in _render_footnote_section)
"footnote-ref-color": "#888888",
```

**`hermes_cli/tui/hermes.tcss`** — declare the TCSS variable:
```css
/* Footnote superscript marker */
$footnote-ref-color: #888888;
```

The TCSS declaration is required: Textual raises a parse-time error if a `$var`
name referenced in CSS is not declared in the `.tcss` file.
(See gotcha: `reference_tcss_variable_gotcha.md`.)

### 7.3 ReasoningFlowEngine

`ReasoningFlowEngine` subclasses `ResponseFlowEngine` but has its own
`__init__` that **does not call `super().__init__()`** — it duplicates all
state assignments manually. Without explicit initialization, accessing
`self._footnote_defs` in an inherited `process_line` call would raise
`AttributeError`.

Add the three footnote attrs to `ReasoningFlowEngine.__init__`:
```python
# Footnote state — mirrored from ResponseFlowEngine.__init__;
# _render_footnote_section is overridden to no-op below.
self._footnote_defs: dict[str, str] = {}
self._footnote_order: list[str] = []
self._footnote_def_open: str | None = None
```

Override `_render_footnote_section` in `ReasoningFlowEngine` to gate on the
`_reasoning_rich_prose` app attribute (default `True` — enabled; set `False`
to suppress footnotes in reasoning):

```python
def _render_footnote_section(self) -> None:
    if not getattr(self._panel.app, "_reasoning_rich_prose", True):
        return
    super()._render_footnote_section()
```

`_reasoning_rich_prose` is wired from `display.reasoning_rich_prose` in
`config.py` (default `True`). Setting it to `False` keeps the reasoning
panel clean. See Phase B spec (`tui-citations-sourcesbar-spec.md`) for the
matching citations gate and the `cli.py` wiring.

---

## 8. Phase B — Source Citations (DONE 2026-04-20)

Implemented. Full spec at `/home/xush/.hermes/tui-citations-sourcesbar-spec.md` (v2).
Summary retained below for context.

**Use case:** The model performs a web search, reads several pages, then writes
a response citing sources. The citations should appear in a dedicated "Sources"
section (distinct from footnotes) with clickable URLs and a favicon or domain
badge.

**Proposed format (model-side):**
```
[CITE:1 Title of page — https://example.com/article]
```

This is a TUI-only tag the system prompt would teach the model to emit. It does
not conflict with any existing Markdown syntax.

**TUI treatment:**
- `[CITE:N ...]` lines suppressed from main output.
- A separate "Sources" bar mounted below the response widget (not inline).
- Each source chip: `[1] domain.com — Title` (clickable, opens browser).
- Source chips share the URL-click infrastructure from the existing
  `ContextMenu → open_browser` path.

**Estimate:** 2–3 sessions; requires: `_CITE_RE` in rich_output.py, new
`SourcesBar` widget in widgets.py, system-prompt injection, 20+ tests.

---

## 9. Implementation Phases

### Phase A — Footnote rendering (this spec)

1. `_FOOTNOTE_REF_RE`, `_SUP_TABLE`, `_to_superscript` in `agent/rich_output.py`.
2. `apply_inline_markdown` — add superscript substitution pass **before** the
   `if "\x1b" in line:` early-exit guard.
3. `_FOOTNOTE_DEF_RE` at module level in `hermes_cli/tui/response_flow.py`.
4. `ResponseFlowEngine.__init__` — add three footnote attrs.
5. `ResponseFlowEngine.process_line` — footnote def detection + suppression
   as first check inside `if self._state == "NORMAL":`.
6. `ResponseFlowEngine._render_footnote_section()` + hookup in `flush()`.
7. `ReasoningFlowEngine.__init__` — mirror the three footnote attrs.
8. `ReasoningFlowEngine._render_footnote_section` — no-op override.
9. `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` — add `"footnote-ref-color"`.
10. `hermes.tcss` — declare `$footnote-ref-color`.
11. Tests: `tests/tui/test_footnotes.py` (see §10).

### Phase B — Source citations (DONE 2026-04-20)

See §8 above.

---

## 10. Test Plan — `tests/tui/test_footnotes.py` (~22 tests)

### Superscript conversion (3)

- `test_to_superscript_single_digit` — `"1"` → `"¹"`
- `test_to_superscript_multi_digit` — `"12"` → `"¹²"`
- `test_to_superscript_zero` — `"0"` → `"⁰"`

### Inline reference substitution (4)

- `test_inline_ref_replaced_in_apply_inline_md` — `"text[^1]"` → contains `"¹"`
- `test_inline_ref_no_bracket_artifacts` — `"[^1]"` → no `[`, `^`, or `]` in output
- `test_inline_ref_multi_in_one_line` — `"[^1] and [^2]"` → `"¹"` and `"²"`
- `test_inline_ref_does_not_match_non_numeric` — `"[^abc]"` is unchanged
  (Phase A: numeric only)

### Definition line suppression (5)

- `test_def_line_is_suppressed` — `"[^1]: text"` → not emitted; in `_footnote_defs`
- `test_def_line_with_leading_whitespace` — `"  [^1]: text"` → suppressed
- `test_def_line_continuation_suppressed` — continuation line (4 spaces) after def
  is suppressed and appended to def body
- `test_def_line_not_suppressed_inside_fence` — engine in `IN_CODE` state;
  `"[^1]: text"` sent → goes to StreamingCodeBlock, `_footnote_defs` stays empty
- `test_duplicate_def_uses_last` — `[^1]: A` then `[^1]: B` → def body is "B"

### Order tracking (3)

- `test_footnote_order_follows_definition_order` — first def → first in order list
- `test_footnote_order_unchanged_on_duplicate` — second same-label def doesn't
  re-add to order list
- `test_empty_defs_no_section_rendered` — no defs → `_render_footnote_section`
  returns early, nothing written to prose log

### Section rendering (5)

- `test_footnote_section_has_separator` — prose log contains `───` separator
  before defs
- `test_footnote_section_superscript_marker` — `"¹"` appears at start of first
  def line plain text
- `test_footnote_section_body_inline_md_applied` — def with `**bold**` → bold
  ANSI in output
- `test_footnote_section_url_in_def` — def with bare `https://example.com` →
  URL styled (ANSI link color applied)
- `test_footnote_section_multi_defs` — 3 defs → 3 entries in section (separator
  + 3 lines)

### Flush cleanup (2)

- `test_flush_clears_footnote_state` — after `flush()`, `_footnote_defs`,
  `_footnote_order`, and `_footnote_def_open` are all empty/None
- `test_flush_idempotent_second_turn` — second `flush()` call with no footnotes
  in between → no section rendered

---

## 11. Implementation Notes

### Ordering: apply before early-exit guard

The substitution in `apply_inline_markdown` is placed **before** the
`if "\x1b" in line: return line` early-exit guard. This is intentional:

- For prose lines (no existing ANSI): substitution runs, early exit does not
  fire, remaining passes (bold, italic, links, etc.) continue normally.
- For heading lines (already ANSI-decorated by `apply_block_line`): substitution
  runs and correctly converts `[^1]` inside the heading to `¹`, then early
  exit fires (skipping further inline passes, which is correct).

Running BEFORE the guard also eliminates the link-parser risk: `[^1]` is
converted to `¹` before any `_MD_LINK_RE` / `_MD_REF_LINK_*` pass can
attempt to interpret `[^1]` as a broken link.

### No look-behind conflict

`_FOOTNOTE_REF_RE = re.compile(r'\[\^(\d{1,4})\]')` does not conflict with
existing patterns because no current pattern matches `[^…]`. The caret `^`
inside `[…]` appears only in character class negation in raw regex patterns,
not in the parsed markdown text.

### CopyableRichLog plain-text path

`_render_footnote_section` uses `write_with_source(styled, plain)` for every
line it writes (separator and footnote entries). This keeps `_plain_lines`
in sync and ensures the footnote section is included in clipboard copies.
Using bare `write()` instead would bypass `_plain_lines` and break clipboard
copy — do not substitute one for the other.

### Streaming safety

Footnote definitions often appear at the **end** of the model's response, after
the references. This is fine: `[^1]` is converted to `¹` the moment it appears
in the stream (the inline pass runs per-line). The definition is collected when
it arrives. At `flush()`, both reference markers and definitions are already in
their final state.

The only minor visual artifact: if the model writes `[^1]` on line 5 and
`[^1]: text` on line 20, the `¹` appears on line 5 but the footnote section
only renders at turn end. This is identical to how footnotes work in static
Markdown renderers and is not confusing.

### False positive avoidance

Limit `\d{1,4}` (max 4 digits). This prevents matching things like
`[^12345]` that are unlikely footnotes. Scientific notation (`[^10]`) would
match but is correct: `10` is a valid footnote number and would render as `¹⁰`.

### ReasoningFlowEngine subclass invariant

`ReasoningFlowEngine.__init__` does not call `super().__init__()`; it manually
duplicates all parent state. Any new state added to `ResponseFlowEngine.__init__`
MUST also be added to `ReasoningFlowEngine.__init__`, otherwise the inherited
`process_line` will raise `AttributeError` at runtime. This is a pre-existing
architectural constraint of the class pair.

---

## 12. File Changes

| File | Action |
|------|--------|
| `agent/rich_output.py` | Add `_FOOTNOTE_REF_RE`, `_SUP_TABLE`, `_to_superscript`; patch `apply_inline_markdown` (sub before early-exit guard) |
| `hermes_cli/tui/response_flow.py` | Add `_FOOTNOTE_DEF_RE` at module level; footnote state in `ResponseFlowEngine.__init__`; detection + suppression in `process_line`; `_render_footnote_section`; hookup in `flush`; mirror attrs + no-op override in `ReasoningFlowEngine` |
| `hermes_cli/tui/theme_manager.py` | Add `"footnote-ref-color": "#888888"` to `COMPONENT_VAR_DEFAULTS` |
| `hermes_cli/tui/hermes.tcss` | Add `$footnote-ref-color: #888888;` declaration |
| `tests/tui/test_footnotes.py` | NEW — 22 tests |
