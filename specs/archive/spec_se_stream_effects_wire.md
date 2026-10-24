# SE — Stream Effects Wire-Up for Prose Streaming

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Stream effects (gradient, glow, shimmer, etc.) never applied to response text
**Test file:** `tests/tui/test_se_stream_effects_wire.py`
**Estimated tests:** 17
**Depends on:** TWR spec (SE-2 uses `_reveal_chars` from TWR-1 for cleanest token call site; SE-2 also patches `append()` as fallback so both paths register tokens)

---

## Summary

`stream_effects.py` contains 13 fully-implemented visual effects (gradient tail, glow settle, shimmer, decrypt, cascade, etc.) and a complete `StreamEffectRenderer` protocol. The effects are wired into `ThinkingWidget` but are completely absent from `LiveLineWidget`, which renders all prose streaming output. Config (`terminal.stream_effect.enabled`) is read by `_stream_effect_cfg()` but the result is never used in the prose path. This spec wires the effect system into `LiveLineWidget`: instantiation at mount, token registration on each revealed char batch, animation clock ticking, and effect-transformed render output.

---

## SE-1 (HIGH) — No StreamEffectRenderer instantiated for prose streaming

### Problem

`LiveLineWidget.on_mount()` (`renderers.py:541`) never calls `make_stream_effect()`. The effect config is read by `_stream_effect_cfg()` in `widgets/_stream_effect.py` but never consulted from `renderers.py`. Setting `terminal.stream_effect.enabled: gradient_tail` (or any non-"none" value) has zero visible effect on the response pane.

### Fix

Add `import threading` at module level in `renderers.py` (alongside existing top-level imports). Do **not** use an alias or import inside `on_mount`.

In `LiveLineWidget.on_mount()`, after the typewriter init block, add:

```python
from hermes_cli.tui.widgets._stream_effect import _stream_effect_cfg
se_cfg = _stream_effect_cfg()
self._se_lock: threading.Lock = threading.Lock()
if se_cfg.get("stream_effect", "none") != "none":
    try:
        from hermes_cli.stream_effects import make_stream_effect
        self._se_effect = make_stream_effect(se_cfg, self._se_lock)
    except Exception:
        _log.warning("LiveLineWidget: failed to load stream effect; disabling", exc_info=True)
        self._se_effect = None
else:
    self._se_effect = None
```

The `try/except` guards against import errors or bad config without crashing the widget.

### Tests (3)

- `test_se1_effect_instantiated_when_cfg_non_none` — patch `_stream_effect_cfg` → `{"stream_effect": "gradient_tail", ...}`, patch `make_stream_effect` → sentinel; mount `LiveLineWidget`; assert `_se_effect is sentinel`
- `test_se1_no_effect_when_cfg_none` — patch cfg → `{"stream_effect": "none"}`; mount; assert `_se_effect is None`
- `test_se1_effect_none_if_import_fails` — patch `make_stream_effect` → raises `ImportError`; mount; assert `_se_effect is None` and warning logged

---

## SE-2 (HIGH) — `register_token_tui` never called; effects have no token events

### Problem

Effects like `GradientTailEffect`, `DecryptEffect`, and `CascadeRevealEffect` track per-token state via `register_token_tui(token)` (`stream_effects.py:108`). This is never called from `LiveLineWidget`. Without it, token-position-dependent effects produce empty or stale output.

### Fix

**In `_reveal_chars()` (from TWR-1)**, after updating `_buf`:

```python
if getattr(self, "_se_effect", None) is not None:
    with self._se_lock:
        self._se_effect.register_token_tui(chars)
```

**In `append()` (`renderers.py:680`)** — covers the non-typewriter path:

```python
def append(self, chunk: str) -> None:
    self._buf += chunk
    if "\n" in self._buf:
        self._commit_lines()
    if getattr(self, "_se_effect", None) is not None:
        with self._se_lock:
            self._se_effect.register_token_tui(chunk)
```

Both paths must call `register_token_tui` so effects work regardless of whether typewriter is enabled.

### Tests (3)

- `test_se2_register_called_on_reveal` — stub `_se_effect`; call `_reveal_chars("hello")`; assert `register_token_tui("hello")` called
- `test_se2_register_called_on_append` — disable typewriter (`_tw_enabled=False`); call `feed("world")`; assert `register_token_tui("world")` called via `append()`
- `test_se2_no_error_when_effect_none` — `_se_effect=None`; call both `_reveal_chars` and `append()`; no AttributeError

---

## SE-3 (HIGH) — No animation timer; frame-advancing effects never tick

### Problem

Effects like `GlowSettleEffect` (`stream_effects.py`) and `ShimmerEffect` advance their internal frame counter via `tick_tui()`, which returns `True` when a repaint is needed. Without a periodic call, these effects produce frame-0 output forever — effectively static.

Note: `BreatheEffect` (`stream_effects.py:439`) sets `needs_clock = False` and drives itself via `time.monotonic()` in `render_tui()`. It does NOT need `tick_tui()`. The timer added here benefits `GlowSettleEffect`, `ShimmerEffect`, `DecryptEffect`, `CascadeRevealEffect`, and `NierEffect`.

`ThinkingWidget` uses `self.set_interval(interval, self._tick)` for a similar purpose.

### Fix

In `LiveLineWidget.on_mount()`, after instantiating `_se_effect`:

```python
if self._se_effect is not None:
    hz = 12  # matches ThinkingWidget tick rate
    self._se_timer = self._register_timer(
        self.set_interval(1 / hz, self._se_tick)
    )
```

Add `_se_tick` method:

```python
def _se_tick(self) -> None:
    se = getattr(self, "_se_effect", None)
    if se is None:
        return
    with self._se_lock:
        needs_repaint = se.tick_tui()
    if needs_repaint and self._buf:
        self.refresh()
```

Only refresh when `_buf` is non-empty — no point ticking an idle widget.

The timer is registered via `_register_timer`, which means `ManagedTimerMixin._stop_all_managed()` stops it on unmount automatically.

### Tests (4)

- `test_se3_timer_scheduled_when_effect_active` — assert `set_interval` called with `1/12` when effect is non-None
- `test_se3_tick_calls_tick_tui` — call `_se_tick()`; assert `_se_effect.tick_tui()` called
- `test_se3_refresh_called_when_tick_returns_true_and_buf_nonempty` — stub `tick_tui` → True, `_buf="x"`; assert `refresh()` called
- `test_se3_no_refresh_when_buf_empty` — stub `tick_tui` → True, `_buf=""`; assert `refresh()` NOT called

---

## SE-4 (HIGH) — `render()` ignores effect; raw buf rendered unconditionally

### Problem

`LiveLineWidget.render()` (`renderers.py:587`) always renders `_buf` through `apply_block_line` + `apply_inline_markdown`. Even with SE-1/2/3 implemented, the visual effect is never visible.

### Fix

After computing `buf` (the stripped string, after the `_ORPHANED_CSI_RE` substitution), add an effect branch before the `apply_block_line` call:

```python
se = getattr(self, "_se_effect", None)
if se is not None and buf:
    # Resolve skin colors via CSS variables (matches ThinkingWidget pattern).
    # get_css_variables() may return non-hex values like "auto 87%" for "text";
    # validate and fall back to safe defaults rather than passing corrupt strings.
    accent_hex = "#00d7ff"
    text_hex = "#ffffff"
    try:
        css_vars = self.app.get_css_variables()
        _a = css_vars.get("accent", "")
        if _a.startswith("#") and len(_a) in (4, 7, 9):
            accent_hex = _a
        _t = css_vars.get("text", "")
        if _t.startswith("#") and len(_t) in (4, 7, 9):
            text_hex = _t
    except Exception:  # il-ex-1-exempt: swallow — best-effort CSS var lookup; widget may be detached
        pass
    with self._se_lock:
        effect_text = se.render_tui(buf, accent_hex, text_hex)
    # render_tui() always returns a Text object; append cursor if animating.
    if self._animating and getattr(self, "_tw_cursor", True):
        effect_text.append("▌", style="blink")
    return effect_text
# Fall through to existing apply_block_line path when effect is None or disabled.
```

`render_tui()` always returns a `rich.text.Text` — it has no `None` return path. The fallback to `apply_block_line` is only taken when `_se_effect is None`.

### Behavior table

| State | `_se_effect` | `buf` | Output |
|-------|-------------|-------|--------|
| Effect active, buf non-empty | non-None | "hello" | `effect.render_tui(...)` result |
| Effect None (disabled) | None | "hello" | `apply_block_line` result (existing path) |
| No buf | any | "" | `Text("")` |
| Animating + effect | non-None, `_animating=True` | "hi" | effect result + `"▌"` (blink) |

### Tests (4)

- `test_se4_render_calls_render_tui_when_effect_active` — stub `_se_effect.render_tui` → `Text("styled")`; call `render()`; assert returns `Text("styled")`
- `test_se4_cursor_appended_with_blink_style` — `_animating=True`, `_tw_cursor=True`; assert `"▌"` with `style="blink"` in returned text
- `test_se4_falls_through_when_effect_disabled` — `_se_effect=None`; assert existing `apply_block_line` path runs
- `test_se4_css_vars_used_for_colors` — stub `app.get_css_variables()` → `{"accent": "#ff0000", "text": "#aaaaaa"}`; assert `render_tui` called with those hex values

---

## SE-5 (MED) — `clear_tui()` not called between stream turns

### Problem

`StreamEffectRenderer.clear_tui()` (`stream_effects.py:120`) resets per-line animation state. Without calling it between committed lines, gradient/glow/decrypt effects carry state from the previous line into the next.

### Fix

In `LiveLineWidget._commit_lines()` (`renderers.py:617`), call `clear_tui()` after each committed line — both in the pre-engine drain replay loop and in the main `engine.process_line` call:

```python
_se = getattr(self, "_se_effect", None)

# Pre-engine drain replay loop (renderers.py:661-672):
for buffered in buf:
    engine.process_line(buffered)
    if _se is not None:
        with self._se_lock:
            _se.clear_tui()

# Main committed-lines loop (renderers.py:630):
for committed in lines[:-1]:
    # ... existing blank-collapse logic ...
    engine.process_line(committed)
    if _se is not None:
        with self._se_lock:
            _se.clear_tui()
```

Also call at the end of `flush()`, after the pacer drains:

```python
# flush() — after pacer.flush() / existing drain:
se = getattr(self, "_se_effect", None)
if se is not None:
    with self._se_lock:
        se.clear_tui()
```

The call must be **inside the committed-lines loop** in `_commit_lines()` so each line boundary resets state. A single call at the end of the method is insufficient when `_buf` contains multiple newlines.

### Tests (3)

- `test_se5_clear_called_per_committed_line` — feed `"line1\nline2\nline3\n"`; assert `clear_tui()` called exactly 3 times (once per committed line)
- `test_se5_clear_called_on_flush` — call `flush()`; assert `clear_tui()` called at least once
- `test_se5_no_error_when_effect_none` — `_se_effect=None`; call `flush()` and feed newlines; no AttributeError

Note: `clear_tui()` is called in both the pre-engine-drain replay loop and the main committed-lines loop, so replayed buffered lines also reset effect state between lines.

---

## Implementation order

1. SE-1 — instantiation at mount; prerequisite for all others
2. SE-2 — token registration; TWR-1 must land first for `_reveal_chars` site; `append()` site is independent
3. SE-3 — tick timer; independent from SE-2 once SE-1 is done
4. SE-4 — render integration; depends on SE-1; benefits from SE-2/3 being live
5. SE-5 — state clear on line commit; after SE-4 is verified working end-to-end

---

## Test file layout

```python
# tests/tui/test_se_stream_effects_wire.py

class TestSE1Instantiation:     # 3 tests
class TestSE2TokenRegistration: # 3 tests
class TestSE3TickTimer:         # 4 tests
class TestSE4RenderIntegration: # 4 tests
class TestSE5ClearOnCommit:     # 3 tests
# Total: 17 tests
```

All tests use `MagicMock()` for `_se_effect`. No full app mounts. `LiveLineWidget` tested in isolation with `app=MagicMock()`.
