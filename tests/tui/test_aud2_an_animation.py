"""AUD2-AN animation fix tests — H-AN-1, M-AN-1..8, L-AN-2..4.

All pure unit tests; no Textual app required.
AnimOrchestrator is constructed with MagicMock overlay.
"""
from __future__ import annotations

import ast
import importlib.util
import logging
import textwrap
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.anim_engines import AnimParams, CrossfadeEngine
from hermes_cli.tui.anim_orchestrator import AnimOrchestrator, _DEFAULT_ENGINE_KEY
from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg
from hermes_cli.tui.anim_engines._composite import CompositeEngine
from hermes_cli.tui.anim_engines._flow import PerlinFlowEngine
from hermes_cli.tui.anim_engines._organic import FlockSwarmEngine
from hermes_cli.tui.character_pacer import CharacterPacer


# ── helpers ──────────────────────────────────────────────────────────────────

def _make_overlay(animation: str = "dna", phase: str = "thinking") -> MagicMock:
    ov = MagicMock()
    ov.animation = animation
    ov.gradient = False
    ov._current_phase = phase
    ov._visibility_state = "active"
    return ov


def _make_cfg(**kw) -> DrawbrailleOverlayCfg:
    cfg = DrawbrailleOverlayCfg(enabled=True)
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


def _make_params(**kw) -> AnimParams:
    defaults = dict(width=20, height=10, dt=1 / 15)
    defaults.update(kw)
    return AnimParams(**defaults)


def _make_engines_pair():
    """Return two distinct mock engines."""
    a = MagicMock()
    a.next_frame.return_value = "frame_a"
    b = MagicMock()
    b.next_frame.return_value = "frame_b"
    return a, b


# ── H-AN-1: carousel snap-back ────────────────────────────────────────────────

class TestHAN1CarouselSnapBack:
    """After crossfade completion _current_engine_instance must be engine_b."""

    def _make_orch_with_crossfade(self):
        ov = _make_overlay()
        orch = AnimOrchestrator(ov)
        eng_a, eng_b = _make_engines_pair()
        orch._carousel_engines = ["dna", "perlin_flow"]
        orch._carousel_idx = 1
        orch._carousel_key = "perlin_flow"
        orch._current_engine_key = "dna"
        orch._current_engine_instance = eng_a
        # Crossfade that is already complete (progress=1.0)
        cf = MagicMock(spec=CrossfadeEngine)
        cf.progress = 1.0
        cf.engine_b = eng_b
        orch._carousel_crossfade = cf
        return orch, eng_a, eng_b, cf

    def test_h_an_1_crossfade_done_commits_engine_b(self):
        """get_carousel_engine must set _current_engine_instance = engine_b when crossfade done.

        WHY: without this, the next frame is rendered by the stale engine_a — a
        visible one-tick snap-back on every carousel transition completion.
        """
        orch, eng_a, eng_b, cf = self._make_orch_with_crossfade()
        cfg = _make_cfg(carousel=True, carousel_interval_s=9999,
                        phase_aware_carousel=False)
        orch.get_carousel_engine(cfg)
        assert orch._current_engine_instance is eng_b, (
            "_current_engine_instance must be engine_b after crossfade completes"
        )

    def test_h_an_1_next_tick_returns_engine_b_not_engine_a(self):
        """_current_engine_instance is engine_b, not engine_a, after crossfade done.

        WHY: if _current_engine_instance is not updated, the next advance_carousel
        call that needs engine_a as the base picks up the stale engine, producing
        a one-tick snap-back to the old animation.
        """
        orch, eng_a, eng_b, cf = self._make_orch_with_crossfade()
        # Set _carousel_last_switch far in the future so advance_carousel does not
        # immediately install a NEW crossfade (which would hide the committed instance).
        import time
        orch._carousel_last_switch = time.monotonic() + 9999
        cfg = _make_cfg(carousel=True, carousel_interval_s=9999,
                        phase_aware_carousel=False)
        orch.get_carousel_engine(cfg)
        # Regardless of what get_carousel_engine returns (it may return the
        # current_engine_instance or a new crossfade), the committed instance
        # must be engine_b — not the stale engine_a.
        assert orch._current_engine_instance is eng_b, (
            "_current_engine_instance must be engine_b immediately after "
            "get_carousel_engine processes a done crossfade"
        )

    def test_h_an_1_on_phase_signal_path_unchanged(self):
        """on_phase_signal must still commit engine_b at progress >= 0.5.

        WHY: regression guard — the existing late-flight path sets
        _current_engine_instance = crossfade.engine_b at progress >= 0.5.
        """
        ov = _make_overlay()
        orch = AnimOrchestrator(ov)
        eng_a, eng_b = _make_engines_pair()
        orch._carousel_engines = ["dna", "perlin_flow"]
        orch._carousel_key = "dna"
        orch._carousel_idx = 0
        orch._current_engine_instance = eng_a

        late_cf = MagicMock(spec=CrossfadeEngine)
        late_cf.progress = 0.7
        late_cf.engine_b = eng_b
        orch._carousel_crossfade = late_cf

        cfg = _make_cfg(carousel=True, carousel_interval_s=9999,
                        phase_aware_carousel=True, phase_crossfade_speed=0.04)
        with patch.object(orch, "pick_carousel_candidate", return_value="perlin_flow"):
            orch.on_phase_signal("thinking", cfg)

        assert orch._current_engine_instance is eng_b, (
            "on_phase_signal late-flight path must commit crossfade.engine_b"
        )


# ── M-AN-1 + M-AN-7: timer contract ──────────────────────────────────────────

class TestMANTimerContract:
    """M-AN-1: _auto_hide_handle uses _deregister_timer, not bare .stop().
    M-AN-7: flush resets _reveal_failure_count on success.
    """

    def test_m_an_1_deregister_timer_called_not_stop(self):
        """All three _auto_hide_handle stop sites must call _deregister_timer.

        WHY: bare .stop() bypasses the managed-timer registry; the timer entry
        stays in _managed_timers and _stop_all_managed double-stops it.
        """
        # Import to check the source code for the pattern — simpler than
        # instantiating the full Textual widget.
        import inspect
        from hermes_cli.tui import drawbraille_overlay
        src = inspect.getsource(drawbraille_overlay.DrawbrailleOverlay)

        # Count deregister_timer calls on the auto_hide_handle
        deregister_count = src.count("self._deregister_timer(self._auto_hide_handle)")
        assert deregister_count == 3, (
            f"Expected 3 _deregister_timer(self._auto_hide_handle) calls, "
            f"found {deregister_count}. Bare .stop() bypasses managed-timer registry."
        )

        # Ensure no bare .stop() remains on _auto_hide_handle
        import re
        bare_stop = re.findall(r"self\._auto_hide_handle\.stop\(\)", src)
        assert not bare_stop, (
            f"Bare _auto_hide_handle.stop() calls still present: {bare_stop}"
        )

    def test_m_an_7_flush_resets_failure_count(self):
        """CharacterPacer.flush must reset _reveal_failure_count=0 on success.

        WHY: without the reset, a transient error permanently suppresses further
        flush calls from notifying callers — silent data loss.
        """
        received: list[str] = []

        def on_reveal(data: str) -> None:
            received.append(data)

        # Use cps=1 so feed() buffers (not passes through).
        # app=None means feed() passes through, so we inject buf directly.
        pacer = CharacterPacer(cps=1, on_reveal=on_reveal)
        pacer._reveal_failure_count = 2  # simulate prior failures
        # Inject buffered chars directly (bypasses app-timer path)
        pacer._buf.extend("hello")
        pacer.flush()

        assert pacer._reveal_failure_count == 0, (
            "flush must reset _reveal_failure_count to 0 after successful on_reveal"
        )
        assert "hello" in "".join(received)


# ── M-AN-2, M-AN-4, M-AN-6: robustness ───────────────────────────────────────

class TestMANRobustness:
    """M-AN-2: None SDF → empty string.
    M-AN-4: fallback engine cached across calls.
    M-AN-6: TrailCanvas not reallocated per frame.
    """

    def test_m_an_2_none_sdf_returns_empty_string(self):
        """_render_frame returns '' when baker.get() yields None for either SDF.

        WHY: without the guard, None * float raises TypeError and crashes the
        render loop, dropping a frame with an unhandled exception.
        """
        from hermes_cli.tui.sdf_morph import SDFMorphEngine, MorphState
        eng = SDFMorphEngine.__new__(SDFMorphEngine)
        # Minimal state — MorphState requires char_a and char_b (dataclass)
        eng._state = MorphState(char_a="A", char_b="B")
        eng._state.t = 0.5

        baker = MagicMock()
        baker.get.return_value = None  # simulate not-ready baker
        eng._baker = baker

        with patch.object(type(eng), "_ensure_baker", return_value=baker):
            result = eng._render_frame(20, 10)

        assert result == "", (
            "_render_frame must return '' when baker.get() returns None "
            "(prevents TypeError on None * float arithmetic)"
        )

    def test_m_an_4_fallback_instance_cached(self):
        """SDF permanently-failed path must return the same object across calls.

        WHY: per-call _ENGINES[fallback]() allocates a new engine each frame,
        wasting memory and losing any warm state the engine accumulates.
        """
        ov = _make_overlay(animation="sdf_morph")
        orch = AnimOrchestrator(ov)
        orch._sdf_permanently_failed = True
        cfg = _make_cfg(sdf_warmup_engine="dna", animation="sdf_morph",
                        carousel=False)
        params = _make_params()

        e1 = orch.get_sdf_engine(params, cfg, "#ffffff", None)
        e2 = orch.get_sdf_engine(params, cfg, "#ffffff", None)

        assert e1 is e2, (
            "get_sdf_engine must return the same fallback instance on consecutive "
            "calls when permanently failed — no per-call allocation."
        )

    def test_m_an_6_trail_not_reallocated_per_frame(self):
        """PerlinFlowEngine must reuse _trail across consecutive next_frame calls.

        WHY: per-frame _make_trail_canvas() discards accumulated trail history,
        defeating the persistence that makes the animation look smooth.
        """
        from hermes_cli.tui.anim_engines._base import _make_trail_canvas
        eng = PerlinFlowEngine()
        params = _make_params(trail_decay=0.85)

        call_count = 0
        original_make = _make_trail_canvas

        def counting_make(decay: float):
            nonlocal call_count
            call_count += 1
            return original_make(decay)

        with patch(
            "hermes_cli.tui.anim_engines._flow._make_trail_canvas",
            side_effect=counting_make,
        ):
            eng.next_frame(params)
            eng.next_frame(params)

        assert call_count == 1, (
            f"_make_trail_canvas called {call_count} times; expected 1. "
            "Second next_frame must reuse self._trail."
        )
        assert eng._trail is not None, "self._trail must be set after first next_frame"


# ── M-AN-3, M-AN-5, M-AN-8: config & clamps ──────────────────────────────────

class TestMANConfigClamps:
    """M-AN-3: CrossfadeEngine speed=0 clamped.
    M-AN-5: _DEFAULT_ENGINE_KEY constant exists and replaces literals.
    M-AN-8: CompositeEngine warned flag suppresses per-frame spam.
    """

    def test_m_an_3_crossfade_speed_zero_clamped(self):
        """CrossfadeEngine(speed=0) must clamp speed to >= 1e-3 and advance progress.

        WHY: speed=0 means progress never advances — crossfade hangs forever,
        stuck rendering the blend of engine_a and engine_b indefinitely.
        """
        eng_a, eng_b = _make_engines_pair()
        cf = CrossfadeEngine(eng_a, eng_b, speed=0)

        assert cf.speed >= 1e-3, (
            f"CrossfadeEngine.speed clamped to {cf.speed}; expected >= 1e-3. "
            "speed=0 produces a permanently stalled crossfade."
        )

        # Call next_frame several times; progress must advance
        params = _make_params()
        for _ in range(10):
            cf.next_frame(params)

        assert cf.progress > 0, (
            "progress must advance after 10 next_frame calls with speed=0 input "
            "(clamped to 1e-3 ensures the crossfade completes)"
        )

    def test_m_an_5_default_engine_key_constant(self):
        """_DEFAULT_ENGINE_KEY must exist, equal 'dna', and replace the 7 literal sites.

        WHY: a hardcoded 'dna' in 7 separate sites means renaming the default
        engine requires hunting 7 independent changes — fragile and error-prone.
        """
        assert _DEFAULT_ENGINE_KEY == "dna", (
            f"_DEFAULT_ENGINE_KEY is {_DEFAULT_ENGINE_KEY!r}; expected 'dna'"
        )

        # AST scan of anim_orchestrator for bare "dna" string literals outside
        # the constant definition and the 3 allowed runtime-fallback lines.
        import hermes_cli.tui.anim_orchestrator as _mod
        import inspect
        src = inspect.getsource(_mod)
        tree = ast.parse(src)

        forbidden_lines: list[int] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value == "dna":
                line = node.lineno
                line_text = src.splitlines()[line - 1]
                # Allow: the constant definition itself
                if "_DEFAULT_ENGINE_KEY" in line_text:
                    continue
                # Allow: the 3 runtime user-config fallback patterns
                if 'or "dna"' in line_text and "sdf_warmup_engine" in line_text:
                    continue
                if 'or "dna"' in line_text and "warmup_key" in line_text:
                    continue
                forbidden_lines.append(line)

        assert not forbidden_lines, (
            f"Bare 'dna' string literals remain at lines {forbidden_lines} in "
            "anim_orchestrator.py; they should use _DEFAULT_ENGINE_KEY."
        )

    def test_m_an_8_composite_warned_flag_suppresses_spam(self):
        """CompositeEngine.next_frame warning must fire once, not per-frame.

        WHY: with 4 layers (cap=3) and a 60fps animation loop, the warning
        fills the log with ~3600 identical lines per minute — unusable noise.
        """
        eng_a, eng_b = _make_engines_pair()
        eng_c = MagicMock()
        eng_c.next_frame.return_value = "c"
        eng_d = MagicMock()
        eng_d.next_frame.return_value = "d"

        comp = CompositeEngine([eng_a, eng_b, eng_c, eng_d])
        params = _make_params()

        with patch("hermes_cli.tui.anim_engines._composite._log") as mock_log:
            comp.next_frame(params)
            comp.next_frame(params)
            comp.next_frame(params)

        # warning() must have been called exactly once across all 3 frames
        # (the __init__ warning fires separately and is not counted here because
        # _log is patched only around next_frame calls)
        assert mock_log.warning.call_count == 1, (
            f"_log.warning called {mock_log.warning.call_count} times; expected 1. "
            "The _warned flag must prevent per-frame warning spam."
        )


# ── L-AN-2, L-AN-3, L-AN-4: polish ──────────────────────────────────────────

class TestLANPolish:
    """L-AN-2+4: collision-risk and cache-global comments present.
    L-AN-3: stall_level docstring disambiguates tool_blocks._streaming.
    """

    def test_l_an_2_and_4_collision_comments_present(self):
        """_banner_geo_cache.py and sdf_morph.py must have the specified comments.

        WHY: without them, future maintainers may truncate the hash further
        (increasing collision risk) or make _noise_grid instance-scoped
        (breaking thread safety).
        """
        import inspect
        from hermes_cli.tui import _banner_geo_cache, sdf_morph

        geo_src = inspect.getsource(_banner_geo_cache)
        assert "48-bit prefix" in geo_src, (
            "_banner_geo_cache.py must contain the collision-risk comment "
            "('48-bit prefix') before the return in _make_geo_key"
        )
        assert "birthday-paradox" in geo_src, (
            "_banner_geo_cache.py must contain the birthday-paradox comment"
        )

        sdf_src = inspect.getsource(sdf_morph._noise_grid)
        # Check the broader module source for the comment (inspect.getsource
        # on a decorated function may not include the preceding comment line)
        sdf_module_src = inspect.getsource(sdf_morph)
        assert "Cache global by design" in sdf_module_src, (
            "sdf_morph.py must contain '# Cache global by design' comment "
            "before @functools.lru_cache on _noise_grid"
        )

    def test_l_an_3_stall_level_docstring_disambiguated(self):
        """stall_level.py module docstring must mention 'tool_blocks._streaming'.

        WHY: the plain '_streaming' link was ambiguous — both tool_blocks/_streaming.py
        and services/_streaming.py exist; maintainers need to know which one
        creates the circular import chain.
        """
        import inspect
        from hermes_cli.tui import stall_level

        src = inspect.getsource(stall_level)
        # The first few lines are the docstring
        docstring_lines = src.split("\n")[:10]
        docstring = "\n".join(docstring_lines)

        assert "tool_blocks._streaming" in docstring, (
            "stall_level.py docstring must contain 'tool_blocks._streaming' to "
            "disambiguate from services/_streaming.py in the circular import chain"
        )
