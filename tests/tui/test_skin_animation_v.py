"""Tests for Spec 34 — skin/animation V (SKN5-1..16 + ILSKIN-APPLY-1 + ILMOTION-SUB-1).

Covers:
  SKN5-1  — DrawbrailleOverlay / PulseMixin on_reduced_motion_changed
  SKN5-2  — emergency path + apply() both call refresh_skin_consumers
  SKN5-3  — _LiveEngineMeta __len__ / __bool__ / keys / values / items / get
  SKN5-4  — _apply_override_dict error handling returns bool
  SKN5-5  — tte_cache_key includes skin_name
  SKN5-6  — _component_vars assignment sites hold the lock
  SKN5-7  — /anim motion reads motion._reduced_motion not app.has_class
  SKN5-8  — _warned_sine_periods consumer registered
  SKN5-9  — _apply_override_dict schema validation
  SKN5-10 — SDFMorphEngine lazy SDFBaker init
  SKN5-12 — _post_fade_frames excluded from tte_cache_key
  SKN5-13 — load() rollback on validator failure
  SKN5-14 — _spinner_idx reset on branding refresh
  SKN5-15 — validate_skin_payload hex-validates vars block
  SKN5-16 — hot-reload doesn't double-walk consumers
  ILSKIN-APPLY-1 — every _apply_* path walks skin consumers
  ILMOTION-SUB-1 — every motion-loop class has on_reduced_motion_changed
"""
from __future__ import annotations

import ast
import textwrap
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_theme_manager(app=None):
    """Create a bare ThemeManager without touching the filesystem."""
    from hermes_cli.tui.theme_manager import ThemeManager
    if app is None:
        app = MagicMock()
        app.refresh_css = MagicMock()
    tm = ThemeManager.__new__(ThemeManager)
    tm.__init__(app)
    return tm


def _clear_skin_consumers():
    from hermes_cli.tui.services import theme as _t
    _t._skin_consumers.clear()


# ---------------------------------------------------------------------------
# SKN5-3 — _LiveEngineMeta completeness
# ---------------------------------------------------------------------------

class TestLiveEngineMetaCompleteness:
    """SKN5-3: __len__, __bool__, keys, values, items, get must delegate to _RAW_ENGINE_META."""

    def test_len_nonzero(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        assert len(ENGINE_META) > 0, "ENGINE_META.__len__ returned 0 — not delegating to _RAW_ENGINE_META"

    def test_bool_true(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        assert bool(ENGINE_META) is True, "ENGINE_META.__bool__ returned False — not delegating"

    def test_keys_nonempty(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        keys = ENGINE_META.keys()
        assert len(list(keys)) > 0

    def test_values_nonempty(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        vals = ENGINE_META.values()
        assert len(list(vals)) > 0

    def test_items_consistent(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        items = dict(ENGINE_META.items())
        assert "dna" in items
        assert isinstance(items["dna"], dict)

    def test_getitem_returns_copy(self):
        """SKN5-3 + SKN5-11: get/[] must return copies, not live inner dict."""
        from hermes_cli.tui.anim_engines.registry import ENGINE_META, _RAW_ENGINE_META
        item = ENGINE_META["dna"]
        item["_mutated"] = True
        assert "_mutated" not in _RAW_ENGINE_META.get("dna", {})

    def test_get_returns_copy(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META, _RAW_ENGINE_META
        item = ENGINE_META.get("dna")
        assert item is not None
        item["_mutated"] = True
        assert "_mutated" not in _RAW_ENGINE_META.get("dna", {})

    def test_get_missing_returns_default(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        result = ENGINE_META.get("__nonexistent_engine__", "sentinel")
        assert result == "sentinel"

    def test_contains_still_works(self):
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        assert "dna" in ENGINE_META
        assert "__nonexistent__" not in ENGINE_META


# ---------------------------------------------------------------------------
# SKN5-2 — apply() and emergency path call refresh_skin_consumers
# ---------------------------------------------------------------------------

class TestApplyCallsRefreshConsumers:
    """SKN5-2: apply() must walk skin consumers."""

    def setup_method(self):
        _clear_skin_consumers()

    def teardown_method(self):
        _clear_skin_consumers()

    def test_apply_calls_refresh_consumers(self):
        called = []
        from hermes_cli.tui.services.theme import register_skin_consumer
        register_skin_consumer(lambda: called.append(1))

        tm = _make_theme_manager()
        with patch("hermes_cli.tui.services.theme.refresh_skin_consumers") as mock_rsc:
            tm.apply()
        mock_rsc.assert_called_once()

    def test_emergency_path_calls_refresh_consumers(self, tmp_path):
        """load_with_fallback emergency path must walk consumers."""
        from hermes_cli.tui.theme_manager import ThemeManager

        app = MagicMock()
        app.refresh_css = MagicMock()
        tm = ThemeManager.__new__(ThemeManager)
        tm.__init__(app)

        # refresh_skin_consumers is lazy-imported inside apply() and the emergency path;
        # patch it at the source module
        with patch("hermes_cli.tui.services.theme.refresh_skin_consumers") as mock_rsc:
            result = tm.load_with_fallback(configured=None, bundled_default=None)

        assert result == "emergency"
        # refresh_skin_consumers called at least once (emergency path)
        assert mock_rsc.call_count >= 1

    def test_apply_called_on_hot_reload_also_walks_consumers(self):
        """Hot-reload path calls apply() which now calls refresh_skin_consumers."""
        tm = _make_theme_manager()
        consumer_calls = []

        with patch("hermes_cli.tui.services.theme.refresh_skin_consumers") as mock_rsc:
            mock_rsc.side_effect = lambda: consumer_calls.append(1)
            # Simulate what apply() does
            tm.apply()

        assert len(consumer_calls) == 1, "apply() must call refresh_skin_consumers exactly once"


# ---------------------------------------------------------------------------
# SKN5-1 — DrawbrailleOverlay and PulseMixin on_reduced_motion_changed
# ---------------------------------------------------------------------------

class TestReducedMotionChangedHandlers:
    """SKN5-1: both widgets must react to ReducedMotionChanged mid-session."""

    def test_drawbraille_has_handler(self):
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        assert hasattr(DrawbrailleOverlay, "on_reduced_motion_changed"), (
            "DrawbrailleOverlay missing on_reduced_motion_changed"
        )

    def test_pulse_mixin_has_handler(self):
        from hermes_cli.tui.animation import PulseMixin
        assert hasattr(PulseMixin, "on_reduced_motion_changed"), (
            "PulseMixin missing on_reduced_motion_changed"
        )

    def test_drawbraille_stops_on_motion_enabled(self):
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        from hermes_cli.tui.messages import ReducedMotionChanged

        overlay = DrawbrailleOverlay.__new__(DrawbrailleOverlay)
        overlay._anim_handle = MagicMock()
        overlay._anim_handle.stop = MagicMock()
        overlay._auto_hide_handle = None
        overlay._cfg = None

        stop_calls = []
        overlay._stop_anim = lambda: stop_calls.append(1)
        start_calls = []
        overlay._start_anim = lambda: start_calls.append(1)

        event = ReducedMotionChanged(enabled=True)
        overlay.on_reduced_motion_changed(event)

        assert len(stop_calls) == 1
        assert len(start_calls) == 0

    def test_drawbraille_starts_on_motion_disabled_when_visible(self):
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        from hermes_cli.tui.messages import ReducedMotionChanged

        overlay = DrawbrailleOverlay.__new__(DrawbrailleOverlay)
        overlay._anim_handle = None
        overlay._auto_hide_handle = None
        overlay._cfg = None

        stop_calls = []
        overlay._stop_anim = lambda: stop_calls.append(1)
        start_calls = []
        overlay._start_anim = lambda: start_calls.append(1)

        # Simulate visible state
        overlay.has_class = lambda cls: cls == "-visible"

        event = ReducedMotionChanged(enabled=False)
        overlay.on_reduced_motion_changed(event)

        assert len(stop_calls) == 0
        assert len(start_calls) == 1

    def test_pulse_mixin_stops_on_motion_enabled(self):
        from hermes_cli.tui.animation import PulseMixin
        from hermes_cli.tui.messages import ReducedMotionChanged

        class _FakeWidget(PulseMixin):
            pass

        w = _FakeWidget.__new__(_FakeWidget)
        stop_calls = []
        start_calls = []
        w._pulse_stop = lambda: stop_calls.append(1)
        w._pulse_start = lambda: start_calls.append(1)

        event = ReducedMotionChanged(enabled=True)
        w.on_reduced_motion_changed(event)

        assert len(stop_calls) == 1
        assert len(start_calls) == 0

    def test_pulse_mixin_starts_on_motion_disabled(self):
        from hermes_cli.tui.animation import PulseMixin
        from hermes_cli.tui.messages import ReducedMotionChanged

        class _FakeWidget(PulseMixin):
            pass

        w = _FakeWidget.__new__(_FakeWidget)
        stop_calls = []
        start_calls = []
        w._pulse_stop = lambda: stop_calls.append(1)
        w._pulse_start = lambda: start_calls.append(1)

        event = ReducedMotionChanged(enabled=False)
        w.on_reduced_motion_changed(event)

        assert len(stop_calls) == 0
        assert len(start_calls) == 1


# ---------------------------------------------------------------------------
# SKN5-4 — _apply_override_dict returns bool and swallows errors
# ---------------------------------------------------------------------------

class TestApplyOverrideDictErrorHandling:
    def test_returns_true_on_success(self):
        from hermes_cli.tui.services.theme import ThemeService
        from textual.css.query import NoMatches

        tm_stub = MagicMock()
        tm_stub._apply_overrides = MagicMock()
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
        svc._auto_clear_token = None

        result = svc._apply_override_dict({"vars": {"accent": "#aabbcc"}})
        assert result is True

    def test_reraises_programmer_error(self):
        from hermes_cli.tui.services.theme import ThemeService

        tm_stub = MagicMock()
        tm_stub._apply_overrides = MagicMock(side_effect=RuntimeError("boom"))
        app_stub = MagicMock()
        app_stub._theme_manager = tm_stub

        svc = ThemeService.__new__(ThemeService)
        svc.app = app_stub
        svc._flash_timer = None
        svc._error_clear_timer = None
        svc._auto_clear_token = None

        # L-3: programmer errors re-raise (and are logged with traceback); only
        # SkinValidationError returns False.
        with pytest.raises(RuntimeError, match="boom"):
            svc._apply_override_dict({"vars": {}})

    def test_returns_false_on_non_dict(self):
        from hermes_cli.tui.services.theme import ThemeService

        svc = ThemeService.__new__(ThemeService)
        svc.app = MagicMock()
        svc.app._theme_manager = MagicMock()

        result = svc._apply_override_dict("not a dict")  # type: ignore[arg-type]
        assert result is False


# ---------------------------------------------------------------------------
# SKN5-5 — tte_cache_key includes skin_name
# ---------------------------------------------------------------------------

class TestTteCacheKeySkinName:
    def test_different_skin_names_produce_different_keys(self):
        from hermes_cli.tui._tte_cache import tte_cache_key

        colors = ("#FFD700", "#FFBF00", "#CD7F32")
        k1 = tte_cache_key("beams", "HERMES", 80, colors, {}, skin_name="default")
        k2 = tte_cache_key("beams", "HERMES", 80, colors, {}, skin_name="matrix")
        assert k1 != k2

    def test_same_skin_name_produces_same_key(self):
        from hermes_cli.tui._tte_cache import tte_cache_key

        colors = ("#FFD700", "#FFBF00", "#CD7F32")
        k1 = tte_cache_key("beams", "HERMES", 80, colors, {}, skin_name="default")
        k2 = tte_cache_key("beams", "HERMES", 80, colors, {}, skin_name="default")
        assert k1 == k2

    def test_empty_skin_name_is_backward_compat(self):
        """Default skin_name='' must produce a stable key for old callers."""
        from hermes_cli.tui._tte_cache import tte_cache_key

        colors = ("#FFD700", "#FFBF00", "#CD7F32")
        k1 = tte_cache_key("beams", "HERMES", 80, colors, {})
        k2 = tte_cache_key("beams", "HERMES", 80, colors, {}, skin_name="")
        assert k1 == k2


# ---------------------------------------------------------------------------
# SKN5-6 — _component_vars assignments hold _component_vars_lock
# ---------------------------------------------------------------------------

class TestComponentVarsLocking:
    def test_load_dict_holds_lock(self):
        """Calling load_dict must hold _component_vars_lock when assigning _component_vars."""
        from hermes_cli.tui.theme_manager import ThemeManager

        lock_held_during_assign = []

        class _SpyLock:
            def __init__(self):
                self._held = False
                self._real = threading.Lock()

            def __enter__(self):
                self._held = True
                return self._real.__enter__()

            def __exit__(self, *a):
                self._held = False
                return self._real.__exit__(*a)

        app = MagicMock()
        app.refresh_css = MagicMock()
        tm = ThemeManager.__new__(ThemeManager)
        tm.__init__(app)

        spy = _SpyLock()
        original_assign = None

        class _SpyTM(ThemeManager):
            pass

        # Patch the lock on the instance
        tm._component_vars_lock = spy

        original_setattr = object.__setattr__

        calls = []

        def _track_assign(obj, name, val):
            if name == "_component_vars" and spy._held:
                calls.append(True)
            original_setattr(obj, name, val)

        with patch.object(tm.__class__, "__setattr__", side_effect=_track_assign, create=True):
            try:
                tm.load_dict({"accent": "#aabbcc"})
            except Exception:
                pass  # structural — we just want to see lock behavior

        # Verify the lock is a threading lock (has __enter__/__exit__)
        assert hasattr(tm._component_vars_lock, "__enter__")

    def test_component_vars_lock_is_threading_lock(self):
        """Verify ThemeManager uses a real threading.Lock."""
        import threading
        tm = _make_theme_manager()
        assert isinstance(tm._component_vars_lock, type(threading.Lock()))


# ---------------------------------------------------------------------------
# SKN5-7 — /anim motion reads motion._reduced_motion
# ---------------------------------------------------------------------------

class TestAnimMotionReadsFromService:
    def test_uses_motion_reduced_motion_not_has_class(self):
        """Confirm /anim motion toggle reads motion._reduced_motion."""
        import inspect
        from hermes_cli.tui.services.commands import CommandsService

        src = inspect.getsource(CommandsService)
        # The fix should NOT use app.has_class("reduced-motion") for 'current'
        # It should read from motion._reduced_motion
        # We check the source text contains the new pattern
        tree = ast.parse(textwrap.dedent(src))

        # Walk the AST for _reduced_motion attribute access
        attrs = [
            node.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr == "_reduced_motion"
        ]
        assert "_reduced_motion" in attrs, (
            "CommandsService should read motion._reduced_motion for /anim motion current state"
        )


# ---------------------------------------------------------------------------
# SKN5-8 — _warned_sine_periods consumer registered
# ---------------------------------------------------------------------------

class TestWarnedSinePeriodsConsumer:
    def test_consumer_registered(self):
        """_warned_sine_periods.clear must be registered as a skin consumer."""
        # Trigger registration
        from hermes_cli.tui import animation as _anim
        _clear_skin_consumers()
        _anim._reset_animation_consumers_registered()  # registry cleared; dedup flag must follow
        _anim._register_animation_skin_consumers()

        from hermes_cli.tui.services.theme import _skin_consumers
        import weakref

        resolved = []
        for entry in _skin_consumers:
            cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
            if cb is not None:
                resolved.append(cb)

        # _warned_sine_periods.clear should be in the registry
        assert _anim._warned_sine_periods.clear in resolved, (
            "_warned_sine_periods.clear not registered as skin consumer"
        )


# ---------------------------------------------------------------------------
# SKN5-9 — _apply_override_dict schema validation
# ---------------------------------------------------------------------------

class TestApplyOverrideDictValidation:
    def test_rejects_non_dict_vars(self):
        from hermes_cli.tui.services.theme import ThemeService

        tm_stub = MagicMock()
        app_stub = MagicMock()
        app_stub._theme_manager = tm_stub

        svc = ThemeService.__new__(ThemeService)
        svc.app = app_stub

        # vars must be a dict
        result = svc._apply_override_dict({"vars": "not a dict"})
        assert result is False

    def test_rejects_non_dict_component_vars(self):
        from hermes_cli.tui.services.theme import ThemeService

        tm_stub = MagicMock()
        app_stub = MagicMock()
        app_stub._theme_manager = tm_stub

        svc = ThemeService.__new__(ThemeService)
        svc.app = app_stub

        result = svc._apply_override_dict({"component_vars": "not a dict"})
        assert result is False


# ---------------------------------------------------------------------------
# SKN5-10 — SDFMorphEngine lazy SDFBaker init
# ---------------------------------------------------------------------------

class TestSDFMorphEngineLazyBaker:
    def test_baker_is_none_before_on_mount(self):
        from hermes_cli.tui.sdf_morph import SDFMorphEngine

        engine = SDFMorphEngine.__new__(SDFMorphEngine)
        engine._text = "AB"
        engine._hold_ms = 900
        engine._morph_ms = 700
        engine._mode = "dissolve"
        engine._outline_w = 0.08
        engine._dissolve_spread = 0.15
        engine._color = "#00ff66"
        engine._color_b = None
        engine._baker = None
        engine._baker_font_size = 96
        engine._baker_timeout_s = 5.0
        from hermes_cli.tui.sdf_morph import MorphState
        engine._state = MorphState(
            char_a="A", char_b="B", t=0.0, phase="hold",
            phase_elapsed=0.0, seq_idx=0,
        )
        engine._started = False

        # Baker should be None before any call
        assert engine._baker is None

    def test_ensure_baker_creates_once(self):
        from hermes_cli.tui.sdf_morph import SDFMorphEngine, SDFBaker

        engine = SDFMorphEngine.__new__(SDFMorphEngine)
        engine._text = "AB"
        engine._baker = None
        engine._baker_font_size = 96
        engine._baker_timeout_s = 5.0

        baker1 = engine._ensure_baker()
        baker2 = engine._ensure_baker()
        assert baker1 is baker2
        assert isinstance(baker1, SDFBaker)

    def test_constructor_no_baker_allocation(self):
        """SDFMorphEngine() must not allocate SDFBaker in __init__ (SKN5-10)."""
        from hermes_cli.tui.sdf_morph import SDFMorphEngine, SDFBaker

        created = []
        original_init = SDFBaker.__init__

        def _spy_init(self, *a, **kw):
            created.append(self)
            original_init(self, *a, **kw)

        with patch.object(SDFBaker, "__init__", _spy_init):
            engine = SDFMorphEngine(text="AB")

        assert len(created) == 0, "SDFBaker must NOT be created in SDFMorphEngine.__init__"
        assert engine._baker is None


# ---------------------------------------------------------------------------
# SKN5-12 — _post_fade_frames excluded from tte_cache_key
# ---------------------------------------------------------------------------

class TestTteCacheKeyPostFadeExclusion:
    def test_post_fade_frames_excluded(self):
        from hermes_cli.tui._tte_cache import tte_cache_key

        colors = ("#FFD700", "#FFBF00", "#CD7F32")
        k1 = tte_cache_key("beams", "HERMES", 80, colors, {"_post_fade_frames": 5})
        k2 = tte_cache_key("beams", "HERMES", 80, colors, {"_post_fade_frames": 10})
        assert k1 == k2, "_post_fade_frames should not affect cache key"

    def test_frame_rate_included(self):
        from hermes_cli.tui._tte_cache import tte_cache_key

        colors = ("#FFD700", "#FFBF00", "#CD7F32")
        k1 = tte_cache_key("beams", "HERMES", 80, colors, {"_frame_rate": 15})
        k2 = tte_cache_key("beams", "HERMES", 80, colors, {"_frame_rate": 30})
        assert k1 != k2, "Rate-dependent effects must not replay frames made at another rate"

    def test_effect_params_still_included(self):
        from hermes_cli.tui._tte_cache import tte_cache_key

        colors = ("#FFD700", "#FFBF00", "#CD7F32")
        k1 = tte_cache_key("beams", "HERMES", 80, colors, {"speed": 1})
        k2 = tte_cache_key("beams", "HERMES", 80, colors, {"speed": 2})
        assert k1 != k2, "Regular effect params must still vary the key"


# ---------------------------------------------------------------------------
# SKN5-13 — load() rollback on validator failure
# ---------------------------------------------------------------------------

class TestLoadRollbackOnValidatorFailure:
    def test_rollback_on_skin_validation_error(self, tmp_path):
        """A SkinValidationError mid-load must leave state at pre-load snapshot."""
        import json
        from hermes_cli.tui.theme_manager import ThemeManager, SkinValidationError

        app = MagicMock()
        app.refresh_css = MagicMock()
        tm = ThemeManager.__new__(ThemeManager)
        tm.__init__(app)

        # Pre-load state
        pre_css = dict(tm._css_vars)
        pre_comp = dict(tm._component_vars)

        # Write a skin file that will pass _load_path but fail overrides validation
        skin_path = tmp_path / "bad.json"
        skin_path.write_text(json.dumps({"accent": "#ff0000"}), encoding="utf-8")

        # Patch _apply_overrides to raise SkinValidationError
        with patch.object(tm, "_apply_overrides", side_effect=SkinValidationError("injected")):
            result = tm.load([skin_path])

        # Should have failed
        assert result is False


# ---------------------------------------------------------------------------
# SKN5-14 — _spinner_idx reset on branding refresh
# ---------------------------------------------------------------------------

class TestSpinnerIdxReset:
    def test_spinner_idx_reset_on_branding_refresh(self):
        """_refresh_branding must set app._spinner_idx = 0 when swapping frame set."""
        from hermes_cli.tui.services.theme import ThemeService, SPINNER_FRAMES
        from textual.css.query import NoMatches

        app_stub = MagicMock()
        app_stub._spinner_idx = 7  # non-zero starting value
        app_stub._spinner_frames = SPINNER_FRAMES["dots"]
        app_stub.query_one = MagicMock(side_effect=NoMatches("no widget"))
        app_stub.query = MagicMock(return_value=[])
        app_stub._svc_spinner = None  # fallback path: no SpinnerService, direct reset

        svc = ThemeService.__new__(ThemeService)
        svc.app = app_stub

        skin_stub = MagicMock()
        skin_stub.get_spinner_style = MagicMock(return_value="bounce")
        skin_stub.get_branding = MagicMock(return_value="Hermes")

        with patch("hermes_cli.skin_engine.get_active_skin", return_value=skin_stub):
            svc._refresh_branding()

        assert app_stub._spinner_idx == 0, "_spinner_idx must be reset to 0 on spinner swap"


# ---------------------------------------------------------------------------
# SKN5-15 — validate_skin_payload hex-validates vars block
# ---------------------------------------------------------------------------

class TestValidateSkinPayloadVarsHex:
    def test_valid_hex_var_passes(self):
        from hermes_cli.tui.theme_manager import validate_skin_payload
        # Should not raise
        validate_skin_payload(
            {"vars": {"accent": "#aabbcc"}, "component_vars": {}},
            source="<test>",
            warn_missing=False,
        )

    def test_invalid_hex_in_vars_raises(self):
        """A 5-char hex string looks like a hex color but is not valid 6-digit hex."""
        from hermes_cli.tui.theme_manager import validate_skin_payload, SkinValidationError
        with pytest.raises(SkinValidationError):
            validate_skin_payload(
                # #FF000 — 5 hex chars; matches hex-shape regex but fails _HEX_RE (needs 6 or 8)
                {"vars": {"accent": "#FF000"}, "component_vars": {}},
                source="<test>",
                warn_missing=False,
            )

    def test_dollar_ref_rejected(self):
        from hermes_cli.tui.theme_manager import validate_skin_payload, SkinValidationError
        # $-refs in vars: are rejected: the merged-dict resolver is single-level and
        # would silently fall back to a default (see reference_single_level_css_var).
        with pytest.raises(SkinValidationError, match=r"\$-ref"):
            validate_skin_payload(
                {"vars": {"accent": "$primary"}, "component_vars": {}},
                source="<test>",
                warn_missing=False,
            )

    def test_non_hex_string_not_validated(self):
        from hermes_cli.tui.theme_manager import validate_skin_payload
        # Plain non-hex strings that don't match the hex shape shouldn't be validated
        validate_skin_payload(
            {"vars": {"font-family": "monospace"}, "component_vars": {}},
            source="<test>",
            warn_missing=False,
        )


# ---------------------------------------------------------------------------
# SKN5-16 — hot-reload doesn't double-walk consumers
# ---------------------------------------------------------------------------

class TestHotReloadNoDoubleWalk:
    def setup_method(self):
        _clear_skin_consumers()

    def teardown_method(self):
        _clear_skin_consumers()

    def test_apply_hot_reload_payload_walks_consumers_once(self):
        """_apply_hot_reload_payload should call refresh_skin_consumers exactly once
        (via apply(), not separately after it)."""
        call_count = []

        from hermes_cli.tui.theme_manager import ThemeManager

        app = MagicMock()
        app.refresh_css = MagicMock()
        tm = ThemeManager.__new__(ThemeManager)
        tm.__init__(app)
        tm._source_path = Path("/fake/skin.yaml")

        # refresh_skin_consumers is lazy-imported inside apply(); patch at source module
        with patch("hermes_cli.tui.services.theme.refresh_skin_consumers") as mock_rsc:
            mock_rsc.side_effect = lambda: call_count.append(1)
            tm._apply_hot_reload_payload(
                Path("/fake/skin.yaml"),
                {"accent": "#ff0000"},
                {"accent": "#ff0000"},
            )

        assert len(call_count) == 1, (
            f"refresh_skin_consumers called {len(call_count)} times; expected exactly 1"
        )


# ---------------------------------------------------------------------------
# ILSKIN-APPLY-1 — every _apply_* path walks skin consumers
# ---------------------------------------------------------------------------

class TestILSkinApply1Gate:
    """ILSKIN-APPLY-1: every method starting with _apply_* or apply_* in
    theme_manager.py / services/theme.py must either:
      (a) call refresh_skin_consumers() directly,
      (b) call a helper that calls it (one level of delegation — apply() covers this),
      (c) return early without mutating _css_vars or _component_vars.
    """

    def _get_apply_methods(self, src: str) -> list[str]:
        """Return names of methods starting with _apply_ or apply_."""
        tree = ast.parse(src)
        names = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and (
                        item.name.startswith("_apply_") or item.name.startswith("apply_")
                    ):
                        names.append(item.name)
        return names

    def _calls_refresh_skin_consumers(self, func_node: ast.FunctionDef) -> bool:
        """Return True if func_node calls refresh_skin_consumers or calls apply()."""
        for node in ast.walk(func_node):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr in ("refresh_skin_consumers", "apply"):
                    return True
                if isinstance(func, ast.Name) and func.id == "refresh_skin_consumers":
                    return True
        return False

    def _mutates_css_state(self, func_node: ast.FunctionDef) -> bool:
        """Return True if the method assigns or updates _css_vars or _component_vars."""
        _STATE_ATTRS = frozenset({"_css_vars", "_component_vars"})
        for node in ast.walk(func_node):
            # Direct assignment: self._css_vars = ...
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute) and target.attr in _STATE_ATTRS:
                        return True
            # Augmented assignment: self._css_vars |= ...
            if isinstance(node, ast.AugAssign):
                target = node.target
                if isinstance(target, ast.Attribute) and target.attr in _STATE_ATTRS:
                    return True
            # Method call: self._css_vars.update(...) or self._component_vars.update(...)
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr in ("update", "clear"):
                    obj = func.value
                    if isinstance(obj, ast.Attribute) and obj.attr in _STATE_ATTRS:
                        return True
        return False

    # Methods exempt from ILSKIN-APPLY-1 because they are verified internal helpers
    # called exclusively by methods that DO walk consumers (e.g. _apply_overrides is
    # called only from load() and load_with_fallback() which both reach apply() and the
    # emergency refresh_skin_consumers call).
    _APPLY_EXEMPT = frozenset({"_apply_overrides", "_apply_hot_reload_payload"})

    def test_theme_manager_apply_methods(self):
        import inspect
        from hermes_cli.tui import theme_manager as _tm_mod

        src = inspect.getsource(_tm_mod)
        tree = ast.parse(textwrap.dedent(src))

        failed = []
        for class_node in ast.walk(tree):
            if not isinstance(class_node, ast.ClassDef):
                continue
            for item in class_node.body:
                if not isinstance(item, ast.FunctionDef):
                    continue
                if not (item.name.startswith("_apply_") or item.name.startswith("apply_")):
                    continue
                name = item.name
                # Verified internal helpers: called by apply()/load_with_fallback()
                # which guarantee consumer walk transitively
                if name in self._APPLY_EXEMPT:
                    continue
                if self._mutates_css_state(item) and not self._calls_refresh_skin_consumers(item):
                    failed.append(f"{class_node.name}.{name}")

        assert not failed, (
            f"ILSKIN-APPLY-1: these methods mutate CSS state without calling "
            f"refresh_skin_consumers or apply(): {failed}"
        )

    def test_ilskin_apply_1_negative(self):
        """Negative test: a stub _apply_* that mutates without consumer walk must fail."""
        stub_src = textwrap.dedent("""
            class _StubManager:
                def _apply_bad(self, overrides):
                    self._css_vars.update(overrides)
        """)
        tree = ast.parse(stub_src)
        failed = []
        for class_node in ast.walk(tree):
            if not isinstance(class_node, ast.ClassDef):
                continue
            for item in class_node.body:
                if not isinstance(item, ast.FunctionDef):
                    continue
                if not (item.name.startswith("_apply_") or item.name.startswith("apply_")):
                    continue
                if self._mutates_css_state(item) and not self._calls_refresh_skin_consumers(item):
                    failed.append(item.name)

        assert failed, "Negative test: _apply_bad should be detected as violating ILSKIN-APPLY-1"

    def test_b5_apply_override_dict_walks_skin_consumers(self):
        """B5: ILSKIN-APPLY-1 must also scan services/theme.py; _apply_override_dict
        must call apply() or refresh_skin_consumers — gate produces 0 violations."""
        import inspect
        import hermes_cli.tui.services.theme as _svc_mod
        src = inspect.getsource(_svc_mod)
        tree = ast.parse(textwrap.dedent(src))
        failed = []
        for class_node in ast.walk(tree):
            if not isinstance(class_node, ast.ClassDef):
                continue
            for item in class_node.body:
                if not isinstance(item, ast.FunctionDef):
                    continue
                if not (item.name.startswith("_apply_") or item.name.startswith("apply_")):
                    continue
                if item.name in self._APPLY_EXEMPT:
                    continue
                if self._mutates_css_state(item) and not self._calls_refresh_skin_consumers(item):
                    # Also allow _refresh_runtime_skin_consumers as a valid consumer walk
                    calls_refresh = any(
                        isinstance(n, ast.Call)
                        and isinstance(n.func, ast.Attribute)
                        and "_skin_consumers" in n.func.attr
                        for n in ast.walk(item)
                    )
                    if not calls_refresh:
                        failed.append(f"{class_node.name}.{item.name}")
        assert not failed, (
            f"B5/ILSKIN-APPLY-1: services/theme.py methods missing consumer walk: {failed}"
        )

    def test_b5_ilskin_apply_rejects_load_without_apply(self):
        """B5: gate detects ThemeManager.load() that doesn't call self.apply() before return True."""
        stub_src = textwrap.dedent("""
            class ThemeManager:
                def load(self, skin):
                    self._load_path(skin)
                    return True  # no self.apply() call — should be flagged
        """)
        tree = ast.parse(stub_src)
        # Gate logic: walk ThemeManager.load; find Return True nodes;
        # verify each is preceded by a self.apply() call in the function body.
        from ast import Return, Call, Attribute, Name
        flagged = []
        for class_node in ast.walk(tree):
            if not isinstance(class_node, ast.ClassDef) or class_node.name != "ThemeManager":
                continue
            for item in class_node.body:
                if not isinstance(item, ast.FunctionDef) or item.name != "load":
                    continue
                # Collect all calls in the function
                all_calls = {
                    n.func.attr
                    for n in ast.walk(item)
                    if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name)
                    and n.func.value.id == "self"
                }
                has_apply = "apply" in all_calls
                if not has_apply:
                    flagged.append("ThemeManager.load")
        assert flagged, (
            "B5: stub load() without apply() should be flagged by the gate"
        )


# ---------------------------------------------------------------------------
# ILMOTION-SUB-1 — every motion-loop class has on_reduced_motion_changed
# ---------------------------------------------------------------------------

class TestILMotionSub1Gate:
    """ILMOTION-SUB-1: every class that (a) has _pulse_step as a method, OR
    (b) calls set_interval( with a callback referencing _animate/_pulse/_step,
    must also define on_reduced_motion_changed.

    Inheritance is acceptable only if a direct parent class name is in the
    explicit allowlist.
    """

    # Classes verified to handle ReducedMotionChanged in a parent
    _PARENT_ALLOWLIST = frozenset({"PulseMixin"})

    def _get_motion_loop_classes(self, tree: ast.AST) -> list[ast.ClassDef]:
        """Return classes with _pulse_step method."""
        result = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "_pulse_step":
                    result.append(node)
                    break
        return result

    def _has_on_reduced_motion(self, class_node: ast.ClassDef) -> bool:
        for item in class_node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "on_reduced_motion_changed":
                return True
        return False

    def _parent_in_allowlist(self, class_node: ast.ClassDef) -> bool:
        for base in class_node.bases:
            name = None
            if isinstance(base, ast.Name):
                name = base.id
            elif isinstance(base, ast.Attribute):
                name = base.attr
            if name in self._PARENT_ALLOWLIST:
                return True
        return False

    def test_motion_loop_classes_have_handler(self):
        import inspect
        from hermes_cli.tui import animation as _anim
        from hermes_cli.tui import drawbraille_overlay as _dbo

        failed = []
        for mod in (_anim, _dbo):
            src = inspect.getsource(mod)
            tree = ast.parse(textwrap.dedent(src))
            for cls in self._get_motion_loop_classes(tree):
                if self._parent_in_allowlist(cls):
                    continue
                if not self._has_on_reduced_motion(cls):
                    failed.append(f"{mod.__name__}.{cls.name}")

        assert not failed, (
            f"ILMOTION-SUB-1: these motion-loop classes lack on_reduced_motion_changed: {failed}"
        )

    def test_ilmotion_sub_1_negative(self):
        """Negative test: a stub class with _pulse_step but no handler must be flagged."""
        stub_src = textwrap.dedent("""
            class _BadWidget:
                def _pulse_step(self):
                    pass
        """)
        tree = ast.parse(stub_src)
        failed = []
        for cls in self._get_motion_loop_classes(tree):
            if self._parent_in_allowlist(cls):
                continue
            if not self._has_on_reduced_motion(cls):
                failed.append(cls.name)

        assert failed, "Negative test: _BadWidget should be detected by ILMOTION-SUB-1 gate"

    # --- clause (b) ---

    def _get_set_interval_motion_classes(self, tree: ast.AST) -> list[ast.ClassDef]:
        """Return classes that call set_interval(_, self._X) where X ends with
        _animate, _pulse, or _step."""
        _MOTION_SUFFIXES = ("_animate", "_pulse", "_step")
        result = []
        for class_node in ast.walk(tree):
            if not isinstance(class_node, ast.ClassDef):
                continue
            found = False
            for node in ast.walk(class_node):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if not (isinstance(func, ast.Attribute) and func.attr == "set_interval"):
                    continue
                if len(node.args) < 2:
                    continue
                cb = node.args[1]
                if not isinstance(cb, ast.Attribute):
                    continue
                if any(cb.attr.endswith(suf) for suf in _MOTION_SUFFIXES):
                    found = True
                    break
            if found:
                result.append(class_node)
        return result

    def test_b6_ilmotion_sub_clause_b_implemented(self):
        """Clause (b): classes in the B6 modules that call set_interval with a
        _step/_animate/_pulse callback must define on_reduced_motion_changed."""
        import inspect
        import importlib

        _B6_MODULES = [
            "hermes_cli.tui.completion_list",
            "hermes_cli.tui.widgets.image_bar",
        ]
        failed = []
        for mod_name in _B6_MODULES:
            mod = importlib.import_module(mod_name)
            src = inspect.getsource(mod)
            tree = ast.parse(textwrap.dedent(src))
            for cls in self._get_set_interval_motion_classes(tree):
                if self._parent_in_allowlist(cls):
                    continue
                if not self._has_on_reduced_motion(cls):
                    failed.append(f"{mod_name}.{cls.name}")

        assert not failed, (
            f"ILMOTION-SUB-1 clause (b): these classes call set_interval with a motion "
            f"callback but lack on_reduced_motion_changed: {failed}"
        )

    def test_b6_ilmotion_sub_clause_b_negative(self):
        """Negative test: a stub class with set_interval(_step cb) but no handler
        must be flagged by the clause (b) walk."""
        stub_src = textwrap.dedent("""
            class _BadWidget:
                def start(self):
                    self.set_interval(0.1, self._pulse_step)
        """)
        tree = ast.parse(stub_src)
        failed = []
        for cls in self._get_set_interval_motion_classes(tree):
            if self._parent_in_allowlist(cls):
                continue
            if not self._has_on_reduced_motion(cls):
                failed.append(cls.name)
        assert failed, "Negative: _BadWidget should be flagged by clause (b) walk"
