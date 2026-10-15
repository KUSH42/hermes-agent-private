# Streaming — Buffer Safety Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** H1 (`_stream_buf` unbounded), M1 (`_char_queue` unbounded)
**Test file:** `tests/tui/test_streaming_buffer_safety.py`
**Estimated tests:** 14

---

## Summary

Two unbounded buffers in the streaming pipeline can exhaust memory under sustained
high-throughput output (> 1000 tok/s with typewriter on, or a response that never
emits a newline).  `cli.py`'s `_stream_buf` accumulates text indefinitely when
paragraphs are very long; `LiveLineWidget._char_queue` is an unbounded
`asyncio.Queue` whose producer (`feed()`) always outpaces the consumer
(`_drain_chars()`).  Both are fixed with a cap + forced flush rather than silent
drop.

---

## H1 — `_stream_buf` unbounded in `cli.py`

### Problem

`cli.py:1700` initialises `self._stream_buf = ""` with no size limit.
`_emit_stream_text()` appends every incoming chunk (line 2725) and only flushes on
`\n` (line 2727) or when a word-boundary flush triggers at `_PARTIAL_FLUSH_CHARS=12`
chars (line 2790).  A response with a single paragraph > 64 KB (e.g. a base64 blob
or very long code line with no newlines) causes `_stream_buf` to grow without bound
until the response ends.

```python
# cli.py:2725 — current
self._stream_buf += text
```

### Fix

Add a constant `_STREAM_BUF_MAX_CHARS = 65_536` near `_PARTIAL_FLUSH_CHARS`.
In `_emit_stream_text()`, after appending to `_stream_buf`, check the length and
force-flush the entire buffer as a single chunk (bypassing the structural-prefix
check) when the cap is exceeded.

```python
# cli.py — near _PARTIAL_FLUSH_CHARS (line 1136)
_STREAM_BUF_MAX_CHARS = 65_536   # 64 KB hard cap on partial-line accumulation

# cli.py — inside _emit_stream_text(), after line 2725 (self._stream_buf += text)
if len(self._stream_buf) > _STREAM_BUF_MAX_CHARS:
    # Force-flush whole buffer — no word boundary found after 64 KB.
    chunk = self._stream_buf
    self._stream_buf = ""
    if _hermes_app is not None and _hermes_app._event_loop is not None:
        _hermes_app.write_output(chunk)
    else:
        _cprint(f"{_tc}{chunk}{_RST}" if _tc else chunk)
```

### Behavior table

| Buffer length | `\n` present | Space found | Action |
|---------------|--------------|-------------|--------|
| < 12 chars | No | — | Accumulate (no change) |
| ≥ 12 chars | No | Yes | Word-boundary flush to last space (existing) |
| ≥ 12 chars | No | No | Accumulate (no word boundary to flush on) |
| > 65 536 chars | No | No | Force-flush entire buffer (new) |
| Any | Yes | — | Line-split flush (existing) |

### Tests (5)

- `test_stream_buf_force_flush_at_cap` — feeds a 65 537-char string with no `\n`
  and no spaces; asserts `write_output` called with a chunk of ≥ 65 536 chars
  when the cap is exceeded
- `test_stream_buf_no_flush_below_cap` — feeds a 65 535-char string with no `\n`
  and no spaces; asserts force-flush path not triggered (buffer remains below cap)
- `test_stream_buf_cap_resets_after_flush` — after force-flush, buffer length is 0
- `test_stream_buf_newline_before_cap` — `\n` at position 100 triggers line-split,
  not force-flush; buffer resets cleanly
- `test_stream_buf_cap_constant_present` — `_STREAM_BUF_MAX_CHARS` imported and ≥
  32 768 (prevents accidental lowering)

---

## M1 — `_char_queue` unbounded in `LiveLineWidget`

### Problem

`renderers.py:342` creates the typewriter character queue with no maxsize:

```python
self._char_queue: asyncio.Queue[str] = asyncio.Queue()
```

`feed()` (lines 436–442) always calls `put_nowait()` for every character in the
incoming chunk.  `_drain_chars()` (lines 444–484) processes at most
`burst * 2` chars per tick.  When the model streams faster than the typewriter
drain rate, queue depth grows without bound, consuming memory linearly with
response length.

### Fix

Set `maxsize = _TW_CHAR_QUEUE_MAX` (a new constant, default 4096) on queue
creation.  When `put_nowait` raises `QueueFull`, flush the queue synchronously
(same logic as `LiveLineWidget.flush()`) and then enqueue the new character.
This preserves all characters in order — no drops — by calling `flush()` to drain
queued chars synchronously before committing the new char, ensuring the overflow
path produces the same output ordering as the normal drain path.

```python
# widgets/utils.py — new constant near _typewriter_burst_threshold
_TW_CHAR_QUEUE_MAX = 4096

# renderers.py — module-level import (top of file, with other widget imports)
from hermes_cli.tui.widgets.utils import _TW_CHAR_QUEUE_MAX

# renderers.py on_mount (line 342)
self._char_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=_TW_CHAR_QUEUE_MAX)

# renderers.py feed() — replace the inner put_nowait loop (lines 436-442)
def _enqueue_char(self, item: str) -> None:
    """Enqueue one char/ANSI-token; fall back to flush+commit on queue full."""
    try:
        self._char_queue.put_nowait(item)
    except asyncio.QueueFull:
        # Drain queue in order first, then append new item — preserves char ordering.
        self.flush()
        self._buf += item
        if "\n" in self._buf:
            self._commit_lines()

# In feed(), replace direct put_nowait calls with self._enqueue_char(ch) / self._enqueue_char(m.group(0))
```

### Behavior table

| Queue depth | Action |
|-------------|--------|
| < 4096 | Enqueue normally (typewriter animates) |
| = 4096 (QueueFull) | `flush()` drains all queued chars in order, then new char committed to `_buf` |
| After flush+commit | Queue is empty; `_drain_chars` resumes from empty queue; ordering preserved |

### Tests (9)

- `test_char_queue_bounded_maxsize` — after `on_mount()`, `_char_queue.maxsize == 4096`
- `test_char_queue_overflow_falls_back_to_direct` — fill queue to maxsize, feed one
  more char; char appears in `_buf`, not dropped
- `test_char_queue_overflow_no_exception_raised` — overflow path does not raise
- `test_char_queue_overflow_commit_lines_called` — when fallback char contains `\n`,
  `_commit_lines` is invoked
- `test_char_queue_normal_path_unaffected` — with queue < maxsize, chars are queued
  normally (not direct-committed)
- `test_char_queue_ansi_token_overflow` — full ANSI escape sequence overflows as
  atomic unit; entire sequence in `_buf`, not split
- `test_tw_char_queue_max_constant` — `_TW_CHAR_QUEUE_MAX` imported from utils,
  value ≥ 1024
- `test_char_queue_reset_after_flush` — `flush()` drains queue; subsequent feed
  enqueues normally
- `test_no_char_queue_when_typewriter_disabled` — typewriter off: `hasattr(widget, '_char_queue')` is False (no regression)

---

## Implementation order

1. **H1** — pure constant + length check in `cli.py`; no widget changes
2. **M1** — add `_enqueue_char` helper + wire in `on_mount` and `feed()`

---

## Test file layout

```python
# tests/tui/test_streaming_buffer_safety.py

class TestStreamBufCap:          # 5 tests  — H1
class TestCharQueueBounded:      # 9 tests  — M1
# Total: 14 tests
```

All tests use `types.SimpleNamespace` mocks for app/TUI references; no full app
runs required.  `TestCharQueueBounded` instantiates `LiveLineWidget` with a fake
mounted DOM via `MagicMock`.
