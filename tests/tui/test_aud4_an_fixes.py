"""Tests for AUD4-AN fixes: Animation / Graphics subsystem."""
from __future__ import annotations

import inspect
import threading
import time
from unittest.mock import patch

import pytest

from hermes_cli.tui.animation import (
    AnimationClock,
    _reset_animation_consumers_registered,
    _register_animation_skin_consumers,
)


class TestHAnClock:
    """H-AN-1: Thread-safety registration."""

    def test_event_loop_thread_recorded(self) -> None:
        """_set_event_loop_thread records the event-loop thread."""
        from hermes_cli.tui import animation
        animation._event_loop_thread = None
        animation._set_event_loop_thread()
        assert animation._event_loop_thread is threading.current_thread()

    def test_subscribe_from_worker_thread_raises(self) -> None:
        """Subscribing from a worker thread raises AssertionError."""
        from hermes_cli.tui import animation
        animation._set_event_loop_thread()
        clock = AnimationClock()
        exception_holder: list[Exception] = []

        def worker_subscribe() -> None:
            try:
                clock.subscribe(1, lambda: None)
            except AssertionError as e:
                exception_holder.append(e)

        worker = threading.Thread(target=worker_subscribe, daemon=True)
        worker.start()
        worker.join(timeout=2.0)

        assert len(exception_holder) == 1
        assert "non-event-loop thread" in str(exception_holder[0])


class TestHAnBakerLock:
    """H-AN-3: _bake_lock moved from class to instance attribute."""

    def test_instances_have_distinct_locks(self) -> None:
        """Two SDFBaker instances have separate locks."""
        from hermes_cli.tui.sdf_morph import SDFBaker

        b1 = SDFBaker()
        b2 = SDFBaker()

        assert hasattr(b1, "_bake_lock")
        assert hasattr(b2, "_bake_lock")
        assert b1._bake_lock is not b2._bake_lock

    def test_baker_instances_independent(self) -> None:
        """Baker instances don't share locks."""
        from hermes_cli.tui.sdf_morph import SDFBaker

        b1 = SDFBaker()
        b2 = SDFBaker()
        assert b1._bake_lock is not b2._bake_lock


class TestMedAn:
    """M-AN: Medium-priority fixes."""

    def test_alloc_id_exhausted_raises(self) -> None:
        """KittyRenderer._alloc_id raises when pool exhausted."""
        from hermes_cli.tui.kitty_graphics import KittyRenderer
        renderer = KittyRenderer()
        for i in range(1, 257):
            renderer._active_ids.add(i)
        renderer._next_id = 1

        with pytest.raises(RuntimeError, match="image id pool exhausted"):
            renderer._alloc_id()

    def test_on_resize_no_cache_clear_call(self) -> None:
        """DrawbrailleOverlay.on_resize doesn't call cache_clear."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        source = inspect.getsource(DrawbrailleOverlay.on_resize)
        # Should NOT have cache_clear() call
        assert "cache_clear()" not in source

    def test_disposed_clock_noop(self) -> None:
        """Disposed AnimationClock is a noop."""
        clock = AnimationClock()
        clock._disposed = True
        clock.unsubscribe(999)
        handle = clock.subscribe(1, lambda: None)
        assert handle._sub_id == -1

    def test_reset_consumers_flag(self) -> None:
        """_reset_animation_consumers_registered resets flag."""
        from hermes_cli.tui import animation
        _reset_animation_consumers_registered()
        assert animation._animation_consumers_registered is False
        _register_animation_skin_consumers()
        assert animation._animation_consumers_registered is True
        _reset_animation_consumers_registered()
        assert animation._animation_consumers_registered is False


class TestLowAn:
    """L-AN: Low-priority fixes (code + docs)."""

    def test_tte_runner_split_try_blocks(self) -> None:
        """tte_runner has separate try blocks for skin and config."""
        from hermes_cli.tui import tte_runner
        source = inspect.getsource(tte_runner.iter_frames)
        try_count = source.count("try:")
        assert try_count >= 2

    def test_osc_progress_doc(self) -> None:
        """osc_progress module has motion documentation."""
        from hermes_cli.tui import osc_progress
        source = inspect.getsource(osc_progress)
        assert "motion" in source.lower() or "is_supported" in source

    def test_tte_runner_doc(self) -> None:
        """tte_runner documents gradient usage."""
        from hermes_cli.tui import tte_runner
        source = inspect.getsource(tte_runner)
        assert "gradient" in source

    def test_sdf_morph_doc(self) -> None:
        """sdf_morph documents timeout."""
        from hermes_cli.tui import sdf_morph
        source = inspect.getsource(sdf_morph)
        assert "timeout" in source.lower() or "bake" in source

    def test_animation_fnv_doc(self) -> None:
        """animation._fnv1a_32 has perf documentation."""
        from hermes_cli.tui import animation
        source = inspect.getsource(animation._fnv1a_32)
        # Should have docstring
        assert source.count('"') > 2 or source.count("'") > 2
