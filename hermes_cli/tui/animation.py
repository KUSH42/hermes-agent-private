"""
Shared animation utilities for the Hermes TUI.

Pure functions have no side effects and no Textual imports.
PulseMixin and AnimationClock use duck-typed Textual APIs (set_interval, refresh).
"""
from __future__ import annotations

import functools
import gc
import logging
import math
import threading
import time
import weakref
from collections import OrderedDict
from dataclasses import dataclass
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

    @property
    def suspended(self) -> bool:
        meta = self._clock._metadata.get(self._sub_id)
        return bool(meta is not None and meta.suspended)

    @property
    def eligible(self) -> bool:
        meta = self._clock._metadata.get(self._sub_id)
        return bool(meta is not None and meta.eligible)


@dataclass(frozen=True)
class FramePolicy:
    """Single owner of application frame limits; compositor work is separate."""

    hz: int = 30
    projection_seconds: float = 0.004
    projection_events: int = 64
    decoration_seconds: float = 0.004
    status_seconds: float = 0.001
    status_launches: int = 64
    dirty_seconds: float = 0.001
    dirty_launches: int = 64


FRAME_POLICY = FramePolicy()


@dataclass
class _FrameSubscriber:
    owner: Any
    kind: str
    interval: float | None
    next_due: float
    visible: Callable[[], bool] | None
    eligible: bool = True
    pending: bool = False
    suspended: bool = False


class _GcWatch:
    """Collections overlapping running clock callbacks; one per process (Frame B amendment GC)."""
    clock = None    # time source of the outermost open callback, else None
    depth = 0       # open _invoke calls
    running = None  # start of the collection in progress; -inf if it began while closed
    spans = []      # (start, stop) of collections that ended while the watch was open


def _on_gc(phase, info):
    # CPython reports a raising gc callback to sys.unraisablehook; it never reaches frame().
    clock = _GcWatch.clock
    if phase == "start":
        _GcWatch.running = clock() if clock is not None else float("-inf")
    elif _GcWatch.running is not None:
        if clock is not None:
            _GcWatch.spans.append((_GcWatch.running, clock()))
        _GcWatch.running = None


def _gc_overlap(started, ended):
    spans = list(_GcWatch.spans)
    if _GcWatch.running is not None:
        spans.append((_GcWatch.running, ended))
    return sum(max(0.0, min(stop, ended) - max(start, started)) for start, stop in spans)


def _register_gc_watch():
    # Drop an earlier module copy's watch (importlib.reload) so one watch runs.
    gc.callbacks[:] = [cb for cb in gc.callbacks
                       if getattr(cb, "__module__", None) != __name__
                       or getattr(cb, "__name__", None) != "_on_gc"]
    gc.callbacks.append(_on_gc)


_register_gc_watch()


class AnimationClock:
    """Bounded frame owner with compatible 15 Hz divisor subscriptions.

    ``frame`` runs at policy.hz. ``tick`` retains the legacy 15 Hz test API.
    Projection callbacks apply one record and return whether work remains ready.
    Status callbacks sample current time and never replay missed deadlines.
    """

    def __init__(self, *, policy=FRAME_POLICY, clock=time.monotonic,
                 on_work_changed=None, app=None) -> None:
        self.policy, self.now = policy, clock
        self.app = app
        self._on_work_changed = on_work_changed
        self._tick = 0
        self._frame = 0
        self._started = clock()
        self._last_frame = None
        self._subscribers = {}
        self._metadata = {}
        self._sub_names = {}
        self._subscriber_failures = {}
        self._handles = {}
        self._next_id = 0
        self._disposed = False
        self._projection = OrderedDict()
        self._dirty = OrderedDict()
        self._visible = set()
        self._rotation = {'status': 0, 'decoration': 0}
        self.in_callback = False

    @property
    def elapsed(self):
        return self.now() - self._started

    def _changed(self):
        if self._on_work_changed is not None and not self._disposed:
            self._on_work_changed()

    def subscribe(self, divisor, callback, *, on_evict=None, owner=None,
                  kind='decoration', interval=None, visible=None):
        if self._disposed:
            return _ClockSubscription(self, -1)
        assert _is_event_loop_thread(), 'AnimationClock.subscribe requires the event-loop thread'
        if kind not in ('decoration', 'status', 'projection'):
            raise ValueError('Unknown frame subscription kind')
        original = divisor
        divisor = max(1, int(divisor))
        if original != divisor:
            _log.warning('AnimationClock: divisor %r clamped to %d', original, divisor)
        if owner is None:
            candidate = getattr(callback, '__self__', None)
            if candidate is not None and hasattr(candidate, 'is_mounted'):
                owner = candidate
        sub_id = self._next_id
        self._next_id += 1
        self._subscribers[sub_id] = (divisor, callback)
        self._sub_names[sub_id] = getattr(callback, '__qualname__', type(callback).__name__)
        self._metadata[sub_id] = _FrameSubscriber(
            weakref.ref(owner) if owner is not None else None, kind, interval,
            self.now() + (interval or 0), visible)
        handle = _ClockSubscription(self, sub_id)
        handle._on_evict = on_evict
        self._handles[sub_id] = handle
        self.visibility_changed()
        return handle

    def unsubscribe(self, sub_id):
        if self._disposed:
            return
        assert _is_event_loop_thread(), 'AnimationClock.unsubscribe requires the event-loop thread'
        self._subscribers.pop(sub_id, None)
        meta = self._metadata.pop(sub_id, None)
        self._projection.pop(('subscription', sub_id), None)
        if meta is not None and meta.owner is not None:
            owner = meta.owner()
            if owner is not None and not any(m.owner is not None and m.owner() is owner for m in self._metadata.values()):
                self._dirty.pop(id(owner), None)
                self._visible.discard(id(owner))
        self._sub_names.pop(sub_id, None)
        self._subscriber_failures.pop(sub_id, None)
        self._handles.pop(sub_id, None)
        self._changed()

    def owner_visible(self, owner):
        if not owner.is_mounted or not owner.display or not owner.visible:
            return False
        if self.app is None:
            return bool(owner.is_on_screen)
        if owner.screen is not self.app.screen:
            return False
        # Textual's compositor owns clipped regions, including scroll clipping.
        geometry = owner.screen._compositor.visible_widgets.get(owner)
        if geometry is None:
            return False
        region = geometry[0].intersection(geometry[1])
        if not region:
            return False
        for modal in getattr(self.app, '_modal_stack', ()):
            if modal is not owner and modal not in owner.ancestors and modal.is_mounted and modal.display and modal.region.contains_region(region):
                return False
        return True

    def visibility_changed(self):
        """Called by layout, modal, motion, and settlement notifications."""
        self._visible.clear()
        reduced = bool(getattr(self.app, '_reduced_motion', False))
        for sub_id, meta in tuple(self._metadata.items()):
            owner = meta.owner() if meta.owner is not None else None
            if meta.owner is not None and (owner is None or not owner.is_mounted):
                # A subscription can precede mount; unmount has explicit release.
                meta.eligible = False
                continue
            meta.eligible = ((meta.kind != 'decoration' or not reduced) and not meta.suspended
                and (meta.visible() if meta.visible else owner is None or self.owner_visible(owner))
                and (meta.kind != 'decoration' or not bool(getattr(owner, '_settled', False))))
        for key, (reference, _) in tuple(self._dirty.items()):
            owner = reference()
            if owner is None or not owner.is_mounted:
                self._dirty.pop(key, None)
            elif self.owner_visible(owner):
                self._visible.add(key)
        self._changed()

    @property
    def has_work(self):
        return (not self._disposed and (bool(self._projection) or bool(self._visible)
            or any(m.kind == 'status' or m.eligible for m in self._metadata.values())))

    def wake_projection(self, key, callback):
        """Coalesce a consumer wake without applying content outside a frame."""
        if self._disposed:
            return
        self._projection[key] = callback
        self._changed()

    def cancel_projection(self, key):
        self._projection.pop(key, None)
        self._changed()

    async def apply_projection(self, callback, *, valid=lambda: True):
        """Apply one prepared display record on the frame, then resume its reader."""
        import asyncio
        if self._disposed:
            return None
        future = asyncio.get_running_loop().create_future()
        def apply():
            if not future.done():
                try:
                    future.set_result(callback() if valid() else None)
                except Exception as error:
                    _log.exception("Frame projection callback failed")
                    future.set_exception(error)
            return False
        self.wake_projection(future, apply)
        try:
            return await future
        finally:
            self.cancel_projection(future)

    def mark_dirty(self, widget, layout=False):
        key = id(widget)
        old = self._dirty.get(key)
        self._dirty[key] = (weakref.ref(widget), bool(layout or (old and old[1])))
        if self.owner_visible(widget):
            self._visible.add(key)
        self._changed()

    def release_owner(self, owner):
        for sub_id, meta in tuple(self._metadata.items()):
            if meta.owner is not None and meta.owner() is owner:
                self.unsubscribe(sub_id)
        self._dirty.pop(id(owner), None)
        self._visible.discard(id(owner))
        self._changed()

    def invalidate_session(self):
        for key in self._projection:
            if hasattr(key, 'done') and not key.done():
                key.set_result(None)
        self._projection.clear()
        self._dirty.clear()
        self._visible.clear()
        self._changed()

    def dispose(self):
        self.invalidate_session()
        for sub_id in tuple(self._subscribers):
            self.unsubscribe(sub_id)
        self._disposed = True

    def _invoke(self, sub_id, callback):
        started = self.now()
        self.in_callback = True
        if _GcWatch.clock is None:
            _GcWatch.clock = self.now
        _GcWatch.depth += 1
        try:
            callback()
        except Exception:
            count = self._subscriber_failures.get(sub_id, 0) + 1
            self._subscriber_failures[sub_id] = count
            _log.exception('AnimationClock: subscriber #%d raised (count=%d)', sub_id, count)
            if count >= 5:
                handle = self._handles.get(sub_id)
                self.unsubscribe(sub_id)
                if handle is not None:
                    handle.evicted = True
                    if handle._on_evict is not None:
                        try:
                            handle._on_evict()
                        except Exception:
                            _log.debug('AnimationClock: eviction callback failed', exc_info=True)
        else:
            self._subscriber_failures.pop(sub_id, None)
        finally:
            self.in_callback = False
            ended = self.now()
            # Garbage collection on any thread stalls this callback; it is not the callback's overrun.
            collected = _gc_overlap(started, ended) if _GcWatch.clock is self.now else 0.0
            _GcWatch.depth -= 1
            if _GcWatch.depth == 0:
                _GcWatch.clock = None
                _GcWatch.spans.clear()
                if _GcWatch.running is not None:
                    _GcWatch.running = float("-inf")
        return ended - started - collected

    def tick(self):
        """Compatibility entry point for callers that supply 15 Hz ticks."""
        self.frame(legacy=True)

    def frame(self, *, legacy=False):
        if self._disposed:
            return
        from .perf import record_frame_metric
        now = self.now()
        if self._last_frame is not None:
            delay = max(0, now - self._last_frame - 1 / self.policy.hz)
            record_frame_metric('event_loop_delay_ms', delay * 1000)
            record_frame_metric('skipped_frames', int(delay * self.policy.hz))
        self._last_frame = now
        self._frame += 1
        if legacy or self._frame % 2 == 0:
            self._tick += 1
            legacy_due = True
        else:
            legacy_due = False
        for sub_id, meta in tuple(self._metadata.items()):
            if meta.kind == 'projection' and meta.eligible and self.now() >= meta.next_due:
                def apply(sub_id=sub_id, meta=meta):
                    if sub_id not in self._subscribers:
                        return False
                    meta.next_due = self.now() + (meta.interval or 0)
                    self._invoke(sub_id, self._subscribers[sub_id][1])
                    return False
                self._projection.setdefault(('subscription', sub_id), apply)
        started, launches = self.now(), 0
        while self._projection and launches < self.policy.projection_events and self.now() - started < self.policy.projection_seconds:
            key, callback = self._projection.popitem(last=False)
            before = self.now()
            self.in_callback = True
            try:
                ready = callback()
            except Exception:
                _log.exception('Frame projection callback failed')
                ready = False
            finally:
                self.in_callback = False
            if ready and key not in self._projection:
                self._projection[key] = callback
            duration = self.now() - before
            record_frame_metric('projection_overruns', int(duration > self.policy.projection_seconds))
            launches += 1
        if launches:
            self.visibility_changed()
        record_frame_metric('projection_ms', (self.now() - started) * 1000)
        record_frame_metric('projection_events', launches)
        for kind, budget, limit in (
                ('status', self.policy.status_seconds, self.policy.status_launches),
                ('decoration', self.policy.decoration_seconds, None)):
            started, launches = self.now(), 0
            ids = [key for key, m in self._metadata.items() if m.kind == kind]
            for sub_id in ids:
                meta = self._metadata[sub_id]
                divisor = self._subscribers[sub_id][0]
                due = self.now() >= meta.next_due if meta.interval is not None else (legacy_due and self._tick % divisor == 0)
                meta.pending = meta.pending or due
            offset = self._rotation[kind] % max(1, len(ids))
            ids = ids[offset:] + ids[:offset]
            for index, sub_id in enumerate(ids):
                if self.now() - started >= budget or (limit is not None and launches >= limit):
                    break
                meta = self._metadata.get(sub_id)
                if meta is None or (kind == 'decoration' and not meta.eligible):
                    continue
                divisor, callback = self._subscribers[sub_id]
                due = self.now() >= meta.next_due if meta.interval is not None else (legacy_due and self._tick % divisor == 0)
                meta.pending = meta.pending or due
                if not meta.pending:
                    continue
                meta.pending = False
                if kind == 'decoration' and self.app is not None and bool(getattr(self.app, '_reduced_motion', False)):
                    continue
                if meta.interval is not None:
                    meta.next_due = self.now() + meta.interval
                elapsed = self._invoke(sub_id, callback)
                launches += 1
                self._rotation[kind] = offset + index + 1
                if kind == 'decoration' and elapsed > budget:
                    meta.suspended = True
                    meta.eligible = False
                    _log.warning('Frame decoration suspended after %.3f ms overrun', elapsed * 1000)
                    record_frame_metric('decoration_overruns', 1)
            record_frame_metric(kind + '_ms', (self.now() - started) * 1000)
        started, launches, layouts = self.now(), 0, 0
        # Pop and append deferred entries to preserve fair service and layout flags.
        for key in tuple(self._dirty):
            if launches >= self.policy.dirty_launches or self.now() - started >= self.policy.dirty_seconds:
                break
            if key not in self._visible:
                continue
            reference, layout = self._dirty.pop(key)
            self._visible.discard(key)
            owner = reference()
            if owner is not None and owner.is_mounted:
                before = self.now()
                owner.refresh(layout=layout)
                record_frame_metric('refresh_overruns', int(self.now() - before > self.policy.dirty_seconds))
                launches += 1
                layouts += int(layout)
        record_frame_metric('refresh_preparation_ms', (self.now() - started) * 1000)
        record_frame_metric('refresh_count', launches)
        record_frame_metric('layout_count', layouts)
        self._changed()


class FrameRefreshMixin:
    """Coalesce scheduler callback refreshes; direct feedback remains immediate."""

    def refresh(self, *regions, repaint=True, layout=False, recompose=False):
        try:
            clock = getattr(self.app, '_anim_clock', None)
        except Exception:
            # Widget construction precedes an attached App context.
            _log.debug("Frame refresh skipped clock lookup before attachment", exc_info=True)
            clock = None
        if isinstance(clock, AnimationClock) and clock.in_callback and not regions and not recompose:
            clock.mark_dirty(self, layout=layout and not getattr(self, '_frame_fixed_geometry', False))
            return self
        return super().refresh(*regions, repaint=repaint, layout=layout, recompose=recompose)

    def on_unmount(self):
        clock = widget_clock(self)
        if clock is not None:
            clock.release_owner(self)
        parent = getattr(super(), 'on_unmount', None)
        if parent is not None:
            parent()


def immediate_refresh(widget):
    """Feedback owns immediate paint, including feedback raised inside frames."""
    if isinstance(widget, FrameRefreshMixin):
        return super(FrameRefreshMixin, widget).refresh()
    return widget.refresh()


def widget_clock(widget):
    """Return the shared clock when a widget has an attached app context."""
    try:
        clock = getattr(getattr(widget, 'app', None), '_anim_clock', None)
    except (RuntimeError, AttributeError):
        # Detached widgets and construction-only test hosts have no app context.
        _log.debug('Frame owner unavailable on detached widget', exc_info=True)
        return None
    return clock if isinstance(clock, AnimationClock) else None


def frame_refresh(widget, *, layout=False):
    """Queue scheduler invalidation; feedback paths retain direct refresh."""
    clock = widget_clock(widget)
    if clock is not None:
        clock.mark_dirty(widget, layout=layout)
    else:
        if layout:
            widget.refresh(layout=True)
        else:
            widget.refresh()


def frame_interval(widget, interval, callback, *, kind='decoration', visible=None):
    """Use the app frame owner; standalone test hosts retain their timer API."""
    clock = widget_clock(widget)
    if clock is None:
        return widget.set_interval(interval, callback)  # il-timer-exempt: standalone test host fallback; caller retains lifecycle handle
    return clock.subscribe(1, callback, owner=widget, interval=interval,
                           kind=kind, visible=visible)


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
            self._pulse_timer = clock.subscribe(1, self._pulse_step, owner=self)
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
        clock = getattr(getattr(self, 'app', None), '_anim_clock', None)
        self._pulse_tick = int(clock.elapsed * 15) if clock is not None else self._pulse_tick + 1
        self._pulse_t = pulse_phase(self._pulse_tick, period=30)
        frame_refresh(self)  # type: ignore[attr-defined]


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
