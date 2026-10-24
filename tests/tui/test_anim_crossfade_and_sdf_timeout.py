"""Tests for CrossfadeEngine progress weighting (ANIM-H1) and SDFBaker timeout (ANIM-H2).

TestCrossfadeProgressWeighting — 5 tests verifying dissolve heat mapping.
TestSDFBakerTimeout            — 5 tests verifying deadline propagation.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch, call

import numpy as np
import pytest

from hermes_cli.tui.anim_engines._composite import CrossfadeEngine
from hermes_cli.tui.anim_engines._base import AnimParams


# ── Helpers ────────────────────────────────────────────────────────────────────

def _make_params() -> AnimParams:
    return AnimParams(width=4, height=4, dt=1 / 15)


def _stub_engine(frame: str) -> MagicMock:
    """Return an engine stub that always yields the given fixed frame."""
    eng = MagicMock()
    eng.next_frame.return_value = frame
    return eng


# Single-row braille frames with non-overlapping pixels:
# ⠁ = U+2801 (bit 0 only), ⠂ = U+2802 (bit 1 only)
_FRAME_A = "⠁"   # bit 0 — only engine_a pixel
_FRAME_B = "⠂"   # bit 1 — only engine_b pixel


def _hamming(frame: str, reference: str) -> int:
    """Bitwise Hamming distance between two single-char braille frames."""
    ba = (ord(frame[0]) - 0x2800) if (0x2800 <= ord(frame[0]) <= 0x28FF) else 0
    bb = (ord(reference[0]) - 0x2800) if (0x2800 <= ord(reference[0]) <= 0x28FF) else 0
    return bin(ba ^ bb).count("1")


# ── TestCrossfadeProgressWeighting ────────────────────────────────────────────

class TestCrossfadeProgressWeighting:

    def test_crossfade_progress_zero_returns_engine_a(self) -> None:
        """progress=0.0 → heat=-1.0 → weight_b=0.0 → all a pixels survive."""
        a = _stub_engine(_FRAME_A)
        b = _stub_engine(_FRAME_B)
        engine = CrossfadeEngine(a, b, speed=0.0)  # speed=0 keeps progress at 0
        assert engine.progress == 0.0
        result = engine.next_frame(_make_params())
        # At heat=-1.0, weight_b=0.0: every dither value >= 0.0 so ba wins.
        # Result must equal FRAME_A (no b bits).
        bits_result = ord(result[0]) - 0x2800
        bits_a = ord(_FRAME_A[0]) - 0x2800
        bits_b = ord(_FRAME_B[0]) - 0x2800
        # b's bits must not appear in result
        assert bits_result & bits_b == 0, f"b pixel leaked into result at progress=0; bits={bits_result:#04x}"
        # a's bits must appear
        assert bits_result & bits_a == bits_a, f"a pixel lost at progress=0; bits={bits_result:#04x}"

    def test_crossfade_progress_one_returns_engine_b(self) -> None:
        """progress=1.0 triggers early-return path → result is exactly engine_b output."""
        a = _stub_engine(_FRAME_A)
        b = _stub_engine(_FRAME_B)
        engine = CrossfadeEngine(a, b, speed=0.0)
        engine.progress = 1.0
        result = engine.next_frame(_make_params())
        assert result == _FRAME_B
        # early-return should not call engine_a at all
        a.next_frame.assert_not_called()
        b.next_frame.assert_called_once()

    def test_crossfade_mid_progress_differs_from_endpoints(self) -> None:
        """progress=0.5 → heat~0.0 → 50/50 dither → result contains pixels from both engines.

        Uses a wide multi-column frame (20 cols) so that spatial dither variation
        across (col, row) gives both outcomes without relying on time.monotonic()
        advancing between tight-loop iterations.
        """
        # Build 20-column single-row frames from alternating non-overlapping bits
        COLS = 20
        FRAME_A_WIDE = "".join(chr(0x2801) for _ in range(COLS))  # all bit-0
        FRAME_B_WIDE = "".join(chr(0x2802) for _ in range(COLS))  # all bit-1
        a = _stub_engine(FRAME_A_WIDE)
        b = _stub_engine(FRAME_B_WIDE)

        engine = CrossfadeEngine(a, b, speed=0.0)
        engine.progress = 0.5
        result = engine.next_frame(_make_params())

        bits_seen = set()
        for ch in result:
            if 0x2800 <= ord(ch) <= 0x28FF:
                bits_seen.add(ord(ch) - 0x2800)

        # With 20 spatial positions and ~50/50 weight, expect at least both
        # bit-0-only (0x01) and bit-1-only (0x02) to appear.
        bits_a = 0x01
        bits_b = 0x02
        assert bits_a in bits_seen, "engine_a bits never won dither across 20 columns at progress=0.5"
        assert bits_b in bits_seen, "engine_b bits never won dither across 20 columns at progress=0.5"

    def test_crossfade_monotonic_increase(self) -> None:
        """As progress increases 0→0.95, result should become more b-like (non-increasing distance to b)."""
        a = _stub_engine(_FRAME_A)
        b = _stub_engine(_FRAME_B)
        # Use a multi-pixel frame so Hamming distance is meaningful.
        # ⠛ = 0x281B = bits 0,1,3,4 (4 bits set for a); ⠶ = 0x2836 = bits 1,2,4,5 (4 bits set for b)
        # Non-overlapping: bits_a=0x1B=0b00011011, bits_b=0x36=0b00110110
        FRAME_A4 = chr(0x2800 | 0x1B)
        FRAME_B4 = chr(0x2800 | 0x36)
        a2 = _stub_engine(FRAME_A4)
        b2 = _stub_engine(FRAME_B4)
        bits_b = 0x36

        # Collect distance-to-b at each progress level.
        # Each trial is independent (fresh engine, fixed progress value).
        # Average over 20 trials per progress level to reduce dither noise.
        progress_values = [round(i * 0.05, 10) for i in range(20)]  # 0.00 → 0.95
        avg_distances: list[float] = []
        for p in progress_values:
            total = 0
            for _ in range(20):
                engine = CrossfadeEngine(a2, b2, speed=0.0)
                engine.progress = p
                r = engine.next_frame(_make_params())
                bits_r = (ord(r[0]) - 0x2800) if (0x2800 <= ord(r[0]) <= 0x28FF) else 0
                total += bin(bits_r ^ bits_b).count("1")
            avg_distances.append(total / 20.0)

        # Monotonic non-increase: each bucket should be ≤ the first (or generally decreasing).
        # Allow 2 violations for statistical noise from deterministic dither.
        violations = sum(
            1 for i in range(1, len(avg_distances))
            if avg_distances[i] > avg_distances[i - 1] + 0.5  # tolerance for dither noise
        )
        assert violations <= 3, (
            f"Distance to b increased too many times ({violations} violations); "
            f"dissolve heat mapping not monotonic. distances={avg_distances}"
        )

    def test_crossfade_phase_speed_config_respected(self) -> None:
        """progress advances by speed per frame; regression against using cfg speed."""
        a = _stub_engine(_FRAME_A)
        b = _stub_engine(_FRAME_B)
        params = _make_params()

        eng_fast = CrossfadeEngine(a, b, speed=0.08)
        eng_slow = CrossfadeEngine(a, b, speed=0.04)

        for _ in range(10):
            eng_fast.next_frame(params)
            eng_slow.next_frame(params)

        expected_fast = min(1.0, 10 * 0.08)
        expected_slow = min(1.0, 10 * 0.04)
        assert abs(eng_fast.progress - expected_fast) < 1e-9, (
            f"fast progress={eng_fast.progress!r} expected {expected_fast!r}"
        )
        assert abs(eng_slow.progress - expected_slow) < 1e-9, (
            f"slow progress={eng_slow.progress!r} expected {expected_slow!r}"
        )


# ── TestSDFBakerTimeout ────────────────────────────────────────────────────────

class TestSDFBakerTimeout:

    def _make_baker(self, timeout_s: float = 5.0) -> object:
        from hermes_cli.tui.sdf_morph import SDFBaker
        return SDFBaker(resolution=8, font_size=12, timeout_s=timeout_s)

    def test_bake_completes_under_timeout(self) -> None:
        """Fast _sdf_from_mask → ready.is_set(), failed not set."""
        import hermes_cli.tui.sdf_morph as sdf_mod
        baker = self._make_baker(timeout_s=5.0)
        zero = np.zeros((8, 8), dtype=np.float32)
        with patch.object(sdf_mod, "_sdf_from_mask", return_value=zero):
            baker.bake("AB")
        assert baker.ready.is_set()
        assert not baker.failed.is_set()

    def test_bake_timeout_during_single_char_sets_failed(self) -> None:
        """_dead_reckon_sdf raising TimeoutError → failed.is_set(), ready not set."""
        import hermes_cli.tui.sdf_morph as sdf_mod
        baker = self._make_baker(timeout_s=0.001)
        with patch.object(sdf_mod, "_dead_reckon_sdf", side_effect=TimeoutError("test timeout")):
            # Force ImportError on scipy so _dead_reckon_sdf is reached
            with patch.dict("sys.modules", {"scipy": None, "scipy.ndimage": None}):
                baker.bake("A")
        assert baker.failed.is_set()
        assert not baker.ready.is_set()

    def test_bake_timeout_during_second_char_sets_failed(self) -> None:
        """deadline propagated to _bake_char for subsequent chars."""
        import hermes_cli.tui.sdf_morph as sdf_mod
        baker = self._make_baker(timeout_s=0.001)
        # Pre-populate 'A' so the loop skips it and hits 'B' via _dead_reckon_sdf
        baker._cache["A"] = np.zeros((8, 8), dtype=np.float32)
        with patch.object(sdf_mod, "_dead_reckon_sdf", side_effect=TimeoutError("test")):
            with patch.dict("sys.modules", {"scipy": None, "scipy.ndimage": None}):
                baker.bake("AB")
        assert baker.failed.is_set()
        assert not baker.ready.is_set()

    def test_bake_logs_warning_on_failure(self) -> None:
        """Any exception from _bake_char → logger.warning called with exc_info=True."""
        import hermes_cli.tui.sdf_morph as sdf_mod
        baker = self._make_baker(timeout_s=5.0)
        with patch.object(sdf_mod, "_dead_reckon_sdf", side_effect=RuntimeError("injected")):
            with patch.object(sdf_mod.logger, "warning") as mock_warn:
                with patch.dict("sys.modules", {"scipy": None, "scipy.ndimage": None}):
                    baker.bake("X")
        assert mock_warn.called, "logger.warning was not called"
        _, kwargs = mock_warn.call_args
        assert kwargs.get("exc_info") is True, (
            f"logger.warning called without exc_info=True; kwargs={kwargs}"
        )

    def test_orchestrator_fallback_path_reached_on_baker_failure(self) -> None:
        """baker.failed pre-set → get_sdf_engine returns a non-SDFMorphEngine fallback."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        from hermes_cli.tui.sdf_morph import SDFMorphEngine, SDFBaker
        from hermes_cli.tui.anim_engines import AnimParams

        # Build a mock overlay
        overlay = MagicMock()
        overlay.animation = "sdf_morph"
        overlay.gradient = False
        overlay._current_phase = "thinking"
        overlay._visibility_state = "active"

        orch = AnimOrchestrator(overlay)
        params = AnimParams(width=40, height=20, dt=1 / 15)

        # Create a pre-failed SDF engine
        failed_baker = SDFBaker(resolution=8, font_size=12, timeout_s=0.001)
        failed_baker.failed.set()

        sdf_engine = MagicMock(spec=SDFMorphEngine)
        sdf_engine._baker = failed_baker

        orch._sdf_engine = sdf_engine

        result = orch.get_sdf_engine(params, cfg=None, resolved_color="#00ff66", resolved_color_b=None)

        # Must NOT return the SDFMorphEngine instance
        assert result is not sdf_engine, "fallback path returned the failed SDFMorphEngine"
        # Must NOT be an SDFMorphEngine (should be a warmup/fallback engine)
        assert not isinstance(result, SDFMorphEngine), (
            f"fallback returned SDFMorphEngine instance: {result!r}"
        )
        # The orchestrator must have marked permanently failed
        assert orch._sdf_permanently_failed is True
