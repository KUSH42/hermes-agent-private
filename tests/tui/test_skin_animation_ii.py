"""Tests for Spec 18 — skin/animation correctness II (SKN2-1..21)."""
from __future__ import annotations

import json
import re
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# SKN2-1: _get_sine_table clamp order
# ---------------------------------------------------------------------------


class TestSineTableClamp:
    def test_sine_table_clamp_before_cache(self):
        """period=3000 and period=2048 must hit the same cache entry."""
        from hermes_cli.tui.animation import _get_sine_table, _get_sine_table_cached
        _get_sine_table_cached.cache_clear()
        r3000 = _get_sine_table(3000)
        r2048 = _get_sine_table(2048)
        assert len(r3000) == 2048
        assert len(r2048) == 2048
        # Both clamp to 2048 → same cached object
        assert r3000 is r2048

    def test_shimmer_text_large_period_no_index_error(self):
        """shimmer_text must not raise IndexError for period > 2048."""
        from hermes_cli.tui.animation import shimmer_text
        from rich.text import Text
        result = shimmer_text("abc", tick=4999, dim="#000000", peak="#ffffff", period=5000)
        assert isinstance(result, Text)

    def test_get_sine_table_period_floor(self):
        """period=0 and period=-5 must both return a tuple of length 1."""
        from hermes_cli.tui.animation import _get_sine_table
        assert len(_get_sine_table(0)) == 1
        assert len(_get_sine_table(-5)) == 1


# ---------------------------------------------------------------------------
# SKN2-2: Skin hot-swap clears caches
# ---------------------------------------------------------------------------


def _make_theme_service_stub():
    """Build a minimal ThemeService-like stub for direct _do_refresh call."""
    from hermes_cli.tui.services.theme import ThemeService
    from hermes_cli.tui import animation as _animation
    from textual.css.query import NoMatches

    # Pre-populate the RGB cache so we can detect a clear
    _animation._rgb_cached("#aabbcc")
    assert _animation._rgb_cached.cache_info().currsize > 0

    # Build a minimal app stub
    tm_stub = MagicMock()
    tm_stub.apply = MagicMock()
    app_stub = MagicMock()
    app_stub._theme_manager = tm_stub
    app_stub.call_after_refresh = lambda f: f()
    app_stub.get_css_variables = MagicMock(return_value={})
    app_stub.query = MagicMock(return_value=[])
    # Raise NoMatches (expected; code has il-ex-1-exempt guards for it)
    app_stub.query_one = MagicMock(side_effect=NoMatches("no widget"))

    # AppService.__init__ stores app as self.app; use it properly
    svc = ThemeService.__new__(ThemeService)
    svc.app = app_stub
    svc._flash_timer = None
    svc._error_clear_timer = None
    return svc


class TestApplySkinClearsCache:
    def test_apply_skin_clears_rgb_cache(self):
        """_do_refresh_runtime_skin_consumers must call _rgb_cached.cache_clear()."""
        from hermes_cli.tui import animation as _animation
        svc = _make_theme_service_stub()
        with patch.object(_animation._rgb_cached, "cache_clear") as mock_clear:
            svc._do_refresh_runtime_skin_consumers()
        mock_clear.assert_called_once()

    def test_apply_named_skin_clears_sine_table_cache(self):
        """_do_refresh_runtime_skin_consumers must call _get_sine_table_cached.cache_clear()."""
        from hermes_cli.tui import animation as _animation
        svc = _make_theme_service_stub()
        with patch.object(_animation._get_sine_table_cached, "cache_clear") as mock_clear:
            svc._do_refresh_runtime_skin_consumers()
        mock_clear.assert_called_once()


# ---------------------------------------------------------------------------
# SKN2-3: _resolve_color handles 8-char #RRGGBBAA
# ---------------------------------------------------------------------------


class TestResolveColor8Char:
    def _make_app(self, var_value: str):
        app = MagicMock()
        app.get_css_variables = MagicMock(return_value={"accent": var_value})
        return app

    def test_resolve_color_8char_hex_strips_alpha(self):
        """#RRGGBBAA → first 7 chars (strips alpha)."""
        from hermes_cli.tui._color_utils import _resolve_color
        app = self._make_app("#ff000080")
        result = _resolve_color("$accent", app)
        assert result == "#ff0000"

    def test_resolve_color_8char_hex_no_cyan_fallback(self):
        """#RRGGBBAA must NOT produce the cyan fallback."""
        from hermes_cli.tui._color_utils import _resolve_color, _DRAWBRAILLE_FALLBACK
        app = self._make_app("#ff000080")
        result = _resolve_color("$accent", app)
        assert result != _DRAWBRAILLE_FALLBACK


# Capture real gc_tte_cache before conftest patches it to a no-op.
# This must happen at module-import time, before any fixtures run.
from hermes_cli.tui._tte_cache import gc_tte_cache as _real_gc_tte_cache


# ---------------------------------------------------------------------------
# SKN2-4: gc_tte_cache removes .pkl.gz
# ---------------------------------------------------------------------------


class TestGcTteCachePklGz:
    def test_gc_tte_cache_removes_pkl_gz(self, tmp_path):
        """gc_tte_cache must delete .pkl.gz orphans and keep .json.gz survivors.

        The conftest patches gc_tte_cache to a no-op; we use the pre-captured
        real function reference to exercise the actual implementation.
        """
        import gzip
        from hermes_cli.tui import _tte_cache

        # Create a .pkl.gz file (legacy format)
        legacy = tmp_path / "oldkey.pkl.gz"
        legacy.write_bytes(b"legacy data")
        # Create a valid .json.gz file
        valid = tmp_path / "newkey.json.gz"
        with gzip.open(valid, "wt", encoding="utf-8") as fh:
            json.dump({"v": 2, "frames": ["frame1"]}, fh)

        with patch.object(_tte_cache, "tte_cache_dir", return_value=tmp_path):
            _real_gc_tte_cache()

        assert not legacy.exists(), ".pkl.gz should be deleted"
        assert valid.exists(), ".json.gz survivor should remain"


# ---------------------------------------------------------------------------
# SKN2-5: _DRAWBRAILLE_FALLBACK is a plain hex string
# ---------------------------------------------------------------------------


class TestDrawbrailleFallbackIsHex:
    def test_drawbraille_fallback_is_hex_string(self):
        from hermes_cli.tui._color_utils import _DRAWBRAILLE_FALLBACK
        assert isinstance(_DRAWBRAILLE_FALLBACK, str)
        assert re.match(r"^#[0-9a-fA-F]{6}$", _DRAWBRAILLE_FALLBACK), (
            f"Expected 6-char hex, got {_DRAWBRAILLE_FALLBACK!r}"
        )


# ---------------------------------------------------------------------------
# SKN2-6: _get_sine_table_cached maxsize == 128
# ---------------------------------------------------------------------------


class TestSineTableCacheMaxsize:
    def test_sine_table_cache_maxsize(self):
        from hermes_cli.tui.animation import _get_sine_table_cached
        assert _get_sine_table_cached.cache_info().maxsize == 128


# ---------------------------------------------------------------------------
# SKN2-7: tool-header-max-gap deleted everywhere
# ---------------------------------------------------------------------------


class TestToolHeaderMaxGapDeleted:
    def test_not_in_component_var_defaults(self):
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert "tool-header-max-gap" not in COMPONENT_VAR_DEFAULTS

    def test_check_drift_no_tool_header_max_gap(self):
        from hermes_cli.tui.build_skin_vars import _check_drift
        drifts = _check_drift()
        assert not any("tool-header-max-gap" in d for d in drifts)


# ---------------------------------------------------------------------------
# SKN2-8: CharacterPacer failure count reset on idle/not-due ticks
# ---------------------------------------------------------------------------


class TestCharacterPacerFailureCountReset:
    def test_failure_count_reset_on_idle_tick(self):
        """After a failure, an idle tick (empty buffer) must reset the count."""
        call_count = 0
        def on_reveal_raise_once(s: str) -> None:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("simulated failure")

        app_stub = MagicMock()
        timer_stub = MagicMock()
        app_stub.set_interval = MagicMock(return_value=timer_stub)

        from hermes_cli.tui.character_pacer import CharacterPacer
        t = 0.0
        def clock() -> float:
            return t

        pacer = CharacterPacer(cps=100, on_reveal=on_reveal_raise_once, app=app_stub, clock=clock)
        pacer.feed("a")
        # First tick: has buf, time due → calls on_reveal → raises → count becomes 1
        t = 1.0
        pacer._tick()
        assert pacer._reveal_failure_count == 1

        # Second tick: empty buffer → idle branch → count reset to 0
        pacer._buf.clear()
        pacer._tick()
        assert pacer._reveal_failure_count == 0


# ---------------------------------------------------------------------------
# SKN2-9: run_sdf_splash reads bake_timeout_s from cfg
# ---------------------------------------------------------------------------


class TestSdfSplashBakeTimeout:
    def test_run_sdf_splash_reads_bake_timeout(self):
        """run_sdf_splash must use cfg.sdf_bake_timeout_s, not hardcoded 10.0."""
        import threading
        from hermes_cli.tui import sdf_splash as _mod

        # Baker that blocks forever
        class _HangBaker:
            def bake(self, text: str) -> None:
                # Block until the event is set (by test teardown) or forever
                _stop.wait(timeout=30)

        _stop = threading.Event()
        cfg = SimpleNamespace(
            text="X",
            hold_ms=0,
            morph_ms=0,
            render_mode="dissolve",
            color="#ffffff",
            total_duration_s=0.0,
            sdf_bake_timeout_s=0.05,  # 50 ms — must timeout well before 10 s default
        )
        with patch.object(_mod, "SDFBaker", return_value=_HangBaker()):
            with patch("shutil.get_terminal_size", return_value=(80, 24)):
                start = time.monotonic()
                _mod.run_sdf_splash(cfg)
                elapsed = time.monotonic() - start
        _stop.set()
        # Must return in well under 2s (configured 50ms), not the 10s default
        assert elapsed < 2.0, f"elapsed={elapsed:.2f}s, expected <2s"


# ---------------------------------------------------------------------------
# SKN2-10: accent-dim fans to primary-darken-3 only
# ---------------------------------------------------------------------------


class TestAccentDimMapping:
    def test_accent_dim_fans_to_primary_darken_3_only(self, tmp_path):
        """A skin with accent-dim must set primary-darken-3 and no other primary-darken-*."""
        skin_yaml = tmp_path / "test_skin.yaml"
        skin_yaml.write_text("accent-dim: '#123456'\n", encoding="utf-8")

        from hermes_cli.tui.skin_loader import load_skin_full
        css_vars, _ = load_skin_full(skin_yaml)
        assert css_vars.get("primary-darken-3") == "#123456"
        # Must NOT fan to primary-darken-1 or primary-darken-2
        for key in ("primary-darken-1", "primary-darken-2"):
            assert css_vars.get(key) != "#123456", f"{key} should not be set to #123456"


# ---------------------------------------------------------------------------
# SKN2-11: $drawbraille-fg not in hermes.tcss as a $var: declaration
# ---------------------------------------------------------------------------


class TestDrawbrailleFgNotInTcss:
    def test_drawbraille_fg_not_in_tcss_declaration(self):
        """hermes.tcss must not have a $drawbraille-fg: ... declaration."""
        from hermes_cli.tui.build_skin_vars import TCSS_PATH
        text = TCSS_PATH.read_text(encoding="utf-8")
        # Check that no line starts with $drawbraille-fg: (declaration form)
        for line in text.splitlines():
            stripped = line.strip()
            assert not stripped.startswith("$drawbraille-fg:"), (
                f"Found '$drawbraille-fg:' declaration in hermes.tcss: {stripped!r}"
            )

    def test_check_drift_no_drawbraille_fg_drift(self):
        """_check_drift must not report drawbraille-fg as a drift."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        drifts = _check_drift()
        assert not any("drawbraille-fg" in d for d in drifts), (
            f"Unexpected drawbraille-fg drift: {[d for d in drifts if 'drawbraille-fg' in d]}"
        )


# ---------------------------------------------------------------------------
# SKN2-12: load_dict validates component_vars
# ---------------------------------------------------------------------------


class TestLoadDictValidates:
    def test_load_dict_validates_component_vars(self):
        """load_dict must raise SkinValidationError for mis-typed component var values."""
        from hermes_cli.tui.theme_manager import ThemeManager, SkinValidationError
        import pytest
        app_stub = MagicMock()
        tm = ThemeManager(app_stub)
        # accent must be a hex string, not an integer
        original_css = dict(tm._css_vars)
        original_comp = dict(tm._component_vars)
        with pytest.raises(SkinValidationError):
            tm.load_dict({"component_vars": {"accent": 99}})
        # State must be unchanged after validation failure
        assert tm._css_vars == original_css
        assert tm._component_vars == original_comp


# ---------------------------------------------------------------------------
# SKN2-13: ANIMATION_LABELS ⊆ ENGINES
# ---------------------------------------------------------------------------


class TestAnimationLabelsSubsetEngines:
    def test_animation_labels_subset_of_engines(self):
        from hermes_cli.tui.anim_engines import ANIMATION_LABELS, ENGINES
        assert set(ANIMATION_LABELS.keys()).issubset(set(ENGINES.keys()))

    def test_sdf_morph_not_in_animation_labels(self):
        """sdf_morph is handled specially; it must not appear in ANIMATION_LABELS."""
        from hermes_cli.tui.anim_engines import ANIMATION_LABELS
        assert "sdf_morph" not in ANIMATION_LABELS

    def test_sdf_morph_in_raw_labels(self):
        """sdf_morph must remain in _RAW_ANIMATION_LABELS for documentation."""
        from hermes_cli.tui.anim_engines import _RAW_ANIMATION_LABELS
        assert "sdf_morph" in _RAW_ANIMATION_LABELS


# ---------------------------------------------------------------------------
# SKN2-14: get_carousel_engine ambient branch calls set_ambient_engine
# ---------------------------------------------------------------------------


class TestCarouselEngineAmbientCallsSetAmbient:
    def test_ambient_guard_calls_set_ambient_engine(self):
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator

        overlay_stub = MagicMock()
        overlay_stub._visibility_state = "ambient"
        orch = AnimOrchestrator(overlay=overlay_stub)
        orch._current_engine_instance = None

        cfg_stub = SimpleNamespace(
            ambient_engine="perlin_flow",
            carousel=False,
            carousel_interval_s=12.0,
        )
        with patch.object(orch, "set_ambient_engine", wraps=orch.set_ambient_engine) as mock_sae:
            orch.get_carousel_engine(cfg_stub)
        mock_sae.assert_called_once_with("perlin_flow")


# ---------------------------------------------------------------------------
# SKN2-15: BrailleCanvas.frame docstring present and result is str
# ---------------------------------------------------------------------------


class TestBrailleCanvasFrame:
    def test_braille_canvas_frame_is_str(self):
        from hermes_cli.tui.braille_canvas import BrailleCanvas
        canvas = BrailleCanvas()
        canvas.set(0, 0)
        canvas.set(1, 1)
        result = canvas.frame()
        assert isinstance(result, str)
        # No wide-char surrogates (every char must be encodable as UTF-8 without surrogates)
        result.encode("utf-8")  # would raise if surrogates present

    def test_braille_canvas_frame_has_docstring(self):
        from hermes_cli.tui.braille_canvas import BrailleCanvas
        assert BrailleCanvas.frame.__doc__ is not None
        assert "Braille" in BrailleCanvas.frame.__doc__


# ---------------------------------------------------------------------------
# SKN2-16: _source_mtime_ns not stored on load failure
# ---------------------------------------------------------------------------


class TestMtimeNotStoredOnLoadFailure:
    def test_mtime_not_stored_on_load_failure(self, tmp_path):
        """check_for_changes must not store mtime when _load_path raises."""
        from hermes_cli.tui.theme_manager import ThemeManager
        app_stub = MagicMock()
        tm = ThemeManager(app_stub)
        tm._source_mtime_ns = 0
        tm._source_path = None

        # Create a real file with a different mtime
        skin_file = tmp_path / "broken.yaml"
        skin_file.write_text("invalid: yaml: [", encoding="utf-8")

        # Patch _load_path to always raise
        with patch.object(tm, "_load_path", side_effect=ValueError("corrupt skin")):
            tm._source_path = skin_file
            result = tm.check_for_changes()

        assert result is False
        assert tm._source_mtime_ns == 0, "mtime must not be stored after a failed load"


# ---------------------------------------------------------------------------
# SKN2-17: skin_loader._HEX_RE is theme_manager._HEX_RE (same object)
# ---------------------------------------------------------------------------


class TestHexReSameObject:
    def test_skin_loader_hex_re_same_as_theme_manager(self):
        from hermes_cli.tui import skin_loader, theme_manager
        assert skin_loader._HEX_RE is theme_manager._HEX_RE


# ---------------------------------------------------------------------------
# SKN2-18: _apply_overrides failure is logged
# ---------------------------------------------------------------------------


class TestApplyOverridesFailureLogged:
    def test_apply_overrides_failure_logged(self, tmp_path):
        """load() must log at debug level when _apply_overrides raises."""
        import logging
        from hermes_cli.tui.theme_manager import ThemeManager
        from hermes_cli.tui.skin_loader import SkinError

        # Create a minimal valid skin file
        skin_yaml = tmp_path / "skin.yaml"
        skin_yaml.write_text(
            "fg: '#ffffff'\nbg: '#000000'\naccent: '#00ff00'\n",
            encoding="utf-8",
        )
        app_stub = MagicMock()
        tm = ThemeManager(app_stub)

        with patch.object(tm, "_apply_overrides", side_effect=ValueError("bad overrides")):
            with patch("hermes_cli.tui.theme_manager._log") as mock_log:
                with patch("hermes_cli.config.read_skin_overrides", return_value={}):
                    tm.load([skin_yaml])
        # debug must have been called with exc_info=True
        debug_calls = [c for c in mock_log.debug.call_args_list if c]
        assert any(
            "skin_overrides apply failed" in str(c)
            for c in debug_calls
        ), f"Expected debug log about skin_overrides; got {debug_calls}"


# ---------------------------------------------------------------------------
# SKN2-19: _scan_tcss_var_usage_typos catches typos
# ---------------------------------------------------------------------------


class TestScanTcssVarUsageTypos:
    def test_catches_unknown_var_usage(self, tmp_path):
        """_scan_tcss_var_usage_typos must flag $nonexistent-var-zzz in a property value."""
        fake_tcss = tmp_path / "fake.tcss"
        fake_tcss.write_text(
            "Widget { color: $nonexistent-var-zzz; }\n",
            encoding="utf-8",
        )
        from hermes_cli.tui.build_skin_vars import _scan_tcss_var_usage_typos
        results = _scan_tcss_var_usage_typos(fake_tcss)
        assert any("nonexistent-var-zzz" in r for r in results), (
            f"Expected typo entry; got {results}"
        )

    def test_skips_declaration_lines(self, tmp_path):
        """Declaration lines ($var: value;) must not be flagged."""
        fake_tcss = tmp_path / "fake.tcss"
        fake_tcss.write_text(
            "$nonexistent-decl-zzz: #ff0000;\n",
            encoding="utf-8",
        )
        from hermes_cli.tui.build_skin_vars import _scan_tcss_var_usage_typos
        results = _scan_tcss_var_usage_typos(fake_tcss)
        assert results == [], f"Declaration lines should not be flagged; got {results}"

    def test_skips_comment_lines(self, tmp_path):
        """Comment lines must not be flagged."""
        fake_tcss = tmp_path / "fake.tcss"
        fake_tcss.write_text(
            "/* use $some-undefined-var here */\n",
            encoding="utf-8",
        )
        from hermes_cli.tui.build_skin_vars import _scan_tcss_var_usage_typos
        results = _scan_tcss_var_usage_typos(fake_tcss)
        assert results == [], f"Comment lines should not be flagged; got {results}"


# ---------------------------------------------------------------------------
# SKN2-20: CrossfadeEngine short-circuits at low progress
# ---------------------------------------------------------------------------


class TestCrossfadeSkipsEngineBAtLowProgress:
    def test_skips_engine_b_at_low_progress(self):
        """At progress=0 engine_B.next_frame must never be called."""
        from hermes_cli.tui.anim_engines._composite import CrossfadeEngine
        from hermes_cli.tui.anim_engines._base import AnimParams

        engine_a = MagicMock()
        engine_a.next_frame = MagicMock(return_value="frame_a")
        engine_b = MagicMock()
        engine_b.next_frame = MagicMock(return_value="frame_b")

        params = AnimParams(width=40, height=10, heat=0.5)
        cf = CrossfadeEngine(engine_a, engine_b, speed=0.0)  # frozen at 0
        cf.next_frame(params)
        engine_b.next_frame.assert_not_called()

    def test_progress_still_advances_at_low_progress(self):
        """progress must still advance even when engine_B is skipped."""
        from hermes_cli.tui.anim_engines._composite import CrossfadeEngine
        from hermes_cli.tui.anim_engines._base import AnimParams

        engine_a = MagicMock(next_frame=MagicMock(return_value="a"))
        engine_b = MagicMock(next_frame=MagicMock(return_value="b"))
        params = AnimParams(width=20, height=5, heat=0.5)
        cf = CrossfadeEngine(engine_a, engine_b, speed=0.1)
        cf.progress = 0.0
        cf.next_frame(params)
        assert cf.progress == 0.1  # advanced by speed


# ---------------------------------------------------------------------------
# SKN2-21: gc_banner_data_cache expires .json entries
# ---------------------------------------------------------------------------


class TestGcBannerDataCacheExpiresJson:
    def test_expires_old_json_keeps_fresh_json(self, tmp_path):
        """Expired *.json entries must be deleted; fresh ones must remain."""
        from hermes_cli.tui import _banner_data_cache as _mod

        expired = tmp_path / "expired.json"
        expired.write_text(
            json.dumps({"_ts": time.time() - 200_000}),
            encoding="utf-8",
        )
        fresh = tmp_path / "fresh.json"
        fresh.write_text(
            json.dumps({"_ts": time.time()}),
            encoding="utf-8",
        )

        with patch.object(_mod, "banner_data_cache_dir", return_value=tmp_path):
            _mod.gc_banner_data_cache()

        assert not expired.exists(), "Expired .json should be deleted"
        assert fresh.exists(), "Fresh .json should be kept"
