"""AUD-J — animation + color + hygiene fixes.

Covers M-STA-1, M-STA-3, M-STA-4, M-STA-5, M-STA-7, M-STA-8, M-HY-1,
M-HY-2, M-HY-3, M-HY-4, M-HY-7. Total: 29 tests.
"""
from __future__ import annotations

import logging
import pathlib
import re
import time
import weakref
from unittest.mock import MagicMock, PropertyMock, patch

import pytest


# ---------------------------------------------------------------------------
# M-STA-1 — lerp_color_oklab endpoint-exact
# ---------------------------------------------------------------------------

class TestLerpOklabEndpoints:
    def test_lerp_oklab_t0_returns_a_exact(self) -> None:
        from hermes_cli.tui.animation import lerp_color_oklab
        assert lerp_color_oklab("#ff0000", "#0000ff", 0.0) == "#ff0000"

    def test_lerp_oklab_t1_returns_b_exact(self) -> None:
        from hermes_cli.tui.animation import lerp_color_oklab
        assert lerp_color_oklab("#ff0000", "#0000ff", 1.0) == "#0000ff"

    def test_lerp_oklab_midpoint_differs_from_endpoints(self) -> None:
        from hermes_cli.tui.animation import lerp_color_oklab
        mid = lerp_color_oklab("#ff0000", "#0000ff", 0.5)
        assert mid != "#ff0000"
        assert mid != "#0000ff"

    def test_lerp_oklab_negative_t_clamps_to_a(self) -> None:
        from hermes_cli.tui.animation import lerp_color_oklab
        assert lerp_color_oklab("#ff0000", "#0000ff", -0.1) == "#ff0000"


# ---------------------------------------------------------------------------
# M-STA-3 — 3-digit hex shorthand warning
# ---------------------------------------------------------------------------

class TestShortHexResolveDiagnostic:
    def _make_app(self, raw_value: str) -> object:
        app = MagicMock()
        app.get_css_variables = MagicMock(return_value={"foo": raw_value})
        return app

    def test_resolve_short_hex_raw_logs_warning(self) -> None:
        from hermes_cli.tui import color_utils
        app = self._make_app("#abc")
        with patch.object(color_utils, "_log") as mock_log:
            result = color_utils._resolve_color("$foo", app)
        assert mock_log.warning.called
        msg = mock_log.warning.call_args[0][0]
        assert "3-digit hex shorthand" in msg
        assert result == color_utils._DRAWBRAILLE_FALLBACK

    def test_resolve_long_hex_raw_does_not_warn(self) -> None:
        from hermes_cli.tui import color_utils
        app = self._make_app("#aabbcc")
        with patch.object(color_utils, "_log") as mock_log:
            result = color_utils._resolve_color("$foo", app)
        assert not mock_log.warning.called
        assert result == "#aabbcc"

    def test_resolve_short_hex_returns_fallback_not_expanded(self) -> None:
        from hermes_cli.tui import color_utils
        app = self._make_app("#abc")
        result = color_utils._resolve_color("$foo", app)
        assert result == color_utils._DRAWBRAILLE_FALLBACK
        assert result != "#aabbcc"


# ---------------------------------------------------------------------------
# M-STA-4 — SDFBaker bake-loop timeout
# ---------------------------------------------------------------------------

class TestSdfBakeTimeout:
    def test_scipy_branch_documents_deadline_gap(self) -> None:
        path = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "sdf_morph.py"
        src = path.read_text(encoding="utf-8")
        assert re.search(r"deadline cannot\s+(?:#\s*)?interrupt", src), (
            "M-STA-4: scipy branch must carry the 'deadline cannot interrupt' comment"
        )

    def test_bake_aborts_when_per_glyph_loop_exceeds_timeout(self) -> None:
        from hermes_cli.tui.sdf_morph import SDFBaker
        import numpy as np

        baker = SDFBaker(resolution=8, font_size=8, timeout_s=0.05)

        def _slow_bake(self, ch, deadline=None):  # noqa: ARG001
            time.sleep(0.1)
            return np.zeros((8, 8), dtype=np.float32)

        with patch.object(SDFBaker, "_bake_char", _slow_bake):
            baker.bake("ABCDE")

        assert baker.failed.is_set()
        assert not baker.ready.is_set()
        assert len(baker._cache) < 5

    def test_bake_completes_when_under_timeout(self) -> None:
        from hermes_cli.tui.sdf_morph import SDFBaker
        import numpy as np

        baker = SDFBaker(resolution=8, font_size=8, timeout_s=5.0)

        def _fast_bake(self, ch, deadline=None):  # noqa: ARG001
            return np.zeros((8, 8), dtype=np.float32)

        with patch.object(SDFBaker, "_bake_char", _fast_bake):
            baker.bake("AB")

        assert baker.ready.is_set()
        assert not baker.failed.is_set()
        assert len(baker._cache) == 2


# ---------------------------------------------------------------------------
# M-STA-5 — theme.py override comment accuracy
# ---------------------------------------------------------------------------

class TestThemeOverrideCommentAccuracy:
    def test_theme_apply_override_comments_accurate(self) -> None:
        path = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "services" / "theme.py"
        src = path.read_text(encoding="utf-8")
        assert "warning logged above" not in src, (
            "M-STA-5: 'warning logged above' is misleading; must be removed from theme.py"
        )
        # New phrasing must appear at least twice (lines 391 and 400 per spec).
        assert src.count("logged in handler body") >= 2, (
            "M-STA-5: new 'logged in handler body' phrasing must appear at both handlers"
        )


# ---------------------------------------------------------------------------
# M-STA-7 — anim_orchestrator._make_engine comment accuracy
# ---------------------------------------------------------------------------

class TestAnimOrchestratorCommentAccuracy:
    def test_anim_orchestrator_make_engine_comment_accurate(self) -> None:
        path = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "anim_orchestrator.py"
        src = path.read_text(encoding="utf-8")
        # Locate _make_engine method and verify no 'logged above' inside it.
        m = re.search(r"def _make_engine\b.*?(?=\n    def |\Z)", src, re.DOTALL)
        assert m, "_make_engine not found"
        body = m.group(0)
        assert "logged above" not in body, (
            "M-STA-7: 'logged above' is misleading inside _make_engine"
        )
        # New phrasing must appear on the line preceding `except Exception:`.
        lines = body.splitlines()
        for i, line in enumerate(lines):
            if "except Exception:" in line and "logged in handler body" in line:
                break
        else:
            pytest.fail(
                "M-STA-7: 'logged in handler body' must be on the except-line inside _make_engine"
            )


# ---------------------------------------------------------------------------
# M-STA-8 — _clear_rgb_cached deregistered from skin consumers
# ---------------------------------------------------------------------------

class TestColorCacheNotCleared:
    def test_clear_rgb_cached_not_registered_as_skin_consumer(self) -> None:
        import hermes_cli.tui.animation as anim_mod
        from hermes_cli.tui.services.theme import _skin_consumers

        anim_mod._register_animation_skin_consumers()
        resolved = []
        for entry in _skin_consumers:
            cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
            if cb is not None:
                resolved.append(cb)
        assert anim_mod._clear_rgb_cached not in resolved, (
            "M-STA-8: _clear_rgb_cached must not be registered as skin consumer"
        )

    def test_color_cache_not_cleared_on_skin_swap(self) -> None:
        import hermes_cli.tui.animation as anim_mod

        with patch.object(anim_mod._rgb_cached, "cache_clear") as mock_clear:
            # Re-register (only _clear_sine_table_cached, etc. — NOT _rgb_cached).
            anim_mod._register_animation_skin_consumers()
            # Simulate skin-swap by invoking every registered consumer.
            from hermes_cli.tui.services.theme import _skin_consumers
            for entry in _skin_consumers:
                cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
                if cb is not None:
                    cb()
        assert not mock_clear.called, (
            "M-STA-8: _rgb_cached.cache_clear must not be called on skin swap"
        )

    def test_color_cache_populated_across_skin_swaps(self) -> None:
        import hermes_cli.tui.animation as anim_mod

        anim_mod._rgb_cached.cache_clear()
        anim_mod._rgb_cached("#ff0000")
        info_before = anim_mod._rgb_cached.cache_info()
        assert info_before.currsize >= 1

        # Simulate skin swap — invoke every registered consumer.
        from hermes_cli.tui.services.theme import _skin_consumers
        anim_mod._register_animation_skin_consumers()
        for entry in _skin_consumers:
            cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
            if cb is not None:
                cb()

        anim_mod._rgb_cached("#ff0000")
        info_after = anim_mod._rgb_cached.cache_info()
        # Hit count should have grown (cache survived swap).
        assert info_after.hits >= 1


# ---------------------------------------------------------------------------
# M-HY-1 — bash_output_block kill() handler narrowness
# ---------------------------------------------------------------------------

class TestBashOutputBlockKillHandler:
    def _make_block(self):
        from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock

        block = BashOutputBlock.__new__(BashOutputBlock)
        block._elapsed_timer = None
        block._cmd = "echo"

        # Stub has_class — avoid Textual lifecycle.
        block.has_class = lambda cls: cls == "--running"  # type: ignore[method-assign]
        return block

    def test_kill_attribute_error_swallowed_silently(self) -> None:
        from hermes_cli.tui.widgets import bash_output_block as mod
        from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock

        # svc_bash = None → AttributeError on .kill()
        app_mock = MagicMock()
        app_mock._svc_bash = None
        block = self._make_block()
        with patch.object(BashOutputBlock, "app", new_callable=PropertyMock, return_value=app_mock):
            with patch.object(mod, "_log") as mock_log:
                block.on_unmount()  # must not raise
        assert not mock_log.debug.called, (
            "M-HY-1: expected AttributeError must be swallowed silently (no DEBUG log)"
        )

    def test_kill_unexpected_error_logs_debug(self) -> None:
        from hermes_cli.tui.widgets import bash_output_block as mod
        from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock

        svc = MagicMock()
        svc.kill.side_effect = RuntimeError("synthetic")
        app_mock = MagicMock()
        app_mock._svc_bash = svc
        block = self._make_block()
        with patch.object(BashOutputBlock, "app", new_callable=PropertyMock, return_value=app_mock):
            with patch.object(mod, "_log") as mock_log:
                block.on_unmount()  # must not raise
        assert mock_log.debug.called
        _, kwargs = mock_log.debug.call_args
        assert kwargs.get("exc_info") is True


# ---------------------------------------------------------------------------
# M-HY-2 — IL-8 specificity baseline tightness (gate added inline in
# test_invariants.py; these two tests verify the regen happened correctly)
# ---------------------------------------------------------------------------

class TestIl8BaselineTightness:
    def test_il8_baseline_entries_match_actual_counts(self) -> None:
        import importlib.util
        spec_path = pathlib.Path(__file__).parent / "test_invariants.py"
        spec = importlib.util.spec_from_file_location("_aud_j_test_invariants", spec_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        mismatches: list[str] = []
        for rel, allowed in mod._IL8_SPECIFICITY_BASELINE.items():
            actual = mod._il8_specificity_violations(mod._REPO_ROOT / rel)
            if actual != allowed:
                mismatches.append(f"{rel}: actual={actual} baseline={allowed}")
        assert not mismatches, (
            "M-HY-2: baseline entries must equal current actual counts:\n"
            + "\n".join(mismatches)
        )

    def test_il8_baseline_has_no_zero_entries(self) -> None:
        import importlib.util
        spec_path = pathlib.Path(__file__).parent / "test_invariants.py"
        spec = importlib.util.spec_from_file_location("_aud_j_test_invariants2", spec_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        zeros = [rel for rel, n in mod._IL8_SPECIFICITY_BASELINE.items() if n == 0]
        assert not zeros, (
            "M-HY-2: zero-count baseline entries are dead allowances:\n" + "\n".join(zeros)
        )


# ---------------------------------------------------------------------------
# M-HY-3 — input legend bar logs at WARNING on CSS var failure
# ---------------------------------------------------------------------------

class TestInputLegendBarLogLevel:
    def _bare_bar(self):
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        return InputLegendBar.__new__(InputLegendBar)

    def test_key_color_logs_warning_on_css_var_failure(self) -> None:
        from hermes_cli.tui.widgets import input_legend_bar as mod
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar

        app_mock = MagicMock()
        app_mock.get_css_variables.side_effect = RuntimeError("boom")
        bar = self._bare_bar()
        with patch.object(InputLegendBar, "app", new_callable=PropertyMock, return_value=app_mock):
            with patch.object(mod, "_log") as mock_log:
                result = bar._key_color()
        assert result == "#5f87d7"
        assert mock_log.warning.called
        _, kwargs = mock_log.warning.call_args
        assert kwargs.get("exc_info") is True

    def test_cmd_token_color_logs_warning_on_css_var_failure(self) -> None:
        from hermes_cli.tui.widgets import input_legend_bar as mod
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar

        app_mock = MagicMock()
        app_mock.get_css_variables.side_effect = RuntimeError("boom")
        bar = self._bare_bar()
        with patch.object(InputLegendBar, "app", new_callable=PropertyMock, return_value=app_mock):
            with patch.object(mod, "_log") as mock_log:
                result = bar._cmd_token_color()
        assert result == "#5f87d7"
        assert mock_log.warning.called
        _, kwargs = mock_log.warning.call_args
        assert kwargs.get("exc_info") is True

    def test_show_legend_logs_warning_on_markup_failure(self) -> None:
        from hermes_cli.tui.widgets import input_legend_bar as mod
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar

        app_mock = MagicMock()
        app_mock.get_css_variables.return_value = {}
        bar = self._bare_bar()
        # Stub Textual base methods.
        bar.update = MagicMock()  # type: ignore[method-assign]
        bar.add_class = MagicMock()  # type: ignore[method-assign]
        bar.remove_class = MagicMock()  # type: ignore[method-assign]
        # show_legend reads self.LEGEND_ENTRIES.keys() to clear classes — no classes attr needed.
        with patch.object(InputLegendBar, "app", new_callable=PropertyMock, return_value=app_mock), \
             patch.object(mod.Text, "from_markup", side_effect=RuntimeError("boom")), \
             patch.object(mod, "_log") as mock_log:
            bar.show_legend("ghost")
        assert mock_log.warning.called
        _, kwargs = mock_log.warning.call_args
        assert kwargs.get("exc_info") is True
        # Fallback path calls update with raw string.
        assert bar.update.called


# ---------------------------------------------------------------------------
# M-HY-4 — watchers compound IL-8 comments simplified
# ---------------------------------------------------------------------------

class TestWatchersCompoundComments:
    def test_watchers_compound_il8_comments_simplified(self) -> None:
        path = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "services" / "watchers.py"
        src = path.read_text(encoding="utf-8")
        assert "safe to ignore, intentional_fire_and_forget" not in src, (
            "M-HY-4: compound 'safe to ignore, intentional_fire_and_forget' must be rewritten"
        )

        # Regression: every il-ex-1-exempt line still matches the justification regex.
        import importlib.util
        spec_path = pathlib.Path(__file__).parent / "test_invariants.py"
        spec = importlib.util.spec_from_file_location("_aud_j_inv_hy4", spec_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        for line in src.splitlines():
            if "il-ex-1-exempt:" in line:
                # Strip code prefix before # to test only the comment portion.
                comment = line[line.index("#"):]
                assert mod._IL8_JUSTIFICATION_RE.search(comment), (
                    f"M-HY-4: comment lost a vocab token: {line!r}"
                )


# ---------------------------------------------------------------------------
# M-HY-7 — SuspicionDetector escalation tests
# ---------------------------------------------------------------------------

class TestSuspicionDetector:
    @staticmethod
    def _make_detector(now_fn):
        from hermes_cli.tui.perf import SuspicionDetector
        return SuspicionDetector(
            "test",
            budget_ms=10.0,
            severe_ms=50.0,
            burst_count=2,
            burst_window=4,
            streak_count=2,
            cooldown_s=15.0,
            burst_multiplier=1.5,
            now_fn=now_fn,
        )

    def test_severe_event_triggers_error_level(self) -> None:
        clock = [100.0]
        det = self._make_detector(lambda: clock[0])
        assert det.observe(60.0) == "error"

    def test_burst_triggers_warning_level(self) -> None:
        clock = [100.0]
        det = self._make_detector(lambda: clock[0])
        # Isolate burst-only (not consecutive): break the streak between overs.
        # over=16 → streak=1, breaches=[T]; consecutive False, burst False (need >=2).
        assert det.observe(16.0) is None
        # under-budget breaks streak; breach window keeps prior True.
        assert det.observe(5.0) is None
        clock[0] += 1.0
        # over=16 → streak=1, breaches=[T,F,T] → recent=2 >= burst_count=2, 16 >= 15.
        # Burst condition trips; consecutive (streak=1) does not.
        assert det.observe(16.0) == "warning"

    def test_consecutive_triggers_warning_level(self) -> None:
        clock = [100.0]
        det = self._make_detector(lambda: clock[0])
        # Both at 11.0: over budget (10) but below burst_multiplier*budget (15),
        # so burst path does not trip; streak_count == 2 trips on second call.
        det.observe(11.0)
        clock[0] += 1.0
        assert det.observe(11.0) == "warning"

    def test_cooldown_suppresses_non_severe_reescalation(self) -> None:
        clock = [100.0]
        det = self._make_detector(lambda: clock[0])
        det.observe(11.0)
        clock[0] += 1.0
        assert det.observe(11.0) == "warning"  # initial warning fires at t=101
        # Within cooldown (cooldown_s=15) — additional consecutive overs suppressed.
        clock[0] = 106.0
        assert det.observe(11.0) is None
        clock[0] = 106.1
        assert det.observe(11.0) is None
        # Past cooldown
        clock[0] = 120.0
        assert det.observe(11.0) == "warning"

    def test_cooldown_does_not_suppress_severe(self) -> None:
        clock = [100.0]
        det = self._make_detector(lambda: clock[0])
        det.observe(11.0)
        clock[0] += 1.0
        assert det.observe(11.0) == "warning"
        clock[0] += 1.0
        # Severe must bypass cooldown.
        assert det.observe(60.0) == "error"

    def test_no_escalation_below_all_thresholds(self) -> None:
        clock = [100.0]
        det = self._make_detector(lambda: clock[0])
        # Single sample over budget but not severe; streak==1, breaches==1.
        assert det.observe(11.0) is None
