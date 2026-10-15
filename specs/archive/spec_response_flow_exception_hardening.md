# Response Flow Engine — Exception Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings H-1..H-3, M-1..M-6, L-1..L-2 from 2026-04-25 deep audit
**Test file:** `tests/tui/test_response_flow_exception_hardening.py`
**Estimated tests:** 19

---

## Summary

Deep audit of `hermes_cli/tui/response_flow.py` found 11 exception-handling violations and
consistency gaps across `ResponseFlowEngine` and `ReasoningFlowEngine`. Three HIGH issues
silently swallow exceptions with no log and no comment. Six MEDIUM issues use the wrong
logger, leak a widget, or miss the `_detached` guard in `flush()`. Two LOW issues are
missing debug logs or a variable-reuse inconsistency. All fixes are in
`response_flow.py`; no other production files change.

---

## H-1 — `_write_prose` and `_write_prose_inline_emojis` swallow prose_callback with no comment

### Problem

`response_flow.py` lines 609–612 and 1026–1030 both contain:

```python
try:
    self._prose_callback(plain)
except Exception:
    pass  # no log, no comment — violates project rule
```

`_prose_callback` is external caller-supplied code. Silent swallow hides bugs in
callers. No comment explains why swallowing is correct.

### Fix

Add a DEBUG log and an explicit comment to both occurrences. Swallowing is correct
(callback failure must not interrupt the streaming pipeline), but a DEBUG log gives
visibility into buggy caller implementations with zero runtime cost:

```python
# _write_prose (line ~609):
try:
    self._prose_callback(plain)
except Exception:
    # prose_callback is optional; failures must not interrupt the streaming pipeline
    logger.debug("ResponseFlowEngine: prose_callback raised", exc_info=True)

# _write_prose_inline_emojis (line ~1026):
try:
    self._prose_callback(plain)
except Exception:
    # prose_callback is optional; failures must not interrupt the streaming pipeline
    logger.debug("ResponseFlowEngine: prose_callback raised (inline-emoji path)", exc_info=True)
```

### Tests (2)

- `test_h1_prose_callback_exception_does_not_propagate` — engine wired with a
  callback that raises; `process_line("hello")` does not raise; prose is still written;
  assert `logger.debug` called with `exc_info=True`
- `test_h1_inline_emoji_callback_exception_does_not_propagate` — same but via
  `_write_prose_inline_emojis` path (engine with emoji registry + image support mocked);
  assert `logger.debug` called

---

## H-2 — `_mount_sources_bar._do_mount` swallows exception with no log or comment

### Problem

`response_flow.py` lines 1133–1135:

```python
def _do_mount() -> None:
    try:
        panel.mount(SourcesBar(entries))
    except Exception:
        pass  # no log, no comment
```

If `SourcesBar` construction fails (import error, malformed entries) or the panel is
unmounted between scheduling and execution, the sources bar silently disappears with
no diagnostic trace.

### Fix

```python
def _do_mount() -> None:
    try:
        panel.mount(SourcesBar(entries))
    except Exception:
        logger.warning("_mount_sources_bar: failed to mount SourcesBar", exc_info=True)
```

### Tests (2)

- `test_h2_sources_bar_mount_failure_logs_warning` — `panel.mount` raises; assert
  `logger.warning` called with `exc_info=True`; no exception propagates
- `test_h2_sources_bar_mount_success_no_warning` — happy path; assert `logger.warning`
  NOT called

---

## H-3 — `_mount_math_image` swallows exception with no log or comment

### Problem

`response_flow.py` lines 1230–1233:

```python
try:
    from hermes_cli.tui.widgets import MathBlockWidget
    widget = MathBlockWidget(image_path=path, max_rows=max_rows)
    self._panel._mount_nonprose_block(widget)
except Exception:
    pass  # no log, no comment
```

Math image render failures are completely invisible to diagnostics.

### Fix

```python
try:
    from hermes_cli.tui.widgets import MathBlockWidget
    widget = MathBlockWidget(image_path=path, max_rows=max_rows)
    self._panel._mount_nonprose_block(widget)
except Exception:
    logger.warning(
        "ResponseFlowEngine._mount_math_image: mount failed (path=%s)", path, exc_info=True
    )
```

### Tests (2)

- `test_h3_mount_math_image_failure_logs_warning` — `_mount_nonprose_block` raises;
  assert `logger.warning` called with path and `exc_info=True`; no propagation
- `test_h3_mount_math_image_import_error_logs_warning` — `MathBlockWidget` import
  patched to raise `ImportError`; assert `logger.warning` called

---

## M-1 — `_handle_unknown_state` uses `panel.app.log` instead of module `logger`

### Problem

`response_flow.py` lines 793–799:

```python
def _handle_unknown_state(self, raw: str) -> bool:
    try:
        self._panel.app.log.warning(
            f"response_flow: unknown _state={self._state!r}; resetting to NORMAL"
        )
    except Exception:
        pass  # panel.app access itself can raise — warning is swallowed
    self._state = "NORMAL"
    self._active_block = None
    return False
```

`panel.app.log` can raise if the panel is unmounted (Textual raises `NoMatches`),
making the outer `except Exception: pass` silently eat the whole warning. The
module-level `logger` is always available and never raises.

### Fix

```python
def _handle_unknown_state(self, raw: str) -> bool:
    logger.warning(
        "response_flow: unknown _state=%r; resetting to NORMAL", self._state
    )
    self._state = "NORMAL"
    self._active_block = None
    return False
```

No try/except needed — `logger.warning` never raises.

### Tests (2)

- `test_m1_unknown_state_logs_via_module_logger` — set `eng._state = "BOGUS"`;
  call `process_line("x")`; assert `logger.warning` was called with the state string;
  assert `eng._state == "NORMAL"` after
- `test_m1_unknown_state_does_not_use_panel_app_log` — verify `eng._panel.app` is
  never accessed during `_handle_unknown_state` (spy on `panel.app`)

---

## M-2 — `_handle_unknown_state` leaks `_active_block` without flushing

### Problem

When an unknown state is encountered with a live `_active_block`, the block is set
to `None` without being flushed or completed. Any visible spinner or buffered content
in the `StreamingCodeBlock` is orphaned.

### Fix

```python
def _handle_unknown_state(self, raw: str) -> bool:
    logger.warning(
        "response_flow: unknown _state=%r; resetting to NORMAL", self._state
    )
    if self._active_block is not None:
        try:
            self._active_block.flush()
        except Exception:
            # flush on an orphaned block may fail if the widget was already removed
            logger.debug(
                "response_flow: _handle_unknown_state: flush on orphaned block failed",
                exc_info=True,
            )
    self._state = "NORMAL"
    self._active_block = None
    return False
```

### Tests (2)

- `test_m2_unknown_state_flushes_active_block` — set `eng._state = "BOGUS"` and
  `eng._active_block = mock_block`; call `_handle_unknown_state("x")`; assert
  `mock_block.flush()` was called; assert `eng._active_block is None`
- `test_m2_unknown_state_block_flush_failure_logs_debug` — `mock_block.flush` raises;
  assert `logger.debug` called; assert `eng._active_block is None` (no propagation)

---

## M-3 — `_resolve_log_width` bare swallows without comments

### Problem

`response_flow.py` lines 193–210 contain 3 `except Exception` blocks with no
explanatory comments:

```python
try:
    region_w = log_widget.scrollable_content_region.width
except Exception:
    region_w = 0  # no comment

try:
    size_w = log_widget.size.width
except Exception:
    size_w = 0  # no comment

try:
    return max(log_widget.app.size.width - 5, 20)
except Exception:
    return 80  # no comment
```

### Fix

Add a comment to each:

```python
try:
    region_w = log_widget.scrollable_content_region.width
except Exception:
    region_w = 0  # widget not yet laid out — dimension unavailable

try:
    size_w = log_widget.size.width
except Exception:
    size_w = 0  # widget not yet laid out — dimension unavailable

try:
    # Same pre-layout fallback as CopyableRichLog.write():
    # app width minus scrollbar + prose margins.
    return max(log_widget.app.size.width - 5, 20)
except Exception:
    return 80  # app not available pre-mount — use safe default
```

Note: the existing comment inside the third `try` block (`# Same pre-layout fallback…`)
must be preserved. The fix only adds the comment on the `except` clause.

### Tests (2)

- `test_m3_resolve_log_width_region_fallback` — widget raises on `scrollable_content_region`;
  assert returns `size.width` value instead
- `test_m3_resolve_log_width_all_fallback` — all three accessors raise; assert returns 80

---

## M-4 — `_make_rule` bare swallows without comments

### Problem

`response_flow.py` lines 223–231:

```python
try:
    w = log_widget.app.size.width
except Exception:
    w = 80  # no comment

try:
    app_cap = max(log_widget.app.size.width - 5, 20)
    w = min(w, app_cap)
except Exception:
    pass  # no comment
```

### Fix

```python
try:
    w = log_widget.app.size.width
except Exception:
    w = 80  # app not available pre-mount

try:
    app_cap = max(log_widget.app.size.width - 5, 20)
    w = min(w, app_cap)
except Exception:
    pass  # app size unavailable; skip cap — rule may overflow by ≤5 cells
```

### Tests (1)

- `test_m4_make_rule_app_cap_failure_does_not_raise` — `log_widget.app.size` raises
  on both accesses; `_make_rule(log_widget)` returns a `Text` object of width 80

---

## M-5 — `_detect_lang` bare `except Exception` without comment

### Problem

`response_flow.py` lines 273–277:

```python
try:
    from pygments.lexers import guess_lexer
    lexer = guess_lexer(code)
    return lexer.aliases[0] if lexer.aliases else "text"
except Exception:
    return "text"  # no comment
```

`pygments.ClassNotFound` is the expected failure mode. No comment explains the swallow.

### Fix

```python
try:
    from pygments.lexers import guess_lexer
    lexer = guess_lexer(code)
    return lexer.aliases[0] if lexer.aliases else "text"
except Exception:
    # pygments.ClassNotFound / any lexer detection failure — plain text is the safe fallback
    return "text"
```

### Tests (1)

- `test_m5_detect_lang_pygments_failure_returns_text` — patch `guess_lexer` to raise
  `Exception("ClassNotFound")`; assert `_detect_lang("anything")` returns `"text"`

---

## M-6 — `flush()` proceeds past `_detached=True` check

### Problem

`process_line()` returns immediately when `_detached=True` (line 899), but `flush()`
has no such guard. After `_mount_code_block` sets `_detached=True` (panel unmounted),
`flush()` still calls `_flush_block_buf()` → `_emit_rule()` →
`self._prose_log.write_with_source()`, which can throw against an unmounted widget.

### Fix

Add an early return at the top of `flush()`. Any pending `_partial` text is
intentionally discarded — the panel is detached so there is nowhere to write:

```python
def flush(self) -> None:
    """Turn ended — close any open code block; flush StreamingBlockBuffer pending state."""
    if self._detached:
        # Panel is gone; discard any pending partial — no widget to write to
        return
    ...  # rest of flush unchanged
```

### Behavior table

| `_detached` | `_partial` | Result |
|-------------|-----------|--------|
| `True` | any | immediate return; pending partial silently discarded; no widget access |
| `False` | `""` | normal flush path |
| `False` | `"some text"` | partial processed via `process_line()` then normal flush |
| `False` | any, `_state == "IN_MATH"` | math block flushed then normal path |
| `False` | any, `_active_block` set | code block `flush()` called, then normal path |

### Tests (3)

- `test_m6_flush_returns_early_when_detached` — set `eng._detached = True`;
  call `eng.flush()`; assert `_prose_log.write_with_source` never called
- `test_m6_flush_skips_block_close_when_detached` — `_detached=True`, `_active_block`
  set to mock; flush; assert `mock_block.flush()` never called
- `test_m6_flush_normal_when_not_detached` — `_detached=False`; flush with a partial;
  assert prose log received the partial content

---

## L-1 — `ReasoningFlowEngine.__init__` inconsistent `panel.app` access

### Problem

`response_flow.py` lines 1407–1410 correctly guard `panel.app` access:

```python
_app_b1 = getattr(panel, "app", None)
if _app_b1 is not None and hasattr(_app_b1, "get_css_variables"):
    self._skin_vars = _app_b1.get_css_variables()
```

But lines 1418–1421 call `panel.app` directly:

```python
_rp = getattr(panel.app, "_reasoning_rich_prose", True)
self._citations_enabled = getattr(panel.app, "_citations_enabled", True) and _rp
_rp_emoji = getattr(panel.app, "_emoji_reasoning", True)
```

If `panel.app` raises (e.g. Textual `NoMatches` in a test that doesn't set up the
app), `__init__` throws and the engine is never constructed. Low-risk in production
(always called from `on_mount`) but inconsistent and fragile in isolation.

### Fix

Reuse the already-bound `_app_b1` for all three attribute reads:

```python
_rp = getattr(_app_b1, "_reasoning_rich_prose", True)
self._citations_enabled = getattr(_app_b1, "_citations_enabled", True) and _rp
_rp_emoji = getattr(_app_b1, "_emoji_reasoning", True)
```

No behavior change when `_app_b1` is a real app. When `_app_b1 is None`, all three
default to their safe values (`True` / `True` / `True`), matching the existing
`test_reasoning_engine_skin_vars_fallback_when_no_app` expectation.

### Tests (1)

- `test_l1_reasoning_engine_init_with_none_app_uses_defaults` — `panel.app` raises
  `AttributeError` (via `PropertyMock` that raises); assert `ReasoningFlowEngine(panel=panel)`
  does not raise; `_citations_enabled == True`; `_emoji_images_enabled == True`

---

## L-2 — `_flush_code_fence_buffer` mount failure not logged

### Problem

`response_flow.py` lines 1278–1284 have a correct recovery path (fallback to prose)
and a comment, but mount failure is not logged at even DEBUG level. Diagnosis of
layout issues requires log evidence.

```python
except Exception:
    # Fallback: write as plain prose
    for line in buf:
        self._prose_log.write_with_source(Text.from_ansi(line), line)
```

### Fix

Add a debug log before the fallback write:

```python
except Exception:
    logger.debug(
        "ResponseFlowEngine._flush_code_fence_buffer: InlineCodeFence mount failed;"
        " falling back to prose (%d lines)",
        len(buf),
        exc_info=True,
    )
    for line in buf:
        self._prose_log.write_with_source(Text.from_ansi(line), line)
```

### Tests (1)

- `test_l2_code_fence_buffer_mount_failure_logs_debug_and_writes_prose` —
  `_mount_nonprose_block` raises; feed 2+ matching lines; assert `logger.debug` called;
  assert prose log received the fallback writes

---

## Implementation order

1. **M-1 + M-2** first — `_handle_unknown_state` fix consolidates both issues; write
   together; tests for both in the same class
2. **H-2, H-3** next — `_mount_sources_bar` and `_mount_math_image` add `logger.warning`;
   straightforward
3. **H-1** — prose callback comments; pure comment-only change, no logic risk
4. **M-3, M-4, M-5** — comment-only additions; one pass
5. **M-6** — `flush()` detached guard; single line, but verify with 3 tests
6. **L-1** — `ReasoningFlowEngine.__init__` variable reuse; verify fallback test still passes
7. **L-2** — `_flush_code_fence_buffer` debug log

---

## Test file layout

```python
# tests/tui/test_response_flow_exception_hardening.py

class TestH1ProseCallbackSwallow:      # 2 tests
class TestH2MountSourcesBarLogging:    # 2 tests
class TestH3MountMathImageLogging:     # 2 tests
class TestM1UnknownStateUsesLogger:    # 2 tests
class TestM2UnknownStateFlushesBlock:  # 2 tests
class TestM3ResolveLogWidthFallback:   # 2 tests
class TestM4MakeRuleCapFailure:        # 1 test
class TestM5DetectLangPygmentsFailure: # 1 test
class TestM6FlushDetachedGuard:        # 3 tests
class TestL1ReasoningInitPanelApp:     # 1 test
class TestL2CodeFenceBufferFallback:   # 1 test
# Total: 19 tests
```

All tests use `MagicMock` / `SimpleNamespace` stubs; no full Textual app runs.
Loggers asserted via `unittest.mock.patch("hermes_cli.tui.response_flow.logger")`.
