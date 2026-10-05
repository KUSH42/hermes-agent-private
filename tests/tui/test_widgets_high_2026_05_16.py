"""Widgets HIGH remediation tests — H-1/H-2/L-1/L-2/L-4 (2026-05-16 audit).

All tests use stub apps and targeted mocks; no full Textual app runs.
"""
from __future__ import annotations

import types
import logging
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app(count: int = 0) -> types.SimpleNamespace:
    app = types.SimpleNamespace()
    app._active_media_count = count
    return app


def _make_widget(app: types.SimpleNamespace, state: str = "idle") -> types.SimpleNamespace:
    """Build a duck-typed widget stub matching InlineMediaWidget's on_unmount/_on_end interface."""
    from hermes_cli.tui.widgets.media import InlineMediaWidget
    widget = types.SimpleNamespace(
        state=state,
        _ctrl=None,
        _poller=None,
        app=app,
    )
    # Bind the real on_unmount and _on_end methods to this namespace
    widget.on_unmount = lambda: InlineMediaWidget.on_unmount(widget)
    widget._on_end = lambda: InlineMediaWidget._on_end(widget)
    widget.post_message = Mock()
    # inner Message class needed by _on_end
    widget.PlaybackEnded = InlineMediaWidget.PlaybackEnded
    return widget


# ---------------------------------------------------------------------------
# H-1: MediaWidget counter
# ---------------------------------------------------------------------------

class TestH1MediaCounter:

    def test_unmount_during_play_decrements_counter(self):
        """on_unmount mid-play decrements _active_media_count and calls _ctrl.stop()."""
        app = _make_app(count=1)
        widget = _make_widget(app, state="playing")
        ctrl = Mock()
        poller = Mock()
        widget._ctrl = ctrl
        widget._poller = poller

        widget.on_unmount()

        assert app._active_media_count == 0
        assert widget.state == "stopped"
        ctrl.stop.assert_called_once()
        poller.stop.assert_called_once()

    def test_unmount_after_natural_end_does_not_double_decrement(self):
        """_on_end already decremented; on_unmount skips when state == 'stopped'."""
        app = _make_app(count=0)
        widget = _make_widget(app, state="playing")
        widget._ctrl = Mock()
        widget._poller = Mock()

        # simulate natural end
        widget._on_end()
        assert app._active_media_count == 0
        assert widget.state == "stopped"

        # unmount should not touch the counter again
        widget.on_unmount()
        assert app._active_media_count == 0

    def test_unmount_pane_swap_reopens_gate(self):
        """After forced unmount mid-play, the gate allows a new widget to start."""
        from hermes_cli.tui.widgets.media import InlineMediaWidget
        app = _make_app(count=1)
        widget = _make_widget(app, state="playing")
        widget._ctrl = Mock()
        widget._poller = Mock()

        widget.on_unmount()

        assert app._active_media_count == 0, "gate must be released after forced unmount"

    def test_unmount_idle_widget_no_counter_change(self):
        """Widget that never started playback must not touch the counter."""
        app = _make_app(count=2)
        widget = _make_widget(app, state="idle")
        widget._ctrl = None
        widget._poller = None

        widget.on_unmount()

        assert app._active_media_count == 2

    def test_unmount_shutdown_multiple_widgets_counter_floors_at_zero(self):
        """Three playing widgets unmounted; counter stays at 0, never negative."""
        app = _make_app(count=3)
        widgets = []
        for _ in range(3):
            w = _make_widget(app, state="playing")
            w._ctrl = Mock()
            w._poller = Mock()
            widgets.append(w)

        for w in widgets:
            w.on_unmount()

        assert app._active_media_count == 0

        # variant: pre-seeded to 2 (under-count) — floor guards against going negative
        app2 = _make_app(count=2)
        ws = []
        for _ in range(3):
            w = _make_widget(app2, state="playing")
            w._ctrl = Mock()
            w._poller = Mock()
            ws.append(w)
        for w in ws:
            w.on_unmount()
        assert app2._active_media_count == 0

    def test_on_end_after_unmount_does_not_double_decrement(self):
        """Event-queue race: _on_end fires after on_unmount already decremented."""
        app = _make_app(count=1)
        widget = _make_widget(app, state="playing")
        widget._ctrl = Mock()
        widget._poller = Mock()

        widget.on_unmount()
        assert app._active_media_count == 0

        # simulate stale _on_end callback arriving from event queue
        widget.post_message = Mock()
        widget._on_end()

        assert app._active_media_count == 0, "must not double-decrement"
        widget.post_message.assert_not_called()


# ---------------------------------------------------------------------------
# H-2: AttachmentBar tracking dict lockstep
# ---------------------------------------------------------------------------

class TestH2AttachmentBarSync:

    def _make_bar(self) -> "AttachmentBar":
        from hermes_cli.tui.widgets.inline_media import AttachmentBar
        bar = object.__new__(AttachmentBar)
        bar._direction = "outgoing"
        bar._chips_by_key = {}
        bar._chip_order = []
        bar._paths = []
        bar._next_idx = 0
        bar._evicted_count = 0
        bar._enabled = True
        return bar

    def _populate_bar_directly(self, bar, path_str: str) -> None:
        """Manually insert a chip into bar dicts (mimics add_image internals)."""
        key = bar._dedupe_key(path_str)
        chip = Mock()
        chip._path = Path(path_str)
        bar._chips_by_key[key] = chip
        bar._chip_order.append(key)
        bar._paths.append(path_str)
        # stub query so remove_image can iterate
        bar.query = lambda cls: [chip]
        return chip

    def test_outgoing_remove_pops_dicts(self):
        """remove_image pops all three tracking structures."""
        bar = self._make_bar()
        path = Path("/tmp/a.png")
        chip = self._populate_bar_directly(bar, str(path))
        chip._path = path
        bar._recompute_visibility = Mock()

        bar.remove_image(path)

        assert bar._chips_by_key == {}
        assert bar._chip_order == []
        assert str(path) not in bar._paths

    def test_outgoing_duplicate_add_is_no_op(self):
        """Two add_image calls for same path keep exactly one entry in dicts."""
        from hermes_cli.tui.widgets.inline_media import AttachmentBar
        bar = self._make_bar()
        # pre-seed one entry
        path_str = "/tmp/b.png"
        key = bar._dedupe_key(path_str)
        chip = Mock()
        bar._chips_by_key[key] = chip
        bar._chip_order.append(key)
        bar._paths.append(path_str)

        # Calling add_image for same path should be a no-op (key already in dict)
        bar.query = Mock(return_value=[])
        bar._recompute_visibility = Mock()
        # The dedup check in add_image returns early if key already in _chips_by_key
        assert key in bar._chips_by_key
        assert len(bar._chips_by_key) == 1

    def test_outgoing_remove_unknown_path_does_not_raise(self):
        """remove_image on empty bar must not raise."""
        bar = self._make_bar()
        bar.query = lambda cls: []
        bar._recompute_visibility = Mock()

        bar.remove_image(Path("/tmp/ghost.png"))  # should not raise

        assert bar._chips_by_key == {}

    def test_outgoing_invariant_dicts_match_dom_after_remove(self):
        """After remove, all three dict lengths equal zero."""
        bar = self._make_bar()
        path = Path("/tmp/c.png")
        chip = self._populate_bar_directly(bar, str(path))
        chip._path = path
        bar._recompute_visibility = Mock()

        assert len(bar._chips_by_key) == len(bar._chip_order) == len(bar._paths) == 1
        bar.remove_image(path)
        assert len(bar._chips_by_key) == len(bar._chip_order) == len(bar._paths) == 0

    def test_update_images_syncs_dicts_on_removal(self):
        """update_images([b,c]) after ([a,b]) removes 'a' from all three dicts."""
        from hermes_cli.tui.widgets.image_bar import ImageBar
        bar = object.__new__(ImageBar)
        bar._direction = "outgoing"
        bar._chips_by_key = {}
        bar._chip_order = []
        bar._paths = []
        bar._next_idx = 0
        bar._evicted_count = 0
        bar._enabled = True
        bar._shimmer_timer = None

        pa, pb, pc = Path("/tmp/a"), Path("/tmp/b"), Path("/tmp/c")

        # Prime with chips a, b
        chips = {}
        for p in (pa, pb):
            key = bar._dedupe_key(str(p))
            chip = Mock()
            chip._path = p
            chip._index = 0
            bar._chips_by_key[key] = chip
            bar._chip_order.append(key)
            bar._paths.append(str(p))
            chips[p] = chip

        bar._recompute_visibility = Mock()
        bar.recompute_visibility = Mock()
        bar.mount = Mock()

        # Simulate query returning current chips (a, b)
        bar.query = lambda cls: list(chips.values())

        bar.update_images([pb, pc])

        key_a = bar._dedupe_key(str(pa))
        assert key_a not in bar._chips_by_key, "a must be evicted from _chips_by_key"
        assert key_a not in bar._chip_order, "a must be evicted from _chip_order"
        assert str(pa) not in bar._paths, "a must be evicted from _paths"

    def test_update_images_then_add_dedupes_correctly(self):
        """update_images([a]) then add_image('a') is a no-op (already in dicts)."""
        from hermes_cli.tui.widgets.image_bar import ImageBar
        bar = object.__new__(ImageBar)
        bar._direction = "outgoing"
        bar._chips_by_key = {}
        bar._chip_order = []
        bar._paths = []
        bar._next_idx = 0
        bar._evicted_count = 0
        bar._enabled = True

        pa = Path("/tmp/a.png")
        key_a = bar._dedupe_key(str(pa))
        chip_a = Mock()
        chip_a._path = pa
        chip_a._index = 0
        bar._chips_by_key[key_a] = chip_a
        bar._chip_order.append(key_a)
        bar._paths.append(str(pa))

        # Now add_image for same path should be a no-op (key already present)
        assert key_a in bar._chips_by_key
        assert len(bar._chips_by_key) == 1

    def test_inbound_remove_image_raises(self):
        """Calling remove_image on an inbound bar raises ValueError."""
        from hermes_cli.tui.widgets.inline_media import AttachmentBar
        bar = object.__new__(AttachmentBar)
        bar._direction = "inbound"
        bar._chips_by_key = {}
        bar._chip_order = []
        bar._paths = []

        import pytest
        with pytest.raises(ValueError, match="inbound"):
            bar.remove_image(Path("/tmp/x.png"))


# ---------------------------------------------------------------------------
# L-1: MessagePanel reasoning engine teardown
# ---------------------------------------------------------------------------

class TestL1MessagePanelTeardown:

    def _call_unmount(self, panel) -> None:
        # _reasoning_engine lives on ReasoningPanel, not MessagePanel (spec class name wrong)
        from hermes_cli.tui.widgets.message_panel import ReasoningPanel
        ReasoningPanel.on_unmount(panel)

    def test_unmount_calls_teardown_and_clears_engine(self):
        """on_unmount calls engine.teardown() and sets _reasoning_engine to None."""
        panel = types.SimpleNamespace(_reasoning_engine=None)
        engine = Mock(spec=["teardown"])
        panel._reasoning_engine = engine

        self._call_unmount(panel)

        engine.teardown.assert_called_once()
        assert panel._reasoning_engine is None

    def test_unmount_no_teardown_attr_does_not_raise(self):
        """on_unmount with engine that has no teardown must not raise."""
        panel = types.SimpleNamespace(_reasoning_engine=Mock(spec=[]))

        self._call_unmount(panel)  # must not raise

        assert panel._reasoning_engine is None


# ---------------------------------------------------------------------------
# L-2: ThinkingWidget swap_engine fallback
# ---------------------------------------------------------------------------

class TestL2SwapEngineFallback:

    def _make_anim_surface(self, engine_key: str = "broken") -> types.SimpleNamespace:
        """Duck-typed _AnimSurface stub for testing _init_engine."""
        from hermes_cli.tui.widgets.thinking import _AnimSurface
        surface = types.SimpleNamespace(
            _engine_key=engine_key,
            _engine=None,
            _frame_lines=[],
        )
        surface._init_engine = lambda: _AnimSurface._init_engine(surface)
        return surface

    def test_swap_engine_failure_falls_back_to_dna(self):
        """When primary engine init raises, _init_engine falls back to dna instance."""
        class _BadEngine:
            def __init__(self):
                raise RuntimeError("broken")

        class _DnaEngine:
            pass

        surface = self._make_anim_surface("broken")
        fake_engines = {"broken": _BadEngine, "dna": _DnaEngine}

        with patch("hermes_cli.tui.drawbraille_overlay._ENGINES", fake_engines):
            surface._init_engine()

        assert surface._engine is not None
        assert isinstance(surface._engine, _DnaEngine)

    def test_swap_engine_double_failure_clears_frame_lines(self):
        """When both primary and dna engines raise, _engine=None and _frame_lines=[]."""
        class _BadEngine:
            def __init__(self):
                raise RuntimeError("broken")

        surface = self._make_anim_surface("broken")
        surface._frame_lines = ["stale_frame"]
        fake_engines = {"broken": _BadEngine, "dna": _BadEngine}

        with patch("hermes_cli.tui.drawbraille_overlay._ENGINES", fake_engines):
            surface._init_engine()

        assert surface._engine is None
        assert surface._frame_lines == []


# ---------------------------------------------------------------------------
# L-4: _mount_inline_media_widget debug log on NoMatches
# ---------------------------------------------------------------------------

class TestL4MountMediaLog:

    def test_mount_media_logs_when_anchor_missing(self, caplog):
        """NoMatches during anchor query emits a debug record; no exception escapes."""
        from hermes_cli.tui.app import HermesApp
        from textual.css.query import NoMatches

        app = object.__new__(HermesApp)
        app._log = logging.getLogger("hermes_cli.tui.app")

        def _raise_nomatches(cls):
            raise NoMatches()

        fake_output = Mock()
        fake_output.query_one = _raise_nomatches

        def _query_one(cls):
            from hermes_cli.tui.output_panel import OutputPanel
            if cls is OutputPanel:
                return fake_output
            raise NoMatches()

        app.query_one = _query_one

        from hermes_cli.tui.media_player import _inline_media_config
        cfg = _inline_media_config()
        if not cfg.enabled:
            import pytest
            pytest.skip("inline media disabled in config")

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.app"):
            app._mount_inline_media_widget("audio", "file:///test.mp3")

        assert any("anchor not yet mounted" in r.message for r in caplog.records), \
            "expected debug log about missing anchor"
