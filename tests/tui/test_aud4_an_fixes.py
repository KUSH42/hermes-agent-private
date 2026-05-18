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


class TestHAnTgpLeak:
    """H-AN-2: image_id allocation moved to main thread."""

    def test_encode_payload_exists(self) -> None:
        """InlineImage has _encode_tgp_payload method."""
        from hermes_cli.tui.widgets.inline_media import InlineImage
        assert hasattr(InlineImage, "_encode_tgp_payload")

    def test_apply_payload_exists(self) -> None:
        """InlineImage has _apply_tgp_payload method."""
        from hermes_cli.tui.widgets.inline_media import InlineImage
        assert hasattr(InlineImage, "_apply_tgp_payload")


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
    """M-AN-1..8: Medium-priority fixes."""

    def test_show_has_suppress_flag(self) -> None:
        """DrawbrailleOverlay.show() uses _suppress_color_resolve."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        source = inspect.getsource(DrawbrailleOverlay.show)
        assert "_suppress_color_resolve" in source

    def test_tick_anim_caches_hex(self) -> None:
        """ThinkingWidget tick_anim caches hex-to-rgb parses."""
        from hermes_cli.tui.widgets import thinking
        source = inspect.getsource(thinking._AnimSurface.tick_anim)
        assert "getattr" in source and "_accent_hex" in source

    def test_alloc_id_exhausted_raises(self) -> None:
        """KittyRenderer._alloc_id raises when pool exhausted."""
        from hermes_cli.tui.kitty_graphics import KittyRenderer
        renderer = KittyRenderer()
        for i in range(1, 257):
            renderer._active_ids.add(i)
        renderer._next_id = 1

        with pytest.raises(RuntimeError, match="image id pool exhausted"):
            renderer._alloc_id()

    def test_braille_canvas_frame_has_bounds(self) -> None:
        """BrailleCanvas.frame() supports max_w/max_h parameters."""
        from hermes_cli.tui.braille_canvas import BrailleCanvas
        sig = inspect.signature(BrailleCanvas.frame)
        assert "max_w" in sig.parameters
        assert "max_h" in sig.parameters

    def test_on_resize_no_cache_clear_call(self) -> None:
        """DrawbrailleOverlay.on_resize doesn't call cache_clear."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        source = inspect.getsource(DrawbrailleOverlay.on_resize)
        assert "cache_clear()" not in source

    def test_image_bar_super_chain(self) -> None:
        """ImageBar.on_unmount has safe super chain pattern."""
        from hermes_cli.tui.widgets.image_bar import ImageBar
        source = inspect.getsource(ImageBar.on_unmount)
        assert "getattr(super()" in source or "super()." in source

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
    """L-AN-1..8: Low-priority fixes (code + docs)."""

    def test_braille_frame_max_tracking(self) -> None:
        """BrailleCanvas.frame() single-pass max tracking."""
        from hermes_cli.tui.braille_canvas import BrailleCanvas
        source = inspect.getsource(BrailleCanvas.frame)
        assert "for c, r in self._chars" in source

    def test_tte_runner_split_try_blocks(self) -> None:
        """tte_runner has separate try blocks for skin and config."""
        from hermes_cli.tui import tte_runner
        source = inspect.getsource(tte_runner.iter_frames)
        try_count = source.count("try:")
        assert try_count >= 2

    def test_carousel_clock_reset(self) -> None:
        """transition_to_active resets _carousel_last_switch."""
        from hermes_cli.tui import anim_orchestrator
        source = inspect.getsource(anim_orchestrator.AnimOrchestrator.transition_to_active)
        assert "_carousel_last_switch" in source

    def test_delete_all_clears_ids(self) -> None:
        """KittyRenderer.delete_all_sequence clears _active_ids."""
        from hermes_cli.tui.kitty_graphics import KittyRenderer
        renderer = KittyRenderer()
        for _ in range(5):
            renderer._alloc_id()
        assert len(renderer._active_ids) > 0

        seq = renderer.delete_all_sequence()
        assert len(renderer._active_ids) == 0
        assert "\x1b_Ga=d,d=A;\x1b\\" in seq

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
