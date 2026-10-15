# stream-effects — Token Reveal FX for Streaming Output

**Spec file:** `/home/xush/.hermes/stream-effects-spec.md`
**Status:** Implemented
**Priority:** P1
**Depends on:** ResponseFlow chunk streaming (implemented)

**Goal:** Implement `hermes_cli/stream_effects.py` (makes `demo_stream_effects.py`
runnable) and wire the streaming effects into `LiveLineWidget` for live TUI use.
Each effect visually marks newly-arrived tokens — flash, gradient tail, glow-settle,
or decrypt scramble — making it easy to see where the model is currently writing.

---

## 1. Problem

`demo_stream_effects.py` at `/home/xush/.hermes/demo_stream_effects.py` imports
`hermes_cli.stream_effects` which does not exist. The module specifies a clean
`StreamEffectRenderer` protocol (`make_stream_effect`, `VALID_EFFECTS`,
`_lerp_color`, `_get_accent_hex`) used by the demo to simulate streaming to a
raw terminal. The TUI's `LiveLineWidget` has no concept of token reveal effects —
it renders `_buf` as plain `Text.from_ansi()` on every repaint.

---

## 2. Goals

1. `hermes_cli/stream_effects.py` exists and the demo runs as-is.
2. Four streaming effects: `flash`, `gradient_tail`, `glow_settle`, `decrypt`.
3. Two static label effects: `shimmer`, `breathe` (demo side-by-side display; no
   TUI wiring needed — static label animation already exists in StatusBar).
4. `LiveLineWidget` optionally applies any streaming effect during `render()`.
5. Config at `terminal.stream_effect` in `config.yaml` (default: `none`).
6. Timer-based effects (`glow_settle`, `decrypt`) use `AnimationClock` in TUI —
   15 Hz repaint rate; no per-effect `set_interval` call.
7. `_get_accent_hex()` reads skin accent or falls back to `#FFD700`.

---

## 3. Non-Goals

- Applying effects to committed prose lines (only the live `LiveLineWidget` line).
- PTY / raw terminal mode effects beyond what the demo shows.
- Effects inside `StreamingCodeBlock` partial previews (already has `▌` cursor).
- Replacing the existing typewriter animation system.

---

## 4. Design

### 4.1 `hermes_cli/stream_effects.py`

```
hermes_cli/
  stream_effects.py        ← NEW canonical module
```

#### 4.1.1 Public API (matches demo imports)

```python
VALID_EFFECTS: list[str]                   # all effect names including "none"
_lerp_color: Callable[[str, str, float], str]   # re-export from animation.py
_get_accent_hex: Callable[[], str]         # reads skin, fallback "#FFD700"

def make_stream_effect(
    cfg: dict,
    lock: threading.Lock | None = None,
) -> "StreamEffectRenderer": ...
```

`make_stream_effect` reads `cfg["stream_effect"]` and returns the matching renderer.
`lock` is stored on the instance for use by callers (e.g. static animator threads in
the demo), but `on_token` does NOT acquire it internally — the demo caller holds the
lock before calling `on_token`. Passing `lock=None` is fine for TUI use (no stdout
writes). See §4.1.4 for the locking contract.

#### 4.1.2 `StreamEffectRenderer` base class

```python
class StreamEffectRenderer:
    active: bool = True             # False → caller should raw-write token
    needs_clock: bool = False       # True → requires timer ticks for animation

    # Terminal mode ─────────────────────────────────────────────────────
    def on_token(
        self,
        token: str,
        raw_buf: str,       # chars written so far on this line (NOT including token)
        vis_len: int,       # visible length of raw_buf
        text_ansi: str,     # ANSI code for base text color (e.g. "\033[38;2;...]m")
        term_width: int,
    ) -> None:
        """Write the styled token (and possibly redraw prior chars) to stdout."""

    def on_line_complete(self) -> None:
        """Newline received — reset per-line state."""

    def on_turn_end(self) -> None:
        """End of turn — reset all state."""

    # TUI mode ───────────────────────────────────────────────────────────
    def register_token_tui(self, token: str) -> None:
        """Called by LiveLineWidget when a new token arrives."""

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        """Return Rich Text for LiveLineWidget.render()."""
        from rich.text import Text
        return Text.from_ansi(buf)   # base fallback (no effect)

    def tick_tui(self) -> bool:
        """Called at 15 Hz from AnimationClock. Return True if repaint needed."""
        return False

    def clear_tui(self) -> None:
        """Called when a line commits — reset per-line state."""
```

#### 4.1.3 Effect classes

| Class | `active` | `needs_clock` | Terminal behavior | TUI behavior |
|-------|----------|---------------|-------------------|--------------|
| `NoneEffect` | False | False | raw-write (caller) | plain `Text.from_ansi` |
| `FlashEffect` | True | False | `\r` + dim prior buf + accent token | last-token-start chars at accent+bold |
| `GradientTailEffect` | True | False | `\r` + prior normal + gradient tail | last `length` chars get text→accent gradient (head→tail) |
| `GlowSettleEffect` | True | True | `\r` + all tokens at age-based brightness | per-token brightness from age |
| `DecryptEffect` | True | True | `\r` + resolved words + scrambled new word | words resolve word-by-word over `scramble_frames` |
| `ShimmerEffect` | True | False | per-call shimmer position advance | n/a — TUI uses AnimationClock path |
| `BreatheEffect` | True | False | per-call breathe oscillation | n/a |

**FlashEffect detail:**

```
_last_token_start: int = 0   # char offset of last token's first char
_buf_len: int = 0            # running accumulated char count for this line

register_token_tui(token):
    _last_token_start = _buf_len   # start = current end (before appending)
    _buf_len += len(token)

on_line_complete() / clear_tui():
    _last_token_start = 0
    _buf_len = 0

render_tui(buf, accent_hex, text_hex):
    t = Text()
    t.append(buf[:_last_token_start], style=f"{text_hex}")
    t.append(buf[_last_token_start:], style=f"bold {accent_hex}")
    return t
```

`register_token_tui` is called AFTER `LiveLineWidget._buf += chunk`, but the
FlashEffect does not read `_buf` directly — it tracks its own `_buf_len` counter
so it is independent of call ordering.

**GradientTailEffect detail:**

```
length: int = cfg.get("stream_effect_length", 16)

render_tui(buf, accent_hex, text_hex):
    t = Text()
    tail_start = max(0, len(buf) - length)
    t.append(buf[:tail_start], style=f"{text_hex}")
    tail = buf[tail_start:]
    for i, ch in enumerate(tail):
        frac = (i + 1) / max(len(tail), 1)   # 1/n at head → 1.0 at tail end (newest)
        color = lerp_color(text_hex, accent_hex, frac)
        t.append(ch, style=color)
    return t
```

`frac` increases from `1/len(tail)` (oldest visible char in gradient, near-text) to `1.0`
(last char, newest, full accent). Each char is slightly more accent than the previous.

**GlowSettleEffect detail:**

```
_tokens: list[tuple[int, int, int]]  # (start, end, age) per token on current line
_buf_len: int = 0                    # running char count for this line
settle_frames: int = cfg.get("stream_effect_settle_frames", 6)

register_token_tui(token):
    start = _buf_len
    _buf_len += len(token)
    _tokens.append((start, _buf_len, 0))

tick_tui() -> bool:
    changed = False
    for i, (s, e, age) in enumerate(_tokens):
        if age < settle_frames:
            _tokens[i] = (s, e, age + 1)
            changed = True
    return changed

render_tui(buf, accent_hex, text_hex):
    t = Text(buf, style=text_hex)  # base layer: all text color
    for (start, end, age) in _tokens:
        brightness = max(0.0, 1.0 - age / max(settle_frames, 1))
        color = lerp_color(text_hex, accent_hex, brightness)
        t.stylize(color, start, end)
    return t

clear_tui() / on_line_complete():
    _tokens.clear()
    _buf_len = 0
```

**DecryptEffect detail:**

```
_SCRAMBLE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%"
_words: list[tuple[str, int]]  # (original_text, age) — ordered, contiguous
_current_partial: str = ""     # chars since last word boundary, not yet in _words

register_token_tui(token):
    _current_partial += token
    # Split on whitespace boundaries; each run of non-space chars → one word entry
    # Simple approach: flush when a space is encountered
    while " " in _current_partial:
        idx = _current_partial.index(" ")
        word = _current_partial[:idx + 1]  # include the trailing space
        _words.append((word, 0))
        _current_partial = _current_partial[idx + 1:]

tick_tui() -> bool:
    changed = False
    for i, (text, age) in enumerate(_words):
        if age < scramble_frames:
            _words[i] = (text, age + 1)
            changed = True
    return changed

render_tui(buf, accent_hex, text_hex):
    t = Text()
    for (original, age) in _words:
        if age < scramble_frames:
            frac = age / scramble_frames
            resolved_n = int(len(original) * frac)
            word_text = original[:resolved_n]
            word_text += "".join(
                random.choice(_SCRAMBLE_CHARS)
                for _ in range(len(original) - resolved_n)
            )
            color = lerp_color(text_hex, accent_hex, 1.0 - frac)
            t.append(word_text, style=color)
        else:
            t.append(original, style=text_hex)
    # Render the in-progress partial word at full accent (age=0 equivalent)
    if _current_partial:
        t.append(_current_partial, style=f"bold {accent_hex}")
    return t

clear_tui():
    _words.clear()
    _current_partial = ""
```

`render_tui` always reconstitutes the visible line from `_words + _current_partial`,
ignoring the `buf` parameter for layout. `buf` is passed for potential future use
(e.g. length validation) but is not read in the current implementation. This avoids
any off-by-one between the widget's `_buf` and the effect's internal tracking.

#### 4.1.4 Terminal mode (`on_token`) unified pattern

All effects follow the same pattern:

```python
def on_token(self, token, raw_buf, vis_len, text_ansi, term_width):
    self._register_terminal(token, raw_buf)
    line = self._build_ansi_line(raw_buf + token, text_ansi)
    out = f"\r{line}{ERASE_EOL}"
    sys.stdout.write(out)
    sys.stdout.flush()
```

`_build_ansi_line` is the effect-specific implementation that returns the full
rewritten line as an ANSI string. Rewriting the entire line on each token is
acceptable — lines are typically ≤ 200 chars and writes are lock-serialized.

**Important:** `on_token` does NOT acquire `self._lock` internally. The demo
acquires the lock *before* calling `on_token`:
```python
with lock:
    fx.on_token(token, raw_buf, vis_len, TEXT_ANSI, term_width)
```
`self._lock` is stored on the renderer but is used only by callers (e.g. the
demo's `_start_static_animator` worker) — not by `on_token` itself. Acquiring
the lock inside `on_token` would cause a deadlock since the caller already holds
it (non-reentrant `threading.Lock`).

**ShimmerEffect / BreatheEffect terminal mode:** These are static-label effects.
When called as a streaming effect (e.g. `./demo_stream_effects.py shimmer`),
`on_token` writes the full line redrawn in the current oscillation state so the
demo doesn't error. Implementation: `_build_ansi_line` calls the same shimmer/breathe
color logic used by `_render_shimmer_line`/`_render_breathe_line` in the demo.
Both have `active = True` so the caller uses `on_token`.

#### 4.1.5 `_get_accent_hex()`

```python
def _get_accent_hex() -> str:
    try:
        from pathlib import Path
        from hermes_cli.tui.skin_loader import load_skin
        from hermes_cli.config import read_raw_config
        skin_path = read_raw_config().get("display", {}).get("skin", None)
        if skin_path:
            vars_ = load_skin(Path(skin_path))
            return vars_.get("accent", "#FFD700")
    except Exception:
        pass
    return "#FFD700"
```

`load_skin` maps semantic key `accent` → Textual CSS var `"accent"` via `_SEMANTIC_MAP`.
`vars_.get("accent", "#FFD700")` returns the skin's accent color directly.

---

### 4.2 Config additions (`hermes_cli/config.py`)

Add under `DEFAULT_CONFIG["terminal"]`:

```python
"stream_effect": {
    "enabled": "none",         # none | flash | gradient_tail | glow_settle | decrypt
    "color": "",               # accent override hex (empty = use skin accent)
    "length": 16,              # gradient_tail: tail length in chars
    "speed": 1.0,              # multiplier — affects delay in terminal mode
    "settle_frames": 6,        # glow_settle: frames to fade to text color
    "scramble_frames": 14,     # decrypt: frames before word resolves
    "period": 0.75,            # breathe: oscillation period in seconds
},
```

Add config reader in `widgets.py`:

```python
def _stream_effect_name() -> str:
    try:
        from hermes_cli.config import read_raw_config
        return read_raw_config().get("terminal", {}).get(
            "stream_effect", {}
        ).get("enabled", "none")
    except Exception:
        return "none"

def _stream_effect_cfg() -> dict:
    try:
        from hermes_cli.config import read_raw_config
        sub = read_raw_config().get("terminal", {}).get("stream_effect", {})
        return {
            "stream_effect": sub.get("enabled", "none"),
            "stream_effect_color": sub.get("color", ""),
            "stream_effect_length": sub.get("length", 16),
            "stream_effect_speed": sub.get("speed", 1.0),
            "stream_effect_settle_frames": sub.get("settle_frames", 6),
            "stream_effect_scramble_frames": sub.get("scramble_frames", 14),
            "stream_effect_period": sub.get("period", 0.75),
        }
    except Exception:
        return {"stream_effect": "none"}
```

---

### 4.3 `LiveLineWidget` TUI wiring (`hermes_cli/tui/widgets.py`)

#### `on_mount` additions

```python
def on_mount(self) -> None:
    # ... existing typewriter setup ...
    self._stream_fx: StreamEffectRenderer | None = None
    self._accent_hex: str = "#FFD700"
    self._text_hex: str = "#FFF8DC"
    _fx_name = _stream_effect_name()
    if _fx_name and _fx_name != "none":
        try:
            from hermes_cli.stream_effects import make_stream_effect, _get_accent_hex
            self._accent_hex = _get_accent_hex()
            cfg = _stream_effect_cfg()
            self._stream_fx = make_stream_effect(cfg, lock=None)
            if self._stream_fx.needs_clock:
                clock = getattr(getattr(self, "app", None), "_anim_clock", None)
                if clock is not None:
                    self._stream_fx_clock_h = clock.subscribe(1, self._tick_stream_fx)
                else:
                    self._stream_fx_clock_h = self.set_interval(1/15, self._tick_stream_fx)
        except Exception:
            self._stream_fx = None
```

`_accent_hex` is set via `_get_accent_hex()` inside the same deferred import block
(only called when an effect is active). `_text_hex` hardcodes `#FFF8DC` (matches the
default Hermes skin `banner_text` color); reading it from CSS vars in `on_mount` is
possible but adds file I/O with no practical benefit for the fallback value.

#### `on_unmount` additions

```python
def on_unmount(self) -> None:
    # ... existing blink timer cleanup ...
    fx_h = getattr(self, "_stream_fx_clock_h", None)
    if fx_h is not None:
        fx_h.stop()
        self._stream_fx_clock_h = None
```

#### `_tick_stream_fx`

```python
def _tick_stream_fx(self) -> None:
    try:
        if self._stream_fx is not None and self._stream_fx.tick_tui():
            self.refresh()
    except Exception:
        pass
```

#### `render()` override

```python
def render(self) -> RenderResult:
    if not self._buf and not self._animating:
        return Text("")
    if self._stream_fx is not None and self._buf:
        try:
            t = self._stream_fx.render_tui(self._buf, self._accent_hex, self._text_hex)
            # Append blink cursor to match the non-effect render path
            if self._animating and getattr(self, "_blink_visible", True):
                t.append("▌", style="blink")
            elif not self._animating and getattr(self, "_blink_visible", True) and getattr(self, "_blink_enabled", True):
                t.append("▌", style="dim")
            return t
        except Exception:
            pass  # fall through to existing render path
    # ... existing path ...
```

#### `append()` — register token with effect

```python
def append(self, chunk: str) -> None:
    self._buf += chunk
    if self._stream_fx is not None:
        self._stream_fx.register_token_tui(chunk)
    if "\n" in self._buf:
        self._commit_lines()
```

In `_drain_chars()`, after `self._buf += char`:

```python
if self._stream_fx is not None:
    self._stream_fx.register_token_tui(char)
```

(Only for non-ANSI chars; ANSI escapes are atomic — register only printable chars.)

#### `_commit_lines()` — clear effect per-line state

```python
def _commit_lines(self) -> None:
    # ... existing commit logic ...
    if self._stream_fx is not None:
        self._stream_fx.clear_tui()
    self._buf = lines[-1]
```

#### `flush()` — on_turn_end

```python
def flush(self) -> None:
    # ... existing blink timer stop ...
    if self._stream_fx is not None:
        self._stream_fx.on_turn_end()
    # ... rest of existing flush ...
```

---

### 4.4 `_get_accent_hex` re-export

`stream_effects.py` exposes `_get_accent_hex` (underscore-prefixed to match demo
import). `lerp_color` from `animation.py` is re-exported as `_lerp_color`:

```python
from hermes_cli.tui.animation import lerp_color as _lerp_color
```

---

## 5. Design Decisions

**Why terminal mode rewrites the whole line on each token?**
`\r` + full redraw is the standard approach for terminal progress bars and inline
animations. Alternative (partial ANSI moves) is fragile under terminal resize and
wrap. Lines are short (< 200 chars); the cost is negligible.

**Why not put effects in `ResponseFlowEngine.feed()`?**
`feed()` already serves `StreamingCodeBlock` partial previews. `LiveLineWidget` is
the right owner: it controls exactly one live in-progress line's display, which
is what token effects apply to.

**Why `needs_clock: bool` flag on the renderer?**
Avoids subscribing to `AnimationClock` for `flash`/`gradient_tail` which need no
timer. Keeps the no-effect path (most users) at zero overhead.

**Why `_accent_hex` and `_text_hex` hardcoded fallbacks?**
Reading skin vars synchronously in `on_mount` is safe but involves config + file
I/O. The fallbacks (`#FFD700` accent, `#FFF8DC` text) match the default hermes skin
and look correct out-of-the-box. A future improvement could subscribe to
`ThemeManager` changes.

**Why are `shimmer` and `breathe` in the module but excluded from TUI wiring?**
The demo uses them as static label animators (side-by-side with streaming). In the
TUI they would apply to `LiveLineWidget`, which is a different UX than static labels.
The static-label pattern already exists (StatusBar shimmer via AnimationClock). 
Both are included in `VALID_EFFECTS` for completeness and demo use.

---

## 6. Configuration

**File:** `~/.hermes/config.yaml`

```yaml
terminal:
  stream_effect:
    enabled: flash          # none | flash | gradient_tail | glow_settle | decrypt
    color: ""               # override accent hex, e.g. "#7C3AED"
    length: 16              # gradient_tail tail length (chars)
    speed: 1.0              # terminal mode delay multiplier
    settle_frames: 6        # glow_settle: frames until text color
    scramble_frames: 14     # decrypt: frames until word resolves  
    period: 0.75            # breathe: seconds per oscillation
```

Default is `none` — no effect, zero overhead. All other keys have safe defaults
and are optional.

---

## 7. Files Changed

| File | Change |
|------|--------|
| `hermes_cli/stream_effects.py` | NEW — all effect classes, `make_stream_effect`, `VALID_EFFECTS`, `_lerp_color`, `_get_accent_hex` |
| `hermes_cli/config.py` | Add `DEFAULT_CONFIG["terminal"]["stream_effect"]` sub-dict |
| `hermes_cli/tui/widgets.py` | `_stream_effect_name()`, `_stream_effect_cfg()` config readers; `LiveLineWidget` TUI wiring |
| `tests/tui/test_stream_effects.py` | NEW — 28 tests |

---

## 8. Implementation Plan

**Step 0 — Config scaffolding**
Add `terminal.stream_effect` sub-dict to `DEFAULT_CONFIG`. No functional change.

**Step 1 — `hermes_cli/stream_effects.py` core**
- `StreamEffectRenderer` base class
- `NoneEffect`, `FlashEffect`, `GradientTailEffect` (stateless)
- `make_stream_effect`, `VALID_EFFECTS`, `_lerp_color`, `_get_accent_hex`
- Terminal mode `on_token` (stdout write) + TUI mode `render_tui` for flash + gradient_tail
- Verify demo runs: `cd /home/xush/.hermes && python demo_stream_effects.py flash gradient_tail`

**Step 2 — Timer-based effects**
- `GlowSettleEffect`: `_tokens` tracking, `tick_tui`, `render_tui`
- `DecryptEffect`: `_words` tracking, scramble logic, `render_tui`
- `ShimmerEffect`, `BreatheEffect`: terminal mode only (demo side-by-side)
- Verify demo: `python demo_stream_effects.py` (all 4 streaming effects)

**Step 3 — `LiveLineWidget` wiring**
- `_stream_effect_name()` + `_stream_effect_cfg()` in `widgets.py`
- `on_mount`: load effect, subscribe clock if `needs_clock`
- `render()`: branch through `_stream_fx.render_tui()` when set
- `append()` / `_drain_chars()`: `register_token_tui` calls
- `_commit_lines()`: `clear_tui()` call
- `flush()`: `on_turn_end()` call
- `on_unmount()`: stop clock handle

**Step 4 — Tests**
Write `tests/tui/test_stream_effects.py`.

---

## 9. State Changes

No new fields on `OrchestratorState`. `LiveLineWidget` gains:

| Field | Type | Set in | Read in |
|-------|------|--------|---------|
| `_stream_fx` | `StreamEffectRenderer | None` | `on_mount` | `render`, `append`, `_drain_chars`, `_commit_lines`, `flush` |
| `_accent_hex` | `str` | `on_mount` | `render` |
| `_text_hex` | `str` | `on_mount` | `render` |
| `_stream_fx_clock_h` | timer handle or None | `on_mount` | `on_unmount` |

---

## 10. Error Conditions

| Scenario | Handling |
|----------|---------|
| `stream_effects.py` import fails | `try/except` in `on_mount` → `_stream_fx = None` |
| `make_stream_effect` raises on bad effect name | Falls through to `NoneEffect` |
| `tick_tui` raises | Caught in `_tick_stream_fx` `except Exception: pass` |
| `render_tui` raises | `LiveLineWidget.render()` wraps in `try/except` → falls back to `Text.from_ansi(self._buf)` |
| `register_token_tui` raises | Same: `try/except Exception: pass` at call sites |
| Clock subscription unavailable | Falls back to `set_interval(1/15, ...)` |

---

## 11. Capabilities Required

None — no profile gating required. Stream effects are purely local rendering;
no tool calls, no API requests, no capability flags.

---

## 12. Cost Impact

None — stream effects are local ANSI/Rich rendering only. Zero additional API
calls or token overhead at any setting.

---

## 13. Backward Compatibility

- `terminal.stream_effect.enabled: none` (default) → zero code path change.
  `_stream_fx` is `None`; all existing paths are 100% unchanged.
- `HERMES_MARKDOWN=0` → engine not created; no impact on stream effects.
- Typewriter enabled/disabled: orthogonal. Both can coexist. Effects apply to
  the visual line regardless of how chars arrive.
- `terminal.typewriter` sub-dict unchanged.

---

## 14. Determinism Impact

None — stream effects are visual-only. They do not affect tool calls, response
content, model sampling, or replay behavior. `random.choice` in `DecryptEffect`
is intentionally non-deterministic (visual noise is acceptable).

---

## 15. Test Plan

**File:** `tests/tui/test_stream_effects.py`
**Target:** 28 tests

### Group A — Module API + factory (5 tests)

| ID | Test |
|----|------|
| A1 | `VALID_EFFECTS` contains all 7 names: `none`, `flash`, `gradient_tail`, `glow_settle`, `decrypt`, `shimmer`, `breathe` |
| A2 | `make_stream_effect({"stream_effect": "none"})` returns `NoneEffect` with `active=False` |
| A3 | `make_stream_effect({"stream_effect": "flash"})` returns `FlashEffect` with `active=True` |
| A4 | Unknown effect name falls back to `NoneEffect` without raising |
| A5 | `_lerp_color` works: `_lerp_color("#000000", "#ffffff", 0.5)` returns mid-grey (`#7f7f7f` or `#808080` depending on rounding) |

### Group B — FlashEffect (5 tests)

| ID | Test |
|----|------|
| B1 | `register_token_tui("hello")` — `_last_token_start == 0` (empty buf before) |
| B2 | `register_token_tui("hello")` then `register_token_tui(" world")` — `_last_token_start == 5` |
| B3 | `render_tui("hello world", accent, text)` with `_last_token_start=6` — " world" span has accent color |
| B4 | `render_tui("hello world", ...)` prior text ("hello") has text color |
| B5 | `clear_tui()` resets `_last_token_start` to 0 |

### Group C — GradientTailEffect (5 tests)

| ID | Test |
|----|------|
| C1 | `render_tui("ab", accent, text)` with `length=4` — all chars in gradient |
| C2 | `render_tui("x" * 20, accent, text)` with `length=4` — first 16 chars are `text` color |
| C3 | Last char of gradient has accent color (t=1.0) |
| C4 | First char of gradient tail has `frac = 1/length > 0` → color is between text and accent (not pure text) |
| C5 | `length=0` → all chars are text color (no gradient) |

### Group D — GlowSettleEffect (5 tests)

| ID | Test |
|----|------|
| D1 | Fresh token (age=0) renders at accent color |
| D2 | Token at `age == settle_frames` renders at text color |
| D3 | `tick_tui()` increments age and returns `True` while age < settle_frames |
| D4 | `tick_tui()` returns `False` once all tokens settled |
| D5 | `clear_tui()` removes all tracked tokens |

### Group E — DecryptEffect (4 tests)

| ID | Test |
|----|------|
| E1 | Word at age=0 renders entirely scrambled (no original chars visible) |
| E2 | Word at `age == scramble_frames` renders original text |
| E3 | `tick_tui()` increments word ages |
| E4 | `clear_tui()` empties word list |

### Group F — on_line_complete / on_turn_end (2 tests)

| ID | Test |
|----|------|
| F1 | `flash.on_line_complete()` resets `_last_token_start` |
| F2 | `glow_settle.on_turn_end()` clears all token state |

### Group G — `_stream_effect_cfg()` config reader (2 tests)

| ID | Test |
|----|------|
| G1 | Flat cfg dict returned with `stream_effect_length = 16` default |
| G2 | Overridden via mocked `read_raw_config` with custom length |

---

## 16. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| `register_token_tui` called with ANSI bytes → `_buf_len` overcounts visible chars | Low | Low | Typewriter path (`_drain_chars`) pre-filters to printable chars. Direct `append()` path passes raw chunks; `len()` overcounts — acceptable visual approximation for token reveal FX. |
| Timer-based effects cause render spikes on slow terminals | Low | Medium | `needs_clock` gated — only subscribed when effect active; `tick_tui` returns early when no tokens |
| `random.choice` in DecryptEffect jitter during render | Low | Low | Acceptable visual noise; can seed `random` per-word from `id(word_text)` for stability |
| Demo stdout interleaving with static animators | Low | Low | `lock` parameter passed to `make_stream_effect`; all writes serialized |

---

## 17. Interaction with Other Specs

**Depends on (implemented):**
- ResponseFlow chunk streaming — `engine.feed()` infrastructure; confirms `LiveLineWidget` is the canonical live-line owner
- Typewriter streaming — `_drain_chars()` drains char-by-char; `register_token_tui` must be called per char in this path

**Does not affect:**
- `StreamingCodeBlock.feed_partial/clear_partial` — separate widget, separate path
- `OutputPanel.flush_live()` / `ResponseFlowEngine.flush()` — unchanged
