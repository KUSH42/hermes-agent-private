"""Tests for Spec 22 — skin/animation correctness III (SKN3-1..13)."""
from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_theme_service_stub():
    """Build a minimal ThemeService stub for direct _do_refresh call."""
    from hermes_cli.tui.services.theme import ThemeService
    from textual.css.query import NoMatches

    tm_stub = MagicMock()
    tm_stub.apply = MagicMock()
    app_stub = MagicMock()
    app_stub._theme_manager = tm_stub
    app_stub.call_after_refresh = lambda f: f()
    app_stub.get_css_variables = MagicMock(return_value={})
    app_stub.query = MagicMock(return_value=[])
    app_stub.query_one = MagicMock(side_effect=NoMatches("no widget"))

    svc = ThemeService.__new__(ThemeService)
    svc.app = app_stub
    svc._flash_timer = None
    svc._error_clear_timer = None
    return svc


def _mock_app(css_vars: dict | None = None) -> MagicMock:
    app = MagicMock()
    app.get_css_variables = MagicMock(return_value=css_vars or {})
    return app


def _json_skin(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "skin.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# SKN3-1: skin-consumer registry
# ---------------------------------------------------------------------------


class TestSkinConsumerRegistry:
    def setup_method(self):
        # Clear registry before each test
        from hermes_cli.tui.services import theme as _theme_mod
        _theme_mod._skin_consumers.clear()

    def test_register_skin_consumer_invoked_on_apply_skin(self):
        """register_skin_consumer cb is called during _do_refresh_runtime_skin_consumers."""
        from hermes_cli.tui.services.theme import register_skin_consumer
        from hermes_cli.tui.services.theme import refresh_skin_consumers
        cb = MagicMock()
        register_skin_consumer(cb)
        refresh_skin_consumers()
        assert cb.call_count == 1

    def test_register_skin_consumer_dedup_on_identity(self):
        """Registering the same callable twice results in only one entry."""
        from hermes_cli.tui.services.theme import register_skin_consumer, _skin_consumers
        cb = MagicMock()
        register_skin_consumer(cb)
        register_skin_consumer(cb)
        assert _skin_consumers.count(cb) == 1

    def test_drawbraille_renderer_resolved_color_refreshes_after_skin_swap(self):
        """_refresh_resolved_colors_for_skin_swap updates renderer colours."""
        from hermes_cli.tui.services.theme import register_skin_consumer, _skin_consumers
        from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer

        # Build a DrawbrailleOverlay-like stub with a real renderer
        renderer = DrawbrailleRenderer()
        app = _mock_app({"accent": "#ff0000"})

        class _FakeOverlay:
            color = "$accent"
            color_b = "$accent"
            multi_color = []
            _renderer = renderer

            def __dict_getter(self):
                return {"_renderer": renderer}
            __dict__ = property(__dict_getter)

        overlay = _FakeOverlay()

        def refresh():
            if "_renderer" not in overlay.__dict__:
                return
            renderer.resolve_colors(
                overlay.color, overlay.color_b, overlay.multi_color, app
            )

        register_skin_consumer(refresh)
        # Call once — renderer gets #ff0000
        refresh()
        assert renderer._resolved_color == "#ff0000"

        # Swap skin — update css vars
        app.get_css_variables.return_value = {"accent": "#00ff00"}
        from hermes_cli.tui.services.theme import refresh_skin_consumers
        refresh_skin_consumers()
        assert renderer._resolved_color == "#00ff00"


# ---------------------------------------------------------------------------
# SKN3-2: sdf_splash handles baker.failed
# ---------------------------------------------------------------------------


class TestSdfSplashBakerFailed:
    def _make_cfg(self, **kwargs):
        defaults = dict(
            text="HI",
            hold_ms=100,
            morph_ms=100,
            render_mode="dissolve",
            color="#00ff66",
            total_duration_s=0.1,
            sdf_bake_timeout_s=2.0,
            sdf_font_size=96,
        )
        defaults.update(kwargs)
        return SimpleNamespace(**defaults)

    def test_sdf_splash_handles_baker_failed(self, caplog):
        """run_sdf_splash returns without rendering when baker.failed is set."""
        from hermes_cli.tui import sdf_splash

        class _FailedBaker:
            ready = threading.Event()
            failed = threading.Event()

            def __init__(self, **_):
                self.failed.set()

            def bake(self, chars):
                pass  # already failed (set in __init__)

        cfg = self._make_cfg()
        frames_written = []
        import io, sys

        orig_stdout = sys.stdout
        buf = io.StringIO()
        sys.stdout = buf
        try:
            with patch.object(sdf_splash, "SDFBaker", _FailedBaker):
                with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.sdf_splash"):
                    sdf_splash.run_sdf_splash(cfg)
        finally:
            sys.stdout = orig_stdout

        output = buf.getvalue()
        # No frame writes (no \x1b[H after cursor-hide)
        # The function should return before the render loop
        assert "\x1b[H" not in output or output.count("\x1b[H") <= 1, (
            "Should not write render frames when baker failed"
        )
        assert any("baker reported failed" in r.message for r in caplog.records)

    def test_sdf_splash_passes_when_baker_ready(self, monkeypatch):
        """run_sdf_splash enters render loop when baker is ready."""
        from hermes_cli.tui import sdf_splash
        import time as _time

        class _ReadyBaker:
            ready = threading.Event()
            failed = threading.Event()

            def __init__(self, **_):
                self.ready.set()

            def bake(self, chars):
                pass

        frames = []

        class _MockEngine:
            def __init__(self, **_):
                pass

            def tick(self, dt_ms, **_):
                return "tick"

            @property
            def _baker(self):
                return None

            @_baker.setter
            def _baker(self, v):
                pass

        cfg = self._make_cfg(total_duration_s=0.01)

        import io, sys
        orig = sys.stdout
        buf = io.StringIO()
        sys.stdout = buf
        try:
            with patch.object(sdf_splash, "SDFBaker", _ReadyBaker):
                with patch.object(sdf_splash, "SDFMorphEngine", _MockEngine):
                    sdf_splash.run_sdf_splash(cfg)
        finally:
            sys.stdout = orig

        output = buf.getvalue()
        # At least one frame written → render loop entered
        assert "\x1b[H" in output


# ---------------------------------------------------------------------------
# SKN3-3: _load_path stores mtime_ns
# ---------------------------------------------------------------------------


class TestLoadPathMtimeNs:
    def test_load_path_stores_mtime_ns(self, tmp_path):
        """After _load_path, _source_mtime_ns equals path.stat().st_mtime_ns."""
        from hermes_cli.tui.theme_manager import ThemeManager
        p = _json_skin(tmp_path, {"fg": "#ffffff"})
        app = MagicMock(spec=["refresh_css"])
        tm = ThemeManager(app)
        with patch("hermes_cli.config.read_skin_overrides", return_value={}):
            tm._load_path(p)
        assert tm._source_mtime_ns == p.stat().st_mtime_ns

    def test_load_path_no_spurious_reload(self, tmp_path):
        """After _load_path, _is_changed returns False immediately after."""
        from hermes_cli.tui.theme_manager import ThemeManager
        p = _json_skin(tmp_path, {"fg": "#ffffff"})
        app = MagicMock(spec=["refresh_css"])
        tm = ThemeManager(app)
        with patch("hermes_cli.config.read_skin_overrides", return_value={}):
            tm._load_path(p)
        # _is_changed compares stat.st_mtime_ns > _source_mtime_ns
        # After load, they should be equal → False
        assert tm._is_changed(p) is False


# ---------------------------------------------------------------------------
# SKN3-4: sdf_splash reads sdf_font_size from cfg
# ---------------------------------------------------------------------------


class TestSdfSplashFontSize:
    def test_run_sdf_splash_reads_font_size_from_cfg(self):
        """SDFBaker and SDFMorphEngine both receive font_size from cfg."""
        from hermes_cli.tui import sdf_splash

        baker_font_sizes = []
        engine_font_sizes = []

        class _TrackBaker:
            ready = threading.Event()
            failed = threading.Event()

            def __init__(self, font_size=96, **_):
                baker_font_sizes.append(font_size)
                self.ready.set()

            def bake(self, chars):
                pass

        class _TrackEngine:
            def __init__(self, font_size=96, **_):
                engine_font_sizes.append(font_size)

            def tick(self, dt_ms, **_):
                return None

            @property
            def _baker(self):
                return None

            @_baker.setter
            def _baker(self, v):
                pass

        cfg = SimpleNamespace(
            text="A",
            hold_ms=100,
            morph_ms=100,
            render_mode="dissolve",
            color="#00ff66",
            total_duration_s=0.01,
            sdf_bake_timeout_s=2.0,
            sdf_font_size=64,
        )

        import io, sys
        orig = sys.stdout
        sys.stdout = io.StringIO()
        try:
            with patch.object(sdf_splash, "SDFBaker", _TrackBaker):
                with patch.object(sdf_splash, "SDFMorphEngine", _TrackEngine):
                    sdf_splash.run_sdf_splash(cfg)
        finally:
            sys.stdout = orig

        assert baker_font_sizes == [64], f"SDFBaker font_size={baker_font_sizes}"
        assert engine_font_sizes == [64], f"SDFMorphEngine font_size={engine_font_sizes}"


# ---------------------------------------------------------------------------
# SKN3-5: _resolve_color rejects length-4 #RGB shorthand
# ---------------------------------------------------------------------------


class TestResolveColorStrictHex:
    def test_resolve_color_3char_logs_and_falls_back(self, caplog):
        """Length-3 hex (e.g. '#ab') falls back to _DRAWBRAILLE_FALLBACK and logs debug."""
        from hermes_cli.tui.color_utils import _resolve_color, _DRAWBRAILLE_FALLBACK
        app = _mock_app({"x": "#ab"})
        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.color_utils"):
            result = _resolve_color("$x", app)
        assert result == _DRAWBRAILLE_FALLBACK
        assert any("does not match strict hex" in r.message for r in caplog.records)

    def test_resolve_color_4char_no_longer_accepted(self):
        """Length-4 #RGB shorthand is no longer expanded — falls back to default."""
        from hermes_cli.tui.color_utils import _resolve_color, _DRAWBRAILLE_FALLBACK
        app = _mock_app({"x": "#abc"})
        result = _resolve_color("$x", app)
        # Must NOT be the expanded #aabbcc — must be the fallback
        assert result == _DRAWBRAILLE_FALLBACK
        assert result != "#aabbcc"


# ---------------------------------------------------------------------------
# SKN3-6: set_ambient_engine calls on_mount
# ---------------------------------------------------------------------------


class TestSetAmbientEngineOnMount:
    def test_set_ambient_engine_calls_on_mount(self):
        """set_ambient_engine calls on_mount(overlay) if the engine has one."""
        from hermes_cli.tui.anim_engines import ENGINES
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator

        on_mount_mock = MagicMock()

        class _StubEngine:
            def tick(self, *a, **kw):
                return None
            on_mount = on_mount_mock

        key = "__test_stub__"
        try:
            ENGINES[key] = _StubEngine
            overlay = MagicMock()
            orch = AnimOrchestrator(overlay)
            orch.set_ambient_engine(key)
            on_mount_mock.assert_called_once_with(overlay)
        finally:
            ENGINES.pop(key, None)


# ---------------------------------------------------------------------------
# SKN3-7: ENGINE_META subset of ENGINES
# ---------------------------------------------------------------------------


class TestEngineMetaSubsetOfEngines:
    def test_engine_meta_subset_of_engines(self):
        """ENGINE_META keys are a subset of ENGINES keys; sdf_morph excluded."""
        from hermes_cli.tui.anim_engines.registry import ENGINE_META, _RAW_ENGINE_META
        from hermes_cli.tui.anim_engines import ENGINES
        assert set(ENGINE_META.keys()).issubset(set(ENGINES.keys()))
        assert "sdf_morph" not in ENGINE_META
        assert "sdf_morph" in _RAW_ENGINE_META


# ---------------------------------------------------------------------------
# SKN3-8: _multi_color_row_buf cleared when multi_color shrinks to empty
# ---------------------------------------------------------------------------


class TestMultiColorRowBufCleared:
    def test_multi_color_row_buf_cleared_on_empty(self):
        """_multi_color_row_buf is cleared when multi_color is set to []."""
        from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer
        r = DrawbrailleRenderer()
        app = _mock_app({"a": "#ff0000", "b": "#00ff00", "accent": "#0000ff"})
        r.resolve_colors("$accent", "$accent", ["$a", "$b", "$a"], app)
        # Simulate post-render state with a populated buffer
        r._multi_color_row_buf = ["#ff0000"] * 80
        # Clear multi_color
        r.resolve_colors("$accent", "$accent", [], app)
        assert r._multi_color_row_buf == []


# ---------------------------------------------------------------------------
# SKN3-9: _warned_sine_periods cleared on skin swap
# ---------------------------------------------------------------------------


class TestWarnedSinePeriodsCleared:
    def test_warned_sine_periods_cleared_on_skin_swap(self):
        """_warned_sine_periods is empty after _do_refresh_runtime_skin_consumers."""
        from hermes_cli.tui.services import theme as _theme_mod
        from hermes_cli.tui import animation
        # Ensure consumers are registered (earlier tests clear the registry but not the flag)
        animation._reset_animation_consumers_registered()
        animation._register_animation_skin_consumers()
        animation._warned_sine_periods.add(99999)
        assert 99999 in animation._warned_sine_periods
        from hermes_cli.tui.services.theme import refresh_skin_consumers
        refresh_skin_consumers()
        assert animation._warned_sine_periods == set()


# ---------------------------------------------------------------------------
# SKN3-10: _source_mtime float field deleted
# ---------------------------------------------------------------------------


class TestSourceMtimeFloatDeleted:
    def test_source_mtime_float_field_deleted(self):
        """theme_manager.py must not contain bare _source_mtime (without _ns)."""
        import ast
        src = Path(
            __file__
        ).parent.parent.parent / "hermes_cli" / "tui" / "theme_manager.py"
        text = src.read_text(encoding="utf-8")
        # Matches _source_mtime NOT followed by _ns
        matches = re.findall(r"\b_source_mtime\b(?!_ns)", text)
        assert matches == [], (
            f"Found bare _source_mtime references: {matches}"
        )


# ---------------------------------------------------------------------------
# SKN3-11: _warn_if_not_hex message no longer contains #RGB
# ---------------------------------------------------------------------------


class TestWarnIfNotHexMessage:
    def test_warn_if_not_hex_message_no_rgb_shorthand(self, caplog):
        """Warning message must not claim #RGB shorthand is supported."""
        from hermes_cli.tui.skin_loader import _warn_if_not_hex
        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.skin_loader"):
            _warn_if_not_hex("k", "#abc")
        assert caplog.records, "Expected a warning to be emitted"
        msg = caplog.records[0].message
        assert "#RGB" not in msg, f"Warning still contains '#RGB': {msg!r}"
        assert "#RRGGBB" in msg


# ---------------------------------------------------------------------------
# SKN3-12: SDFBaker cache bounded
# ---------------------------------------------------------------------------


class TestSdfBakerCacheBounded:
    def test_sdf_baker_cache_bounded(self):
        """Baking more than _CACHE_MAX distinct chars stays within _CACHE_MAX entries (bounds memory)."""
        import numpy as np
        from hermes_cli.tui.sdf_morph import SDFBaker

        baker = SDFBaker(timeout_s=30.0)
        tiny = np.zeros((4, 4), dtype=np.uint8)

        with patch.object(baker, "_bake_char", return_value=tiny):
            chars = "".join(chr(0x4E00 + i) for i in range(SDFBaker._CACHE_MAX + 50))
            baker.bake(chars)

        assert len(baker._cache) <= SDFBaker._CACHE_MAX, (
            f"Cache size {len(baker._cache)} exceeds {SDFBaker._CACHE_MAX}"
        )


# ---------------------------------------------------------------------------
# SKN3-13: _apply_overrides failure log includes keys
# ---------------------------------------------------------------------------


class TestApplyOverridesFailureLog:
    def test_apply_overrides_failure_log_includes_keys(self, tmp_path, caplog):
        """When _apply_overrides raises, the debug log includes override dict keys."""
        from hermes_cli.tui.theme_manager import ThemeManager
        p = _json_skin(tmp_path, {"fg": "#ffffff"})
        app = MagicMock(spec=["refresh_css"])
        tm = ThemeManager(app)
        overrides = {"vars": {"accent": "#ff0000"}, "component_vars": {}}

        with patch("hermes_cli.config.read_skin_overrides", return_value=overrides):
            with patch.object(tm, "_apply_overrides", side_effect=ValueError("test")):
                with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.theme_manager"):
                    tm.load(p)

        debug_msgs = [r.message for r in caplog.records if r.levelno == logging.DEBUG]
        assert any(
            "vars" in m and "component_vars" in m for m in debug_msgs
        ), f"Override keys not found in debug log. Messages: {debug_msgs}"
