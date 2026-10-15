# streaming-md — Block Rendering Width Threading Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** Resize regression — markdown HR rules in the streaming response panel render at the OS-terminal width rather than the owning widget's content region width, producing wrap-overflow or under-fill on resize and on any terminal whose pty width differs from the widget content width.
**Test file:** `tests/tui/test_md_block_resize.py`
**Estimated tests:** 10

---

## Summary

`apply_block_line` in `agent/rich_output.py` sizes its `─` horizontal-rule
string using `shutil.get_terminal_size()` — the OS pty width — rather than
the owning widget's `scrollable_content_region.width`. The widget is narrower
than the terminal (padding, scrollbar), so HRs either overflow into a second
visual row (looking blank) or under-fill (visible gap), depending on the
relative sizes.

This spec threads widget width through `apply_block_line` so the in-progress
streaming line (re-rendered every frame by `LiveLineWidget.render`) and every
fresh commit from `response_flow.py` produces a HR sized to the actual
content region. An AST invariant gate prevents future drift back to
`shutil.get_terminal_size` inside the markdown layer.

Out of scope: re-deriving HRs that are **already committed** to the
`InlineProseLog` when a resize happens — that fights the FM-5 design intent
documented at `widgets/prose.py:358-366` (CopyableRichLog reflow is
intentionally disabled on `InlineProseLog.on_resize`) and requires a
separate concept-doc update. Today, committed HRs remain at their write-time
width until the next session-clear; this spec narrows the window to the
single committed HR rather than the entire streaming response, and is the
prerequisite for a future committed-HR resize spec.

---

## H-MDR-1 — `apply_block_line` HR uses OS terminal width, not widget width

### Problem

`agent/rich_output.py:1412–1417`:

```python
# Horizontal rule
stripped = line.rstrip()
if _MD_HR_RE.match(stripped):
    cols = shutil.get_terminal_size((80, 24)).columns
    hr_ansi = _md_ansi("hr")
    return f"{hr_ansi}{'─' * cols}{_MD_RST_ANSI}"
```

`shutil.get_terminal_size()` returns the OS pty size. The owning widget
(`InlineProseLog` / `LiveLineWidget`) has a smaller content region (padding,
scrollbar, borders). When the in-progress streaming HR is rendered or when
a fresh commit is taken at the current frame, the dash count exceeds the
content region width and visually wraps; the user reads "missing separator".

Same bug class as commit `14210ccea` (banned bare `rich.rule.Rule` in
`body_renderers/*.py` for the same console-width defaulting). The
`apply_block_line` site escaped that sweep because it builds a raw
`'─' * cols` string rather than importing `Rule`.

### Fix

1. Add keyword-only `width: int | None = None` parameter to
   `apply_block_line`. When `width is not None and width > 0`, use it as the
   dash count. When `None` (or non-positive), fall through to
   `shutil.get_terminal_size((80, 24)).columns` — preserves all current
   non-TUI callers (unit tests, batch rendering, the sentinel-check call
   at `agent/rich_output.py:1574`: `return apply_block_line(pending) is pending`).

2. Clamp dash count: `'─' * max(1, cols)` so a zero-result from the
   fallback (impossible from `shutil` but cheap to guard) does not produce
   an empty-row collapse.

3. Update all in-tree callers to pass widget width:

   **`hermes_cli/tui/widgets/renderers.py:594-596`** —
   `LiveLineWidget.render()`. Replace:
   ```python
   block_styled = apply_block_line(buf)
   ```
   with:
   ```python
   region_w = self.scrollable_content_region.width
   if region_w <= 0 and self.size.width > 0:
       region_w = self.size.width
   block_styled = apply_block_line(buf, width=region_w or None)
   ```
   Mirrors the write-path fallback at `renderers.py:252–257`. `or None`
   keeps the legacy `shutil` path during the pre-mount window when both
   region and size widths are 0.

   **`hermes_cli/tui/response_flow.py`** — four call sites: `1743`, `1904`,
   `2592`, `2668`. All four are method bodies on `ResponseFlowEngine`
   holding `self._prose_log`. Replace each:
   ```python
   block_ansi = apply_block_line(<line_var>)
   ```
   with:
   ```python
   w = self._prose_log.scrollable_content_region.width
   if w <= 0:
       w = self._prose_log.size.width
   block_ansi = apply_block_line(<line_var>, width=w or None)
   ```

```python
# agent/rich_output.py — signature
def apply_block_line(line: str, reset_suffix: str = "", *, width: int | None = None) -> str:
    ...
    # Horizontal rule
    stripped = line.rstrip()
    if _MD_HR_RE.match(stripped):
        if width is not None and width > 0:
            cols = width
        else:
            cols = shutil.get_terminal_size((80, 24)).columns
        hr_ansi = _md_ansi("hr")
        return f"{hr_ansi}{'─' * max(1, cols)}{_MD_RST_ANSI}"
```

### Tests (5)

- `test_hr_uses_explicit_width_when_passed` — `apply_block_line("---", width=40)`
  result strip-ANSI'd has exactly 40 `─` characters.
- `test_hr_falls_back_to_terminal_size_when_width_omitted` — monkeypatch
  `shutil.get_terminal_size` → `os.terminal_size((73, 24))`; result has 73 `─`.
- `test_hr_zero_width_routes_to_shutil_fallback` — `apply_block_line("---",
  width=0)` does NOT produce a 0-dash result; it falls through to the
  `shutil.get_terminal_size` branch (monkeypatched to return 77 → result
  has 77 `─`). Verifies the `width > 0` guard.
- `test_hr_width_one_yields_single_dash` — `apply_block_line("---", width=1)`
  returns exactly 1 `─` between ANSI markers. Verifies the `max(1, cols)`
  clamp on the explicit-width branch.
- `test_apply_block_line_width_is_keyword_only` — `inspect.signature(...)`
  asserts `width` lives after the `*` (rejects positional misuse).

---

## M-MDR-2 — `LiveLineWidget.render()` passes no width to `apply_block_line`

### Problem

`hermes_cli/tui/widgets/renderers.py:595`:

```python
block_styled = apply_block_line(buf)        # no width
styled = apply_inline_markdown(block_styled, partial_line=True)
```

This is the in-progress streaming-line render path. Without an explicit
width arg, `apply_block_line` defaults to `shutil.get_terminal_size()` —
the same defect H-MDR-1 fixes upstream.

### Fix

See H-MDR-1, step 3, `renderers.py` block. Listed as a separate issue so it
can be split into its own commit if needed; the actual code change is the
same edit.

### Tests (2)

- `test_live_line_render_passes_region_width` — instantiate `LiveLineWidget`
  with `scrollable_content_region` stubbed so `.width == 64` (use the
  attribute-assignment-on-MagicMock pattern at
  `tests/tui/test_streaming_gaps_ii.py:34` —
  `prose_log.scrollable_content_region.width = 80` against a `MagicMock()`
  instance — adapted to the LiveLineWidget); write `"---"`; assert HR in
  `render()`'s output is 64 `─`.
- `test_live_line_render_falls_back_to_size_width_when_region_zero` —
  `scrollable_content_region.width = 0`, `size.width = 50`; HR is 50 `─`.

---

## L-MDR-3 — AST invariant gate: ban `shutil.get_terminal_size` inside markdown layer

### Problem

Once H-MDR-1/M-MDR-2 land, a future contributor can silently regress by
re-introducing a `shutil.get_terminal_size` call inside the streaming-md
surface. The prior-art `rich.rule.Rule` gate from commit `14210ccea` lives
in `tests/tui/test_regression_recurring_three.py`; that gate is tied to a
single regression. This gate is forward-looking AST hygiene, so it
co-locates in `tests/tui/test_invariants.py`.

Note: `agent/rich_output.py` already has three preexisting
`shutil.get_terminal_size` calls **outside** `apply_block_line` (at lines
461, 710, 2237 — Console code-block sizing and `_number_code_lines`
wrap-width). These are not part of the markdown layer being gated and
must not be flagged.

### Fix

Add `test_shutil_get_terminal_size_banned_in_md_layer` to
`tests/tui/test_invariants.py`. The gate has two arms:

**Arm A — `agent/rich_output.py`:** walk the file's AST; flag any
`shutil.get_terminal_size` reference (`ast.Attribute` or `ast.ImportFrom`)
whose enclosing function is `apply_block_line`, **except** the single
fallback-branch call documented in H-MDR-1. Preexisting calls at lines
461, 710, 2237 live in `to_ansi`, helpers, and `_number_code_lines` — none
are inside `apply_block_line`, so the function-name filter naturally
excludes them. No explicit line allowlist required.

**Arm B — `hermes_cli/tui/response_flow.py`:** walk the file's AST; flag
any `shutil.get_terminal_size` reference anywhere in the module. No
allowlist — this file should never call it.

Implementation: subclass `ast.NodeVisitor` with `_fn_stack: list[str]`
pushed in `visit_FunctionDef` (and `visit_AsyncFunctionDef`) and popped on
exit. In `visit_Attribute` and `visit_ImportFrom`, consult `_fn_stack` to
identify the enclosing function. For Arm A, the gate counts
`shutil.get_terminal_size` references inside `apply_block_line` and
asserts exactly 1 (the documented fallback); >1 means a new call was
added inside the function. For Arm B, the gate asserts the count is 0
across the whole file. Plain `ast.walk` is insufficient — it provides no
parent linkage.

### Tests (3)

- `test_gate_passes_on_clean_tree` — current HEAD (post H-MDR-1) passes.
- `test_gate_fails_on_new_call_in_response_flow` — synthesise an
  `ast.Module` containing `shutil.get_terminal_size()` at top level; gate
  raises `AssertionError` with the offending node's line number.
- `test_gate_allowlists_fallback_in_apply_block_line` — the lone fallback
  call inside `apply_block_line` is not flagged.

---

## Implementation order

1. **H-MDR-1** first — additive signature change. Lands the `width=` kwarg
   and the `max(1, cols)` clamp. No behaviour change at omitted-width
   call sites.
2. **M-MDR-2** second — wires `LiveLineWidget.render()`. Same edit token
   as H-MDR-1's renderers.py block; split for review clarity, can land in
   one commit with H-MDR-1.
3. **L-MDR-3** last — gate is meaningless until call sites are clean.

---

## Test file layout

```python
# tests/tui/test_md_block_resize.py

class TestHMDR1ApplyBlockLineWidth: ...      # 5 tests
class TestMMDR2LiveLineRenderWidth: ...      # 2 tests
class TestLMDR3ASTGate: ...                  # 3 tests
# Total: 10 tests
```

All tests use targeted mocks. The `LiveLineWidget` tests stub
`scrollable_content_region` by attribute assignment on a `MagicMock()`
instance (`.width = N`) per the pattern at
`tests/tui/test_streaming_gaps_ii.py:34`; no full app run required. The AST
gate test parses real files plus a synthetic `ast.Module` for the fail case.

---

## Out of scope

- **Committed-HR resize.** Once a HR has been written to `InlineProseLog`
  via `write_with_source`, it is stored as a Strip whose dash count is
  fixed. On terminal resize, `InlineProseLog.on_resize` deliberately does
  not invoke `_do_reflow` (FM-5 design intent at `widgets/prose.py:358-366`).
  Rewriting committed HRs in place requires either (a) a new in-place
  mutation primitive (the existing `_rewrite_text_at` *appends* a new line,
  it does not rewrite — verified at `prose.py:251-253`), or (b) lifting
  the FM-5 constraint. Both require a separate spec and likely a
  concept-doc revision. This spec narrows the regression to the single
  committed HR (instead of the entire streaming response) and is the
  prerequisite for that follow-up.

- **Bullet / heading collapse at wider widths.** Committed lines are
  written as independent `Text.from_ansi(...)` objects (verified at
  `response_flow.py:1912`); ANSI state does not bleed across them, so
  there is no causal chain from HR overflow to bullet/heading style loss.
  The bullet anomaly visible in the wider screenshot has no pinned cause
  yet. This spec explicitly does not claim to fix it; if it persists after
  H-MDR-1/M-MDR-2 land, open a follow-up spec with a fresh repro.

- **Heading underline / setext heading width**, **blockquote gutter
  resize** — no observed regression; reserve for follow-ups if surfaced.
