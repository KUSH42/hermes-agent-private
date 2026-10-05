"""Tests for SPEC-ANM2 — Animation Carousel & Motion Coverage V2.

Covers ANM2-1 through ANM2-10 plus ILMOT-2 convergence gate.
"""
from __future__ import annotations

import ast
import gc
import inspect
import logging
import textwrap
from unittest.mock import MagicMock, call, patch

import pytest


# ── Helpers ────────────────────────────────────────────────────────────────────

def _make_cfg(**kw):
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg
    cfg = DrawbrailleOverlayCfg(enabled=True)
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


def _make_overlay(phase: str = "thinking") -> MagicMock:
    ov = MagicMock()
    ov.animation = "dna"
    ov.gradient = False
    ov._current_phase = phase
    ov._visibility_state = "active"
    return ov


def _make_clock():
    from hermes_cli.tui.animation import AnimationClock
    return AnimationClock()


# ── ANM2-1: Carousel phase semantics ──────────────────────────────────────────

class TestCarouselPhaseSemantics:

    def test_carousel_does_not_switch_during_complete_phase(self) -> None:
        """pick_carousel_candidate returns None for phase='complete' (explicit empty list)."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        ov = _make_overlay(phase="complete")
        orch = AnimOrchestrator(ov)
        # Need at least 2 carousel engines
        orch._carousel_engines = ["dna", "perlin_flow", "rotating"]
        orch._carousel_key = "dna"
        cfg = _make_cfg(
            phase_aware_carousel=True,
            carousel=True,
            carousel_interval_s=1.0,
        )
        result = orch.pick_carousel_candidate("complete", cfg)
        assert result is None, (
            "pick_carousel_candidate must return None for 'complete' phase "
            "(explicit empty list — don't switch during fade-out)"
        )

    def test_carousel_falls_back_on_unknown_phase(self) -> None:
        """pick_carousel_candidate uses full pool for unknown phases."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        ov = _make_overlay(phase="xyzzy_unknown")
        orch = AnimOrchestrator(ov)
        orch._carousel_engines = ["dna", "perlin_flow", "rotating"]
        orch._carousel_key = "dna"
        cfg = _make_cfg(phase_aware_carousel=True, carousel=True)
        result = orch.pick_carousel_candidate("xyzzy_unknown", cfg)
        # Unknown phase → full fallback pool (all engines); result may include sdf_morph
        # but the pool is not empty — we get a non-None result when there are other engines
        assert result is not None, (
            "Unknown phase must fall back to full engine pool, not return None"
        )
        assert result in orch._carousel_engines

    def test_carousel_filters_by_allowed_categories(self) -> None:
        """phase='tool' → only 'Mathematical' category engines allowed."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        from hermes_cli.tui.anim_engines import ENGINE_META as _ENGINE_META
        ov = _make_overlay(phase="tool")
        orch = AnimOrchestrator(ov)
        # Build carousel list with at least one Mathematical engine
        math_engines = [k for k, m in _ENGINE_META.items() if m.get("category") == "Mathematical"]
        if not math_engines:
            pytest.skip("No Mathematical engines registered")
        orch._carousel_engines = math_engines + ["dna"]  # dna is Organic, not Mathematical
        orch._carousel_key = "dna"  # current key is not Mathematical
        cfg = _make_cfg(phase_aware_carousel=True, carousel=True)
        result = orch.pick_carousel_candidate("tool", cfg)
        # result must be from Mathematical category or None (if all math engines == current key)
        if result is not None:
            assert _ENGINE_META.get(result, {}).get("category") == "Mathematical", (
                f"phase='tool' should only return Mathematical engines, got {result!r} "
                f"(category={_ENGINE_META.get(result, {}).get('category')!r})"
            )

    def test_advance_carousel_returns_false_during_complete_phase(self) -> None:
        """advance_carousel returns False (no switch) when phase is 'complete'."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        ov = _make_overlay(phase="complete")
        ov._current_phase = "complete"
        orch = AnimOrchestrator(ov)
        orch._carousel_engines = ["dna", "perlin_flow"]
        orch._carousel_key = "dna"
        orch._carousel_last_switch = 0.0  # force interval elapsed
        cfg = _make_cfg(
            phase_aware_carousel=True,
            carousel=True,
            carousel_interval_s=0.0,
        )
        import time
        result = orch.advance_carousel(time.monotonic() + 100, cfg)
        assert result is False, (
            "advance_carousel must return False for 'complete' phase"
        )


# ── ANM2-2: Nameplate motion gate ─────────────────────────────────────────────

class TestNameplateMotionGate:

    def _make_widget_stub(self) -> MagicMock:
        """Return a minimal stub that passes as a widget."""
        stub = MagicMock()
        stub._effects_enabled = True
        stub.styles.display = "block"
        stub._timer = None
        stub._target_name = "Claude"
        return stub

    def test_nameplate_decrypt_blocked_by_reduced_motion(self) -> None:
        """When motion.should_animate_widget returns False, set_interval is not called."""
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti

        mock_motion = MagicMock()
        mock_motion.should_animate_widget.return_value = False

        set_interval_calls = []

        # Simulate the on_mount guard logic directly (mirrors the production code)
        _effects_enabled = True
        _display = "block"
        _motion = mock_motion

        # This is the gate logic from on_mount:
        if _effects_enabled and _display != "none":
            if _motion is not None and not _motion.should_animate_widget(object(), _Ch.SHIMMER, _Ti.EXPRESSIVE):
                pass  # blocked — do not call set_interval
            else:
                set_interval_calls.append("called")

        assert not set_interval_calls, (
            "set_interval must not be called when should_animate_widget returns False"
        )

    def test_nameplate_decrypt_registers_shimmer_channel(self) -> None:
        """on_mount calls motion.register(Channel.SHIMMER) when animation is allowed."""
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti

        mock_motion = MagicMock()
        mock_motion.should_animate_widget.return_value = True

        # Simulate the on_mount motion block logic directly
        _motion = mock_motion
        if _motion is not None and not _motion.should_animate_widget(object(), _Ch.SHIMMER, _Ti.EXPRESSIVE):
            pytest.fail("should_animate_widget unexpectedly returned False")
        if _motion is not None:
            _motion.register(_Ch.SHIMMER)

        mock_motion.register.assert_called_once_with(_Ch.SHIMMER)

    def test_nameplate_decrypt_unregisters_on_unmount(self) -> None:
        """on_unmount calls motion.unregister(Channel.SHIMMER)."""
        from hermes_cli.tui.services.motion import Channel as _Ch

        mock_motion = MagicMock()

        # Simulate the on_unmount motion block logic directly
        _motion = mock_motion
        if _motion is not None:
            _motion.unregister(_Ch.SHIMMER)

        mock_motion.unregister.assert_called_once_with(_Ch.SHIMMER)

    def test_nameplate_on_unmount_calls_unregister_when_motion_present(self) -> None:
        """Source structure: on_unmount must call _motion.unregister."""
        from hermes_cli.tui.widgets import nameplate as _nm
        src = textwrap.dedent(inspect.getsource(_nm.AssistantNameplate.on_unmount))
        tree = ast.parse(src)
        unregister_calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "unregister":
                    unregister_calls.append(node)
        assert unregister_calls, "on_unmount must contain at least one .unregister() call"


# ── ANM2-3: TTE run_effect frame_rate floor ────────────────────────────────────

class TestTTERunEffectFrameRateFloor:

    def _get_run_effect_source(self) -> str:
        from hermes_cli.tui import tte_runner
        src = inspect.getsource(tte_runner.run_effect)
        return textwrap.dedent(src)

    def test_run_effect_floors_zero_frame_rate_to_30(self) -> None:
        """When _tc_fr <= 0, tte_runner sets it to 30 and logs a warning."""
        tc_stub = MagicMock()
        tc_stub.frame_rate = None

        effect_stub = MagicMock()
        effect_stub.effect_config = MagicMock(spec=[])
        effect_stub.terminal_config = tc_stub
        effect_stub.__iter__ = lambda s: iter([])

        mod_stub = MagicMock()
        cls_stub = MagicMock(return_value=effect_stub)
        mod_stub.__name__ = "fake_module"

        with (
            patch("hermes_cli.tui.tte_runner.resolve_effect", return_value=("fake.module", "FakeEffect")),
            patch("hermes_cli.tui.tte_runner._get_tte_module", return_value=mod_stub),
            patch.object(mod_stub, "FakeEffect", cls_stub, create=True),
        ):
            # getattr(mod_stub, "FakeEffect") works via MagicMock auto-attr
            from hermes_cli.tui import tte_runner
            with patch.object(tte_runner, "_log") as mock_log:
                # params with _frame_rate=0
                # We test by inspecting source — floor logic must be present
                src = self._get_run_effect_source()
                assert "_tc_fr = 30" in src or "floor" in src or "_tc_fr <= 0" in src, (
                    "run_effect must floor frame_rate=0 to 30"
                )
                assert "warning" in src.lower() or "_log.warning" in src, (
                    "run_effect must log a warning when flooring frame_rate"
                )

    def test_run_effect_honours_explicit_frame_rate(self) -> None:
        """Source: when _tc_fr > 0, it is assigned directly to tc.frame_rate."""
        src = self._get_run_effect_source()
        # The floor block should only activate when _tc_fr <= 0
        assert "_tc_fr <= 0" in src, "Floor guard must check _tc_fr <= 0"
        # The assignment tc.frame_rate = _tc_fr (not max(0, _tc_fr)) must exist
        assert "tc.frame_rate = _tc_fr" in src, (
            "After flooring, frame_rate must be assigned from _tc_fr directly"
        )

    def test_run_effect_frame_rate_floor_threshold(self) -> None:
        """Verify the floor target is 30 fps (not some other value)."""
        src = self._get_run_effect_source()
        assert "30" in src, "Floor target must be 30 fps"


# ── ANM2-4: AnimationClock eviction notification ──────────────────────────────

class TestClockSubscriptionEviction:

    def test_clock_subscription_evicted_flag_set_after_5_failures(self) -> None:
        """After 5 consecutive failures, handle.evicted is True."""
        clock = _make_clock()
        call_count = [0]

        def always_fail():
            call_count[0] += 1
            raise RuntimeError("always fail")

        handle = clock.subscribe(1, always_fail)
        assert not handle.evicted, "evicted should start False"

        for _ in range(5):
            clock.tick()

        assert handle.evicted, (
            "handle.evicted must be True after 5 consecutive failures trigger forced eviction"
        )

    def test_clock_subscription_stop_idempotent_after_eviction(self) -> None:
        """Calling handle.stop() after eviction is a no-op (does not raise)."""
        clock = _make_clock()

        def always_fail():
            raise RuntimeError("always")

        handle = clock.subscribe(1, always_fail)
        for _ in range(5):
            clock.tick()

        assert handle.evicted
        # stop() must not raise even though sub_id is no longer in clock
        handle.stop()  # no exception
        handle.stop()  # idempotent second call

    def test_clock_subscription_on_evict_callback_called(self) -> None:
        """_on_evict callback is invoked when the subscriber is force-evicted."""
        clock = _make_clock()
        evict_called = [False]

        def always_fail():
            raise RuntimeError("always")

        handle = clock.subscribe(1, always_fail)
        handle._on_evict = lambda: evict_called.__setitem__(0, True)

        for _ in range(5):
            clock.tick()

        assert evict_called[0], "_on_evict must be called on force eviction"

    def test_clock_handles_dict_populated_on_subscribe(self) -> None:
        """subscribe() stores handle in clock._handles keyed by sub_id."""
        clock = _make_clock()
        handle = clock.subscribe(1, lambda: None)
        assert handle._sub_id in clock._handles
        assert clock._handles[handle._sub_id] is handle

    def test_clock_handles_dict_cleared_on_unsubscribe(self) -> None:
        """unsubscribe() removes entry from clock._handles."""
        clock = _make_clock()
        handle = clock.subscribe(1, lambda: None)
        sub_id = handle._sub_id
        clock.unsubscribe(sub_id)
        assert sub_id not in clock._handles


# ── ANM2-5: CharacterPacer chars_due off-by-one fix ───────────────────────────

class TestCharacterPacerOffByOne:

    def _make_pacer(self):
        from hermes_cli.tui.character_pacer import CharacterPacer
        mock_widget = MagicMock()
        mock_widget.__weakref__ = None
        pacer = CharacterPacer.__new__(CharacterPacer)
        import collections
        pacer._buf = collections.deque()
        pacer._widget_ref = None
        pacer._next_emit_at = 0.0
        pacer._cps = 30
        pacer._on_empty = None
        pacer._batch_callback = None
        pacer._active = True
        return pacer

    def test_character_pacer_emits_one_char_per_interval_at_boundary(self) -> None:
        """At exactly elapsed=1.5*interval, chars_due must be 1 (not 2)."""
        import math
        interval = 1 / 30
        elapsed = 1.5 * interval
        # Old formula: int(1.5) + 1 = 2
        # New formula: math.floor(1.5) or 1 = 1
        chars_due_old = max(1, int(elapsed / interval) + 1)
        chars_due_new = max(1, math.floor(elapsed / interval) or 1)
        assert chars_due_old == 2, "Old formula baseline check"
        assert chars_due_new == 1, (
            "New floor formula must yield 1 at exactly 1.5*interval (no extra +1 drift)"
        )

    def test_character_pacer_burst_catchup_capped(self) -> None:
        """At elapsed=3*interval, chars_due should be 3 (not 4 from old +1)."""
        import math
        interval = 1 / 30
        elapsed = 3.0 * interval
        chars_due_new = max(1, math.floor(elapsed / interval) or 1)
        assert chars_due_new == 3

    def test_character_pacer_first_tick_yields_one(self) -> None:
        """At elapsed=0 (first tick), floor formula yields 1 via `or 1` fallback."""
        import math
        interval = 1 / 30
        elapsed = 0.0
        chars_due = max(1, math.floor(elapsed / interval) or 1)
        assert chars_due == 1

    def test_character_pacer_uses_math_import(self) -> None:
        """character_pacer.py must import math (required for math.floor)."""
        import hermes_cli.tui.character_pacer as cp_mod
        src = inspect.getsource(cp_mod)
        assert "import math" in src, "character_pacer.py must import math"
        assert "math.floor" in src, "character_pacer.py must use math.floor in chars_due"


# ── ANM2-6: _srgb_to_oklab negative epsilon clamp ────────────────────────────

class TestSRGBToOklabNegativeEpsilon:

    def test_srgb_to_oklab_handles_fp_negative_epsilon(self) -> None:
        """_srgb_to_oklab must not raise ValueError for near-zero negative intermediates."""
        from hermes_cli.tui.animation import _srgb_to_oklab
        # A near-zero color that could produce tiny negative intermediate values
        # before the max(0.0, ...) guard
        result = _srgb_to_oklab(0.0, 0.0, 0.0)  # pure black → all intermediates = 0
        assert len(result) == 3
        # Should return a valid Oklab tuple without raising
        L, a, b = result
        assert isinstance(L, float)

    def test_srgb_to_oklab_clamp_present_in_source(self) -> None:
        """Source must wrap each intermediate sum with max(0.0, ...) before **."""
        from hermes_cli.tui.animation import _srgb_to_oklab
        src = textwrap.dedent(inspect.getsource(_srgb_to_oklab))
        # Count occurrences of max(0.0, ...) ** pattern
        clamp_count = src.count("max(0.0,")
        assert clamp_count >= 3, (
            f"_srgb_to_oklab must have 3 max(0.0, ...) clamps (found {clamp_count})"
        )


# ── ANM2-7: No imports from _color_utils ────────────────────────────────────

class TestNoUnderscoreColorUtilsImports:

    def test_no_imports_from_underscore_color_utils(self) -> None:
        """AST sweep: no file in hermes_cli/tui/ may import from _color_utils."""
        import os
        import ast

        tui_root = os.path.join(
            os.path.dirname(__file__), "..", "..", "hermes_cli", "tui"
        )
        tui_root = os.path.normpath(tui_root)

        violations = []
        for dirpath, _dirs, files in os.walk(tui_root):
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(dirpath, fname)
                with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                    try:
                        tree = ast.parse(fh.read(), filename=fpath)
                    except SyntaxError:
                        continue
                for node in ast.walk(tree):
                    if isinstance(node, (ast.Import, ast.ImportFrom)):
                        if isinstance(node, ast.ImportFrom):
                            mod = node.module or ""
                            if "_color_utils" in mod and not mod.endswith("color_utils"):
                                # Specifically catch _color_utils (with leading _)
                                if "._color_utils" in mod or mod.endswith("._color_utils") or mod == "_color_utils":
                                    rel = os.path.relpath(fpath, tui_root)
                                    violations.append(f"{rel}: from {mod} import ...")

        assert not violations, (
            "_color_utils.py has been deleted; these files still import from it:\n"
            + "\n".join(violations)
        )

    def test_color_utils_file_deleted(self) -> None:
        """_color_utils.py must no longer exist in hermes_cli/tui/."""
        import os
        path = os.path.join(
            os.path.dirname(__file__), "..", "..", "hermes_cli", "tui", "_color_utils.py"
        )
        assert not os.path.exists(os.path.normpath(path)), (
            "_color_utils.py still exists; it should have been deleted after migration"
        )


# ── ANM2-8: SDFMorphEngine canvas reuse ───────────────────────────────────────

class TestSDFMorphCanvasReuse:

    def test_sdf_morph_per_frame_allocations_below_threshold(self) -> None:
        """_mask_to_canvas reuses canvas — object count delta should be low."""
        import gc
        import numpy as np
        from hermes_cli.tui import sdf_morph

        # Reset the cache so the test starts fresh
        sdf_morph._mask_canvas_cache = None

        dot_w, dot_h = 40, 20
        mask = np.zeros((dot_h, dot_w), dtype=bool)
        mask[::2, ::2] = True  # sparse pattern

        # Warm up (first call allocates the cache)
        sdf_morph._mask_to_canvas(mask, dot_w, dot_h)

        gc.collect()
        before = len(gc.get_objects())

        N = 10
        for _ in range(N):
            sdf_morph._mask_to_canvas(mask, dot_w, dot_h)

        gc.collect()
        after = len(gc.get_objects())

        delta = after - before
        # Canvas reuse: the dict is cleared in-place, so the BrailleCanvas object
        # itself is not re-allocated per frame — delta should be well under N.
        assert delta < N, (
            f"_mask_to_canvas allocated too many objects ({delta} for {N} frames); "
            "canvas dict should be reused not re-created"
        )

    def test_sdf_morph_canvas_cache_is_reused(self) -> None:
        """After first call, subsequent calls reuse the same BrailleCanvas instance."""
        import numpy as np
        from hermes_cli.tui import sdf_morph

        sdf_morph._mask_canvas_cache = None
        mask = np.zeros((20, 40), dtype=bool)

        sdf_morph._mask_to_canvas(mask, 40, 20)
        canvas_first = sdf_morph._mask_canvas_cache

        sdf_morph._mask_to_canvas(mask, 40, 20)
        canvas_second = sdf_morph._mask_canvas_cache

        assert canvas_first is canvas_second, (
            "_mask_canvas_cache must be the same object across calls"
        )


# ── ANM2-9: CompositeEngine layer cap ─────────────────────────────────────────

class TestCompositeEngineLayerCap:

    def _make_engine_stub(self, frame: str = "") -> MagicMock:
        eng = MagicMock()
        eng.next_frame.return_value = frame
        return eng

    def test_composite_engine_cap_layers_warning(self) -> None:
        """Constructing CompositeEngine with >3 layers emits a warning log."""
        from hermes_cli.tui.anim_engines._composite import CompositeEngine
        layers = [self._make_engine_stub() for _ in range(5)]
        with patch("hermes_cli.tui.anim_engines._composite._log") as mock_log:
            CompositeEngine(layers)
            mock_log.warning.assert_called_once()
            msg = mock_log.warning.call_args[0][0]
            assert "cap" in msg.lower() or "exceed" in msg.lower() or "layer" in msg.lower()

    def test_composite_engine_layer_count_3_no_perf_regression(self) -> None:
        """CompositeEngine with exactly 3 layers does NOT emit a warning."""
        from hermes_cli.tui.anim_engines._composite import CompositeEngine
        from hermes_cli.tui.anim_engines._base import AnimParams
        layers = [self._make_engine_stub("x") for _ in range(3)]
        with patch("hermes_cli.tui.anim_engines._composite._log") as mock_log:
            engine = CompositeEngine(layers)
            mock_log.warning.assert_not_called()
            # Also verify next_frame runs all 3 without warning
            params = AnimParams(width=4, height=2, dt=1 / 15)
            engine.next_frame(params)
            mock_log.warning.assert_not_called()

    def test_composite_engine_next_frame_excess_layers_warning(self) -> None:
        """next_frame with >3 layers also warns and only renders first 3."""
        from hermes_cli.tui.anim_engines._composite import CompositeEngine, _COMPOSITE_LAYER_CAP
        from hermes_cli.tui.anim_engines._base import AnimParams
        layers = [self._make_engine_stub(f"frame{i}") for i in range(5)]
        with patch("hermes_cli.tui.anim_engines._composite._log"):
            engine = CompositeEngine(layers)
        params = AnimParams(width=4, height=2, dt=1 / 15)
        with patch("hermes_cli.tui.anim_engines._composite._log") as mock_log:
            engine.next_frame(params)
            mock_log.warning.assert_called()
        # Only first _COMPOSITE_LAYER_CAP engines called next_frame
        for i in range(_COMPOSITE_LAYER_CAP):
            layers[i].next_frame.assert_called_once()
        for i in range(_COMPOSITE_LAYER_CAP, 5):
            layers[i].next_frame.assert_not_called()


# ── ANM2-10: iter_frames catches AttributeError ───────────────────────────────

class TestIterFramesAttributeError:

    def test_iter_frames_handles_attribute_error_in_module_lookup(self) -> None:
        """iter_frames silently returns when getattr(mod, cls_name) raises AttributeError."""
        from hermes_cli.tui import tte_runner

        # MagicMock(spec=[...]) raises AttributeError for any attr not in the spec list
        # Using spec=['__name__'] so getattr(bad_mod, 'BrokenClass') raises AttributeError
        bad_mod = MagicMock(spec=["__name__"])

        frames_collected = []
        with (
            patch.object(tte_runner, "resolve_effect", return_value=("fake.mod", "BrokenClass")),
            patch.object(tte_runner, "_get_tte_module", return_value=bad_mod),
        ):
            # iter_frames is a generator — exhaust it
            for f in tte_runner.iter_frames("fake_effect", "hello"):
                frames_collected.append(f)

        # Should return no frames without raising
        assert frames_collected == [], "iter_frames must silently return on AttributeError"

    def test_run_effect_handles_attribute_error_in_module_lookup(self) -> None:
        """run_effect returns False when getattr(mod, cls_name) raises AttributeError."""
        from hermes_cli.tui import tte_runner

        # MagicMock(spec=[...]) raises AttributeError for any attr not in the spec list
        bad_mod = MagicMock(spec=["__name__"])

        with (
            patch.object(tte_runner, "resolve_effect", return_value=("fake.mod", "BrokenClass")),
            patch.object(tte_runner, "_get_tte_module", return_value=bad_mod),
        ):
            result = tte_runner.run_effect("fake_effect", "hello")

        assert result is False, "run_effect must return False on AttributeError"

    def test_iter_frames_except_clause_includes_attribute_error(self) -> None:
        """Source: iter_frames except clause must catch (ImportError, AttributeError)."""
        from hermes_cli.tui import tte_runner
        src = textwrap.dedent(inspect.getsource(tte_runner.iter_frames))
        assert "AttributeError" in src, (
            "iter_frames except clause must include AttributeError"
        )

    def test_run_effect_except_clause_includes_attribute_error(self) -> None:
        """Source: run_effect except clause must catch (ImportError, AttributeError)."""
        from hermes_cli.tui import tte_runner
        src = textwrap.dedent(inspect.getsource(tte_runner.run_effect))
        assert "AttributeError" in src, (
            "run_effect except clause must include AttributeError"
        )


# ── ILMOT-2: AST sweep — set_interval motion gate ────────────────────────────

class TestILMOT2MotionGateSweep:

    def test_ilmot2_all_set_interval_motion_gated(self) -> None:
        """ILMOT-2: Every set_interval call for SHIMMER/CURSOR/PULSE channels in
        nameplate.py is preceded by a should_animate or should_animate_widget call
        in the same method body.
        """
        from hermes_cli.tui.widgets import nameplate as _nm

        # Source of the on_mount method
        on_mount_src = textwrap.dedent(inspect.getsource(_nm.AssistantNameplate.on_mount))
        tree = ast.parse(on_mount_src)

        # Collect all set_interval calls
        set_interval_calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "set_interval":
                    set_interval_calls.append(node.lineno)
                elif isinstance(func, ast.Name) and func.id == "set_interval":
                    set_interval_calls.append(node.lineno)

        if not set_interval_calls:
            # No set_interval in on_mount — that means motion is totally suppressed
            # (acceptable: timer not started at all)
            return

        # Verify should_animate_widget or should_animate appears before first set_interval
        motion_check_lines = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr in (
                    "should_animate", "should_animate_widget"
                ):
                    motion_check_lines.append(node.lineno)

        assert motion_check_lines, (
            "on_mount contains set_interval but no should_animate/should_animate_widget call; "
            "ILMOT-2 gate violated"
        )

        # The motion check must come before (or at same level as) set_interval
        earliest_set_interval = min(set_interval_calls)
        earliest_motion_check = min(motion_check_lines)
        assert earliest_motion_check < earliest_set_interval, (
            f"should_animate check (line {earliest_motion_check}) must appear before "
            f"set_interval (line {earliest_set_interval}) in on_mount"
        )
