# Stream Effects v2 — 5 New Renderers

**Status:** Draft v1  
**File:** `hermes_cli/stream_effects.py`  
**Tests:** `tests/tui/test_stream_effects.py` (extend existing)  
**Target:** ~25 new tests, 5 new `StreamEffectRenderer` subclasses  

---

## Background

`stream_effects.py` ships 7 effects (`none`, `flash`, `gradient_tail`, `glow_settle`,
`decrypt`, `shimmer`, `breathe`). This spec adds 5 more, adapted from the
glitched-writer library's preset/generator patterns (JS → pure-Python stdlib only).

All new effects are **TUI-mode only** (`needs_clock` noted per effect; terminal-mode
`on_token` / `_build_ansi_line` fall back to `StreamEffectRenderer` base — acceptable,
no one uses terminal mode with these presets).

---

## Shared invariants

These apply to every new effect. Don't re-state them in each section.

- `register_token_tui(token)` — token is one or more chars. Process char-by-char
  where needed (`for ch in token: ...`).
- `render_tui(buf, accent_hex, text_hex) -> Text` — `buf` is the full committed line.
  For effects that track per-char state, `buf` length may differ from internal list
  if chars were cleared mid-line; guard with `min(len(buf), len(self._chars))`.
- `tick_tui() -> bool` — runs at 15 Hz from `AnimationClock`. Return `True` if any
  state changed (repaint needed).
- `clear_tui()` — line committed; reset all per-line state to initial.
- `on_turn_end()` — calls `clear_tui()`.
- Never acquire `self._lock` inside TUI methods — all TUI calls are on event loop.
- All randomness via `random.choice` / `random.randint` (stdlib; no seed needed).
- No numpy, no third-party imports.

---

## 1. `GlitchMorphEffect` — key `"glitch_morph"`

**Concept:** Each arriving character descends through a symbol ladder before
revealing itself. Adapted from glitched-writer's "neo" preset glyph generator.

```
stepsLeft > 7  →  "_"
stepsLeft > 4  →  random from _NEO_SYMBOLS
stepsLeft > 1  →  "\\"
stepsLeft == 1 →  "#"
stepsLeft == 0 →  real char (text_hex)
```

**Module constant:**

```python
_NEO_SYMBOLS = "!<>-_\\/[]{}—=+*^?#"
```

**Class fields:**

```python
needs_clock = True

def __init__(self, cfg, lock=None):
    super().__init__(cfg, lock)
    self._morph_steps: int = cfg.get("stream_effect_morph_steps", 10)
    # list of [real_char, steps_left]
    self._chars: list[list[str | int]] = []
```

**`register_token_tui(token)`:**  
For each char in token: append `[ch, self._morph_steps]`.

**`tick_tui()`:**  
Decrement all `steps_left > 0` by 1. Return `True` if any was decremented.

**`render_tui(buf, accent_hex, text_hex)`:**  
Iterate `self._chars` (up to `len(buf)` chars):

- `steps == 0` → append real char with `text_hex`
- `steps > 7` → append `"_"` with dim accent (`_lerp_color(text_hex, accent_hex, 0.3)`)
- `steps > 4` → append random `_NEO_SYMBOLS` char with accent_hex
- `steps > 1` → append `"\\"` with `_lerp_color(text_hex, accent_hex, 0.7)`
- `steps == 1` → append `"#"` with accent_hex bold

**`clear_tui()`:** `self._chars.clear()`  
**`on_turn_end()`:** `self.clear_tui()`

**Config key:** `stream_effect_morph_steps` (default 10)

---

## 2. `CascadeRevealEffect` — key `"cascade"`

**Concept:** Characters reveal in a left-to-right wave. Each char's start is delayed
by `cascade_ticks` ticks per position. After its delay passes, the char progresses
through `_ → \ → #` → real char over `reveal_ticks` total frames.

**Glyph based on effective age** (ticks since this char's individual delay expired):

```
effective_age < 2  →  "_"   (dim)
effective_age < 5  →  "\\"  (mid accent)
effective_age < 8  →  "#"   (bright accent)
effective_age >= 8 →  real char (text_hex)
```

**Class fields:**

```python
needs_clock = True

def __init__(self, cfg, lock=None):
    super().__init__(cfg, lock)
    self._cascade_ticks: int = cfg.get("stream_effect_cascade_ticks", 2)
    self._global_tick: int = 0
    # list of (real_char, char_index)
    self._chars: list[tuple[str, int]] = []
    self._char_counter: int = 0
```

**`register_token_tui(token)`:**  
For each char: append `(ch, self._char_counter)`, increment `_char_counter`.

**`tick_tui()`:**  
`self._global_tick += 1`. Return `True` if any char has `effective_age < 8`.
(Optimisation: return False once all chars are settled — global_tick > max_index * cascade_ticks + 8.)

**`render_tui(buf, accent_hex, text_hex)`:**  
For each `(ch, idx)` in `_chars`:

```python
delay = idx * self._cascade_ticks
effective_age = max(0, self._global_tick - delay)
```

Apply glyph + color per table above. Dim accent = `_lerp_color(text_hex, accent_hex, 0.25)`.

**`clear_tui()`:** `_chars.clear()`, `_char_counter = 0`, `_global_tick = 0`  
**`on_turn_end()`:** `clear_tui()`

**Config keys:** `stream_effect_cascade_ticks` (default 2)

---

## 3. `NierEffect` — key `"nier"`

**Concept:** Each arriving char scrambles through random Katakana/CJK codepoints for
`scramble_frames` ticks, then snaps to its real value. Inspired by NieR:Automata UI.

**Module constant:**

```python
# Katakana U+30A0–U+30FF (96 chars) — readable, single-width, alien-looking
_NIER_CHARS = [chr(c) for c in range(0x30A0, 0x3100)]
```

**Class fields:**

```python
needs_clock = True

def __init__(self, cfg, lock=None):
    super().__init__(cfg, lock)
    self._scramble_frames: int = cfg.get("stream_effect_scramble_frames", 12)
    # list of [real_char, age]
    self._chars: list[list[str | int]] = []
```

**`register_token_tui(token)`:**  
For each char: append `[ch, 0]`. Skip whitespace: append `[ch, self._scramble_frames]`
(whitespace resolves immediately — avoids scrambled spaces ruining word breaks).

**`tick_tui()`:**  
Increment all `age < _scramble_frames` by 1. Return `True` if any changed.

**`render_tui(buf, accent_hex, text_hex)`:**  
For each `[real_char, age]` in `_chars`:

- `age >= _scramble_frames` → `real_char` in `text_hex`
- else:
  - glyph = `random.choice(_NIER_CHARS)` (if `real_char.isalpha()`) else `real_char`
  - frac = `1.0 - age / _scramble_frames`
  - color = `_lerp_color(text_hex, accent_hex, frac * 0.8)`
  - append glyph with color

**`clear_tui()`:** `_chars.clear()`  
**`on_turn_end()`:** `clear_tui()`

**Config key:** `stream_effect_scramble_frames` (default 12) — shared with DecryptEffect;
NierEffect reads the same key so both are tunable with one config value.

---

## 4. `ZalgoEffect` — key `"zalgo"`

**Concept:** Newly arrived chars accumulate stacked combining diacritics (Unicode
U+0300–U+036F). Each tick, one combining char peels off until the glyph is clean.
Creates a haunted, decaying text appearance.

**Module constant:**

```python
# Combining diacritical marks — safe subset (avoid wide/breaking marks)
_ZALGO_MARKS = [chr(c) for c in range(0x0300, 0x0370)]
```

**Class fields:**

```python
needs_clock = True

def __init__(self, cfg, lock=None):
    super().__init__(cfg, lock)
    self._max_marks: int = cfg.get("stream_effect_zalgo_marks", 5)
    # list of [real_char, marks_count]
    self._chars: list[list[str | int]] = []
```

**`register_token_tui(token)`:**  
For each char: append `[ch, self._max_marks]`.  
If `ch.isspace()`: append `[ch, 0]` instead (don't zalgo whitespace — avoids mangling word spacing).

**`tick_tui()`:**  
Decrement all `marks_count > 0` by 1. Return `True` if any changed.

**`render_tui(buf, accent_hex, text_hex)`:**  
For each `[real_char, marks_count]` in `_chars`:

- Build glyph: `real_char + "".join(random.choice(_ZALGO_MARKS) for _ in range(marks_count))`
- Color: if `marks_count > 0`: `_lerp_color(text_hex, accent_hex, marks_count / self._max_marks)`
  else: `text_hex`
- Append glyph with color

Note: combining chars in Rich `Text.append(str, style)` work correctly — they attach
to the preceding base character visually.

**`clear_tui()`:** `_chars.clear()`  
**`on_turn_end()`:** `clear_tui()`

**Config key:** `stream_effect_zalgo_marks` (default 5)

---

## 5. `CosmicFadeEffect` — key `"cosmic"`

**Concept:** Each char materialises from a dim ghost glyph (dots, stars, circles) to
its real value. The ghost phase uses a cosmic glyph set; color fades from near-black
to `text_hex` over `fade_frames` ticks. Settling chars never show scrambled text —
only brightness/opacity change, which feels ethereal rather than glitchy.

**Module constant:**

```python
_COSMIC_GHOSTS = "·•✦✧⋆∗○◌◦∘"
```

**Class fields:**

```python
needs_clock = True

def __init__(self, cfg, lock=None):
    super().__init__(cfg, lock)
    self._fade_frames: int = cfg.get("stream_effect_fade_frames", 8)
    # list of [real_char, age]
    self._chars: list[list[str | int]] = []
```

**`register_token_tui(token)`:**  
For each char: append `[ch, 0]`.

**`tick_tui()`:**  
Increment all `age < _fade_frames` by 1. Return `True` if any changed.

**`render_tui(buf, accent_hex, text_hex)`:**  
For each `[real_char, age]` in `_chars`:

```python
frac = age / max(self._fade_frames, 1)  # 0.0 (new) → 1.0 (settled)
```

- `frac >= 1.0` → `real_char` in `text_hex`
- `frac < 0.3` → ghost glyph (`random.choice(_COSMIC_GHOSTS)` for printable chars,
  else `real_char`) in `_lerp_color("#111111", accent_hex, frac / 0.3)`
- `0.3 <= frac < 1.0` → `real_char` in `_lerp_color(accent_hex, text_hex, (frac - 0.3) / 0.7)`

Whitespace: always `real_char` in `text_hex` (skip ghost phase).

**`clear_tui()`:** `_chars.clear()`  
**`on_turn_end()`:** `clear_tui()`

**Config key:** `stream_effect_fade_frames` (default 8)

---

## Factory + VALID_EFFECTS

Append to `_EFFECT_MAP`:

```python
"glitch_morph": GlitchMorphEffect,
"cascade":      CascadeRevealEffect,
"nier":         NierEffect,
"zalgo":        ZalgoEffect,
"cosmic":       CosmicFadeEffect,
```

Append to `VALID_EFFECTS`:

```python
"glitch_morph", "cascade", "nier", "zalgo", "cosmic"
```

---

## Config changes

`hermes_cli/config.py` — no new top-level keys needed. Existing
`DEFAULT_CONFIG["terminal"]["stream_effect"]` accepts the new keys.
New per-effect tuning keys (`stream_effect_morph_steps`, `stream_effect_cascade_ticks`,
`stream_effect_zalgo_marks`, `stream_effect_fade_frames`) are **optional** — default
values live in each `__init__`. They can be passed via the config dict if users want to
tune without code changes.

---

## Tests (25 target)

All in `tests/tui/test_stream_effects.py`, new class `TestGlitchMorphEffect`,
`TestCascadeRevealEffect`, `TestNierEffect`, `TestZalgoEffect`, `TestCosmicFadeEffect`
(5 tests each).

**Per-effect test pattern (5 tests each):**

1. **`test_factory`** — `make_stream_effect({"stream_effect": "<key>"})` returns correct class.
2. **`test_register_render_initial`** — register one token; before any ticks, glyph is
   NOT the real char (morphing/ghost phase).
3. **`test_settles_after_ticks`** — register one token; tick N times (enough to fully
   settle); `render_tui` returns real char in `text_hex`.
4. **`test_clear_resets_state`** — register tokens, call `clear_tui()`, verify
   `_chars` (or equivalent field) is empty and `render_tui` returns empty Text.
5. **Effect-specific** — one test covering the distinguishing mechanic:
   - GlitchMorphEffect: `steps == 1` renders `"#"` specifically.
   - CascadeRevealEffect: char at index 3 is still in ghost phase when char at index 0
     has settled (cascade delay works).
   - NierEffect: whitespace char settles immediately (age == scramble_frames on registration).
   - ZalgoEffect: `marks_count` combining chars appended; after one tick count decrements.
   - CosmicFadeEffect: `frac < 0.3` renders cosmic ghost glyph, not real char.

---

## Non-goals

- Terminal-mode ANSI rendering for new effects (base class fallback is fine).
- GPU or sub-15Hz rendering.
- Configuring effects from the TUI directly (use `config.yaml`).
