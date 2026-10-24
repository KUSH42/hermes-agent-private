# TWR — Typewriter Prose Pacing Fix

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Typewriter effect invisible for fast-streaming models (prose path)
**Test file:** `tests/tui/test_twr_typewriter_pacing.py`
**Estimated tests:** 16

---

## Summary

`LiveLineWidget` implements typewriter pacing via `_drain_chars`, an async sleep loop with aggressive burst-drain compensation. At typical LLM streaming rates the burst guard fires immediately and dumps up to 256 chars per event-loop tick with `await asyncio.sleep(0)`, making the typewriter effect invisible. The correct model — a 60fps deadline-based pacer — already exists in `CharacterPacer` (used by `ExecuteCodeBlock` and `WriteFileBlock`). This spec replaces the broken sleep-loop with `CharacterPacer` and adds a `feed_atomic()` method to preserve ANSI escape-sequence atomicity through the pacer's deque.

---

## TWR-1 (HIGH) — Burst drain defeats typewriter for fast models

### Problem

`LiveLineWidget._drain_chars` (`renderers.py:734`) uses an async sleep loop. When queue depth reaches `burst_threshold` (default 128), it batch-drains `min(qsize, burst*2)` chars with only `await asyncio.sleep(0)`:

```python
# renderers.py:756-768
qsize = self._char_queue.qsize()
if qsize >= burst:
    for _ in range(min(qsize, burst * 2)):   # up to 256 chars
        c = self._char_queue.get_nowait()
        self._buf += c
    await asyncio.sleep(0)   # one scheduler yield; all chars appear "instantly"
else:
    await asyncio.sleep(delay)
```

At LLM streaming rates of 300-1000 chars/sec, 128 chars accumulate in 128–400ms. The burst drainer then commits them all in one tick, collapsing the typewriter animation to a near-instant dump.

### Fix

**Step A — Add `CharacterPacer.feed_atomic(token: str)`**

`CharacterPacer.feed()` (`character_pacer.py:76`) iterates `chars` character-by-character before appending to `_buf` deque. This splits multi-byte ANSI sequences like `\x1b[32m` into 6 separate deque entries; `_tick` may then pop a mid-sequence batch.

Add a new method that appends the whole token as one deque entry:

```python
# character_pacer.py — add after feed()
def feed_atomic(self, token: str) -> None:
    """Enqueue *token* as an indivisible unit (e.g. a full ANSI escape sequence).

    Unlike feed(), which iterates char-by-char, feed_atomic appends the whole
    string as one deque entry so _tick never emits a partial token.
    """
    if not token:
        return
    if self._app is None:
        if not self._warned_no_app:
            _log.warning("CharacterPacer: no app provided — pacing disabled")
            self._warned_no_app = True
        self._safe_reveal(token)
        return
    if self._cps == 0:
        self._safe_reveal(token)
        return
    was_empty = not self._buf
    self._buf.append(token)   # whole token = one deque entry
    if was_empty and self._timer is None:
        self._next_emit_at = self._clock()
        self._start_timer()
```

**Step B — Replace `_drain_chars` in `LiveLineWidget`**

In `LiveLineWidget.on_mount()` (`renderers.py:541`), replace the `asyncio.Queue` / `_drain_chars()` block:

```python
# REMOVE these lines from the if self._tw_enabled: block:
#   self._char_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=_TW_CHAR_QUEUE_MAX)
#   self._drain_chars()

# ADD:
from hermes_cli.tui.character_pacer import CharacterPacer
cps = int(round(1.0 / max(self._tw_delay, 1e-9)))
self._tw_pacer: CharacterPacer = CharacterPacer(
    cps=cps,
    on_reveal=self._reveal_chars,
    app=self.app,
    owner_widget=self,
)
self._tw_pacer = self._register_pacer(self._tw_pacer)
```

Add `_reveal_chars` method (complete — incorporates the TWR-3 idle flip):

```python
def _reveal_chars(self, chars: str) -> None:
    """CharacterPacer on_reveal callback — appends revealed chars to live buf."""
    self._buf += chars
    if "\n" in self._buf:
        self._commit_lines()
    # Flip _animating off when pacer drains; reactive repaint collapses height.
    self._animating = bool(self._tw_pacer._buf)
```

Replace the typewriter branch of `feed()` (`renderers.py:697-719`):

```python
def feed(self, chunk: str) -> None:
    if not getattr(self, "_tw_enabled", False):
        # ... existing non-typewriter path unchanged ...
        return
    # Parse ANSI sequences as atomic tokens so the pacer never emits a
    # partial escape code.  Plain chars feed one-by-one; ANSI sequences
    # feed as a single unit via feed_atomic().
    pos = 0
    for m in _ANSI_SEQ_RE.finditer(chunk):
        for ch in chunk[pos:m.start()]:
            self._tw_pacer.feed(ch)
        self._tw_pacer.feed_atomic(m.group(0))
        pos = m.end()
    for ch in chunk[pos:]:
        self._tw_pacer.feed(ch)
    self._animating = True   # set immediately so cursor renders before first reveal
```

Replace the typewriter branch of `flush()` (`renderers.py:777`):

```python
def flush(self) -> None:
    # Stop non-typewriter blink timer  (existing lines unchanged)
    ...
    if getattr(self, "_tw_enabled", False):
        pacer = getattr(self, "_tw_pacer", None)
        if pacer is not None:
            pacer.flush()    # drains deque via _reveal_chars synchronously
    self._animating = False
    self._blink_visible = True
```

**Step C — Delete dead code**

Delete from `LiveLineWidget`:
- `_drain_chars` method (`renderers.py:734–775`)
- `_enqueue_char` method (`renderers.py:721–731`)
- `self._tw_burst` assignment in `on_mount()` (line 550) — only used in `_drain_chars`
- `_typewriter_burst_threshold` from the `import hermes_cli.tui.widgets as _w` block (or wherever imported)

Remove from `renderers.py` top-level imports:
- `work` from `from textual import events, work` → `from textual import events`
- `import asyncio` (all remaining `asyncio.*` references are inside `_drain_chars`, which is deleted)

Keep a re-export alias for `_TW_CHAR_QUEUE_MAX` so existing tests that import it from `renderers` don't break:

```python
# renderers.py — compat re-export; constant lives in utils.py
from hermes_cli.tui.widgets.utils import _TW_CHAR_QUEUE_MAX as _TW_CHAR_QUEUE_MAX  # noqa: F401
```

**Step D — Migrate affected tests**

The following test files reference deleted symbols and must be updated:

| File | Symbols referenced | Action |
|------|-------------------|--------|
| `tests/tui/test_typewriter.py` | `_char_queue`, `_drain_chars`, `_enqueue_char` | Replace with pacer-based assertions; keep test intent |
| `tests/tui/test_streaming_buffer_safety.py` | `_char_queue`, `_enqueue_char`, `_TW_CHAR_QUEUE_MAX` | Replace queue access with `_tw_pacer._buf`; constant stays via re-export |
| `tests/tui/test_streaming_response.py` | `live._char_queue`, `live._drain_chars()` | Replace with `live._tw_pacer.feed()` + reveal assertions |
| `tests/tui/test_aud4_st_fixes.py:137` | `inspect.getsource(LiveLineWidget._drain_chars)` | Replace getsource check with equivalent pacer invariant |
| `tests/tui/test_streaming_polish.py:176–199` | `_TW_CHAR_QUEUE_MAX`, `_char_queue` overflow test | Rewrite `test_typewriter_queue_overflow_does_not_lose_chars` as a large-batch pacer+flush test; deque is unbounded so overflow premise is gone; new test: feed `_TW_CHAR_QUEUE_MAX + 904` chars, call `flush()`, assert all chars received via `_reveal_chars` without loss |

Migrated tests must preserve the original intent (typewriter paces chars, burst doesn't collapse, cursor appears during animation).

### Behavior table

| Condition | Before | After |
|-----------|--------|-------|
| LLM sends 200 chars in one chunk | burst fires, all 200 appear in ~1 tick | pacer emits `floor(elapsed / (1/cps))` per 60fps tick |
| LLM stream pauses >0.5s | queue timeout wait, then continue | pacer timer stops; resumes on next `feed()` |
| `flush()` at stream end | sync `get_nowait()` loop | `pacer.flush()` drains via `_reveal_chars` |
| cps=0 / typewriter disabled | falls through to `append()` | pacer not created; same fallthrough |
| ANSI sequence in chunk | stored as split chars, may emit partial | `feed_atomic()` stores as one unit; always emitted intact |

### Tests (7)

- `test_twr1_chars_reveal_at_configured_rate` — inject mock clock; feed 200 chars; advance 1/60s; assert `_buf` contains ≤ `ceil(cps/60)` chars
- `test_twr1_burst_does_not_dump_all_chars` — feed 200 chars; advance single tick; assert fewer than 200 in buf
- `test_twr1_animating_true_on_feed` — call `feed("hello")`; assert `_animating` is True before pacer drains
- `test_twr1_animating_false_after_drain` — drain pacer fully; assert `_animating` is False
- `test_twr1_flush_drains_immediately` — feed 100 chars; call `flush()`; assert all chars in `_buf` without advancing time
- `test_twr1_disabled_typewriter_bypasses_pacer` — `_tw_enabled=False`; `feed()` calls `append()` directly, no pacer
- `test_twr1_on_unmount_stops_pacer` — mount/unmount; assert pacer registered via `_register_pacer` stops on unmount

---

## TWR-2 (MED) — ANSI atomicity through CharacterPacer

### Problem

Before TWR-1, `feed()` parses ANSI sequences atomically so `_buf` never contains a partial escape code between renders. After TWR-1, chunks are routed to `CharacterPacer` which (in its original `feed()`) iterates char-by-char. Without `feed_atomic()`, `_tick` may pop a mid-sequence batch (e.g. `\x1b` + `[` + `3` without `2m`), producing a corrupt ANSI prefix in the rendered line.

`feed_atomic()` (introduced in TWR-1, Step A) resolves this. This section specifies the contract and tests.

### Contract

- `CharacterPacer.feed(chars: str)` — splits into individual chars; use for plain text
- `CharacterPacer.feed_atomic(token: str)` — appends whole token as one deque entry; use for ANSI sequences and any multi-char atom
- `_tick` pops deque entries regardless of entry length; emits `"".join(batch)` — always atomic because each entry is already atomic

### Tests (3)

- `test_twr2_ansi_sequence_emitted_atomically` — feed chunk `"hi\x1b[32mbye"`; drain one entry at a time; assert `\x1b[32m` never split across two reveals
- `test_twr2_mixed_ansi_and_text_ordering` — feed `"abc\x1b[1mdef"`; full drain; assert reveals concatenate to the original string in order
- `test_twr2_feed_atomic_single_char` — `feed_atomic("x")` is equivalent to `feed("x")` (deque has one entry `"x"`)

---

## TWR-3 (MED) — `_animating` idle flip when pacer exhausts

### Problem

Without a notification when the pacer empties, `_animating` stays `True` after stream end. `get_content_height` returns 1 instead of 0 and the cursor glyph persists on an empty widget.

### Fix

`_reveal_chars` (defined in TWR-1) already sets `self._animating = bool(self._tw_pacer._buf)` after each reveal. This covers the common case: when the last char is emitted, `_tw_pacer._buf` is empty → `_animating` becomes False → reactive repaint.

Edge case: `flush()` drains the pacer synchronously then sets `self._animating = False` explicitly — handles the end-of-stream sentinel path.

No additional code beyond TWR-1.

### Tests (3)

- `test_twr3_height_collapses_after_drain` — after full drain, `get_content_height` returns 0
- `test_twr3_cursor_not_rendered_after_drain` — `render()` after drain returns `Text("")` (no `▌`)
- `test_twr3_animating_stays_true_mid_stream` — after partial drain (still chars in pacer), `_animating == True`

---

## TWR-4 (LOW) — `cps` formula via `_tw_delay`

### Problem

Original spec used `int(1.0 / max(_typewriter_delay_s(), 1e-9))`, calling the accessor twice. `_tw_delay` is already cached in `on_mount`.

### Fix

Use the already-cached value:

```python
cps = int(round(1.0 / max(self._tw_delay, 1e-9)))
```

This is already reflected in TWR-1's Step B. No additional code.

### Tests (3)

- `test_twr4_cps_matches_configured_speed` — config speed=120 → pacer created with cps=120
- `test_twr4_cps_zero_when_delay_zero` — config speed=0 → pacer cps=0 (pass-through)
- `test_twr4_cps_clamped_positive` — config speed=1e12 → cps is finite positive int

---

## Implementation order

1. TWR-2 (Step A: `CharacterPacer.feed_atomic`) — prerequisite for TWR-1
2. TWR-1 (Steps B/C/D: replace drain loop, migrate tests) — main wiring
3. TWR-3 / TWR-4 — trivially satisfied by TWR-1's `_reveal_chars` implementation

---

## Test file layout

```python
# tests/tui/test_twr_typewriter_pacing.py

class TestTWR1PacerWiring:      # 7 tests — pacer replaces _drain_chars
class TestTWR2AnsiAtomicity:    # 3 tests — feed_atomic contract
class TestTWR3AnimatingIdle:    # 3 tests — _animating idle flip
class TestTWR4CpsFormula:       # 3 tests — cps from _tw_delay
# Total: 16 tests
```

Migrated tests in existing files (not counted above):
- `test_typewriter.py` — replace queue-based assertions with pacer-based
- `test_streaming_buffer_safety.py` — replace `_char_queue` access with `_tw_pacer._buf`
- `test_streaming_response.py` — replace `_drain_chars` calls
- `test_aud4_st_fixes.py` — replace getsource check

All new tests stub `CharacterPacer` with `FakePacer` or use mock clock. No full app mounts.
