"""
hermes_cli/stream_effects.py — Token reveal FX for streaming output.

Two operating modes:
  Terminal mode: on_token() rewrites the current line to stdout via \\r + ANSI.
  TUI mode:      render_tui() returns a Rich Text for LiveLineWidget.render().

Public API (matches demo_stream_effects.py imports):
  make_stream_effect(cfg, lock=None) -> StreamEffectRenderer
  VALID_EFFECTS: list[str]
  _lerp_color(hex1, hex2, t) -> str
  _get_accent_hex() -> str
"""
from __future__ import annotations

import logging
import math
import random
import re
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rich.text import Text

# ---------------------------------------------------------------------------
# Re-exports matching demo imports
# ---------------------------------------------------------------------------

from hermes_cli.tui.animation import lerp_color as _lerp_color  # noqa: F401

ERASE_EOL = "\033[K"

_log = logging.getLogger(__name__)


def _get_accent_hex() -> str:
    try:
        from pathlib import Path
        from hermes_cli.tui.skin_loader import load_skin_full
        from hermes_cli.config import read_raw_config
        skin_path = read_raw_config().get("display", {}).get("skin", None)
        if skin_path:
            vars_, _ = load_skin_full(Path(skin_path))
            return vars_.get("accent", "#FFD700")
    except Exception:
        pass
    return "#FFD700"


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class StreamEffectRenderer:
    """Protocol base for all stream effect renderers."""

    active: bool = True
    needs_clock: bool = False

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        self._lock = lock
        effect = next(
            (name for cls in type(self).__mro__
             for name, registered in _EFFECT_MAP.items() if cls is registered),
            None,
        )
        self._cfg = normalize_stream_effect_config(cfg, effect=effect)

    # -- Terminal mode -------------------------------------------------------

    def on_token(
        self,
        token: str,
        raw_buf: str,
        vis_len: int,
        text_ansi: str,
        term_width: int,
    ) -> None:
        """Write the styled token to stdout (full line rewrite via \\r)."""
        self._register_terminal(token, raw_buf)
        line = self._build_ansi_line(raw_buf + token, text_ansi)
        sys.stdout.write(f"\r{line}{ERASE_EOL}")
        sys.stdout.flush()

    def _register_terminal(self, token: str, raw_buf: str) -> None:
        """Pre-write hook — update any terminal-mode state before building the line."""

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        """Return the full rewritten line as an ANSI string."""
        return f"{text_ansi}{full_text}\033[0m"

    def on_line_complete(self) -> None:
        """Newline received — reset per-line state."""

    def on_turn_end(self) -> None:
        """End of turn — reset all state."""

    # -- TUI mode ------------------------------------------------------------

    def register_token_tui(self, token: str) -> None:
        """Called by LiveLineWidget when a new token arrives."""

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        """Return Rich Text for LiveLineWidget.render()."""
        from rich.text import Text
        return Text.from_ansi(buf)

    def tick_tui(self) -> bool:
        """Called at 15 Hz from AnimationClock. Return True if repaint needed."""
        return False

    def clear_tui(self) -> None:
        """Called when a line commits — reset per-line state."""


# ---------------------------------------------------------------------------
# NoneEffect
# ---------------------------------------------------------------------------

class NoneEffect(StreamEffectRenderer):
    active = False
    needs_clock = False


# ---------------------------------------------------------------------------
# FlashEffect
# ---------------------------------------------------------------------------

class FlashEffect(StreamEffectRenderer):
    """Most recent token rendered in accent+bold; prior text is text color."""

    active = True
    needs_clock = False

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._last_token_start: int = 0
        self._buf_len: int = 0

    def _register_terminal(self, token: str, raw_buf: str) -> None:
        self._last_token_start = len(raw_buf)

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        prior = full_text[:self._last_token_start]
        token_part = full_text[self._last_token_start:]
        accent = _get_accent_hex()
        return (
            f"{text_ansi}\033[2m{prior}\033[0m"
            f"\033[1m\033[38;2;{_hex_to_rgb_ansi(accent)}m{token_part}\033[0m"
        )

    def on_line_complete(self) -> None:
        self._last_token_start = 0
        self._buf_len = 0

    def on_turn_end(self) -> None:
        self.on_line_complete()

    # TUI ----------------------------------------------------------------

    def register_token_tui(self, token: str) -> None:
        self._last_token_start = self._buf_len
        self._buf_len += len(token)

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        t.append(buf[:self._last_token_start], style=text_hex)
        t.append(buf[self._last_token_start:], style=f"bold {accent_hex}")
        return t

    def clear_tui(self) -> None:
        self._last_token_start = 0
        self._buf_len = 0


# ---------------------------------------------------------------------------
# GradientTailEffect
# ---------------------------------------------------------------------------

class GradientTailEffect(StreamEffectRenderer):
    """Last `length` chars rendered as a text→accent gradient (head→tail)."""

    active = True
    needs_clock = False

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._length: int = self._cfg[STREAM_EFFECT_SCHEMA["length"].internal_key]

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        length = self._length
        accent = _get_accent_hex()
        tail_start = max(0, len(full_text) - length)
        parts = [f"{text_ansi}{full_text[:tail_start]}\033[0m"]
        tail = full_text[tail_start:]
        n = max(len(tail), 1)
        for i, ch in enumerate(tail):
            frac = (i + 1) / n
            color = _lerp_color("#808080", accent, frac)  # dim→accent
            parts.append(f"\033[38;2;{_hex_to_rgb_ansi(color)}m{ch}\033[0m")
        return "".join(parts)

    # TUI ----------------------------------------------------------------

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        length = self._length
        t = Text()
        tail_start = max(0, len(buf) - length)
        t.append(buf[:tail_start], style=text_hex)
        tail = buf[tail_start:]
        n = max(len(tail), 1)
        for i, ch in enumerate(tail):
            frac = (i + 1) / n
            color = _lerp_color(text_hex, accent_hex, frac)
            t.append(ch, style=color)
        return t


# ---------------------------------------------------------------------------
# GlowSettleEffect
# ---------------------------------------------------------------------------

class GlowSettleEffect(StreamEffectRenderer):
    """Tokens glow at accent on arrival and settle to text color over `settle_frames`."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._settle_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["settle_frames"].internal_key]
        self._tokens: list[tuple[int, int, int]] = []  # (start, end, age)
        self._buf_len: int = 0

    def _register_terminal(self, token: str, raw_buf: str) -> None:
        pass  # terminal mode uses buf reconstruct, not per-token tracking

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        # Simple terminal: most recent token at accent, rest at text color
        return f"{text_ansi}{full_text}\033[0m"

    def on_line_complete(self) -> None:
        self._tokens.clear()
        self._buf_len = 0

    def on_turn_end(self) -> None:
        self.on_line_complete()

    # TUI ----------------------------------------------------------------

    def register_token_tui(self, token: str) -> None:
        start = self._buf_len
        self._buf_len += len(token)
        self._tokens.append((start, self._buf_len, 0))

    def tick_tui(self) -> bool:
        changed = False
        for i, (s, e, age) in enumerate(self._tokens):
            if age < self._settle_frames:
                self._tokens[i] = (s, e, age + 1)
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text(buf, style=text_hex)
        for start, end, age in self._tokens:
            brightness = max(0.0, 1.0 - age / max(self._settle_frames, 1))
            color = _lerp_color(text_hex, accent_hex, brightness)
            t.stylize(color, start, end)
        return t

    def clear_tui(self) -> None:
        self._tokens.clear()
        self._buf_len = 0


# ---------------------------------------------------------------------------
# DecryptEffect
# ---------------------------------------------------------------------------

_SCRAMBLE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%"


class DecryptEffect(StreamEffectRenderer):
    """Words briefly scramble then resolve character-by-character."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._scramble_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["scramble_frames"].internal_key]
        self._words: list[tuple[str, int]] = []  # (original_text, age)
        self._current_partial: str = ""

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        return f"{text_ansi}{full_text}\033[0m"

    def on_line_complete(self) -> None:
        self._words.clear()
        self._current_partial = ""

    def on_turn_end(self) -> None:
        self.on_line_complete()

    # TUI ----------------------------------------------------------------

    def register_token_tui(self, token: str) -> None:
        self._current_partial += token
        while " " in self._current_partial:
            idx = self._current_partial.index(" ")
            word = self._current_partial[:idx + 1]  # include trailing space
            self._words.append((word, 0))
            self._current_partial = self._current_partial[idx + 1:]

    def tick_tui(self) -> bool:
        changed = False
        for i, (text, age) in enumerate(self._words):
            if age < self._scramble_frames:
                self._words[i] = (text, age + 1)
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        for original, age in self._words:
            if age < self._scramble_frames:
                frac = age / self._scramble_frames
                resolved_n = int(len(original) * frac)
                word_text = original[:resolved_n]
                word_text += "".join(
                    random.choice(_SCRAMBLE_CHARS)
                    for _ in range(len(original) - resolved_n)
                )
                color = _lerp_color(text_hex, accent_hex, 1.0 - frac)
                t.append(word_text, style=color)
            else:
                t.append(original, style=text_hex)
        if self._current_partial:
            t.append(self._current_partial, style=f"bold {accent_hex}")
        return t

    def clear_tui(self) -> None:
        self._words.clear()
        self._current_partial = ""


# ---------------------------------------------------------------------------
# ShimmerEffect
# ---------------------------------------------------------------------------

_SHIMMER_ADVANCE_PER_TICK: float = 1.2  # chars/tick; at 12 Hz → ~2s cycle (30 ticks × 1/12s)


class ShimmerEffect(StreamEffectRenderer):
    """Bright wave sweeps across text — static label animation in the demo."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._pos: float = -8.0
        self._window: int = 8
        self._buf_len: int = 0  # tracks streaming text length for wrap reset

    def _register_terminal(self, token: str, raw_buf: str) -> None:
        self._pos += 1.5
        full_len = len(raw_buf) + len(token)
        if self._pos > full_len + self._window:
            self._pos = -float(self._window)

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        accent = _get_accent_hex()
        text_hex = "#FFF8DC"
        parts = []
        for i, ch in enumerate(full_text):
            dist = abs(i - self._pos)
            t = max(0.0, 1.0 - dist / max(self._window, 1))
            if t > 0.001:
                color = _lerp_color(text_hex, accent, t)
                parts.append(f"\033[1m\033[38;2;{_hex_to_rgb_ansi(color)}m{ch}\033[0m")
            else:
                parts.append(f"{text_ansi}{ch}\033[0m")
        return "".join(parts)

    def register_token_tui(self, token: str) -> None:
        self._buf_len += len(token)

    def clear_tui(self) -> None:
        self._pos = -float(self._window)
        self._buf_len = 0

    def on_line_complete(self) -> None:
        self._pos = -float(self._window)

    def on_turn_end(self) -> None:
        self.on_line_complete()

    def tick_tui(self) -> bool:
        # For ThinkingWidget labels (_buf_len==0): falls back to 20-char ceiling.
        # For streaming text: covers full line width.
        label_len = max(self._buf_len, 20)
        self._pos += _SHIMMER_ADVANCE_PER_TICK
        if self._pos > label_len + self._window:
            self._pos = -float(self._window)
        return True

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        window = max(self._window, 1)
        for i, ch in enumerate(buf):
            dist = abs(i - self._pos)
            frac = max(0.0, 1.0 - dist / window)
            if frac > 0.001:
                t.append(ch, style=f"bold {_lerp_color(text_hex, accent_hex, frac)}")
            else:
                t.append(ch, style=text_hex)
        return t


# ---------------------------------------------------------------------------
# BreatheEffect
# ---------------------------------------------------------------------------

class BreatheEffect(StreamEffectRenderer):
    """Text pulses between text and accent color."""

    active = True
    needs_clock = False

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        import time
        self._t0: float = time.monotonic()
        self._period: float = self._cfg[STREAM_EFFECT_SCHEMA["period"].internal_key]

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        import time
        accent = _get_accent_hex()
        text_hex = "#FFF8DC"
        elapsed = time.monotonic() - self._t0
        t = (math.sin(2 * math.pi * elapsed / self._period) + 1) / 2
        t = 0.15 + t * 0.85
        color = _lerp_color(text_hex, accent, t)
        parts = [f"\033[38;2;{_hex_to_rgb_ansi(color)}m{ch}\033[0m" for ch in full_text]
        return "".join(parts)

    def on_line_complete(self) -> None:
        pass

    def on_turn_end(self) -> None:
        pass

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        import time
        from rich.text import Text
        elapsed = time.monotonic() - self._t0
        frac = (math.sin(2 * math.pi * elapsed / self._period) + 1) / 2
        frac = 0.15 + frac * 0.85
        return Text(buf, style=_lerp_color(text_hex, accent_hex, frac))


# ---------------------------------------------------------------------------
# GlitchMorphEffect
# ---------------------------------------------------------------------------

_NEO_SYMBOLS = "!<>-_\\/[]{}—=+*^?#"


class GlitchMorphEffect(StreamEffectRenderer):
    """Each char descends through a symbol ladder before revealing itself (neo preset)."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._morph_steps: int = self._cfg[STREAM_EFFECT_SCHEMA["morph_steps"].internal_key]
        self._chars: list[list] = []  # [real_char, steps_left]

    def register_token_tui(self, token: str) -> None:
        for ch in token:
            self._chars.append([ch, self._morph_steps])

    def tick_tui(self) -> bool:
        changed = False
        for entry in self._chars:
            if entry[1] > 0:
                entry[1] -= 1
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        dim_accent = _lerp_color(text_hex, accent_hex, 0.3)
        mid_accent = _lerp_color(text_hex, accent_hex, 0.7)
        n = min(len(buf), len(self._chars))
        total = self._morph_steps
        for i in range(n):
            real_char, steps = self._chars[i]
            # Stage bounds scale with total steps (70% / 40% / 10%), so a
            # longer morph slows every stage; at 10 steps they are 7 / 4 / 1.
            if steps == 0:
                t.append(real_char, style=text_hex)
            elif steps * 10 > total * 7:
                t.append("_", style=dim_accent)
            elif steps * 10 > total * 4:
                t.append(random.choice(_NEO_SYMBOLS), style=accent_hex)
            elif steps * 10 > total:
                t.append("\\", style=mid_accent)
            else:
                t.append("#", style=f"bold {accent_hex}")
        return t

    def clear_tui(self) -> None:
        self._chars.clear()

    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# CascadeRevealEffect
# ---------------------------------------------------------------------------

class CascadeRevealEffect(StreamEffectRenderer):
    """Left-to-right wave reveal: each char's start is delayed by its index."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._cascade_ticks: int = self._cfg[STREAM_EFFECT_SCHEMA["cascade_ticks"].internal_key]
        self._global_tick: int = 0
        self._chars: list[tuple[str, int]] = []  # (real_char, char_index)
        self._char_counter: int = 0

    def register_token_tui(self, token: str) -> None:
        for ch in token:
            self._chars.append((ch, self._char_counter))
            self._char_counter += 1

    def tick_tui(self) -> bool:
        self._global_tick += 1
        if not self._chars:
            return False
        last_idx = self._chars[-1][1]
        return self._global_tick <= last_idx * self._cascade_ticks + 8

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        dim = _lerp_color(text_hex, accent_hex, 0.25)
        mid = _lerp_color(text_hex, accent_hex, 0.6)
        n = min(len(buf), len(self._chars))
        for i in range(n):
            real_char, idx = self._chars[i]
            delay = idx * self._cascade_ticks
            effective_age = max(0, self._global_tick - delay)
            if effective_age >= 8:
                t.append(real_char, style=text_hex)
            elif effective_age < 2:
                t.append("_", style=dim)
            elif effective_age < 5:
                t.append("\\", style=mid)
            else:
                t.append("#", style=f"bold {accent_hex}")
        return t

    def clear_tui(self) -> None:
        self._chars.clear()
        self._char_counter = 0
        self._global_tick = 0

    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# NierEffect
# ---------------------------------------------------------------------------

_NIER_CHARS = [chr(c) for c in range(0x30A0, 0x3100)]


class NierEffect(StreamEffectRenderer):
    """Chars scramble through Katakana before revealing (NieR:Automata style)."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._scramble_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["scramble_frames"].internal_key]
        self._chars: list[list] = []  # [real_char, age]

    def register_token_tui(self, token: str) -> None:
        for ch in token:
            age = self._scramble_frames if ch.isspace() else 0
            self._chars.append([ch, age])

    def tick_tui(self) -> bool:
        changed = False
        for entry in self._chars:
            if entry[1] < self._scramble_frames:
                entry[1] += 1
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        n = min(len(buf), len(self._chars))
        for i in range(n):
            real_char, age = self._chars[i]
            if age >= self._scramble_frames:
                t.append(real_char, style=text_hex)
            else:
                glyph = random.choice(_NIER_CHARS) if real_char.isalpha() else real_char
                frac = 1.0 - age / self._scramble_frames
                color = _lerp_color(text_hex, accent_hex, frac * 0.8)
                t.append(glyph, style=color)
        return t

    def clear_tui(self) -> None:
        self._chars.clear()

    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# ZalgoEffect
# ---------------------------------------------------------------------------

_ZALGO_MARKS = [chr(c) for c in range(0x0300, 0x0370)]


class ZalgoEffect(StreamEffectRenderer):
    """Chars accumulate stacked combining diacritics that decay each tick."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._max_marks: int = self._cfg[STREAM_EFFECT_SCHEMA["zalgo_marks"].internal_key]
        self._chars: list[list] = []  # [real_char, marks_count]

    def register_token_tui(self, token: str) -> None:
        for ch in token:
            marks = 0 if ch.isspace() else self._max_marks
            self._chars.append([ch, marks])

    def tick_tui(self) -> bool:
        changed = False
        for entry in self._chars:
            if entry[1] > 0:
                entry[1] -= 1
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        n = min(len(buf), len(self._chars))
        for i in range(n):
            real_char, marks_count = self._chars[i]
            combining = "".join(random.choice(_ZALGO_MARKS) for _ in range(marks_count))
            glyph = real_char + combining
            if marks_count > 0:
                frac = marks_count / max(self._max_marks, 1)
                color = _lerp_color(text_hex, accent_hex, frac)
            else:
                color = text_hex
            t.append(glyph, style=color)
        return t

    def clear_tui(self) -> None:
        self._chars.clear()

    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# CosmicFadeEffect
# ---------------------------------------------------------------------------

_COSMIC_GHOSTS = "·•✦✧⋆∗○◌◦∘"


class CosmicFadeEffect(StreamEffectRenderer):
    """Chars materialise from dim cosmic glyphs to real text."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._fade_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["fade_frames"].internal_key]
        self._chars: list[list] = []  # [real_char, age]

    def register_token_tui(self, token: str) -> None:
        for ch in token:
            self._chars.append([ch, 0])

    def tick_tui(self) -> bool:
        changed = False
        for entry in self._chars:
            if entry[1] < self._fade_frames:
                entry[1] += 1
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        n = min(len(buf), len(self._chars))
        frames = max(self._fade_frames, 1)
        for i in range(n):
            real_char, age = self._chars[i]
            if real_char.isspace():
                t.append(real_char, style=text_hex)
                continue
            frac = age / frames
            if frac >= 1.0:
                t.append(real_char, style=text_hex)
            elif frac < 0.3:
                glyph = random.choice(_COSMIC_GHOSTS)
                color = _lerp_color("#111111", accent_hex, frac / 0.3)
                t.append(glyph, style=color)
            else:
                color = _lerp_color(accent_hex, text_hex, (frac - 0.3) / 0.7)
                t.append(real_char, style=color)
        return t

    def clear_tui(self) -> None:
        self._chars.clear()

    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# GeneratorEffect  (glitched-writer neo preset)
# ---------------------------------------------------------------------------


class GeneratorEffect(StreamEffectRenderer):
    """Each char cycles _ → / → - → real, staggered left-to-right by index.

    Mirrors the glitched-writer "neo" preset: steps are randomised per character
    (default range 3–8), and each character's countdown doesn't begin until
    global_tick >= char_index * stagger_ticks, so earlier chars resolve first.
    """

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None) -> None:
        super().__init__(cfg, lock)
        self._min_steps: int = self._cfg[STREAM_EFFECT_SCHEMA["gen_min_steps"].internal_key]
        self._max_steps: int = self._cfg[STREAM_EFFECT_SCHEMA["gen_max_steps"].internal_key]
        self._stagger: int = self._cfg[STREAM_EFFECT_SCHEMA["gen_stagger"].internal_key]
        self._global_tick: int = 0
        # [real_char, steps_left, char_index]
        self._chars: list[list] = []
        self._char_counter: int = 0

    def register_token_tui(self, token: str) -> None:
        for ch in token:
            steps = 0 if ch.isspace() else random.randint(self._min_steps, self._max_steps)
            self._chars.append([ch, steps, self._char_counter])
            self._char_counter += 1

    def tick_tui(self) -> bool:
        self._global_tick += 1
        changed = False
        for entry in self._chars:
            _, steps, idx = entry
            if steps > 0 and self._global_tick >= idx * self._stagger:
                entry[1] -= 1
                changed = True
        return changed

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        from rich.text import Text
        t = Text()
        dim = _lerp_color(text_hex, accent_hex, 0.25)
        mid = _lerp_color(text_hex, accent_hex, 0.6)
        near = _lerp_color(text_hex, accent_hex, 0.85)
        n = min(len(buf), len(self._chars))
        for i in range(n):
            real_char, steps, idx = self._chars[i]
            if steps == 0:
                t.append(real_char, style=text_hex)
            elif steps > 5:
                t.append("_", style=dim)
            elif steps > 2:
                t.append("/", style=mid)
            else:
                t.append("-", style=near)
        return t

    def clear_tui(self) -> None:
        self._chars.clear()
        self._char_counter = 0
        self._global_tick = 0

    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

_EFFECT_MAP: dict[str, type[StreamEffectRenderer]] = {
    "none": NoneEffect,
    "flash": FlashEffect,
    "gradient_tail": GradientTailEffect,
    "glow_settle": GlowSettleEffect,
    "decrypt": DecryptEffect,
    "shimmer": ShimmerEffect,
    "breathe": BreatheEffect,
    "glitch_morph": GlitchMorphEffect,
    "cascade": CascadeRevealEffect,
    "nier": NierEffect,
    "zalgo": ZalgoEffect,
    "cosmic": CosmicFadeEffect,
    "generator": GeneratorEffect,
}

VALID_EFFECTS: list[str] = list(_EFFECT_MAP)


@dataclass(frozen=True)
class _StreamEffectParameter:
    internal_key: str
    effects: tuple[str, ...]
    value_type: type
    minimum: int | float
    maximum: int | float
    default: int | float
    always_default: bool = False


# SEC-1 owns parameter values; SER-3 owns their conversion to elapsed time.
STREAM_EFFECT_SCHEMA: dict[str, _StreamEffectParameter] = {
    "length": _StreamEffectParameter(
        "stream_effect_length", ("gradient_tail",), int, 0, 256, 16, True),
    "settle_frames": _StreamEffectParameter(
        "stream_effect_settle_frames", ("glow_settle",), int, 0, 120, 12, True),
    "scramble_frames": _StreamEffectParameter(
        "stream_effect_scramble_frames", ("decrypt", "nier"), int, 0, 120, 24, True),
    "period": _StreamEffectParameter(
        "stream_effect_period", ("breathe",), float, 1 / 60, 60, 0.75),
    "morph_steps": _StreamEffectParameter(
        "stream_effect_morph_steps", ("glitch_morph",), int, 0, 120, 20),
    "cascade_ticks": _StreamEffectParameter(
        "stream_effect_cascade_ticks", ("cascade",), int, 0, 120, 2),
    "zalgo_marks": _StreamEffectParameter(
        "stream_effect_zalgo_marks", ("zalgo",), int, 0, 8, 5),
    "fade_frames": _StreamEffectParameter(
        "stream_effect_fade_frames", ("cosmic",), int, 0, 120, 8),
    "gen_min_steps": _StreamEffectParameter(
        "stream_effect_gen_min_steps", ("generator",), int, 0, 120, 3),
    "gen_max_steps": _StreamEffectParameter(
        "stream_effect_gen_max_steps", ("generator",), int, 0, 120, 8),
    "gen_stagger": _StreamEffectParameter(
        "stream_effect_gen_stagger", ("generator",), int, 0, 120, 1),
}


def normalize_stream_effect_config(
    cfg: Mapping, effect: str | None = None,
) -> dict:
    """Resolve names and parameter values once for readers and renderers."""
    name = next((value for value in
                 (effect, cfg.get("enabled"), cfg.get("stream_effect"))
                 if value is not None), "none")
    rejected = []
    if not isinstance(name, str) or name not in _EFFECT_MAP:
        rejected.append("effect name")
        name = "none"
    result = {"stream_effect": name}
    supplied = set()
    for public_key, field in STREAM_EFFECT_SCHEMA.items():
        key = public_key if public_key in cfg else field.internal_key
        if key not in cfg:
            if field.always_default or name in field.effects:
                result[field.internal_key] = field.default
            continue
        supplied.add(public_key)
        value = cfg[key]
        parsed = None
        if not isinstance(value, bool):
            if isinstance(value, int):
                parsed = value
            elif isinstance(value, float):
                if math.isfinite(value) and (field.value_type is float or value.is_integer()):
                    parsed = value
            elif isinstance(value, str):
                value = value.strip(" \t\n\r\v\f")
                pattern = (r"[+-]?[0-9]+" if field.value_type is int else
                           r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)")
                if re.fullmatch(pattern, value):
                    try:
                        if field.value_type is int:
                            digits = value.lstrip("+-").lstrip("0") or "0"
                            bound = max(abs(field.minimum), abs(field.maximum))
                            if len(digits) <= len(str(bound)):
                                sign = "-" if value.startswith("-") else ""
                                parsed = int(sign + digits)
                        else:
                            parsed = float(value)
                    except (ValueError, OverflowError):
                        # Failed numeric conversions use defaults and join the warning below.
                        parsed = None
        if parsed is None or not field.minimum <= parsed <= field.maximum:
            rejected.append(public_key)
            parsed = field.default
        result[field.internal_key] = field.value_type(parsed)

    minimum = STREAM_EFFECT_SCHEMA["gen_min_steps"]
    maximum = STREAM_EFFECT_SCHEMA["gen_max_steps"]
    if result.get(minimum.internal_key, minimum.default) > result.get(maximum.internal_key, maximum.default):
        rejected.append("Generator pair (gen_min_steps, gen_max_steps)")
        for public_key, field in (("gen_min_steps", minimum), ("gen_max_steps", maximum)):
            if public_key in supplied:
                result[field.internal_key] = field.default
    if rejected:
        _log.warning("Stream effect config rejected: %s; using defaults", ", ".join(rejected))
    return result


def make_stream_effect(
    cfg: dict,
    lock: threading.Lock | None = None,
) -> StreamEffectRenderer:
    """Return a StreamEffectRenderer for the given config dict."""
    normalized = normalize_stream_effect_config(cfg)
    cls = _EFFECT_MAP[normalized["stream_effect"]]
    return cls(normalized, lock)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hex_to_rgb_ansi(hex_color: str) -> str:
    """Convert #rrggbb to 'r;g;b' for ANSI 24-bit color sequences."""
    h = hex_color.lstrip("#")
    if len(h) == 6:
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
        return f"{r};{g};{b}"
    return "255;215;0"  # fallback gold
