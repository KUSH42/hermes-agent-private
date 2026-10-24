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

import bisect
import logging
import math
import random
import re
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from rich.cells import split_graphemes
from rich.console import Console
from rich.text import Span, Text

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

@dataclass(frozen=True)
class _StreamEffectPolicy:
    nominal_hz: int = 12
    max_duration_s: float = 2.0
    active_clusters: int = 256


STREAM_EFFECT_POLICY = _StreamEffectPolicy()
_FINITE_EFFECTS = frozenset(("glow_settle", "decrypt", "glitch_morph", "cascade", "nier", "zalgo", "cosmic", "generator"))
_CONTINUOUS_EFFECTS = frozenset(("breathe", "shimmer"))
_STEP_PARAMETERS = {
    "glow_settle": "settle_frames", "decrypt": "scramble_frames",
    "nier": "scramble_frames", "glitch_morph": "morph_steps",
    "zalgo": "zalgo_marks", "cosmic": "fade_frames",
    "generator": "gen_max_steps",
}


@dataclass
class _EffectCluster:
    start: int
    end: int
    source: str
    arrival: float
    steps: int
    delay: int
    seed: int
    age: int = 0
    glyph: str = ""


class StreamEffectRenderer:
    """Protocol base for all stream effect renderers."""

    active: bool = True
    needs_clock: bool = False

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        self._lock = lock
        effect = next(
            (name for cls in type(self).__mro__
             for name, registered in _EFFECT_MAP.items() if cls is registered),
            None,
        )
        self._cfg = normalize_stream_effect_config(cfg, effect=effect)
        self._kind = effect
        self._clock = clock or time.monotonic
        self._origin = self._sample = self._clock()
        self._source = Text()
        self._records: list[_EffectCluster] = []
        self._last_token_start = 0
        self._phase = 0.0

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

    def register_token_tui(self, token: str | Text) -> None:
        """Accept decoded clusters and source styles from StreamPresentationInput."""
        source = token if isinstance(token, Text) else Text(token)
        start = len(self._source)
        self._last_token_start = start
        self._append_source(source)
        now = self._clock()
        if self._kind not in _FINITE_EFFECTS:
            return
        steps = self._steps()
        bound = STREAM_EFFECT_POLICY.active_clusters
        plain = source.plain
        clusters = [(index, left, right) for index, (left, right, _width)
                    in enumerate(split_graphemes(plain)[0]) if not plain[left:right].isspace()]
        # A large arrival settles its prefix at once; only the tail animates.
        for index, left, right in clusters[-bound:] if steps else ():
            cluster = plain[left:right]
            count = random.randint(self._min_steps, self._max_steps) if self._kind == "generator" else steps
            delay = index * (self._cascade_ticks if self._kind == "cascade" else
                             self._stagger if self._kind == "generator" else 0)
            record = _EffectCluster(start + left, start + right, cluster, now,
                                    count, delay, random.randrange(2**31))
            self._sample_record(record, now)
            self._records.append(record)
        del self._records[:-bound]

    def _append_source(self, source: Text) -> None:
        """Append decoded source; extend the previous style run when it continues."""
        spans = self._source._spans
        count = len(spans)
        self._source.append_text(source)
        if count and len(spans) > count:
            last, first = spans[count - 1], spans[count]
            if last.end == first.start and last.style == first.style:
                spans[count - 1:count + 1] = [Span(last.start, first.end, last.style)]

    def _steps(self) -> int:
        if self._kind == "cascade":
            return 8
        parameter = _STEP_PARAMETERS[self._kind]
        return self._cfg[STREAM_EFFECT_SCHEMA[parameter].internal_key]

    def _sample_record(self, record, now) -> None:
        elapsed = max(0.0, now - record.arrival)
        age = max(0, int(elapsed * STREAM_EFFECT_POLICY.nominal_hz + 1e-9) - record.delay)
        if elapsed >= STREAM_EFFECT_POLICY.max_duration_s:
            age = record.steps
        record.age = min(record.steps, age)
        record.glyph = record.source
        left = record.steps - record.age
        ascii_cell = len(record.source) == 1 and "!" <= record.source <= "~"
        if not left or not ascii_cell:
            return
        if self._kind in ("decrypt", "nier"):
            record.glyph = _SCRAMBLE_CHARS[(record.seed + age) % len(_SCRAMBLE_CHARS)]
        elif self._kind == "glitch_morph":
            record.glyph = ("_" if left * 10 > record.steps * 7 else
                            _SCRAMBLE_CHARS[(record.seed + age) % len(_SCRAMBLE_CHARS)]
                            if left * 10 > record.steps * 4 else
                            "\\" if left * 10 > record.steps else "#")
        elif self._kind == "cascade":
            record.glyph = "_" if age < 2 else "\\" if age < 5 else "#"
        elif self._kind == "generator":
            record.glyph = "_" if left > 5 else "/" if left > 2 else "-"
        elif self._kind == "cosmic" and age / record.steps < 0.3:
            record.glyph = ".*+"[(record.seed + age) % 3]
        elif self._kind == "zalgo":
            record.glyph += "".join(_ZALGO_MARKS[(record.seed + i) % len(_ZALGO_MARKS)] for i in range(left))

    def advance_tui(self, now: float) -> bool:
        """Sample monotonic time; a False result does not end future work."""
        changed = False
        for record in self._records:
            before = (record.age, record.glyph)
            self._sample_record(record, now)
            changed |= before != (record.age, record.glyph)
        self._records[:] = [record for record in self._records if record.age < record.steps]
        if self._source and self._kind == "breathe":
            elapsed = max(0.0, now - self._origin)
            phase = (math.sin(2 * math.pi * elapsed / self._period) + 1) / 2
            changed |= phase != self._phase
            self._phase = phase
        self._sample = now
        return changed

    def tick_tui(self) -> bool:
        """Keep the legacy signature without synthesizing elapsed time."""
        return self.advance_tui(self._clock())

    @property
    def continuous_tui(self) -> bool:
        return self._kind in _CONTINUOUS_EFFECTS

    def needs_frame_tui(self) -> bool:
        return bool(self._records or (self._source and self._kind in _CONTINUOUS_EFFECTS))

    def begin_finish_tui(self, now: float) -> None:
        """Keep non-gradient effects on their existing completion path."""

    def settle_tui(self) -> None:
        """Release finite decoration without writing or changing source text."""
        self._records.clear()

    def clear_tui(self, *, preserve_phase: bool = False) -> None:
        self._source = Text()
        self._records.clear()
        self._last_token_start = 0
        if not preserve_phase:
            self._origin = self._sample = self._clock()
            self._phase = 0.0

    def drop_prefix_tui(self, count: int) -> None:
        """Forget *count* leading source cells that another view now shows; keep the phase."""
        if count <= 0:
            return
        count = min(count, len(self._source))
        self._source = self._source[count:]
        self._records[:] = [replace(record, start=record.start - count, end=record.end - count)
                            for record in self._records if record.end > count and record.start >= count]
        self._last_token_start = max(0, self._last_token_start - count)

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> "Text":
        """Paint the sampled state without random draws, clock reads, or mutation."""
        source = self._source if self._source.plain == buf else Text.from_ansi(buf)
        kind = self._kind
        if self._records and kind not in _CONTINUOUS_EFFECTS:
            return self._render_records(source, accent_hex, text_hex)
        result = source.copy()
        result.style = text_hex
        if kind == "flash":
            result.stylize(f"bold {accent_hex}", self._last_token_start)
        elif kind == "gradient_tail":
            start = max(0, len(result) - self._length)
            for i in range(start, len(result)):
                result.stylize(_lerp_color(text_hex, accent_hex, (i - start + 1) / max(1, len(result) - start)), i, i + 1)
        elif kind == "breathe":
            result.stylize(_lerp_color(text_hex, accent_hex, 0.15 + self._phase * 0.85))
        elif kind == "shimmer":
            for i in range(max(0, int(self._phase - self._window)), min(len(result), int(self._phase + self._window) + 1)):
                frac = max(0.0, 1.0 - abs(i - self._phase) / self._window)
                if frac > 0.001:
                    result.stylize(f"bold {_lerp_color(text_hex, accent_hex, frac)}", i, i + 1)
        return result

    def _render_records(self, source: Text, accent_hex: str, text_hex: str) -> Text:
        """Copy settled text once; restyle only the bounded active tail."""
        plain = source.plain
        offset = self._records[0].start
        pieces = [plain[:offset]]
        effect_spans = []
        ends, shifts = [], []
        shift = 0
        styles = {}
        for record in self._records:
            pieces.append(plain[offset:record.start])
            pieces.append(record.glyph)
            start = record.start + shift
            shift += len(record.glyph) - (record.end - record.start)
            if shift != (shifts[-1] if shifts else 0):
                ends.append(record.end)
                shifts.append(shift)
            key = (record.age, record.steps)
            if key not in styles:
                frac = 1.0 - record.age / max(record.steps, 1)
                left = record.steps - record.age
                styles[key] = (
                    _lerp_color(text_hex, accent_hex, frac) if self._kind != "glitch_morph" else
                    _lerp_color(text_hex, accent_hex, 0.3) if left * 10 > record.steps * 7 else
                    accent_hex if left * 10 > record.steps * 4 else
                    _lerp_color(text_hex, accent_hex, 0.7) if left * 10 > record.steps else
                    f"bold {accent_hex}")
            effect_spans.append(Span(start, record.end + shift, styles[key]))
            offset = record.end
        pieces.append(plain[offset:])
        spans = source._spans
        if ends:
            # Combining-mark glyphs lengthen clusters; move later source positions with them.
            def move(position: int) -> int:
                index = bisect.bisect_right(ends, position)
                return position + (shifts[index - 1] if index else 0)
            spans = [Span(move(span.start), move(span.end), span.style) for span in spans]
        return Text("".join(pieces), style=text_hex, spans=[*spans, *effect_spans])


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

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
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
        self.clear_tui()
        self._last_token_start = 0
        self._buf_len = 0

    def on_turn_end(self) -> None:
        self.on_line_complete()

    # TUI ----------------------------------------------------------------


# ---------------------------------------------------------------------------
# GradientTailEffect
# ---------------------------------------------------------------------------

class GradientTailEffect(StreamEffectRenderer):
    """Last `length` chars rendered as a text→accent gradient (head→tail)."""

    active = True
    needs_clock = False

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._length: int = self._cfg[STREAM_EFFECT_SCHEMA["length"].internal_key]
        self._settle_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["settle_frames"].internal_key]
        self._finish_at: float | None = None
        self._finish_progress = 0.0
        self._finish_start = self._finish_width = 0
        self._style_console = Console(color_system="truecolor")

    def register_token_tui(self, token: str | Text) -> None:
        if token:
            self._finish_at = None
            self._finish_progress = 0.0
        super().register_token_tui(token)

    def begin_finish_tui(self, now: float) -> None:
        if self._finish_at is not None:
            return
        self._finish_at = now
        self._finish_width = min(self._length, len(self._source))
        self._finish_start = len(self._source) - self._finish_width
        self._finish_progress = 0.0 if self._finish_width and self._settle_frames else 1.0

    def advance_tui(self, now: float) -> bool:
        changed = super().advance_tui(now)
        if self._finish_at is not None and self._finish_progress < 1:
            duration = min(self._settle_frames / STREAM_EFFECT_POLICY.nominal_hz,
                           STREAM_EFFECT_POLICY.max_duration_s)
            progress = min(1.0, max(0.0, (now - self._finish_at) / duration))
            changed |= progress != self._finish_progress
            self._finish_progress = progress
        return changed

    def needs_frame_tui(self) -> bool:
        return self._finish_at is not None and self._finish_progress < 1

    def settle_tui(self) -> None:
        super().settle_tui()
        if self._finish_at is not None:
            self._finish_progress = 1.0

    def clear_tui(self, *, preserve_phase: bool = False) -> None:
        super().clear_tui(preserve_phase=preserve_phase)
        self._finish_at = None
        self._finish_progress = 0.0
        self._finish_start = self._finish_width = 0

    def drop_prefix_tui(self, count: int) -> None:
        retired = min(max(0, count), len(self._source))
        super().drop_prefix_tui(count)
        if self._finish_at is not None:
            self._finish_start -= retired
            if not self._source:
                self._finish_progress = 1.0

    def render_tui(self, buf: str, accent_hex: str, text_hex: str) -> Text:
        if self._finish_at is None:
            return super().render_tui(buf, accent_hex, text_hex)
        source = self._source if self._source.plain == buf else Text.from_ansi(buf)
        result = source.copy()
        result.style = text_hex
        if self._finish_progress < 1:
            for index in range(max(0, self._finish_start), len(result)):
                weight = (index - self._finish_start + 1) / self._finish_width
                initial = _lerp_color(text_hex, accent_hex, weight)
                color = result.get_style_at_offset(self._style_console, index).color
                canonical = color.get_truecolor().hex if color and not color.is_default else text_hex
                result.stylize(_lerp_color(initial, canonical, self._finish_progress), index, index + 1)
        return result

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


# ---------------------------------------------------------------------------
# GlowSettleEffect
# ---------------------------------------------------------------------------

class GlowSettleEffect(StreamEffectRenderer):
    """Tokens glow at accent on arrival and settle to text color over `settle_frames`."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._settle_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["settle_frames"].internal_key]
        self._buf_len: int = 0

    def _register_terminal(self, token: str, raw_buf: str) -> None:
        pass  # terminal mode uses buf reconstruct, not per-token tracking

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        # Simple terminal: most recent token at accent, rest at text color
        return f"{text_ansi}{full_text}\033[0m"

    def on_line_complete(self) -> None:
        self.clear_tui()

    def on_turn_end(self) -> None:
        self.on_line_complete()

    # TUI ----------------------------------------------------------------


# ---------------------------------------------------------------------------
# DecryptEffect
# ---------------------------------------------------------------------------

_SCRAMBLE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%"


class DecryptEffect(StreamEffectRenderer):
    """Words briefly scramble then resolve character-by-character."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._scramble_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["scramble_frames"].internal_key]

    def _build_ansi_line(self, full_text: str, text_ansi: str) -> str:
        return f"{text_ansi}{full_text}\033[0m"

    def on_line_complete(self) -> None:
        self.clear_tui()

    def on_turn_end(self) -> None:
        self.on_line_complete()

    # TUI ----------------------------------------------------------------


# ---------------------------------------------------------------------------
# ShimmerEffect
# ---------------------------------------------------------------------------

_SHIMMER_ADVANCE_PER_TICK: float = 1.2  # chars/tick; at 12 Hz → ~2s cycle (30 ticks × 1/12s)


class ShimmerEffect(StreamEffectRenderer):
    """Advance a bright wave across text without rewinding on arrivals."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._pos: float = -8.0
        self._window: int = 8
        self._buf_len: int = 0  # tracks streaming text length for wrap reset
        self._phase = -float(self._window)
        self._sweep_time = self._sample
        self._sweep_position = self._phase

    def advance_tui(self, now: float) -> bool:
        before = self._phase
        elapsed = max(0.0, now - self._sweep_time)
        if elapsed:
            travel = elapsed * STREAM_EFFECT_POLICY.nominal_hz * _SHIMMER_ADVANCE_PER_TICK
            width = max(len(self._source), 20) + 2 * self._window
            self._phase = (self._sweep_position + self._window + travel) % width - self._window
        self._sample = now
        return bool(self._source) and self._phase != before

    def register_token_tui(self, token: str | Text) -> None:
        self.advance_tui(self._clock())
        self._sweep_time, self._sweep_position = self._sample, self._phase
        super().register_token_tui(token)

    def clear_tui(self, *, preserve_phase: bool = False) -> None:
        if preserve_phase:
            self.advance_tui(self._clock())
        super().clear_tui(preserve_phase=preserve_phase)
        if not preserve_phase:
            self._phase = -float(self._window)
        self._sweep_time, self._sweep_position = self._sample, self._phase

    def drop_prefix_tui(self, count: int) -> None:
        if count > 0:
            self.advance_tui(self._clock())
            self._sweep_time, self._sweep_position = self._sample, self._phase
        super().drop_prefix_tui(count)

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


    def on_line_complete(self) -> None:
        self.clear_tui()
        self._pos = -float(self._window)

    def on_turn_end(self) -> None:
        self.on_line_complete()


# ---------------------------------------------------------------------------
# BreatheEffect
# ---------------------------------------------------------------------------

class BreatheEffect(StreamEffectRenderer):
    """Text pulses between text and accent color."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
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
        self.clear_tui()


# ---------------------------------------------------------------------------
# GlitchMorphEffect
# ---------------------------------------------------------------------------

_NEO_SYMBOLS = "!<>-_\\/[]{}—=+*^?#"


class GlitchMorphEffect(StreamEffectRenderer):
    """Each char descends through a symbol ladder before revealing itself (neo preset)."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._morph_steps: int = self._cfg[STREAM_EFFECT_SCHEMA["morph_steps"].internal_key]


    def on_turn_end(self) -> None:
        self.clear_tui()


# ---------------------------------------------------------------------------
# CascadeRevealEffect
# ---------------------------------------------------------------------------

class CascadeRevealEffect(StreamEffectRenderer):
    """Left-to-right wave reveal: each char's start is delayed by its index."""

    active = True
    needs_clock = True

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._cascade_ticks: int = self._cfg[STREAM_EFFECT_SCHEMA["cascade_ticks"].internal_key]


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

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._scramble_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["scramble_frames"].internal_key]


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

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._max_marks: int = self._cfg[STREAM_EFFECT_SCHEMA["zalgo_marks"].internal_key]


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

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._fade_frames: int = self._cfg[STREAM_EFFECT_SCHEMA["fade_frames"].internal_key]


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

    def __init__(self, cfg: dict, lock: threading.Lock | None = None, *, clock=None) -> None:
        super().__init__(cfg, lock, clock=clock)
        self._min_steps: int = self._cfg[STREAM_EFFECT_SCHEMA["gen_min_steps"].internal_key]
        self._max_steps: int = self._cfg[STREAM_EFFECT_SCHEMA["gen_max_steps"].internal_key]
        self._stagger: int = self._cfg[STREAM_EFFECT_SCHEMA["gen_stagger"].internal_key]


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
        "stream_effect_settle_frames", ("glow_settle", "gradient_tail"), int, 0, 120, 12, True),
    "scramble_frames": _StreamEffectParameter(
        "stream_effect_scramble_frames", ("decrypt", "nier"), int, 0, 120, 24, True),
    "period": _StreamEffectParameter(
        "stream_effect_period", ("breathe",), float, 1 / 60, 60, 0.75),
    "morph_steps": _StreamEffectParameter(
        "stream_effect_morph_steps", ("glitch_morph",), int, 0, 120, 20),
    "cascade_ticks": _StreamEffectParameter(
        "stream_effect_cascade_ticks", ("cascade",), int, 0, 120, 2),
    "zalgo_marks": _StreamEffectParameter(
        "stream_effect_zalgo_marks", ("zalgo",), int, 0, 24, 5),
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
    *, clock=None,
) -> StreamEffectRenderer:
    """Return a StreamEffectRenderer for the given config dict."""
    normalized = normalize_stream_effect_config(cfg)
    cls = _EFFECT_MAP[normalized["stream_effect"]]
    return cls(normalized, lock, clock=clock)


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
