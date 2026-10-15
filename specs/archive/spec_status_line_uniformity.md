# Status Line — Uniform Readout Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** M-CTX-1, L-TITLE-1, L-TOK-1 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_status_line_uniformity.py`
**Estimated tests:** ~10

Note: L-BANNER-1 (`455 commits behind` collapse behaviour) is dropped from this spec. `widgets/info_banner.py` does not exist; the feature would require a new module. This belongs in a standalone new-feature spec.

---

## Summary

Three inconsistencies in the live readouts:

1. **M-CTX-1** — Context counter shows `0` during streaming. `status_context_tokens` on the app (reactive, `int`) is initialised to `0` and **never written to** by any code path — the reactive has no updater. The status bar reads it, but because it's never populated with the committed context count, it always shows 0. This spec adds the missing write site.
2. **L-TITLE-1** — No streaming indicator in the OS titlebar. Adds a cycling spinner glyph in the app title during active turns.
3. **L-TOK-1** — `GLYPH_NO_DATA tok/s` (`— tok/s`) may display briefly on first-chunk because `_refresh_live_response_metrics` initialises `live_tok_s = 0.0` (not `None`), which sends `tok_s=0.0` to the renderer, potentially showing `0 tok/s` on the first frame instead of a meaningful rate.

---

## M-CTX-1 — Context counter shows 0 during or before the first streaming turn

### Problem

`status_bar.py` (lines 865-870, 880-893) reads `getattr(app, "status_context_tokens", 0)`. The reactive `status_context_tokens: reactive[int] = reactive(0)` (app.py:350) IS written: `cli.py:2957` sets `tui.status_context_tokens = snapshot["context_tokens"]` when a context snapshot is available.

The bug: this write fires after the context snapshot is taken, which may be at turn-end or at a point in the API response cycle that doesn't include the pre-turn context size. During the FIRST streaming turn (no prior snapshot), `status_context_tokens` is 0.

### Fix

Investigate when `cli.py:2957` fires relative to streaming start. If it fires only at turn-end:
- At streaming start, read the current context count from whatever pre-turn state is available (e.g., the `context_tokens` in the API's initial response metadata) and write it to `status_context_tokens` immediately, before streaming begins.

If `status_context_tokens` is already being set to a non-zero value before streaming, the bug may be a rendering issue (status bar not refreshing mid-turn). Verify by logging `status_context_tokens` at streaming start.

Do not reset `status_context_tokens` to 0 at streaming start — keep the prior committed value.

### Tests (4)

- `test_context_tokens_not_reset_at_stream_start` — set `status_context_tokens = 1000`; start streaming; assert still 1000.
- `test_status_bar_shows_nonzero_after_first_snapshot` — simulate `tui.status_context_tokens = 5000`; assert status bar renders `5000` (not 0).
- `test_context_tokens_reactive_drives_bar` — write `status_context_tokens` and trigger bar render; assert reflected in output.
- `test_zero_context_on_fresh_session` — new session, no snapshot yet; assert 0 displayed.

---

## L-TITLE-1 — OS titlebar has no streaming activity indicator

### Problem / Feature

During an active streaming turn, `self.title` remains `"Hermes"`. A cycling spinner in the title signals activity in the OS titlebar.

`_on_streaming_start` exists at line 1934 in `app.py`. It currently only sets `self.status_streaming = True`. `_on_streaming_end` exists at line 1938.

### Implementation

```python
# app.py — instance attributes (set in __init__, matching pattern of _metrics_h etc.)
# self._title_timer: Timer | None = None   (add to __init__)
# self._title_spinner_idx: int = 0         (add to __init__)

_TITLE_SPINNER_FRAMES = "◐◓◑◒"   # module-level constant

def _on_streaming_start(self, **_: object) -> None:
    self.status_streaming = True
    self._title_spinner_idx = 0
    self._title_timer = self.set_interval(0.25, self._tick_title_spinner)  # il-timer-exempt: stored in handle

def _on_streaming_end(self, **_: object) -> None:
    self.status_streaming = False
    if timer := self._title_timer:
        timer.stop()
        self._title_timer = None
    self.title = "Hermes"

def _tick_title_spinner(self) -> None:
    frame = _TITLE_SPINNER_FRAMES[self._title_spinner_idx % 4]
    self.title = f"{frame} Hermes"
    self._title_spinner_idx += 1
```

Pattern matches existing timer handles (`_metrics_h`, `_fps_h`) in the same file.

### Tests (3)

- `test_title_idle_no_glyph` — no streaming; assert `self.title == "Hermes"`.
- `test_title_glyph_cycles_during_stream` — advance timer 2 ticks; assert `self.title` changed between ticks.
- `test_title_glyph_from_known_set` — during stream; assert leading char ∈ `"◐◓◑◒"`.

---

## L-TOK-1 — First-chunk tok/s shows `0` instead of live rate

### Problem

`_refresh_live_response_metrics` (`app.py:1986`) initialises `live_tok_s = 0.0`:

```python
live_tok_s = 0.0
if self._response_token_window:
    token_sum = sum(tokens for _, tokens in self._response_token_window)
    span = max(now - self._response_token_window[0][0], 0.2)
    live_tok_s = token_sum / span
msg.set_response_metrics(tok_s=live_tok_s, ...)
```

When the window is non-empty (first chunk present), `live_tok_s` is computed. But on the very first timer tick after the turn starts (before the first chunk arrives), `live_tok_s = 0.0` is sent to `set_response_metrics`. The renderer at `renderers.py:998` checks `if self._response_tok_s is not None` — since 0.0 is not None, it displays `0 tok/s` instead of `— tok/s` on the first frame.

### Fix

Use `None` as the sentinel for "no data yet":

```python
# app.py — in _refresh_live_response_metrics:
live_tok_s: float | None = None
if self._response_token_window:
    token_sum = sum(tokens for _, tokens in self._response_token_window)
    span = max(now - self._response_token_window[0][0], 0.2)
    live_tok_s = token_sum / span
msg.set_response_metrics(tok_s=live_tok_s, streaming=True, elapsed_s=elapsed)
```

`set_response_metrics` already accepts `tok_s: float | None` (verify against its signature). When `tok_s=None`, `renderers.py` shows `GLYPH_NO_DATA tok/s` (the `—`) instead of `0 tok/s`.

### Tests (3)

- `test_first_tick_before_chunks_shows_em_dash` — empty window; call `_refresh_live_response_metrics`; assert `_response_tok_s is None` → renderer shows `—`.
- `test_first_chunk_yields_nonzero_tok_s` — inject one token chunk; call refresh; assert `live_tok_s > 0` → renderer shows numeric value.
- `test_multi_chunk_uses_window_average` — inject 3 chunks with known timestamps; assert `live_tok_s` matches expected window average.

---

## Implementation order

1. L-TOK-1 — isolated change in `_refresh_live_response_metrics`.
2. M-CTX-1 — find and add the missing write site for `status_context_tokens`.
3. L-TITLE-1 — extend `_on_streaming_start` / `_on_streaming_end`.

---

## Test file layout

```python
# tests/tui/test_status_line_uniformity.py

class TestContextCounter: ...   # 4 tests (M-CTX-1)
class TestTitleGlyph: ...       # 3 tests (L-TITLE-1)
class TestTokRate: ...          # 3 tests (L-TOK-1)
# Total: 10 tests
```
