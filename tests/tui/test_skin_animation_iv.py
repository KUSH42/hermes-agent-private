"""Tests for Spec 28 — Skin/Animation IV: SKN4-1..14.

Covers hot-reload registry coverage, cursor safety, frame-rate parity,
WeakMethod registry, geo cache key, SDF atomic swap, engine on_mount,
module-load registration, live ENGINE_META, single file read,
_warned_no_app rebind, and _rich_to_hex caching.
"""
from __future__ import annotations

import ast
import gc
import pathlib
import threading
from unittest.mock import MagicMock, patch, call
import pytest


# ---------------------------------------------------------------------------
# SKN4-1: hot-reload paths walk the skin-consumer registry
# ---------------------------------------------------------------------------

class TestSKN4_1:
    """check_for_changes and _apply_hot_reload_payload must walk _skin_consumers."""

    def test_check_for_changes_walks_registry(self, tmp_path):
        """check_for_changes success branch calls apply(), which walks the consumer registry."""
        from hermes_cli.tui.theme_manager import ThemeManager
        import threading

        skin_file = tmp_path / "skin.md"
        skin_file.write_text("# skin\n", encoding="utf-8")

        tm = ThemeManager.__new__(ThemeManager)
        tm._source_path = skin_file
        tm._source_mtime_ns = 0
        tm._source_digest = b""
        tm._css_vars = {}
        tm._component_vars = {}
        tm._skin_overrides = {}
        tm._watcher_stop = threading.Event()
        tm._watcher_interval_s = 1.0
        tm._watcher_thread = None
        tm._app = None
        tm._source_lock = threading.Lock()  # set in ThemeManager.__init__ (L-8/S-6)
        tm._component_vars_lock = threading.Lock()  # set in ThemeManager.__init__ (H-4)

        stat_result = MagicMock()
        stat_result.st_mtime_ns = 999999

        original_stat = pathlib.Path.stat

        def fake_stat(self_path, *a, **kw):
            if self_path == skin_file:
                return stat_result
            return original_stat(self_path, *a, **kw)

        # SKN5-2: apply() owns the consumer walk; hot reload must reach it exactly once.
        with patch.object(tm, "_load_path"), \
             patch.object(tm, "apply", return_value=True) as mock_apply, \
             patch("pathlib.Path.stat", fake_stat):
            result = tm.check_for_changes()

        assert result is True
        mock_apply.assert_called_once()

    def test_apply_hot_reload_payload_walks_registry(self, tmp_path):
        """_apply_hot_reload_payload calls apply(), which walks the consumer registry."""
        from hermes_cli.tui.theme_manager import ThemeManager
        import threading

        skin_file = tmp_path / "skin.md"
        skin_file.write_text("# skin\n", encoding="utf-8")

        tm = ThemeManager.__new__(ThemeManager)
        tm._source_path = skin_file
        tm._source_mtime_ns = 0
        tm._source_digest = b""
        tm._css_vars = {}
        tm._component_vars = {}
        tm._skin_overrides = {}
        tm._watcher_stop = threading.Event()
        tm._watcher_interval_s = 1.0
        tm._watcher_thread = None
        tm._app = None
        tm._source_lock = threading.Lock()  # set in ThemeManager.__init__ (L-8/S-6)
        tm._component_vars_lock = threading.Lock()  # set in ThemeManager.__init__ (H-4)

        # SKN5-16: apply() owns the consumer walk; the payload path must reach it exactly once.
        with patch.object(tm, "apply", return_value=True) as mock_apply, \
             patch("hermes_cli.tui.theme_manager._defaults_as_strs", return_value={}):
            tm._apply_hot_reload_payload(skin_file, {"accent": "#ff0000"}, {})

        mock_apply.assert_called_once()

    def test_hot_reload_refreshes_drawbraille_resolved_hex(self):
        """After refresh_skin_consumers, registered consumer is called."""
        from hermes_cli.tui.services.theme import (
            register_skin_consumer,
            unregister_skin_consumer,
            refresh_skin_consumers,
        )

        consumer_calls = []

        def consumer():
            consumer_calls.append(1)

        register_skin_consumer(consumer)
        try:
            refresh_skin_consumers()
            assert len(consumer_calls) >= 1
        finally:
            unregister_skin_consumer(consumer)


# ---------------------------------------------------------------------------
# SKN4-2: _apply_override_dict schedules skin consumer refresh
# ---------------------------------------------------------------------------

class TestSKN4_2:
    """_apply_override_dict must schedule _refresh_runtime_skin_consumers."""

    def _make_service(self):
        from hermes_cli.tui.services.theme import ThemeService
        app = MagicMock()
        app._theme_manager = MagicMock()
        svc = ThemeService.__new__(ThemeService)
        svc.app = app  # AppService stores as .app not ._app
        return svc, app

    def test_apply_override_dict_schedules_refresh(self):
        svc, app = self._make_service()
        with patch.object(svc, "_refresh_runtime_skin_consumers") as mock_refresh:
            svc._apply_override_dict({"vars": {"accent": "#000000"}})
        mock_refresh.assert_called_once()

    def test_apply_override_dict_calls_tm_apply(self):
        svc, app = self._make_service()
        with patch.object(svc, "_refresh_runtime_skin_consumers"):
            svc._apply_override_dict({"vars": {"accent": "#000000"}})
        app._theme_manager.apply.assert_called_once()


# ---------------------------------------------------------------------------
# SKN4-3: sdf_splash cursor inside try
# ---------------------------------------------------------------------------

class TestSKN4_3:
    """Cursor hide must be inside the try block."""

    def test_sdf_splash_no_hide_on_construction_failure(self):
        """If SDFMorphEngine raises before try block, no hide-cursor emitted."""
        # Verify the source: hide-cursor must be INSIDE the try
        import inspect
        from hermes_cli.tui import sdf_splash as _mod
        src = inspect.getsource(_mod.run_sdf_splash)
        # Find try block and hide-cursor relative positions
        try_pos = src.find("try:")
        hide_pos = src.find("\\x1b[?25l")
        if hide_pos == -1:
            # escaped in source
            hide_pos = src.find("?25l")
        # hide-cursor must appear after try:
        assert try_pos != -1, "try block not found in run_sdf_splash"
        assert hide_pos != -1, "hide-cursor escape not found"
        assert hide_pos > try_pos, (
            "SKN4-3: hide-cursor write must be INSIDE the try block "
            f"(try at {try_pos}, hide at {hide_pos})"
        )

    def test_sdf_splash_show_cursor_after_loop_failure(self):
        """Verify that finally block contains show-cursor after hide-cursor."""
        import inspect
        from hermes_cli.tui import sdf_splash as _mod
        src = inspect.getsource(_mod.run_sdf_splash)
        finally_pos = src.find("finally:")
        show_pos = src.find("?25h")
        assert finally_pos != -1, "finally block not found"
        assert show_pos != -1, "show-cursor escape not found"
        assert show_pos > finally_pos, (
            "SKN4-3: show-cursor must be in finally block"
        )


# ---------------------------------------------------------------------------
# SKN4-4: _make_engine calls on_mount
# ---------------------------------------------------------------------------

class TestSKN4_4:
    """_make_engine helper calls on_mount on engines that define it."""

    def _make_orchestrator(self):
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        overlay = MagicMock()
        overlay.animation = "dna"
        overlay.gradient = False
        orch = AnimOrchestrator.__new__(AnimOrchestrator)
        orch._overlay = overlay
        orch._current_engine_instance = None
        orch._current_engine_key = ""
        orch._carousel_engines = []
        orch._carousel_idx = 0
        orch._carousel_last_switch = 0.0
        orch._carousel_crossfade = None
        orch._carousel_key = ""
        orch._external_trail = None
        orch._sdf_engine = None
        orch._sdf_warmup_instance = None
        orch._sdf_crossfade = None
        orch._sdf_baker_was_ready = False
        orch._sdf_permanently_failed = False
        orch._sdf_failure_reason = None
        return orch

    def test_make_engine_calls_on_mount(self):
        orch = self._make_orchestrator()
        on_mount_called = []

        class StubEngine:
            def on_mount(self, overlay):
                on_mount_called.append(overlay)

            def next_frame(self, *a, **kw):
                return ""

        from hermes_cli.tui.anim_engines import ENGINES
        from hermes_cli.tui.anim_engines.registry import _RAW_ENGINE_META
        ENGINES["_test_skn4_4"] = StubEngine
        _RAW_ENGINE_META["_test_skn4_4"] = {"category": "Classic", "desc": "test"}
        try:
            inst = orch._make_engine("_test_skn4_4")
            assert len(on_mount_called) == 1
            assert on_mount_called[0] is orch._overlay
        finally:
            del ENGINES["_test_skn4_4"]
            del _RAW_ENGINE_META["_test_skn4_4"]

    def test_make_engine_swallows_on_mount_exception(self):
        orch = self._make_orchestrator()

        class BrokenEngine:
            def on_mount(self, overlay):
                raise RuntimeError("boom")

            def next_frame(self, *a, **kw):
                return ""

        from hermes_cli.tui.anim_engines import ENGINES
        from hermes_cli.tui.anim_engines.registry import _RAW_ENGINE_META
        ENGINES["_test_skn4_4b"] = BrokenEngine
        _RAW_ENGINE_META["_test_skn4_4b"] = {"category": "Classic", "desc": "test"}
        try:
            with patch("hermes_cli.tui.anim_orchestrator._log") as mock_log:
                inst = orch._make_engine("_test_skn4_4b")  # must not raise
            assert isinstance(inst, BrokenEngine)
            mock_log.warning.assert_called_once()
        finally:
            del ENGINES["_test_skn4_4b"]
            del _RAW_ENGINE_META["_test_skn4_4b"]


# ---------------------------------------------------------------------------
# SKN4-5: run_effect honours _frame_rate
# ---------------------------------------------------------------------------

class TestSKN4_5:
    """run_effect must read _frame_rate from params and set tc.frame_rate."""

    def test_run_effect_honours_frame_rate(self):
        tc = MagicMock()
        tc.frame_rate = None

        effect = MagicMock()
        effect.terminal_config = tc
        effect.terminal_output.return_value.__enter__ = lambda s: MagicMock()
        effect.terminal_output.return_value.__exit__ = lambda s, *a: False
        effect.__iter__ = lambda self: iter([])

        with patch("hermes_cli.tui.tte_runner.resolve_effect", return_value=("mod", "Cls")), \
             patch("hermes_cli.tui.tte_runner._get_tte_module") as mock_mod, \
             patch("hermes_cli.tui.tte_runner._apply_effect_params", return_value=False):
            cls_mock = MagicMock(return_value=effect)
            mod_obj = MagicMock()
            mod_obj.Cls = cls_mock
            mock_mod.return_value = mod_obj

            skin = MagicMock()
            skin.get_color = lambda key, default: default
            from hermes_cli.tui import tte_runner
            tte_runner.run_effect("matrix", "x", skin=skin, params={"_frame_rate": 8})

        assert tc.frame_rate == 8

    def test_run_effect_default_frame_rate_zero(self):
        """ANM audit safety-floor: run_effect floors _frame_rate=0 to 30 fps.

        Unlike iter_frames (which is consumer-paced and CAN honour 0 as
        "as-fast-as-the-consumer-asks"), run_effect drives the terminal_output
        loop directly — 0 fps would emit 100k+ near-identical ticks and pin a
        core. The floor is enforced in tte_runner.run_effect with a WARNING.
        Original SKN4-5 test asserted honour-0; that contract was retired by
        the ANM audit.
        """
        tc = MagicMock()
        tc.frame_rate = None

        effect = MagicMock()
        effect.terminal_config = tc
        effect.terminal_output.return_value.__enter__ = lambda s: MagicMock()
        effect.terminal_output.return_value.__exit__ = lambda s, *a: False
        effect.__iter__ = lambda self: iter([])

        with patch("hermes_cli.tui.tte_runner.resolve_effect", return_value=("mod", "Cls")), \
             patch("hermes_cli.tui.tte_runner._get_tte_module") as mock_mod, \
             patch("hermes_cli.tui.tte_runner._apply_effect_params", return_value=False):
            cls_mock = MagicMock(return_value=effect)
            mod_obj = MagicMock()
            mod_obj.Cls = cls_mock
            mock_mod.return_value = mod_obj

            skin = MagicMock()
            skin.get_color = lambda key, default: default
            from hermes_cli.tui import tte_runner
            tte_runner.run_effect("matrix", "x", skin=skin, params={"_frame_rate": 0})

        # ANM safety-floor: 0 is replaced with 30 to prevent pinning a core.
        assert tc.frame_rate == 30


# ---------------------------------------------------------------------------
# SKN4-6: WeakMethod registry
# ---------------------------------------------------------------------------

class TestSKN4_6:
    """Bound methods stored as WeakMethod; GC'd widgets don't raise errors."""

    def test_skin_consumer_weakmethod_drops_dead_widget(self):
        """GC'd widget's bound method is skipped without error."""
        from hermes_cli.tui.services.theme import (
            register_skin_consumer,
            unregister_skin_consumer,
            refresh_skin_consumers,
            _skin_consumers,
        )
        import weakref

        class Widget:
            def refresh_skin(self):
                pass

        w = Widget()
        register_skin_consumer(w.refresh_skin)

        # Verify it was stored as WeakMethod
        found_wm = any(isinstance(e, weakref.WeakMethod) for e in _skin_consumers)
        assert found_wm

        # Drop widget, force GC
        del w
        gc.collect()

        # refresh_skin_consumers must not raise
        refresh_skin_consumers()  # should silently skip the dead entry

    def test_skin_consumer_module_callable_strong_ref(self):
        """Module-level callables stored strongly; not affected by GC."""
        from hermes_cli.tui.services.theme import (
            register_skin_consumer,
            unregister_skin_consumer,
            _skin_consumers,
        )
        import weakref

        def my_consumer():
            pass

        register_skin_consumer(my_consumer)
        try:
            gc.collect()
            # Module-level callable should still be callable
            found = any(
                (e() if isinstance(e, weakref.WeakMethod) else e) is my_consumer
                for e in _skin_consumers
            )
            assert found
        finally:
            unregister_skin_consumer(my_consumer)


# ---------------------------------------------------------------------------
# SKN4-7: geo_cache_key combined hash
# ---------------------------------------------------------------------------

class TestSKN4_7:
    """geo_cache_key includes css_vars so palette changes invalidate the cache."""

    def test_geo_cache_key_invalidates_on_css_var_change(self):
        from hermes_cli.tui._banner_geo_cache import geo_cache_key
        k1 = geo_cache_key(100, "hermes", True, True, css_vars={"accent": "#ff0000"})
        k2 = geo_cache_key(100, "hermes", True, True, css_vars={"accent": "#00ff00"})
        assert k1 != k2

    def test_geo_cache_key_stable_for_equal_inputs(self):
        from hermes_cli.tui._banner_geo_cache import geo_cache_key
        kwargs = dict(
            panel_width=100,
            skin_name="hermes",
            wide_layout=True,
            tall_layout=True,
            css_vars={"accent": "#aabbcc"},
            component_vars={"cursor-color": "#ffffff"},
        )
        k1 = geo_cache_key(**kwargs)
        k2 = geo_cache_key(**kwargs)
        assert k1 == k2


# ---------------------------------------------------------------------------
# SKN4-8: AST gate — no patch.object on _rgb_cached directly
# ---------------------------------------------------------------------------

class TestSKN4_8:
    """AST gate flags direct patch.object(_, '_rgb_cached') patterns."""

    def _scan_for_forbidden_patch(self, src: str) -> bool:
        """Return True if src contains forbidden patch.object on lru-cached func."""
        if '"_rgb_cached"' not in src and "'_rgb_cached'" not in src:
            return False
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr == "object"):
                continue
            if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                if node.args[1].value in ("_rgb_cached", "_get_sine_table_cached"):
                    return True
        return False

    def test_no_patch_object_on_lru_cached_funcs(self):
        """Gate flags positive fixture and passes negative fixture."""
        fixtures_dir = pathlib.Path(__file__).parent / "fixtures"

        bad_file = fixtures_dir / "bad_patch_lru_cached.py"
        good_file = fixtures_dir / "good_patch_lru_cached.py"

        assert bad_file.exists(), f"Missing fixture: {bad_file}"
        assert good_file.exists(), f"Missing fixture: {good_file}"

        assert self._scan_for_forbidden_patch(bad_file.read_text()), \
            "Gate should flag bad_patch_lru_cached.py"
        assert not self._scan_for_forbidden_patch(good_file.read_text()), \
            "Gate should NOT flag good_patch_lru_cached.py"


# ---------------------------------------------------------------------------
# SKN4-9: SDFBaker atomic swap
# ---------------------------------------------------------------------------

class TestSKN4_9:
    """SDFBaker.bake performs atomic dict swap; get() is thread-safe."""

    def test_sdf_baker_atomic_swap(self):
        """After bake, self._cache is a new dict (not mutated in place)."""
        try:
            from hermes_cli.tui.sdf_morph import SDFBaker
        except ImportError:
            pytest.skip("sdf_morph requires PIL/numpy")

        baker = SDFBaker.__new__(SDFBaker)
        baker._resolution = 16
        baker._font_size = 16
        baker._timeout_s = 5.0
        baker._cache = {}
        initial_id = id(baker._cache)
        baker.ready = threading.Event()
        baker.failed = threading.Event()
        baker._start_time = 0.0
        baker._bake_lock = threading.Lock()  # instance lock set in __init__ (H-AN-3)

        with patch.object(baker, "_bake_char", return_value=MagicMock()):
            baker.bake("A")

        # After bake, _cache should be a new dict object (atomic swap)
        assert id(baker._cache) != initial_id

    def test_sdf_baker_concurrent_get_no_keyerror(self):
        """get() on a dict being atomically swapped doesn't raise KeyError."""
        try:
            from hermes_cli.tui.sdf_morph import SDFBaker
        except ImportError:
            pytest.skip("sdf_morph requires PIL/numpy")

        baker = SDFBaker.__new__(SDFBaker)
        baker._resolution = 16
        baker._font_size = 16
        baker._timeout_s = 5.0
        baker._cache = {"A": MagicMock()}
        baker.ready = threading.Event()
        baker.failed = threading.Event()
        baker._start_time = 0.0

        errors = []

        def reader():
            for _ in range(200):
                try:
                    _ = baker._cache.get("A")
                except Exception as e:
                    errors.append(e)

        def writer():
            for _ in range(100):
                new = dict(baker._cache)
                new["A"] = MagicMock()
                baker._cache = new

        t_r = threading.Thread(target=reader)
        t_w = threading.Thread(target=writer)
        t_r.start()
        t_w.start()
        t_r.join(timeout=5)
        t_w.join(timeout=5)

        assert not errors, f"Thread safety errors: {errors}"


# ---------------------------------------------------------------------------
# SKN4-10: animation registers at module load
# ---------------------------------------------------------------------------

class TestSKN4_10:
    """_register_animation_skin_consumers runs at animation module load."""

    def test_animation_registers_on_import(self):
        """After importing animation, _clear_sine_table_cached is in _skin_consumers.

        M-STA-8: _clear_rgb_cached intentionally deregistered (cache is
        skin-invariant). Use _clear_sine_table_cached as the canary that
        proves _register_animation_skin_consumers still runs.
        """
        import weakref
        import importlib

        # Ensure animation is imported and registration ran
        import hermes_cli.tui.animation as anim_mod
        # Force re-registration to handle test isolation
        anim_mod._register_animation_skin_consumers()

        from hermes_cli.tui.services.theme import _skin_consumers
        resolved = []
        for entry in _skin_consumers:
            cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
            if cb is not None:
                resolved.append(cb)

        assert anim_mod._clear_sine_table_cached in resolved, \
            "_clear_sine_table_cached should be registered after animation import"
        assert anim_mod._clear_rgb_cached not in resolved, \
            "M-STA-8: _clear_rgb_cached must NOT be registered (skin-invariant cache)"

    def test_refresh_does_not_reimport_animation(self):
        """_do_refresh_runtime_skin_consumers no longer calls _register_animation_skin_consumers."""
        # Verify via source code inspection: _register_animation_skin_consumers
        # must NOT appear in _do_refresh_runtime_skin_consumers body
        import inspect
        from hermes_cli.tui.services.theme import ThemeService
        src = inspect.getsource(ThemeService._do_refresh_runtime_skin_consumers)
        assert "_register_animation_skin_consumers" not in src, (
            "SKN4-10: _do_refresh_runtime_skin_consumers must not call "
            "_register_animation_skin_consumers (moved to module load)"
        )


# ---------------------------------------------------------------------------
# SKN4-11: _LiveEngineMeta picks up post-import engines
# ---------------------------------------------------------------------------

class TestSKN4_11:
    """ENGINE_META reflects post-import ENGINES mutations."""

    def test_engine_meta_picks_up_post_import_engines(self):
        from hermes_cli.tui.anim_engines import ENGINES
        from hermes_cli.tui.anim_engines.registry import ENGINE_META, _RAW_ENGINE_META

        class StubEng:
            def next_frame(self, *a, **kw):
                return ""

        ENGINES["_test_stub_skn4_11"] = StubEng
        _RAW_ENGINE_META["_test_stub_skn4_11"] = {"category": "Classic", "desc": "stub"}
        try:
            assert "_test_stub_skn4_11" in ENGINE_META
            assert ENGINE_META.get("_test_stub_skn4_11", {}).get("category") == "Classic"
        finally:
            del ENGINES["_test_stub_skn4_11"]
            del _RAW_ENGINE_META["_test_stub_skn4_11"]

    def test_animeng_1_gate(self):
        """All entries in ENGINES must have metadata in _RAW_ENGINE_META."""
        from hermes_cli.tui.anim_engines import ENGINES
        from hermes_cli.tui.anim_engines.registry import _RAW_ENGINE_META
        missing = set(ENGINES) - set(_RAW_ENGINE_META)
        assert not missing, f"ANIMENG-1: engines without metadata: {missing}"


# ---------------------------------------------------------------------------
# SKN4-12: _load_path reads file bytes for digest (single explicit read)
# ---------------------------------------------------------------------------

class TestSKN4_12:
    """_load_path calls read_bytes explicitly for digest (SKN4-12 fix verified via source)."""

    def test_load_path_reads_file_once(self, tmp_path):
        """_load_path contains raw_bytes = path.read_bytes() for digest computation."""
        import inspect
        from hermes_cli.tui.theme_manager import ThemeManager
        src = inspect.getsource(ThemeManager._load_path)
        # The fix: raw_bytes = path.read_bytes() appears before load_skin_full
        assert "raw_bytes" in src, "SKN4-12: raw_bytes variable must exist in _load_path"
        assert "read_bytes()" in src, "SKN4-12: path.read_bytes() must be called in _load_path"
        # Verify raw_bytes is used for digest (not a separate path.read_bytes)
        assert "sha256(raw_bytes)" in src, "SKN4-12: digest must use raw_bytes, not re-read"


# ---------------------------------------------------------------------------
# SKN4-13: _warned_no_app resets on rebind
# ---------------------------------------------------------------------------

class TestSKN4_13:
    """_set_app resets _warned_no_app on None→real and real→None transitions."""

    def test_warned_no_app_resets_on_rebind(self):
        from hermes_cli.tui.character_pacer import CharacterPacer

        def fake_on_reveal(chars):
            pass

        pacer = CharacterPacer(cps=10, on_reveal=fake_on_reveal, app=None)
        # First None state — warning fires on feed
        pacer.feed("x")
        assert pacer._warned_no_app is True

        # Bind to a real app — warning should reset
        fake_app = MagicMock()
        fake_app.set_interval = MagicMock(return_value=MagicMock())
        pacer._set_app(fake_app)
        assert pacer._warned_no_app is False

        # Back to None — warning flag reset
        pacer._set_app(None)
        assert pacer._warned_no_app is False
        # Should re-warn on next feed
        pacer.feed("y")
        assert pacer._warned_no_app is True


# ---------------------------------------------------------------------------
# SKN4-14: _rich_to_hex is cached
# ---------------------------------------------------------------------------

class TestSKN4_14:
    """_rich_to_hex calls the Rich parser at most once per unique input."""

    def test_rich_to_hex_cached_across_calls(self):
        from hermes_cli.tui import color_utils

        # Clear the cache first
        color_utils._rich_to_hex.cache_clear()

        # Call twice with same input; second call should be a cache hit
        r1 = color_utils._rich_to_hex("red")
        info_after_first = color_utils._rich_to_hex.cache_info()
        r2 = color_utils._rich_to_hex("red")
        info_after_second = color_utils._rich_to_hex.cache_info()

        assert r1 == r2
        # After two calls with same arg, hits should be at least 1
        assert info_after_second.hits >= 1

    def test_rich_to_hex_has_lru_cache(self):
        """_rich_to_hex must be decorated with lru_cache."""
        from hermes_cli.tui import color_utils
        # lru_cache adds cache_info method
        assert hasattr(color_utils._rich_to_hex, "cache_info"), \
            "_rich_to_hex must have cache_info (requires lru_cache)"
        assert hasattr(color_utils._rich_to_hex, "cache_clear"), \
            "_rich_to_hex must have cache_clear (requires lru_cache)"
