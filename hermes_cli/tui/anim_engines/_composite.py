"""Composite/crossfade animation engines."""
from __future__ import annotations

from ._base import AnimParams, _layer_frames


class CompositeEngine:
    """Layers multiple engines and blends their frames."""

    def __init__(self, layers: list, blend_mode: str = "overlay") -> None:
        self.layers = layers
        self.blend_mode = blend_mode

    def next_frame(self, params: AnimParams) -> str:
        if not self.layers:
            return ""
        frames = [e.next_frame(params) for e in self.layers]
        result = frames[0]
        for f in frames[1:]:
            result = _layer_frames(result, f, self.blend_mode, params.heat)
        return result


class CrossfadeEngine:
    """Smooth crossfade transition between two engines."""

    def __init__(self, engine_a: object, engine_b: object, speed: float = 0.04) -> None:
        self.engine_a = engine_a
        self.engine_b = engine_b
        self.progress = 0.0
        self.speed = speed

    # CRX-1: advance progress first, then compute heat from the updated value.
    # Without this, the last tick before progress clamps to 1.0 uses a heat
    # that is (speed * 2) below 1.0 — producing a ~4% pixel snap on the final
    # crossfade frame.  By computing heat from the post-advance progress the
    # dissolve function sees heat values that reach 1.0 exactly.
    _HEAT_EPSILON: float = 1e-6  # guards against float rounding keeping heat < 1.0
    # SKN2-20: below this progress, engine_B's contribution is below the perceptible
    # threshold — skip engine_B entirely to save a frame render.
    _CROSSFADE_EPSILON: float = 1e-3

    def next_frame(self, params: AnimParams) -> str:
        if self.progress >= 1.0:
            return self.engine_b.next_frame(params)
        if self.progress < self._CROSSFADE_EPSILON:
            # engine_B contribution imperceptible — skip it; still advance progress
            # so the crossfade timeline is unaffected by the skip.
            self.progress = min(1.0, self.progress + self.speed)
            return self.engine_a.next_frame(params)
        fa = self.engine_a.next_frame(params)
        fb = self.engine_b.next_frame(params)
        self.progress = min(1.0, self.progress + self.speed)
        # heat computed after advance so the final tick reaches heat=1.0 exactly
        heat = min(1.0, 2.0 * self.progress - 1.0 + self._HEAT_EPSILON)  # maps [0,1] → [-1,1+ε]
        return _layer_frames(fa, fb, "dissolve", heat=heat)
