# Streaming Pipeline — Polish Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** L1, L2, L3, L5, L6, L7, L11 from `docs/audit_streaming_typewriter_2026-04-25.md`
**Test file:** `tests/tui/test_streaming_polish.py`
**Estimated tests:** 8

---

## Summary

Seven low-severity items grouped into one spec. None individually warrants its own
review pass; together they close out the audit's tail. Most are mechanical: regex
de-duplication, state-reset on remount, debug logging additions, a documentation
clarification, and one missing test case.

---

## L1 — Diff regex duplicated between streaming and tool_blocks

### Problem

`_DIFF_HEADER_RE` and `_DIFF_ARROW_RE` defined in both
`hermes_cli/tui/body_renderers/streaming.py:244-248` and
`hermes_cli/tui/tool_blocks/_shared.py`. Streaming and post-completion diff parsing can
drift independently.

### Fix

Single source in `tool_blocks/_shared.py`. `streaming.py` imports:

```python
from hermes_cli.tui.tool_blocks._shared import _DIFF_HEADER_RE, _DIFF_ARROW_RE
```

Delete the duplicated regex literals from `streaming.py`. Verify import does not create a
circular dependency (if it does, hoist regexes to a new `body_renderers/_diff_re.py` and
import from both sides).

### Tests (1)

- `test_diff_regex_single_source` — assert `streaming._DIFF_HEADER_RE is shared._DIFF_HEADER_RE` (same object), and the same for `_DIFF_ARROW_RE`.

---

## L2 — `LiveLineWidget._blink_visible` not reset on remount

### Problem

`hermes_cli/tui/widgets/renderers.py`: `flush()` (line ~551) sets `_blink_visible = True` (line ~562). If
`flush()` never fires (response complete before any chunk), and widget is remounted in
the same session, `_blink_visible` carries the prior value, blink may appear disabled.

### Fix

Reset in `on_mount`:

```python
def on_mount(self):
    self._blink_visible = True
    ...
```

### Tests (1)

- `test_blink_visible_reset_on_remount` — mount, set `_blink_visible = False` directly, unmount, remount; assert `_blink_visible is True`.

---

## L3 — Orphaned-CSI strip can shift color boundaries

### Problem

`hermes_cli/tui/widgets/renderers.py`: `_ORPHANED_CSI_RE` (defined at line 18, used at line ~385) strips malformed ANSI before `Text.from_ansi`. If a chunk contains a valid ESC but incomplete sequence (e.g., `ESC[38;2;` without final `m`), the regex deletes the tail, shifting subsequent color boundaries.

### Fix

Lookahead-validate ESC sequences before stripping; log dropped sequences at debug:

**Minimum fix (in scope):** replace the bare `.sub(...)` call at `renderers.py:385` with a `subn` + debug log inline. No function extraction, no cross-chunk buffering:

```python
buf, _n = _ORPHANED_CSI_RE.subn("", self._buf) if self._buf else ("", 0)
if _n:
    _log.debug("stripped %d orphaned CSI sequences from chunk", _n)
```

(Note: `renderers.py` declares `logger = logging.getLogger(__name__)` at line 58 — use `logger` here, or rename it to `_log` to match project convention (`_log` is the standard per CLAUDE.md). Either way, be consistent — do not mix `logger` and `_log` in the same file.)

Cross-chunk continuation (holding a trailing `ESC[38;2;` fragment for the next chunk) is **out of scope** for this polish spec. If the new log reveals it in production, escalate to its own spec.

### Tests (1)

- `test_orphaned_csi_strip_logs_count` — feed text with two orphaned CSI sequences; assert debug log captured with count 2, output text has them removed.

---

## L5 — `FileRenderer.render_stream_line` silent syntax fallback

### Problem

`hermes_cli/tui/body_renderers/streaming.py:292-302`: lexer/syntax failures silently
return `Text(plain)`. User receives unsyntaxed line, no indication of failure.

### Fix

`body_renderers/streaming.py` has no module-level logger. Add `import logging; _log = logging.getLogger(__name__)` at module top (after the import block), then update the fallback:

```python
try:
    return Syntax(plain, lang, theme="ansi_dark", background_color="default",
                  line_numbers=False)
except Exception:
    _log.debug("syntax render failed for lang=%s line=%r", lang, plain[:80],
               exc_info=True)
    return Text(plain, style="dim")
```

The `dim` style is a subtle visual cue for the user; full reason in the log.

### Tests (1)

- `test_syntax_render_failure_logs_and_returns_dim_text` — patch `Syntax` to raise; assert debug log captured, returned Text has `dim` style.

---

## L6 — `_detached` flag not lock-protected

### Problem

`hermes_cli/tui/response_flow.py`: `_detached` boolean read without lock at lines 631, 908, and 1097 (`feed`, `process_line`, and one additional guard) while `_mount_code_block` writes it at lines 1401 and 1492. No active race in current design (single consumer per engine), but fragile.

### Fix

Two options. Pick the **lighter** one for this polish spec: a module/class docstring note
documenting the single-consumer guarantee. The heavier option (`threading.Lock` around
mutations) is correct but not justified by current usage and would add overhead to a hot
path.

```python
class ResponseFlowEngine:
    """...

    Threading: this class is single-consumer. `feed`, `process_line`,
    `_mount_code_block`, and the `_detached` flag are all owned by exactly one
    thread (the IOService consumer). If multi-thread access is ever introduced,
    add explicit locking — current code is **not** thread-safe.
    """
```

### Tests (0)

Documentation-only change. Covered by code review, not test.

---

## L7 — Logger declaration position

### Problem

`hermes_cli/tui/response_flow.py:159`: `logger` declared mid-module instead of at top
after imports. Inconsistent with other modules and tui-development skill convention.

### Fix

Move to module top (immediately after the last `from …` import line, before any class or function definition):

```python
import logging
...
_log = logging.getLogger(__name__)
```

Rename `logger` → `_log` throughout `response_flow.py`. **All call sites must be updated** — at minimum `logger.exception(...)` at line 609 and any other `logger.` references in the file (run `grep -n "logger\." hermes_cli/tui/response_flow.py` to enumerate them before committing).

### Tests (1)

- `test_response_flow_module_logger_at_top` — AST-walk `response_flow.py`; assert the `_log = logging.getLogger(...)` assignment node appears before the first `ClassDef` or `FunctionDef` node in the module body. Do **not** use a fixed line-number bound (the import block ends at ~line 37, so any bound ≤ 37 will fail).

---

## L11 — Tests don't exercise queue-overflow path

### Problem

`tests/tui/test_typewriter.py:63-74, 213-227` patch `_typewriter_delay_s` but don't test
the `_TW_CHAR_QUEUE_MAX` (4096) full-flush path.

### Fix

Add a test pumping ≥ 5000 chars through `feed` to exercise the QueueFull branch. Assert
no chars lost. If H8 (deadline-based pacer in Spec C) has not landed yet, this test
documents the current behavior; once H8 lands, update the test to assert deadline-based
pacing under overflow.

### Tests (1)

- `test_typewriter_queue_overflow_does_not_lose_chars` — instantiate `LiveLineWidget` outside an app (or use a minimal `App` pilot); call `widget.feed("a" * 5000)` to trigger the `QueueFull` path; then call `widget.flush()` (synchronous drain, `renderers.py:552`) to collapse the queue; assert `len("".join(widget._buf_committed or []))` (or the equivalent rendered plain string) equals 5000. Do **not** rely on `_drain_loop` (async, requires a running event loop); use `flush()` as the drain mechanism.

---

## Regression guards

Two tests that protect against silent re-introduction of the pattern fixed by L1 and L5,
respectively. These are static/import-level checks, not behavior tests.

### Tests (2)

- `test_no_duplicate_regex_in_streaming_module` — import `streaming` and `_shared`; assert neither `_DIFF_HEADER_RE` nor `_DIFF_ARROW_RE` has a standalone literal definition inside `streaming.py` (AST-walk: no `Assign` whose target name matches those constants in the streaming module body at top level).
- `test_file_renderer_except_block_logs` — import `streaming`; AST-walk `FileRenderer.render_stream_line`; assert the `except` handler body contains at least one `Call` node whose function name is `_log.debug` or `_log.exception` (guards against re-silencing the swallow).

---

## Implementation order

All seven items are independent. Suggested order optimizes review effort:

1. L7 (logger) — trivial, lands in 1 line.
2. L1 (diff regex) — mechanical de-dup.
3. L2 (blink reset) — single line in `on_mount`.
4. L6 (docstring) — one comment.
5. L11 (test) — additive.
6. L5 (syntax fallback log) — narrow, tested.
7. L3 (CSI strip log) — last; the cross-chunk fix is parked, log-only landing.

Or: bundle into one PR titled "streaming polish" if reviewers prefer single-shot.

---

## Test file layout

```python
# tests/tui/test_streaming_polish.py

class TestL1DiffRegexShared: ...           # 1 test
class TestL2BlinkVisibleReset: ...         # 1 test
class TestL3OrphanedCSILog: ...            # 1 test
class TestL5SyntaxFallbackLog: ...         # 1 test
class TestL7LoggerPosition: ...            # 1 test
class TestL11QueueOverflow: ...            # 1 test
class TestRegressionGuards: ...            # 2 tests
# Total: 8 tests
```

Static-check tests use `inspect.getsourcelines` or AST walk. Behavior tests use targeted
mocks per pattern in the rest of the audit suite.
