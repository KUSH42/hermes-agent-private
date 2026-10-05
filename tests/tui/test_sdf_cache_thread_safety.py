"""TAUD-11: SDF cache thread safety and env-var unification tests.

Tests:
  ANIM-1: _noise_grid lru_cache thread-safety and eviction
  ANIM-2: reset_sdf_failure flag clearing
  ANIM-3: is_truthy_env semantics and cache module agreement
  ANIM-4: reset_refresh_flag / schedule_refresh idempotency
"""
from __future__ import annotations

import os
import threading
import unittest
from unittest.mock import patch, MagicMock


class TestAnim1NoiseLruCache(unittest.TestCase):
    """ANIM-1: _noise_grid uses lru_cache — thread-safe and eviction-bounded."""

    def setUp(self):
        from hermes_cli.tui.sdf_morph import _noise_grid
        _noise_grid.cache_clear()

    def tearDown(self):
        from hermes_cli.tui.sdf_morph import _noise_grid
        _noise_grid.cache_clear()

    def test_noise_grid_thread_safe_under_concurrent_access(self):
        """4 threads each calling _noise_grid 100× produce valid float32 arrays (no exception)."""
        from hermes_cli.tui.sdf_morph import _noise_grid
        import numpy as np

        errors = []

        def worker():
            try:
                for _ in range(100):
                    result = _noise_grid(50, 14, 0.02)
                    assert isinstance(result, np.ndarray), "Expected ndarray"
                    assert result.shape == (14, 50), f"Wrong shape: {result.shape}"
                    assert result.dtype == np.float32, f"Wrong dtype: {result.dtype}"
                    assert -1.0 <= result.min() and result.max() <= 1.0, "Values out of [-1, 1]"
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual([], errors, f"Thread errors: {errors}")

    def test_noise_grid_lru_eviction(self):
        """Calling with 250 distinct t_q values stays within maxsize=200."""
        from hermes_cli.tui.sdf_morph import _noise_grid

        for i in range(250):
            t_q = round(i * 0.02, 10)
            _noise_grid(50, 14, t_q)

        info = _noise_grid.cache_info()
        self.assertLessEqual(info.currsize, 200)

    def test_noise_grid_returns_same_array_on_repeated_call(self):
        """Same args return the is-identical cached object (cache hit)."""
        from hermes_cli.tui.sdf_morph import _noise_grid

        result_a = _noise_grid(50, 14, 0.04)
        result_b = _noise_grid(50, 14, 0.04)
        self.assertIs(result_a, result_b)


class TestAnim2ResetSdfFailure(unittest.TestCase):
    """ANIM-2: reset_sdf_failure clears the failure flag and allows SDF engine creation."""

    def _make_orchestrator(self):
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        overlay = MagicMock()
        overlay.animation = "dna"
        overlay.gradient = False
        return AnimOrchestrator(overlay)

    def test_reset_sdf_failure_clears_flag(self):
        """After setting failure, reset_sdf_failure brings both fields back to clean state."""
        orch = self._make_orchestrator()
        orch._sdf_permanently_failed = True
        orch._sdf_failure_reason = "timeout"

        orch.reset_sdf_failure()

        self.assertFalse(orch._sdf_permanently_failed)
        self.assertIsNone(orch._sdf_failure_reason)

    def test_skin_reload_resets_sdf_failure_allows_engine_creation(self):
        """After reset, get_sdf_engine creates an SDFMorphEngine (not the fallback path)."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator, AnimParams
        from unittest.mock import patch as _patch, MagicMock as _MM

        overlay = MagicMock()
        overlay.animation = "sdf_morph"
        overlay.gradient = False
        orch = AnimOrchestrator(overlay)
        orch._sdf_permanently_failed = True

        orch.reset_sdf_failure()

        # Build minimal params
        params = AnimParams(
            width=100, height=56, dt=1 / 15,
            sdf_text="HE",
            sdf_hold_ms=900.0,
            sdf_morph_ms=700.0,
            sdf_render_mode="dissolve",
            sdf_outline_width=0.08,
            sdf_dissolve_spread=0.15,
            sdf_font_size=96,
        )

        engine = orch.get_sdf_engine(params, cfg=None,
                                      resolved_color="#00ff66",
                                      resolved_color_b=None)

        self.assertEqual(type(engine).__name__, "SDFMorphEngine")


class TestAnim3TruthyEnv(unittest.TestCase):
    """ANIM-3: is_truthy_env semantics and agreement across cache modules."""

    def _set_env(self, name: str, value: str):
        os.environ[name] = value

    def _clear_env(self, name: str):
        os.environ.pop(name, None)

    def tearDown(self):
        for name in ("HERMES_NO_CACHE", "HERMES_TTE_NO_CACHE"):
            self._clear_env(name)

    def test_truthy_env_returns_true_for_truthy_values(self):
        """1, true, yes, on (and uppercase) all return True."""
        from hermes_cli.tui._env import is_truthy_env

        for val in ("1", "true", "yes", "on", "TRUE", "ON"):
            self._set_env("HERMES_NO_CACHE", val)
            self.assertTrue(
                is_truthy_env("HERMES_NO_CACHE"),
                f"Expected True for value={val!r}",
            )

    def test_truthy_env_returns_false_for_falsy_values(self):
        """Empty string, 0, false, no, off all return False.

        Guards against old `not in ('', '0')` bug where 'false' was treated as True.
        """
        from hermes_cli.tui._env import is_truthy_env

        for val in ("", "0", "false", "no", "off"):
            self._set_env("HERMES_NO_CACHE", val)
            self.assertFalse(
                is_truthy_env("HERMES_NO_CACHE"),
                f"Expected False for value={val!r}",
            )

    def test_three_cache_modules_agree_on_truthy_env(self):
        """Banner data and geo cache modules agree on HERMES_NO_CACHE=true/false."""
        import importlib

        # Force reimport to pick up env changes
        import hermes_cli.tui._banner_data_cache as bdc
        import hermes_cli.tui._banner_geo_cache as bgc

        self._set_env("HERMES_NO_CACHE", "true")
        # Reload to re-evaluate module-level state (is_truthy_env is called at call time, not import)
        self.assertTrue(bdc.is_cache_disabled(), "banner_data: expected True for 'true'")
        self.assertTrue(bgc.is_cache_disabled(), "banner_geo: expected True for 'true'")

        self._set_env("HERMES_NO_CACHE", "false")
        self.assertFalse(bdc.is_cache_disabled(), "banner_data: expected False for 'false'")
        self.assertFalse(bgc.is_cache_disabled(), "banner_geo: expected False for 'false'")


class TestAnim4ResetRefreshFlag(unittest.TestCase):
    """ANIM-4: reset_refresh_flag allows schedule_refresh to spawn a second thread."""

    def tearDown(self):
        # Ensure _refresh_started is cleared after each test
        from hermes_cli.tui import _banner_data_cache as bdc
        bdc._refresh_started.clear()

    def test_reset_refresh_flag_allows_re_schedule(self):
        """schedule_refresh → reset_refresh_flag → schedule_refresh spawns Thread twice."""
        from hermes_cli.tui import _banner_data_cache as bdc

        bdc._refresh_started.clear()
        thread_calls = []

        def fake_thread(*args, **kwargs):
            mock_t = MagicMock()
            thread_calls.append(kwargs)
            return mock_t

        with patch("hermes_cli.tui._banner_data_cache.threading.Thread",
                   side_effect=fake_thread) as mock_thread_cls:
            bdc.schedule_refresh()
            bdc.reset_refresh_flag()
            bdc.schedule_refresh()

        self.assertEqual(mock_thread_cls.call_count, 2)

    def test_refresh_flag_idempotent_without_reset(self):
        """Calling schedule_refresh twice without reset spawns Thread exactly once."""
        from hermes_cli.tui import _banner_data_cache as bdc

        bdc._refresh_started.clear()

        with patch("hermes_cli.tui._banner_data_cache.threading.Thread") as mock_thread_cls:
            mock_thread_cls.return_value = MagicMock()
            bdc.schedule_refresh()
            bdc.schedule_refresh()

        self.assertEqual(mock_thread_cls.call_count, 1)


if __name__ == "__main__":
    unittest.main()
