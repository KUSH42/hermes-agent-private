# Streaming — Engine Safety Guards Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** L2 (ANSI corruption on drop), L3 (panel unmount race), L4 (emoji mount unbounded)
**Test file:** `tests/tui/test_streaming_engine_safety.py`
**Estimated tests:** 18

---

## Summary

Three safety gaps in `ResponseFlowEngine` (`response_flow.py`): a dropped chunk
mid-ANSI-sequence leaves `_partial` holding an orphaned CSI tail that corrupts the
next partial preview; `_open_code_block()` calls `panel._mount_nonprose_block()`
without checking whether the panel is still mounted, which raises a Textual
`MountError` if the panel was removed during streaming; and `_mount_emoji()` has no
per-turn cap, allowing a response with many `:name:` tokens to mount an unbounded
number of image widgets.

`response_flow.py` currently has no `logging` import. All three fixes add
`logger.debug()` calls, so the first step is adding the logger.

---

## L2 — ANSI partial corruption when chunk is dropped

### Problem

`response_flow.py:619–643`: `feed(chunk)` appends the chunk to `_partial` and
routes it to the active code block via `_route_partial`.  When a chunk is dropped
by `IOService.write_output()` (queue full), the next chunk arrives mid-ANSI-
sequence.  `_partial` then contains an orphaned CSI tail such as `"[38;2;200;100;0m"`
(missing leading `\x1b`).  When this is passed to `StreamingCodeBlock.feed_partial()`,
the fragment renders with visible garbage or mis-coloured text.

```python
# response_flow.py:630
self._partial += chunk    # chunk may be mid-sequence after a drop
if self._partial:
    self._route_partial(self._partial)
```

### Fix

Declare a module-level regex constant `_ORPHANED_CSI_RE` that strips CSI bodies
**not** preceded by an ESC byte, using a negative lookbehind:

```python
# response_flow.py — near other _RE module constants
_ORPHANED_CSI_RE = re.compile(r"(?<!\x1b)\[[0-9;]+[A-Za-z]")
```

`re` is already imported at the top of `response_flow.py`.  Do **not** import
`_ORPHANED_CSI_RE` from `renderers.py`; that module's regex lacks the lookbehind
and would strip the CSI body from valid sequences like `\x1b[32m`.

Apply the regex to `_partial` before routing.  Replace lines 631-632 (the shared
routing block at method-body indent, not the `else` clause body at line 630):

```python
# response_flow.py — complete feed() method after the fix
def feed(self, chunk: str) -> None:
    """Update partial preview for the in-progress line.

    Called from _consume_output() on every chunk.  Does NOT process
    complete lines — that remains _commit_lines() → process_line().
    Manages _partial so flush() can drain it at end-of-turn.
    """
    if "\n" in chunk:
        self._clear_partial_preview()
        self._partial = chunk.rsplit("\n", 1)[1]
    else:
        self._partial += chunk
    if self._partial:
        clean = _ORPHANED_CSI_RE.sub("", self._partial)
        if clean:
            self._route_partial(clean)
```

`_partial` itself is left unchanged (holds raw accumulated text so that a
subsequent chunk can complete the sequence).  Only the routed copy is stripped.

### Behavior table

| `_partial` content | `clean` after strip | Action |
|--------------------|---------------------|--------|
| `"hello"` | `"hello"` | routed unchanged |
| `"\x1b[32mhello"` | `"\x1b[32mhello"` | routed unchanged (lookbehind preserves valid ESC-prefixed CSI) |
| `"[32mhello"` (orphaned CSI) | `"hello"` | orphaned prefix stripped before routing |
| `"hello [38;2;0;0;0mworld"` | `"hello world"` | mid-string orphan stripped |
| `"\x1b[32m"` (complete, no text) | `"\x1b[32m"` | routed; valid ANSI intact |
| `"[0m"` only | `""` | `clean` empty → `_route_partial` not called |
| `""` | `""` | not routed (no change) |

### Tests (5)

- `test_partial_orphaned_csi_stripped_before_route` — call `feed("[38;2;0;0;0mtext")`;
  captured `_route_partial` arg has no orphaned CSI prefix
- `test_partial_valid_ansi_not_stripped` — call `feed("\x1b[32mtext")`; routed
  fragment unchanged (lookbehind preserves the sequence)
- `test_partial_raw_unchanged_after_feed` — `_partial` still holds raw accumulated
  bytes (not stripped)
- `test_partial_empty_not_routed` — `feed("")` does not call `_route_partial`
- `test_partial_no_route_when_clean_is_empty` — chunk is purely orphaned CSI with
  no text; stripped clean is empty; `_route_partial` not called

---

## L3 — Panel unmount race in `_open_code_block`

### Problem

`response_flow.py:1330–1342`: `_open_code_block()` creates a `StreamingCodeBlock`
and immediately calls `self._mount_code_block(block)`, which calls
`self._panel._mount_nonprose_block(block)`.  If the panel was removed from the DOM
between the last chunk arriving and `process_line()` executing (e.g. user navigated
away, or a test tears down the app), Textual raises `MountError: ... not in the
layout` or `NoMatches`.

`ReasoningFlowEngine` overrides `_mount_code_block()` (line 1415) and calls
`self._panel.mount(block, before=self._panel._live_line)` directly — it does not
call the base class method — so the base class guard alone is insufficient.

```python
# base class (line 1330)
def _mount_code_block(self, block):
    self._panel._mount_nonprose_block(block)   # no is_mounted guard

# subclass (line 1415)
def _mount_code_block(self, block):
    block.add_class("reasoning-code-block")
    self._panel.mount(block, before=self._panel._live_line)  # also unguarded
```

### Fix

Guard **both** `_mount_code_block` implementations with `self._panel.is_mounted`
(`Widget.is_mounted` is a built-in Textual bool property).  On guard failure, log a
debug message and set `self._detached = True` so subsequent `process_line` and
`feed` calls skip DOM mutations.

```python
# response_flow.py — ResponseFlowEngine._mount_code_block (replace line 1330-1332)
def _mount_code_block(self, block: "StreamingCodeBlock") -> None:
    """Mount block into output DOM. Override in subclasses."""
    if not getattr(self._panel, "is_mounted", False):
        logger.debug(
            "ResponseFlowEngine._mount_code_block: panel unmounted, skipping block mount"
        )
        self._detached = True
        return
    self._panel._mount_nonprose_block(block)

# response_flow.py — ReasoningFlowEngine._mount_code_block (replace line 1415-1418)
def _mount_code_block(self, block: "StreamingCodeBlock") -> None:
    """Mount dim code block inside ReasoningPanel, above the live line."""
    if not getattr(self._panel, "is_mounted", False):
        logger.debug(
            "ReasoningFlowEngine._mount_code_block: panel unmounted, skipping block mount"
        )
        self._detached = True
        return
    block.add_class("reasoning-code-block")
    self._panel.mount(block, before=self._panel._live_line)
```

Add `self._detached: bool = False` to `_init_fields()`.  At the top of
`process_line()` and `feed()`, guard with:

```python
if self._detached:
    return
```

`flush()` calls `self.process_line(pending)` (line 1065) when draining `_partial`.
Since `process_line` is guarded, the detached-engine flush path is safe with no
additional guard on `flush()` itself.

### Behavior table

| `_panel.is_mounted` | Engine | Action |
|---------------------|--------|--------|
| `True` | Either | mount proceeds normally |
| `False` | Base | debug log, `_detached = True`, block not mounted |
| `False` | Reasoning | debug log, `_detached = True`, block not mounted |
| Subsequent `process_line` after detach | Either | returns immediately |
| Subsequent `feed` after detach | Either | returns immediately |

### Tests (7)

- `test_mount_code_block_when_panel_mounted` — normal path; `_mount_nonprose_block`
  called
- `test_mount_code_block_skipped_when_panel_unmounted` — `panel.is_mounted = False`;
  `_mount_nonprose_block` not called; `_detached is True`
- `test_detached_sets_on_unmount_guard` — after guard fires, `engine._detached` is
  True
- `test_process_line_noop_when_detached` — call `process_line("text")` with
  `_detached = True`; no DOM mutations attempted
- `test_feed_noop_when_detached` — same for `feed("text")`
- `test_debug_logged_on_unmount_guard` — `logger.debug` called with
  "panel unmounted" message
- `test_reasoning_engine_mount_code_block_guarded` — construct `ReasoningFlowEngine`
  with mock panel; set `panel.is_mounted = False`; call `_mount_code_block(mock_block)`;
  assert `panel.mount` not called and `engine._detached is True`

---

## L4 — Emoji mount count unbounded

### Problem

`response_flow.py:1018–1058`: `_mount_emoji()` mounts an `InlineImage` or animated
emoji widget for each `:name:` token in a response, with no cap.  A response
containing 200 `:smile:` tokens mounts 200 image widgets, causing a Textual layout
thrash and potentially an OOM in PIL image cache.

### Fix

Add `_emoji_mounts: int = 0` and `_MAX_EMOJI_MOUNTS: int = 50` (class constant) to
`ResponseFlowEngine`.  Increment in `_do_mount()` inside `_mount_emoji()`; skip
mount and log a debug message when the cap is reached.  Reset `_emoji_mounts` in
`flush()` so the cap applies per-turn, not per-session.

`_do_mount()` is a nested function that closes over `self` from the enclosing
`_mount_emoji()` method, so `self._emoji_mounts` is directly accessible inside it.
The cap check and increment happen inside `_do_mount()` (not in `_mount_emoji()`)
because `_do_mount` is always called on the event-loop thread (directly or via
`app.call_from_thread`), keeping counter mutations single-threaded.

The existing `except Exception: pass` in `_do_mount()` (line 1050) is a bare
swallow with no rationale.  Add a comment explaining why swallowing is correct here:

```python
except Exception:
    # Mount may fail if panel is removed between call_from_thread scheduling
    # and execution; treat as a no-op, not an error.
    pass
```

```python
# response_flow.py — class body
_MAX_EMOJI_MOUNTS: int = 50

# _init_fields():
self._emoji_mounts: int = 0

# _mount_emoji() — inside _do_mount(), before the existing try block
def _do_mount() -> None:
    if self._emoji_mounts >= self._MAX_EMOJI_MOUNTS:
        logger.debug(
            "ResponseFlowEngine._mount_emoji: cap reached (%d), skipping '%s'",
            self._MAX_EMOJI_MOUNTS, name,
        )
        return
    self._emoji_mounts += 1
    try:
        if entry.n_frames > 1 and use_images:
            ...
        elif use_images:
            ...
    except Exception:
        # Mount may fail if panel is removed between call_from_thread scheduling
        # and execution; treat as a no-op, not an error.
        pass

# flush() — after self._emitted_media_urls.clear() (the last reset in flush)
self._emoji_mounts = 0
```

### Behavior table

| `_emoji_mounts` | Action |
|-----------------|--------|
| < 50 | counter incremented; mount proceeds |
| = 50 | debug log, mount skipped, counter not incremented |
| After `flush()` | counter reset to 0 for next turn |

### Tests (6)

- `test_emoji_mount_increments_counter` — mount one emoji; `engine._emoji_mounts == 1`
- `test_emoji_mount_cap_prevents_excess` — call `_mount_emoji` 55 times; exactly 50
  widgets mounted
- `test_emoji_mount_cap_logs_debug` — on 51st call, `logger.debug` called with
  "cap reached"
- `test_emoji_mount_reset_on_flush` — mount 50 emojis, call `flush()`; counter == 0
- `test_emoji_mount_cap_constant` — `_MAX_EMOJI_MOUNTS` exists on class, value ≥ 10
- `test_emoji_mount_skipped_no_exception` — calling beyond cap does not raise

---

## Implementation order

1. **Logger** — add `import logging` and `logger = logging.getLogger(__name__)` to
   `response_flow.py` (no such logger exists today); required by all three fixes
2. **L2** — declare `_ORPHANED_CSI_RE` module constant + 2-line change in `feed()`;
   no structural change
3. **L3** — add `_detached` field to `_init_fields()` + guard in both
   `ResponseFlowEngine._mount_code_block` and `ReasoningFlowEngine._mount_code_block`
   + early-returns in `process_line` / `feed`
4. **L4** — add `_emoji_mounts` + class constant + reset in `flush()` + bare-swallow
   comment; depends on `_init_fields()` touched by L3

---

## Files Changed

- `hermes_cli/tui/response_flow.py` — add logger, `_ORPHANED_CSI_RE`, feed() routing
  fix, `_detached` field + guards, `ReasoningFlowEngine._mount_code_block` guard,
  `_emoji_mounts` cap, `_MAX_EMOJI_MOUNTS`, flush reset, bare-swallow comment
- `tests/tui/test_streaming_engine_safety.py` — new file, 18 tests

---

## Test file layout

```python
# tests/tui/test_streaming_engine_safety.py

class TestPartialAnsiGuard:     # 5 tests  — L2
class TestPanelUnmountRace:     # 7 tests  — L3 (includes ReasoningFlowEngine case)
class TestEmojiMountCap:        # 6 tests  — L4
# Total: 18 tests
```

Tests for L2/L3 instantiate `ResponseFlowEngine` or `ReasoningFlowEngine` with a
`MagicMock` panel.  `panel.is_mounted` defaults to `True`; set to `False` for
guard tests.  Tests for L4 mock `_do_mount` internals to avoid needing PIL/Pillow
and real widget classes.  No full Textual app run required.
