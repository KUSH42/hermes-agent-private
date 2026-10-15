# [Stream] — Flush Cadence Visibility SF-1..SF-4

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Four streaming pipeline blind spots: no visibility into buffer-and-dump vs incremental output
**Test file:** `tests/tui/test_stream_flush_cadence.py`
**Estimated tests:** 13

---

## Background

The existing `[STREAM]` probe (PM-01..PM-03) measures **inter-chunk arrival gaps** — it
shows whether the *provider* is batching. This spec instruments the **render pipeline**:
once a chunk is in-process, do individual lines become visible incrementally, or is
content held in a buffer and dumped all at once?

There are two distinct batch-dump paths in the current codebase:

1. **`_code_fence_buffer` (InlineCodeFence path)** — `ResponseFlowEngine._commit_prose_line`
   accumulates numbered-list-style lines in `self._code_fence_buffer` and only creates a
   widget when the pattern breaks. A long numbered list is entirely invisible until the
   next non-matching line arrives.

2. **`StreamingCodeBlock` COMPLETE path** — lines ARE written incrementally via
   `append_line` (per-line Pygments highlight, visible immediately), but when the fence
   closes, `complete()` calls `call_after_refresh(_finalize_syntax)` which replaces all
   streamed content with a full `rich.Syntax` re-render. This is an intentional batch
   swap but produces a visible "flash" and latency spike.

Neither path has any logging. A third gap: the `ResponseFlowEngine` has no timer on how
long it stays in `IN_CODE` state before the fence closes or the turn ends, so there is
no way to know whether a slow streaming code block is the provider, the engine, or the
renderer.

---

## SF-1 — `_code_fence_buffer` buffer/flush lifecycle log

### Problem

`ResponseFlowEngine._commit_prose_line` (`response_flow.py:1322`) appends to
`self._code_fence_buffer` silently. `_flush_code_fence_buffer` (`response_flow.py:1342`)
flushes it silently. A model outputting a 20-line numbered list will buffer all 20 lines
with zero UI updates, then dump them as one `InlineCodeFence` widget mount — the user
sees nothing for the entire block, then it appears all at once.

There is no log evidence of this happening; it looks identical to normal streaming from
the outside.

### Fix

Add two debug log calls (no behaviour change):

```python
# response_flow.py:1330 — inside _commit_prose_line, replace the existing if/else:
if _NUMBERED_LINE_RE.match(plain):
    if not self._code_fence_buffer:   # first line — log buffer start
        _log.debug(
            "[STREAM-BUF] InlineCodeFence buffering started (first numbered line)"
        )
    if len(self._code_fence_buffer) < _MAX_CODE_FENCE_BUFFER:
        self._code_fence_buffer.append(plain)
    else:
        # preserve existing overflow log — do not remove
        _log.debug(
            "code fence buffer cap (%d lines) reached; dropping overflow line",
            _MAX_CODE_FENCE_BUFFER,
        )
else:
    self._flush_code_fence_buffer()
    self._write_prose(Text.from_ansi(_normalize_ansi_for_render(inline_ansi)), plain)

# response_flow.py:1342 — top of _flush_code_fence_buffer, before early return
def _flush_code_fence_buffer(self) -> None:
    buf = self._code_fence_buffer
    if not buf:
        return
    _log.debug(
        "[STREAM-BUF] InlineCodeFence flushing %d lines → %s",
        len(buf),
        "widget" if len(buf) >= 2 else "prose",
    )
    ...
```

The first snippet replaces `_commit_prose_line`'s `if/else` block entirely — the
existing overflow-log `else` branch is **preserved verbatim**. Only the first-line
debug log is added.

Both new calls are at `DEBUG` level — zero overhead when debug logging is off. The
first log fires once per buffered sequence (not per line), so it is not noisy.

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_sf01_buffer_start_logged` | `[STREAM-BUF] InlineCodeFence buffering started` logged exactly once when first numbered line enters buffer |
| `test_sf01_flush_logged_with_count` | `[STREAM-BUF] InlineCodeFence flushing N lines → widget` logged at flush; N matches lines buffered |
| `test_sf01_no_log_when_empty` | `_flush_code_fence_buffer()` with empty buffer emits no `[STREAM-BUF]` log |

---

## SF-2 — `StreamingCodeBlock` lifecycle log

### Problem

`StreamingCodeBlock` (`widgets/code_blocks.py:143`) has three state transitions with no
logging:

- `STREAMING → COMPLETE` (`complete()`, line 225) — triggered when the response engine
  sees the closing fence. Schedules `call_after_refresh(_finalize_syntax)`.
- `COMPLETE` → `_finalize_syntax` fires (`line 354`) — the batch re-render that replaces
  all per-line content with a single `rich.Syntax` object. This is the visible "flash"
  and the most expensive step.
- `STREAMING → FLUSHED` (`flush()`, line 381) — turn ended before fence closed;
  `_render_flushed_content()` is called.

None of these log how many lines were buffered, when they fired, or elapsed time between
open and close. When a code block appears slowly or causes a flash, there is no trail.

### Fix

**Important:** `StreamingCodeBlock.__init__` assigns `self._log = CopyableRichLog(...)` (line 181).
The module-level logger must be named `_log` (added if absent), but inside methods, bare `_log`
resolves to the module-level `logging.Logger` — **not** `self._log`. All three log calls below
use bare `_log`, which is correct. Do NOT write `self._log.debug(...)` — that would call the
widget, which has no `.debug()` method.

Add `import logging; _log = logging.getLogger(__name__)` at module level if absent.

Add one log call per state transition (no behaviour change):

```python
# code_blocks.py — StreamingCodeBlock.complete() — after line 230 (_state = "COMPLETE")
_log.debug(
    "[STREAM-CODE] fence closed lang=%r %d lines STREAMING→COMPLETE",
    self._lang,
    len(self._code_lines),
)

# code_blocks.py — StreamingCodeBlock._finalize_syntax() — before line 356 (self._render_syntax(skin_vars))
_log.debug(
    "[STREAM-CODE] finalize_syntax lang=%r %d lines (batch re-render)",
    self._lang,
    len(self._code_lines),
)

# code_blocks.py — StreamingCodeBlock.flush() — after line 385 (_state = "FLUSHED")
_log.debug(
    "[STREAM-CODE] fence flushed (turn ended) lang=%r %d lines STREAMING→FLUSHED",
    self._lang,
    len(self._code_lines),
)
```

All calls are `DEBUG` level.

### Tests (4)

| Test | Assertion |
|------|-----------|
| `test_sf02_complete_logged` | `[STREAM-CODE] fence closed lang=...` logged when `complete()` is called; line count matches lines fed via `append_line` |
| `test_sf02_finalize_logged` | `[STREAM-CODE] finalize_syntax` logged when `_finalize_syntax()` fires |
| `test_sf02_flush_logged` | `[STREAM-CODE] fence flushed (turn ended)` logged when `flush()` is called |
| `test_sf02_line_count_accurate` | count in `complete()` log equals number of `append_line` calls made before `complete()` |

---

## SF-3 — `ResponseFlowEngine` fence state timer

### Problem

`ResponseFlowEngine._state` transitions to `IN_CODE` when a fence opens and back to
`NORMAL` when it closes (`response_flow.py:786, 850-855`). There is no timestamp
recorded at fence open, so it is impossible to know how long the engine was in `IN_CODE`
state — i.e., how long a code block streamed before it closed.

This makes it impossible to distinguish:
- Provider sending code lines slowly (large elapsed, line count proportional to time)
- Engine stalling while in `IN_CODE` (large elapsed, few lines)
- Normal fast streaming (small elapsed)

### Fix

**Step 1.** Add `_fence_opened_at: float | None = None` to
`ResponseFlowEngine.__init__` (`response_flow.py:556`):

```python
# response_flow.py:__init__ — add alongside _state
self._fence_opened_at: float | None = None
```

Add `import time as _time` to the **module-level** import block of `response_flow.py`
(lines 27–33). Do not add it inside a method body.

**Step 2.** In `_dispatch_normal_state`, when `_state` becomes `IN_CODE` (line 786),
record the timestamp and log. Capture `lang` from the fence match before it is used:

```python
# response_flow.py:~786, just after: self._state = "IN_CODE"
self._fence_opened_at = _time.monotonic()
_log.debug("[STREAM-FENCE] opened lang=%r", lang)
```

**Step 3.** In `_dispatch_non_normal_state`, when `IN_CODE` → `NORMAL` (fence close,
lines 852–856). Capture `lang` from `self._active_block._lang` **before** clearing
`_active_block`, then log after:

```python
# response_flow.py:852 — fence close block (IN_CODE path):
if self._clf.is_fence_close(raw, self._fence_char, self._fence_depth):
    _lang = getattr(self._active_block, "_lang", "")   # capture before clearing
    self._active_block.complete(self._skin_vars)
    self._active_block = None
    self._state = "NORMAL"
    _elapsed_ms = (
        (_time.monotonic() - self._fence_opened_at) * 1000.0
        if self._fence_opened_at is not None else -1.0
    )
    _log.debug(
        "[STREAM-FENCE] closed lang=%r elapsed_ms=%.1f",
        _lang,
        _elapsed_ms,
    )
    self._fence_opened_at = None
    return True
```

**Step 4.** Reset `_fence_opened_at = None` in the two remaining `IN_CODE` exit paths
so the field never leaks between turns or error-recovery paths:

```python
# response_flow.py:1147 — ResponseFlowEngine.flush(), IN_CODE branch; add reset after line 1150
if self._active_block is not None and self._state == "IN_CODE":
    self._active_block.flush()
    self._active_block = None
    self._state = "NORMAL"
    self._fence_opened_at = None   # add after line 1150

# response_flow.py:837 — _handle_unknown_state; add reset after line 838 (_active_block = None)
self._state = "NORMAL"
self._active_block = None
self._fence_opened_at = None   # add after line 838 — covers unknown-state escape
```

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_sf03_fence_open_logged` | `[STREAM-FENCE] opened lang=...` logged when `_state` transitions to `IN_CODE` |
| `test_sf03_fence_close_logged_with_elapsed` | `[STREAM-FENCE] closed elapsed_ms=...` logged when fence closes; elapsed is a positive float |
| `test_sf03_fence_opened_at_reset` | `_fence_opened_at` is `None` after fence closes (no leak into next fence) |

---

## SF-4 — Chunk sequence counter in `io.consume_output`

### Problem

`services/io.py:96` receives chunks from the streaming loop. The existing `[STREAM]`
probe records inter-chunk *gaps* (time since last chunk), but there is no sequence
number. When correlating log output with streaming behaviour — e.g., "did chunk 47
produce visible output?" — there is no way to identify a specific chunk in the log.

### Fix

Add a per-session `_perf_chunk_seq` counter to the app and increment it each chunk.
Log the sequence number and chunk size at `DEBUG` level inside the existing
`io.consume_output` loop:

```python
# services/io.py — inside the chunk processing loop, before panel query
_seq = getattr(app, "_perf_chunk_seq", 0) + 1
app._perf_chunk_seq = _seq
logger.debug("[STREAM-SEQ] seq=%d size=%d", _seq, len(chunk))
```

`io.py` declares `logger = _logging.getLogger(__name__)` at line 19 — use `logger`,
not `_log`. The counter starts
fresh each session (no `__init__` change needed — `getattr` with default 0 handles it).
Overhead is one `getattr` + one `setattr` per chunk — negligible.

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_sf04_seq_logged_per_chunk` | `[STREAM-SEQ] seq=...` logged once per chunk processed |
| `test_sf04_seq_monotonically_increasing` | seq values across three consecutive chunks are 1, 2, 3 |
| `test_sf04_size_matches_chunk_len` | logged `size=` value equals `len(chunk)` for the test chunk |

---

## Implementation order

No inter-issue dependencies. Implement in this order (lowest risk first):

1. **SF-4** — one-liner in `io.py`; zero behaviour change
2. **SF-1** — two log calls in `response_flow.py`; no existing logic touched
3. **SF-3** — new field + two log calls in `response_flow.py`; `_fence_opened_at` field reset must be verified
4. **SF-2** — three log calls in `code_blocks.py`; verify `_log` module logger exists first

All four changes are additive (log calls only). No renderer logic, no CSS, no test
fixtures beyond standard log-capture patching.
