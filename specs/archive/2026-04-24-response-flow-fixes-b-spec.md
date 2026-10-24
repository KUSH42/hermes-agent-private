# response_flow.py — Reasoning / Proxy Parity (Spec B)

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** B-1, B-2, B-3, B-5, D-2, D-5, D-6 from `2026-04-24-response-flow-audit.md`
**Landing commit:** `003688ec` — `feat(response-flow): A-1..A-6, B-1..B-3, B-5, C-1+C-2, D-2, D-5, D-6 audit fixes`
**Test file:** `tests/tui/test_response_flow_audit.py` (shared with Spec A; B-* and D-* classes start at line 465)
**Tests landed:** 31 total in that file (B-1: 2, B-2: 1, B-3: 2, B-5: 1, D-5: 2, D-6: 2; D-2: 0 new tests)
**Parent:** `2026-04-24-response-flow-fixes-spec.md` (index)
**Sibling specs:** A (state machine, also in `003688ec`). C (classifier routing, also in `003688ec`).

> **Note on process:** All three spec-split fixes (A, B, C) were implemented in a single pre-spec
> commit (`003688ec`, 08:19) before the individual specs were written. Spec A received a
> follow-up commit (`702264b5`, 15:41) that added 19 extra tests; Spec B and C had no follow-up
> commits because the original commit was already complete. Specs are recorded here as
> post-hoc documentation of what shipped.

---

## Summary

Seven fixes closing `ReasoningFlowEngine` ↔ `ResponseFlowEngine` parity gaps and abstraction
leaks in `_DimRichLogProxy` / `_emit_rule`:

- B-1 `ReasoningFlowEngine` pulls real skin vars from app (MEDIUM)
- B-2 walk reasoning engines in `ThemeService.apply_skin` (MEDIUM)
- B-3 `_DimRichLogProxy.write` documented as plain-list-bypass (MEDIUM)
- B-5 docstring + setext test pinning the post-`super()` flush behaviour (LOW)
- D-2 docstring tags marking `_extract_emoji_refs` / `_mount_emoji` test-only (LOW)
- D-5 `_DimRichLogProxy.write_inline` wraps `TextSpan` in dim italic (MEDIUM)
- D-6 `_emit_rule` uses `write_with_source`; reasoning override simplified (LOW)

Two files touched: `hermes_cli/tui/response_flow.py` and
`hermes_cli/tui/services/theme.py`. No public API changes.

---

## B-1 — `ReasoningFlowEngine` pulls real skin vars from app

### Problem

`ReasoningFlowEngine.__init__` was setting `_skin_vars = {}` and
`_pygments_theme = "monokai"`. Code blocks inside reasoning never themed
correctly; `_render_footnote_section` always fell back to `"dim"` for
`footnote-ref-color`.

### Implementation (current source: `response_flow.py:1356–1370`)

```python
_app_b1 = getattr(panel, "app", None)
if _app_b1 is not None and hasattr(_app_b1, "get_css_variables"):
    self._skin_vars = _app_b1.get_css_variables()
else:
    self._skin_vars = {}
self._pygments_theme = self._skin_vars.get("preview-syntax-theme", "monokai")
```

Safe when `app` is absent (tests) — falls back to `{}` / `"monokai"`.

### Tests (`test_response_flow_audit.py:465–501`, class `TestB1ReasoningSkinVars`)

- `test_reasoning_engine_uses_app_skin_vars` — panel with `app.get_css_variables()`
  returning `{"preview-syntax-theme": "github-dark", "footnote-ref-color": "yellow"}`;
  asserts `engine._pygments_theme == "github-dark"` and correct `_skin_vars`.
- `test_reasoning_engine_skin_vars_fallback_when_no_app` — `panel.app = None`;
  asserts `engine._skin_vars == {}` and `engine._pygments_theme == "monokai"`.

---

## B-2 — Walk reasoning engines in `ThemeService.apply_skin`

### Problem

`ThemeService.apply_skin` walked `ToolBlock` and `StreamingCodeBlock` widgets but
not the plain-Python `ResponseFlowEngine` / `ReasoningFlowEngine` objects. Hot-reload
left reasoning code blocks and new-turn syntax highlighting on the old theme.

Engine storage (verified):
- `MessagePanel._response_engine` — set in `on_mount` (`widgets/message_panel.py`)
- `ReasoningPanel._reasoning_engine` — set in `on_mount` (`widgets/message_panel.py`)

### Implementation (current source: `services/theme.py:87–99`)

```python
from hermes_cli.tui.widgets.message_panel import MessagePanel, ReasoningPanel
for mp in app.query(MessagePanel):
    if mp._response_engine is not None:
        try:
            mp._response_engine.refresh_skin(css)
        except Exception:
            logger.debug("ResponseFlowEngine skin refresh failed", exc_info=True)
for rp in app.query(ReasoningPanel):
    if rp._reasoning_engine is not None:
        try:
            rp._reasoning_engine.refresh_skin(css)
        except Exception:
            logger.debug("ReasoningFlowEngine skin refresh failed", exc_info=True)
```

Import is function-local (inside `apply_skin`) to avoid circular import risk with
`message_panel.py → services/theme.py`.

`refresh_skin(css)` is defined on `ResponseFlowEngine` (`response_flow.py:1201`)
and inherited by `ReasoningFlowEngine`.

### Tests (`test_response_flow_audit.py:509–569`, class `TestB2ApplySkinReachesReasoning`)

- `test_apply_skin_calls_refresh_skin_on_reasoning_engine` — exercises the engine-walk
  block directly via `_patched_apply_skin` helper (isolates from the full
  `apply_skin` setup chain: `_theme_manager`, `StatusBar`, `VirtualCompletionList`,
  etc.). Stubs `app.query(MessagePanel)` and `app.query(ReasoningPanel)`;
  asserts both `mock_response_engine.refresh_skin` and
  `mock_reasoning_engine.refresh_skin` called once with the CSS vars dict.

---

## B-3 — `_DimRichLogProxy.write` documented as plain-list bypass

### Problem

`proxy.write(renderable)` forwarded to the real log without appending to
`_plain_list`. Parent `_emit_rule` was calling `self._prose_log.write(...)` then
directly mutating `self._prose_log._plain_lines.append("---")` — but on the proxy
`_plain_lines` is the wrapped `CopyableRichLog`'s list, NOT the panel's
`_plain_list` the proxy was constructed with. D-6 (below) fixed the mutation; this
fix documents the bypass contract so future callers know to use `write_with_source`.

### Implementation (current source: `response_flow.py:403–409`)

```python
def write(self, renderable, **kw) -> None:
    # Forwards without dim wrap and without _plain_list update.
    # Callers that need copy-source MUST use write_with_source.
    # Documented exception: rule emission goes through
    # ReasoningFlowEngine._emit_rule which writes to _reasoning_log
    # directly and appends to _plain_lines explicitly.
    self._log.write(renderable, **kw)
```

`write_with_source` is the canonical entry point (L396–401): wraps `Text` in
`dim italic`, calls `self._log.write(wrapped, expand=True)`, appends `plain` to
`self._plain_list`.

### Tests (`test_response_flow_audit.py:577–600`, class `TestB3DimProxyWrite`)

- `test_dim_proxy_write_does_not_append_plain_list_by_design` — `proxy.write(Text("x"))`;
  asserts `plain_list` length unchanged.
- `test_dim_proxy_write_with_source_appends_plain` — `proxy.write_with_source(t, "hello")`;
  asserts `plain_list[-1] == "hello"` and the `Text` passed to `_log.write` has
  `dim italic` style.

---

## B-5 — Document and pin `ReasoningFlowEngine.process_line` double-flush behaviour

### Problem

`ReasoningFlowEngine.process_line` flushes `_block_buf` after every line, defeating
`StreamingBlockBuffer`'s setext/table lookahead. The prior docstring understated
this: setext headings do not render as "prose + HR" — the `===` underline is never
paired, so both lines appear as separate prose entries.

### Implementation (current source: `response_flow.py:1384–1396`)

Docstring updated to match observed behaviour and name the pinning test:

```
Tradeoff: setext headings (`Heading\n========`) and pipe tables render
as their constituent lines (no setext promotion, no table widget). Both
are rare in reasoning output. Pinned by
test_reasoning_engine_setext_renders_as_two_prose_lines.
```

### Tests (`test_response_flow_audit.py:608–617`, class `TestB5ReasoningSetext`)

- `test_reasoning_engine_setext_renders_as_two_prose_lines` — feeds `"Heading"` then
  `"========"`. Asserts both lines appear in `plain_lines` as separate entries and no
  rule (`"---"`) is emitted between them.

---

## D-2 — Document `_extract_emoji_refs` / `_mount_emoji` as test-only

### Problem

Both methods are called only from `tests/tui/test_emoji_registry.py`. Production
emoji rendering goes through `_write_prose_inline_emojis`. They are remnants from
the pre-inline emoji design.

### Implementation (current source: `response_flow.py:934–939`, `1007–1011`)

One-line docstring tag added to each:

```python
NOTE: Test-only public surface. Production emoji rendering goes through
`_write_prose_inline_emojis`. Do not call from new production code.
```

Removal deferred to a follow-up that also updates `test_emoji_registry.py`.

### Tests

No new tests. Existing `test_emoji_registry.py` tests still pass.

---

## D-5 — Reasoning inline-emoji prose lines render dim italic

### Problem

`_DimRichLogProxy.__getattr__` forwarded `write_inline` straight to the underlying
`CopyableRichLog` without dim-italic wrap. Lines containing `:emoji:` inside
reasoning rendered at full intensity while neighbouring prose was dim — visual
inconsistency.

### Implementation (current source: `response_flow.py:411–434`)

Explicit `write_inline` override on `_DimRichLogProxy`:

```python
def write_inline(self, spans) -> None:
    from hermes_cli.tui.inline_prose import ImageSpan, TextSpan
    from rich.text import Text as RichText
    wrapped: list[object] = []
    plain_parts: list[str] = []
    for span in spans:
        if isinstance(span, TextSpan):
            new_text = RichText(style="dim italic")
            new_text.append_text(span.text)
            wrapped.append(TextSpan(text=new_text))
            plain_parts.append(span.text.plain)
        elif isinstance(span, ImageSpan):
            wrapped.append(span)
            plain_parts.append(getattr(span, "alt_text", "") or "")
        else:
            wrapped.append(span)
    self._log.write_inline(wrapped)
    self._plain_list.append("".join(plain_parts))
```

`TextSpan.text` is a Rich `Text` object (set at call site `response_flow.py:979`);
`append_text` copies content with inherited style from the `dim italic` parent.
`ImageSpan` passes through unchanged. Plain-buffer entry is appended to
`self._plain_list` (the panel's list, not the underlying log's).

### Tests (`test_response_flow_audit.py:678–743`, class `TestD5ReasoningInlineEmojiDim`)

- `test_dim_proxy_write_inline_wraps_text_spans_in_dim_italic` — calls
  `proxy.write_inline([TextSpan(Text("hi")), ImageSpan(alt_text="img"), TextSpan(Text("!"))])`;
  asserts each `TextSpan` has `dim italic` style, `ImageSpan` is the same object
  (identity), and `plain_list[-1] == "hi" + "img" + "!"` (literal `"hiimg!"`).
- `test_reasoning_engine_inline_emoji_line_is_dim` — single `TextSpan("hi ")`
  through proxy; asserts `dim` and `italic` in `captured[0].text.style`.

---

## D-6 — `_emit_rule` uses `write_with_source`

### Problem

`_emit_rule` reached into `self._prose_log._plain_lines.append("---")` — a private
attribute of `CopyableRichLog`. On `_DimRichLogProxy`, `_plain_lines` forwards via
`__getattr__` to the underlying log's list, not the panel's `_plain_list`. Copy
buffer drifted. `ReasoningFlowEngine._emit_rule` override wrote to `_reasoning_log`
directly to dodge the bug rather than fixing the abstraction.

### Implementation (current source: `response_flow.py:1281–1285`, `1414–1415`)

Parent `_emit_rule` now uses `write_with_source`:

```python
def _emit_rule(self) -> None:
    self._sync_prose_log()
    rule = _make_rule(self._prose_log)
    self._prose_log.write_with_source(rule, "---")
```

`ReasoningFlowEngine._emit_rule` override simplified to:

```python
def _emit_rule(self) -> None:
    super()._emit_rule()  # parent uses write_with_source which the proxy handles
```

**Behaviour change:** reasoning copy buffer now gains `"---"` separators at HR
boundaries. Previously the override bypassed `_plain_list` entirely. This is a bug
fix — the copy buffer was missing rule lines.

### Tests (`test_response_flow_audit.py:751–796`, class `TestD6EmitRuleViaWriteWithSource`)

- `test_emit_rule_appends_dash_marker_to_plain_lines_via_write_with_source` —
  patches `eng._prose_log.write_with_source` with `wraps=`; asserts it was called
  with `"---"` as plain arg and `log._plain_lines[-1] == "---"`.
- `test_reasoning_engine_emit_rule_styles_rule_dim_italic` — wires a
  `_DimRichLogProxy` backed by a capture log onto a reasoning engine; calls
  `_emit_rule()`; asserts `"---"` in `plain_list` (the proxy's `_plain_list`, which
  is the panel-side list — not `proxy._plain_lines` which would forward to the wrong
  underlying list) and the wrapped `RichText` written to `cap_log.write()` has
  `dim italic` style.

---

## Test file layout (as shipped)

```python
# tests/tui/test_response_flow_audit.py (lines 465+)

class TestB1ReasoningSkinVars:            # 2 tests
class TestB2ApplySkinReachesReasoning:    # 1 test
class TestB3DimProxyWrite:                # 2 tests
class TestB5ReasoningSetext:              # 1 test
class TestD5ReasoningInlineEmojiDim:      # 2 tests
class TestD6EmitRuleViaWriteWithSource:   # 2 tests
# D-2: 0 new tests (docstring only)
# Subtotal for Spec B: 10 tests
```

Verification commands:

```
pytest tests/tui/test_response_flow_audit.py -x
pytest tests/tui/test_response_flow.py -x               # broader regression
pytest tests/tui/test_emoji_registry.py -x              # D-2 docstring change
```
