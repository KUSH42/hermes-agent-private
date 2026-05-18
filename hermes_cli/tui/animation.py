"""
Shared animation utilities for the Hermes TUI.

Pure functions have no side effects and no Textual imports.
PulseMixin and AnimationClock use duck-typed Textual APIs (set_interval, refresh).
"""
from __future__ import annotations

import functools
import logging
import math
import threading
from collections.abc import Callable
from typing import Any

from rich.style import Style
from rich.text import Text

_log = logging.getLogger(__name__)

# THR2-11: thread-safety helper — AnimationClock subscribe/unsubscribe must only
# be called from the event-loop thread (they mutate _subscribers without a lock).
_event_loop_thread: threading.Thread | None = None


def _set_event_loop_thread(t: threading.Thread | None = None) -> None:
    """Record the event-loop thread so _is_event_loop_thread() can check it.

    Call this from HermesApp.on_mount (event loop thread). If never called,
    subscribe/unsubscribe asserts are skipped (safe degradation during tests).
    """
    global _event_loop_thread
    _event_loop_thread = t if t is not None else threading.current_thread()


def _is_event_loop_thread() -> bool:
    """Return True if the current thread is the registered event-loop thread.

    Returns True when not yet registered (test/headless environments).
    """
    if _event_loop_thread is None:
        return True
    return threading.current_thread() is _event_loop_thread

try:
    from hermes_cli.tui.app_utils import _log_lag
except ImportError:  # il-ex-1-exempt: optional import; _log_lag degrades to None when unavailable
    _log_lag = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Pure numeric helpers
# ---------------------------------------------------------------------------

def lerp(a: float, b: float, t: float) -> float:
    """Linear interpolation between a and b at position t ∈ [0, 1]."""
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    """Cubic ease-out: fast start, gentle deceleration. t ∈ [0, 1]."""
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    """Symmetric S-curve. t ∈ [0, 1]."""
    if t < 0.5:
        return 4.0 * t ** 3
    return 1.0 - (-2.0 * t + 2.0) ** 3 / 2.0


def pulse_phase(tick: int, period: int = 30) -> float:
    """  # il-glyph-exempt: pre-DSR literal
    Sine-based oscillation: returns a value in [0, 1] that cycles smoothly
    over `period` ticks. Tick 0 → 0.0; tick period/4 → 1.0; tick period/2 → 0.0.

    At 15fps with period=30: one full breath = 2 seconds.
    """
    return (math.sin(2.0 * math.pi * tick / period) + 1.0) / 2.0


def pulse_phase_offset(tick: int, offset: float, period: int = 30) -> float:
    """Sine phase with a fractional-cycle offset applied before the trig call.

    Unlike adding offset to the already-computed pulse_phase() output and
    taking modulo — which creates a hard discontinuity at the wrap point —
    this shifts the entire sine wave cleanly so adjacent ticks always differ
    by at most 2π/period.

    offset ∈ [0, 1): 0.0 = no shift, 0.5 = half-cycle ahead.
    At 15fps / period=30: full cycle = 2 s.
    """
    offset = offset % 1.0  # L-STA-8: enforce documented [0, 1) range
    return (math.sin(2.0 * math.pi * (tick / period + offset)) + 1.0) / 2.0


# ---------------------------------------------------------------------------
# Per-tool spinner identity
# ---------------------------------------------------------------------------

def _fnv1a_32(s: str) -> int:
    """FNV-1a 32-bit hash. Stable cross-process (unlike Python hash())."""
    h = 2166136261  # FNV offset basis
    for c in s.encode():
        h ^= c
        h = (h * 16777619) & 0xFFFFFFFF  # FNV prime, masked to 32 bits
    return h



_SINE_TABLE_WARN_THRESHOLD: int = 360
_warned_sine_periods: set[int] = set()


def _get_sine_table(period: int) -> tuple[float, ...]:
    """Return precomputed sine table. Clamps period to [1, 2048] before caching.

    SKN2-1: shim clamps BEFORE the cache key is formed, so callers that pass
    period=3000 and period=2048 both hit the same cache entry and receive a
    2048-element table.  shimmer_text uses the clamped value for the modulo
    index so IndexError is impossible.
    """
    original = int(period)
    clamped = min(max(original, 1), 2048)
    if clamped > _SINE_TABLE_WARN_THRESHOLD and clamped not in _warned_sine_periods:
        if original != clamped:
            _log.warning(
                "_get_sine_table: period %d out of range; clamped to %d",
                original, clamped,
            )
        else:
            _log.warning("_get_sine_table: unusually large period %d", clamped)
        _warned_sine_periods.add(clamped)
    return _get_sine_table_cached(clamped)


@functools.lru_cache(maxsize=128)
def _get_sine_table_cached(period: int) -> tuple[float, ...]:
    """Internal LRU-cached sine table worker. Caller must pre-clamp period.

    PRF-4: replaces unbounded _SINE_TABLES dict; lru_cache(maxsize=128) bounds
    memory usage (128 × ≤2048 floats × 8 bytes ≈ 2 MB worst-case).
    """
    two_pi_over_period = 2.0 * math.pi / period
    return tuple((math.sin(i * two_pi_over_period) + 1.0) / 2.0 for i in range(period))


# SKN3-STRUCT: register caches with the skin consumer registry so an interactive
# skin swap clears them in one place.  Lazy import to avoid services/theme.py
# being imported at TUI module-load time (it depends on the App).
def _clear_rgb_cached() -> None:
    """Wrapper so _rgb_cached.cache_clear() is looked up at call time (patch-safe)."""
    _rgb_cached.cache_clear()


def _clear_sine_table_cached() -> None:
    """Wrapper so _get_sine_table_cached.cache_clear() is looked up at call time (patch-safe)."""
    _get_sine_table_cached.cache_clear()


_animation_consumers_registered: bool = False


def _register_animation_skin_consumers() -> None:
    global _animation_consumers_registered
    if _animation_consumers_registered:
        return
    _animation_consumers_registered = True
    from hermes_cli.tui.services.theme import register_skin_consumer
    from hermes_cli.tui.color_utils import _clear_rich_to_hex_cached
    # Named module-level wrappers: stable identity for dedup guard; late-binding
    # so patch.object on cache_clear is respected by tests (SKN2 test compat).
    # M-STA-8: _clear_rgb_cached deregistered — _rgb_cached is keyed on hex
    # strings (skin-invariant); wiping it on skin swap forces unnecessary
    # cold re-parses on every animation frame.
    register_skin_consumer(_clear_sine_table_cached)
    register_skin_consumer(_warned_sine_periods.clear)   # SKN3-9
    register_skin_consumer(_clear_rich_to_hex_cached)   # SKN2-9


def _reset_animation_consumers_registered() -> None:
    """Test-only: reset the dedup flag so a fresh ThemeService re-registers consumers."""
    global _animation_consumers_registered
    _animation_consumers_registered = False


# Registration deferred to first ThemeService construction; see services/theme.py:__init__.


# ---------------------------------------------------------------------------
# Color helpers
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=256)
def _rgb_cached(hex_str: str) -> tuple[int, int, int]:
    """Parse hex color to RGB tuple, with LRU cache (maxsize=256)."""
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _parse_rgb(h: str) -> tuple[int, int, int]:
    """Parse hex color to RGB tuple. Delegates to _rgb_cached for LRU caching."""
    return _rgb_cached(h)


def lerp_color(hex1: str, hex2: str, t: float) -> str:
    """  # il-glyph-exempt: pre-DSR literal
    Linearly interpolate between two hex colors.

    Args:
        hex1: Start color, e.g. "#4caf50" or "4caf50".
        hex2: End color.
        t:    Blend factor ∈ [0, 1]. 0 → hex1, 1 → hex2.

    Returns:
        Interpolated hex color string, e.g. "#7abc60".

    Interpolation is in linear RGB. Gamma error is negligible (<1 step per
    channel) for terminal truecolor output.
    """
    r1, g1, b1 = _rgb_cached(hex1)
    r2, g2, b2 = _rgb_cached(hex2)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def lerp_color_rgb(
    c1: tuple[int, int, int], c2: tuple[int, int, int], t: float
) -> str:
    """lerp_color from pre-parsed RGB tuples — skip hex parse entirely."""
    r = round(c1[0] + (c2[0] - c1[0]) * t)
    g = round(c1[1] + (c2[1] - c1[1]) * t)
    b = round(c1[2] + (c2[2] - c1[2]) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


# ---------------------------------------------------------------------------
# Oklab perceptual color interpolation (SKN-16)
# Reference: https://bottosson.github.io/posts/oklab/
# ---------------------------------------------------------------------------

def _hex_to_rgb_float(h: str) -> tuple[float, float, float]:
    """'#rrggbb' → (r, g, b) as [0, 1] floats."""
    h = h.lstrip("#")
    return int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0


def _rgb_float_to_hex(r: float, g: float, b: float) -> str:
    """(r, g, b) in [0, 1] → '#rrggbb'."""
    ri = max(0, min(255, round(r * 255)))
    gi = max(0, min(255, round(g * 255)))
    bi = max(0, min(255, round(b * 255)))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _srgb_to_oklab(r: float, g: float, b: float) -> tuple[float, float, float]:
    """Linear sRGB [0,1] → Oklab (L, a, b). Applies sRGB linearisation first."""
    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    lr, lg, lb = _lin(r), _lin(g), _lin(b)
    l = max(0.0, 0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb) ** (1 / 3)
    m = max(0.0, 0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb) ** (1 / 3)
    s = max(0.0, 0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb) ** (1 / 3)
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def _oklab_to_srgb(L: float, a: float, b: float) -> tuple[float, float, float]:
    """Oklab (L, a, b) → linear sRGB [0,1] with sRGB gamma applied."""
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3

    lr = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    lg = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    lb = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s

    def _gamma(c: float) -> float:
        c = max(0.0, min(1.0, c))
        return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055

    return _gamma(lr), _gamma(lg), _gamma(lb)


def lerp_color_oklab(a: str, b: str, t: float) -> str:
    """Perceptually-uniform interpolation between two hex colors via Oklab.

    Unlike ``lerp_color`` (linear RGB), this avoids hue banding across large
    hue traversals (e.g. purple → cyan on the thinking gradient).

    Args:
        a: Start hex color, e.g. "#7b68ee".
        b: End hex color.
        t: Blend factor in [0, 1]. 0 → a, 1 → b.

    Returns:
        Interpolated hex color string.
    """
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    la = _srgb_to_oklab(*_hex_to_rgb_float(a))
    lb = _srgb_to_oklab(*_hex_to_rgb_float(b))
    mid_L = la[0] + (lb[0] - la[0]) * t
    mid_a = la[1] + (lb[1] - la[1]) * t
    mid_b = la[2] + (lb[2] - la[2]) * t
    return _rgb_float_to_hex(*_oklab_to_srgb(mid_L, mid_a, mid_b))


# ---------------------------------------------------------------------------
# Shared animation clock
# ---------------------------------------------------------------------------

class _ClockSubscription:
    """Adapter so clock subscriptions expose the same .stop() as Textual timer handles."""

    __slots__ = ("_clock", "_sub_id", "evicted", "_on_evict")

    def __init__(self, clock: "AnimationClock", sub_id: int) -> None:
        self._clock = clock
        self._sub_id = sub_id
        self.evicted: bool = False
        self._on_evict: "Callable | None" = None

    def stop(self) -> None:
        if self.evicted:
            return  # already evicted; stop is a no-op
        self._clock.unsubscribe(self._sub_id)


class AnimationClock:
    """Single 15Hz master tick bus. App creates one and exposes it as ``_anim_clock``.  # il-glyph-exempt: pre-DSR literal

    Widgets subscribe in start/activate/on_mount and unsubscribe via the returned
    handle's ``.stop()`` (same interface as Textual timer handles).

    Divisor reference at 15Hz:
      divisor=1  → 15.0 Hz   (pulse, helix shimmer)
      divisor=2  → 7.5  Hz   (hint-bar shimmer, completion shimmer)
      divisor=4  → 3.75 Hz   (thinking shimmer, was 4 Hz)
      divisor=8  → 1.875 Hz  (cursor blink, was 2 Hz)
      divisor=75 → 0.2  Hz   (status-bar hint rotation, was 5 s)
    """

    def __init__(self) -> None:
        self._tick: int = 0
        self._subscribers: dict[int, tuple[int, Callable[[], None]]] = {}
        self._sub_names: dict[int, str] = {}
        self._next_id: int = 0
        self._subscriber_failures: dict[int, int] = {}
        self._handles: dict[int, "_ClockSubscription"] = {}
        self._disposed: bool = False  # M-AN-7: flag for graceful teardown

    def subscribe(
        self,
        divisor: int,
        callback: Callable[[], None],
        *,
        on_evict: "Callable[[], None] | None" = None,
    ) -> _ClockSubscription:
        """Register *callback* to fire every *divisor* ticks. Returns a stoppable handle.

        THR2-11: MUST be called from the event-loop thread — _subscribers is not
        thread-safe. Use app.call_from_thread(clock.subscribe, ...) from workers.
        """
        if self._disposed:
            return _ClockSubscription(self, -1)  # M-AN-7: detached handle
        assert _is_event_loop_thread(), (
            "AnimationClock.subscribe called from non-event-loop thread; "
            "use safe_call_from_thread or app.call_from_thread"
        )
        original = divisor
        divisor = max(1, int(divisor))
        if original != divisor:
            import logging as _logging
            _logging.getLogger(__name__).warning(
                "AnimationClock: divisor %r clamped to %d", original, divisor
            )
        sub_id = self._next_id
        self._next_id += 1
        self._subscribers[sub_id] = (divisor, callback)
        try:
            self._sub_names[sub_id] = getattr(callback, "__qualname__", repr(callback))
        except Exception:
            _log.debug("AnimationClock.subscribe: qualname lookup failed", exc_info=True)
            self._sub_names[sub_id] = repr(callback)
        handle = _ClockSubscription(self, sub_id)
        handle._on_evict = on_evict
        self._handles[sub_id] = handle
        return handle

    def unsubscribe(self, sub_id: int) -> None:
        """THR2-11: MUST be called from the event-loop thread."""
        if self._disposed:
            return  # M-AN-7: no-op when disposed
        assert _is_event_loop_thread(), (
            "AnimationClock.unsubscribe called from non-event-loop thread; "
            "use safe_call_from_thread or app.call_from_thread"
        )
        self._subscribers.pop(sub_id, None)
        self._sub_names.pop(sub_id, None)
        self._subscriber_failures.pop(sub_id, None)
        self._handles.pop(sub_id, None)

    def tick(self) -> None:
        """15Hz interval callback — must be plain def, registered via set_interval(1/15, ...)."""
        if self._disposed:
            return  # M-AN-7: no-op when disposed
        import time as _t
        _t0 = _t.perf_counter()
        self._tick += 1
        n_subs = len(self._subscribers)
        slowest_ms = 0.0
        slowest_id = -1
        for sub_id, (divisor, callback) in list(self._subscribers.items()):
            if self._tick % divisor != 0:
                continue
            _s0 = _t.perf_counter()
            try:
                callback()
            except Exception:
                n = self._subscriber_failures.get(sub_id, 0) + 1
                self._subscriber_failures[sub_id] = n
                name = self._sub_names.get(sub_id, repr(callback))
                _log.exception("AnimationClock: subscriber #%d %s raised (count=%d)", sub_id, name, n)
                if n >= 5:
                    _log.error("AnimationClock: unsubscribing #%d %s after 5 failures", sub_id, name)
                    self._subscribers.pop(sub_id, None)
                    self._sub_names.pop(sub_id, None)
                    self._subscriber_failures.pop(sub_id, None)
                    handle = self._handles.pop(sub_id, None)
                    if handle is not None:
                        handle.evicted = True
                        if handle._on_evict is not None:
                            try:
                                handle._on_evict()
                            except Exception:
                                _log.debug("AnimationClock: _on_evict callback raised", exc_info=True)
                continue
            self._subscriber_failures.pop(sub_id, None)  # PRF2-5: dict.pop with default is safe on empty dict; no guard needed.  success: clear accumulated failures
            _s_ms = (_t.perf_counter() - _s0) * 1000
            if _s_ms > slowest_ms:
                slowest_ms = _s_ms
                slowest_id = sub_id
        _dt = (_t.perf_counter() - _t0) * 1000
        if _dt > 16 or n_subs > 50:
            if _log_lag is not None:
                if slowest_ms > 8:
                    slowest_name = self._sub_names.get(slowest_id, "?")
                    detail = f" (slowest sub#{slowest_id} {slowest_name}: {slowest_ms:.1f}ms)"
                else:
                    detail = ""
                _log_lag(f"anim_clock.tick took {_dt:.1f}ms ({n_subs} subs){detail}")


# ---------------------------------------------------------------------------
# PulseMixin
# ---------------------------------------------------------------------------

class PulseMixin:
    """  # il-glyph-exempt: pre-DSR literal
    Mixin that drives a sinusoidal pulse at 15fps using Textual's set_interval.

    Subclass must appear before Widget in the MRO:
        class MyWidget(PulseMixin, Widget): ...

    PulseMixin has no __init__ to avoid MRO conflicts. It uses duck-typing
    for Textual APIs (set_interval, refresh) — these are resolved at call
    time via self, which is always a Widget subclass in practice.

    Usage:
        def on_mount(self) -> None:
            ...

        def watch_some_reactive(self, value: bool) -> None:
            if value:
                self._pulse_start()
            else:
                self._pulse_stop()

        def render(self) -> RenderResult:
            color = lerp_color("#888888", "#ffbf00", self._pulse_t)  # il-tok-1-exempt: docstring example only — not production code
            return Text("●", style=f"bold {color}")
    """

    @classmethod
    def __init_subclass__(cls, **kw: object) -> None:
        super().__init_subclass__(**kw)
        # PCH-1: use class identity for Widget lookup, not __name__ string compare.
        # String compare fails when Widget is imported under an alias or subclassed
        # with a different name.
        try:
            from textual.widget import Widget as _Widget
        except Exception:  # il-ex-1-swallow: optional import, fallback to None is correct
            _Widget = None  # type: ignore[assignment]
        mro = cls.__mro__
        pm_pos = next((i for i, c in enumerate(mro) if c is PulseMixin), -1)
        if _Widget is not None:
            widget_pos = next((i for i, c in enumerate(mro) if c is _Widget), -1)
        else:
            # Fallback to name compare when textual is unavailable (e.g. unit tests)
            widget_pos = next((i for i, c in enumerate(mro) if c.__name__ == "Widget"), -1)
        if 0 <= widget_pos < pm_pos:
            import warnings as _warnings
            _warnings.warn(
                f"{cls.__name__}: PulseMixin must appear before Widget in class bases. "
                f"Use: class {cls.__name__}(PulseMixin, Widget, ...)",
                stacklevel=2,
            )

    _pulse_t: float = 0.0
    _pulse_tick: int = 0
    _pulse_timer: object | None = None
    _pulse_paused: bool = False

    def _pulse_start(self) -> None:
        """Start the pulse. Safe to call multiple times (idempotent)."""
        if self._pulse_timer is not None:
            return  # already running — preserve idempotency
        _app = getattr(self, "app", None)
        _motion = getattr(_app, "motion", None)
        if _motion is not None:
            from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
            if not _motion.should_animate_widget(self, _Ch.PULSE, _Ti.EXPRESSIVE):
                return  # budget, reduced-motion, or off-screen blocks pulse
            _motion.register(_Ch.PULSE)
        self._pulse_tick = 0
        clock: AnimationClock | None = getattr(
            getattr(self, "app", None), "_anim_clock", None
        )
        if clock is not None:
            self._pulse_timer = clock.subscribe(1, self._pulse_step)
        else:
            # Fallback for unit tests (no app / no clock).
            self._pulse_timer = self.set_interval(  # type: ignore[attr-defined]  # il-timer-exempt: fallback path; _pulse_stop stops in lifecycle
                1 / 15, self._pulse_step
            )

    def _pulse_stop(self) -> None:
        """Stop the pulse and reset to neutral."""
        _app = getattr(self, "app", None)
        _motion = getattr(_app, "motion", None)
        if _motion is not None:
            from hermes_cli.tui.services.motion import Channel as _Ch
            _motion.unregister(_Ch.PULSE)
        if self._pulse_timer is not None:
            self._pulse_timer.stop()
            self._pulse_timer = None
        self._pulse_t = 0.0
        # TB5-14: clear _pulse_paused so a subsequent _pulse_start is not blocked
        # by a stale paused flag from a previous frozen-motion cycle.
        self._pulse_paused = False
        self.refresh()  # type: ignore[attr-defined]

    def on_unmount(self) -> None:
        """Safety net: stop pulse on widget removal regardless of subclass cleanup."""
        self._pulse_stop()
        # Textual Widget does not define on_unmount as a method; guard with getattr.
        parent_fn = getattr(super(), "on_unmount", None)
        if callable(parent_fn):
            parent_fn()

    def on_reduced_motion_changed(self, event: object) -> None:
        """SKN5-1: stop/start pulse when reduced-motion state changes mid-session."""
        from hermes_cli.tui.messages import ReducedMotionChanged
        if not isinstance(event, ReducedMotionChanged):
            return
        if event.enabled:
            self._pulse_stop()
        else:
            self._pulse_start()

    def _pulse_step(self) -> None:
        """15Hz timer callback — must be plain def."""
        if getattr(self, "_pulse_paused", False):
            return
        if not self.is_on_screen:  # type: ignore[attr-defined]
            return
        self._pulse_tick += 1
        self._pulse_t = pulse_phase(self._pulse_tick, period=30)
        self.refresh()  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Shimmer
# ---------------------------------------------------------------------------

def shimmer_text(
    source: "str | Text",
    tick: int,
    dim: str,
    peak: str,
    period: int = 40,
    skip_ranges: "list[tuple[int, int]] | None" = None,
) -> Text:
    """  # il-glyph-exempt: pre-DSR literal
    Returns a Rich Text where each character's foreground color is driven by
    a traveling sine wave — left edge leads, right edge trails.

    The wave completes one traversal across the full text in `period` ticks:
      At 15fps / period=40 → ~2.7s traversal
      At  8fps / period=32 → ~4.0s traversal (subtler, less distracting)

    Existing bold/italic/dim span attributes are preserved. Only foreground
    color is overridden per character via Text.stylize().

    Args:
        source:       Plain str or Rich Text. Source is never mutated.
        tick:         Monotonically increasing animation tick (int).
        dim:          Hex color at wave trough (leading/trailing edge).
        peak:         Hex color at wave crest (traveling highlight).
        period:       Ticks for one full wave traversal across the text.
        skip_ranges:  List of (start, end) character index pairs where end
                      is EXCLUSIVE (matches Python slice convention). Characters
                      in these ranges keep their existing color — use this to
                      protect key badge names from the shimmer wave.

    Returns:
        New Rich Text with shimmer applied. Caller owns the result.
    """
    result = Text(source) if isinstance(source, str) else source.copy()
    n = len(result)
    if n == 0:
        return result

    protected: set[int] = set()
    if skip_ranges:
        for start, end in skip_ranges:  # end is exclusive
            protected.update(range(start, end))

    # Pre-parse dim/peak RGB once (cached via _rgb_cached)
    dr, dg, db = _rgb_cached(dim)
    pr, pg, pb = _rgb_cached(peak)

    # SKN2-1: clamp period before both the sine table call AND the modulo index
    # so they always agree (table has _clamped_period entries, index wraps by same).
    _clamped_period = min(max(int(period), 1), 2048)
    # Precomputed sine table — eliminates per-character math.sin()
    sine_tbl = _get_sine_table(_clamped_period)

    # Pre-compute hex color strings for all positions, batched into runs.
    # Avoids intermediate list + per-char f-string formatting.
    colors: list[str | None] = [None] * n
    for i in range(n):
        if i in protected:
            continue
        # integer math instead of float division: tick - int(i * period / n)
        char_tick = tick - (i * _clamped_period // n)
        # table lookup instead of math.sin — index wraps via %
        t = sine_tbl[char_tick % _clamped_period]
        r = round(dr + (pr - dr) * t)
        g = round(dg + (pg - dg) * t)
        b = round(db + (pb - db) * t)
        # direct hex build — avoids f-string format overhead
        colors[i] = f"#{r:02x}{g:02x}{b:02x}"

    # Batch consecutive same-color runs into single spans
    run_start = 0
    run_color = colors[0]
    for i in range(1, n + 1):
        c = colors[i] if i < n else None
        if c != run_color:
            if run_color is not None:
                result.stylize(Style(color=run_color), start=run_start, end=i)
            run_start = i
            run_color = c

    return result
