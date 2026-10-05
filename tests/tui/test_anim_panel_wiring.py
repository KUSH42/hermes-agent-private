"""Tests for spec-anim-panel-wiring — CAR-1 / CAR-2 / DBG-1 / LAY-1 / panel cap."""
from __future__ import annotations

import ast
import inspect
import time
from unittest.mock import MagicMock

import pytest


# ── Helpers ──────────────────────────────────────────────────────────────────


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


def _make_orch(engines: list[str], idx: int = 0, key: str | None = None):
    """Build an orchestrator with a known carousel pool. Real engine keys only
    so _ENGINE_META lookups behave normally."""
    from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
    orch = AnimOrchestrator(_make_overlay())
    orch._carousel_engines = list(engines)
    orch._carousel_idx = idx
    orch._carousel_key = key if key is not None else engines[idx]
    return orch


# ── CAR-1: cyclic carousel walk ─────────────────────────────────────────────


# Module-level: gate that random import is gone (L-2: outside class so it doesn't
# slip through fixture filters).
def test_carousel_no_random_import() -> None:
    import hermes_cli.tui.anim_orchestrator as m
    tree = ast.parse(inspect.getsource(m))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    assert "random" not in names, (
        "anim_orchestrator must not import random — carousel is now cyclic"
    )


class TestCAR1CarouselCycle:

    def test_cyclic_walk_returns_next_in_order(self) -> None:
        orch = _make_orch(["dna", "perlin_flow", "wave_function", "rotating"], idx=0)
        assert orch._next_cyclic_key(None) == "perlin_flow"

    def test_cyclic_walk_wraps_to_start(self) -> None:
        orch = _make_orch(["dna", "perlin_flow", "wave_function", "rotating"], idx=3)
        assert orch._next_cyclic_key(None) == "dna"

    def test_cyclic_walk_skips_current_key(self) -> None:
        # idx=0, key="perlin_flow" — engine at idx+1 is perlin_flow itself
        orch = _make_orch(["dna", "perlin_flow", "wave_function"], idx=0, key="perlin_flow")
        # Forward walk: idx 1 → "perlin_flow" (skip, == current key) → idx 2 → "wave_function"
        assert orch._next_cyclic_key(None) == "wave_function"

    def test_cyclic_walk_filters_by_allowed_category(self) -> None:
        from hermes_cli.tui.anim_engines import ENGINE_META
        # find one Organic + one Mathematical key
        organic = next(k for k, m in ENGINE_META.items() if m.get("category") == "Organic")
        math_keys = [k for k, m in ENGINE_META.items() if m.get("category") == "Mathematical"]
        assert math_keys, "registry must contain Mathematical engines"
        math_key = math_keys[0]
        # pool: [organic, math, organic2?]
        orch = _make_orch([organic, math_key], idx=0, key=organic)
        assert orch._next_cyclic_key({"Mathematical"}) == math_key

    def test_cyclic_walk_returns_none_when_no_match(self) -> None:
        orch = _make_orch(["dna", "perlin_flow"], idx=0, key="dna")
        # No engine has category "NoSuchCategory"
        assert orch._next_cyclic_key({"NoSuchCategory"}) is None

    def test_cyclic_walk_returns_none_for_singleton_pool(self) -> None:
        orch = _make_orch(["dna"], idx=0, key="dna")
        assert orch._next_cyclic_key(None) is None

    def test_advance_carousel_uses_cyclic_order(self) -> None:
        """Drive 4 advances on a 4-engine pool → A→B→C→D→A."""
        pool = ["dna", "perlin_flow", "wave_function", "rotating"]
        orch = _make_orch(pool, idx=0, key="dna")
        cfg = _make_cfg(
            carousel=True,
            phase_aware_carousel=False,
            carousel_interval_s=0.01,
        )
        seen = ["dna"]
        for _ in range(4):
            # Force interval to elapse
            orch._carousel_last_switch = time.monotonic() - 10.0
            switched = orch.advance_carousel(time.monotonic(), cfg)
            assert switched, "advance must switch when interval elapsed"
            seen.append(orch._carousel_key)
        # Cyclic order
        assert seen == ["dna", "perlin_flow", "wave_function", "rotating", "dna"]

    def test_advance_carousel_phase_aware_walks_within_category(self) -> None:
        from hermes_cli.tui.anim_engines import ENGINE_META
        organic = [k for k, m in ENGINE_META.items() if m.get("category") == "Organic"][:2]
        math = [k for k, m in ENGINE_META.items() if m.get("category") == "Mathematical"][:2]
        if len(organic) < 2 or len(math) < 2:
            pytest.skip("need ≥2 Organic + ≥2 Mathematical engines")
        pool = [organic[0], math[0], organic[1], math[1]]
        orch = _make_orch(pool, idx=0, key=organic[0])
        # thinking → Organic only
        ov = orch._overlay
        ov._current_phase = "thinking"
        cfg = _make_cfg(carousel=True, phase_aware_carousel=True, carousel_interval_s=0.01)
        seen_keys = []
        for _ in range(3):
            orch._carousel_last_switch = time.monotonic() - 10.0
            switched = orch.advance_carousel(time.monotonic(), cfg)
            if switched:
                seen_keys.append(orch._carousel_key)
        # All chosen keys must be Organic
        for k in seen_keys:
            assert ENGINE_META.get(k, {}).get("category") == "Organic"

    def test_pick_carousel_candidate_uses_cyclic_order(self) -> None:
        pool = ["dna", "perlin_flow", "wave_function"]
        orch = _make_orch(pool, idx=0, key="dna")
        cfg = _make_cfg(carousel=True, phase_aware_carousel=False)
        # pick_carousel_candidate doesn't mutate state; it just predicts next
        assert orch.pick_carousel_candidate("thinking", cfg) == "perlin_flow"


# ── CAR-2: init_carousel seeds last_switch ──────────────────────────────────


class TestCAR2InitLastSwitch:

    def test_init_carousel_seeds_last_switch_to_now(self) -> None:
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        orch = AnimOrchestrator(_make_overlay())
        cfg = _make_cfg(carousel=True)
        t0 = time.monotonic()
        orch.init_carousel(cfg)
        assert abs(orch._carousel_last_switch - t0) < 0.5


# ── DBG-1: scrim ────────────────────────────────────────────────────────────


class TestDBG1Scrim:

    @pytest.mark.asyncio
    async def test_scrim_class_present_on_app_compose(self) -> None:
        from textual.app import App
        from hermes_cli.tui.drawbraille_overlay import (
            DrawbrailleOverlay,
            DrawbrailleScrim,
        )

        class _StubApp(App):
            def compose(self):
                yield DrawbrailleScrim()
                yield DrawbrailleOverlay()

        async with _StubApp().run_test() as pilot:
            assert len(pilot.app.query(DrawbrailleScrim)) == 1

    def _call_apply_scrim(self, visible: bool, dim: bool):
        """Call DrawbrailleOverlay._apply_scrim against a stub overlay.

        _apply_scrim only reads self.app, self.has_class, self.dim_bg, so we
        don't need a real DrawbrailleOverlay (which would require Textual app
        context to set the reactive).
        """
        from hermes_cli.tui.drawbraille_overlay import (
            DrawbrailleOverlay, DrawbrailleScrim,
        )
        scrim = MagicMock(spec=DrawbrailleScrim)
        app_mock = MagicMock()
        app_mock.query_one = lambda cls: scrim
        stub = MagicMock()
        stub.app = app_mock
        stub.has_class = lambda c: c == "-visible" and visible
        stub.dim_bg = dim
        # Bind real method to stub
        DrawbrailleOverlay._apply_scrim(stub)
        return scrim

    def test_scrim_hidden_when_overlay_hidden(self) -> None:
        scrim = self._call_apply_scrim(visible=False, dim=True)
        scrim.set_class.assert_any_call(False, "-visible")
        scrim.set_class.assert_any_call(False, "--dim")

    def test_scrim_visible_no_dim_when_dim_bg_off(self) -> None:
        scrim = self._call_apply_scrim(visible=True, dim=False)
        scrim.set_class.assert_any_call(True, "-visible")
        scrim.set_class.assert_any_call(False, "--dim")

    def test_scrim_visible_and_dim_when_dim_bg_on(self) -> None:
        scrim = self._call_apply_scrim(visible=True, dim=True)
        scrim.set_class.assert_any_call(True, "-visible")
        scrim.set_class.assert_any_call(True, "--dim")

    def test_watch_dim_bg_skips_when_overlay_hidden(self) -> None:
        """H-DBG-2: toggling dim_bg while overlay hidden must NOT alter scrim."""
        from hermes_cli.tui.drawbraille_overlay import (
            DrawbrailleOverlay, DrawbrailleScrim,
        )
        scrim = MagicMock(spec=DrawbrailleScrim)
        app_mock = MagicMock()
        app_mock.query_one = lambda cls: scrim
        stub = MagicMock()
        stub.app = app_mock
        stub.has_class = lambda c: False
        DrawbrailleOverlay.watch_dim_bg(stub, True)
        scrim.set_class.assert_not_called()

    def test_scrim_layer_below_overlay(self) -> None:
        """TCSS Screen { layers: ... } must contain 'dim' before 'overlay'."""
        from pathlib import Path
        tcss = Path(__file__).resolve().parents[2] / "hermes_cli" / "tui" / "hermes.tcss"
        text = tcss.read_text()
        # find the layers line under Screen { ... }
        for line in text.splitlines():
            if "layers:" in line and "base" in line:
                parts = line.split(":", 1)[1].strip().rstrip(";").split()
                assert "dim" in parts, f"layers missing 'dim': {parts}"
                assert parts.index("dim") < parts.index("overlay"), (
                    "scrim layer 'dim' must come before 'overlay' in layers tuple"
                )
                return
        pytest.fail("no Screen layers: rule found in hermes.tcss")


# ── LAY-1: CompositeEngine wrap ─────────────────────────────────────────────


class TestLAY1Composite:

    def _orch_with_base(self):
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        orch = AnimOrchestrator(_make_overlay())
        return orch

    def _base_engine(self, orch):
        from hermes_cli.tui.anim_engines import ENGINES
        return ENGINES["dna"]()

    def test_layer_b_empty_returns_base_engine(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="", blend_mode="overlay")
        assert orch._maybe_layer(base, cfg) is base

    def test_layer_b_set_returns_composite(self) -> None:
        from hermes_cli.tui.anim_engines import CompositeEngine
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="perlin_flow", blend_mode="xor")
        wrapped = orch._maybe_layer(base, cfg)
        assert isinstance(wrapped, CompositeEngine)
        assert wrapped.layers[0] is base
        assert wrapped.layers[1] is orch._layer_b_instance

    def test_layer_b_blend_mode_forwarded(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="perlin_flow", blend_mode="xor")
        wrapped = orch._maybe_layer(base, cfg)
        assert wrapped.blend_mode == "xor"

    def test_layer_b_same_as_animation_skipped(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="dna", carousel=False)
        assert orch._maybe_layer(base, cfg) is base

    def test_layer_b_same_as_carousel_key_skipped(self) -> None:
        orch = self._orch_with_base()
        orch._carousel_engines = ["dna", "perlin_flow"]
        orch._carousel_key = "dna"
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="perlin_flow", layer_b="dna", carousel=True)
        assert orch._maybe_layer(base, cfg) is base

    def test_layer_b_differs_from_carousel_key_wraps(self) -> None:
        from hermes_cli.tui.anim_engines import CompositeEngine
        orch = self._orch_with_base()
        orch._carousel_engines = ["dna", "perlin_flow"]
        orch._carousel_key = "perlin_flow"
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="perlin_flow", layer_b="dna", carousel=True)
        wrapped = orch._maybe_layer(base, cfg)
        assert isinstance(wrapped, CompositeEngine)

    def test_layer_b_unknown_key_skipped(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="nonexistent_engine_xyz")
        assert orch._maybe_layer(base, cfg) is base

    def test_layer_b_sdf_morph_skipped(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="sdf_morph")
        assert orch._maybe_layer(base, cfg) is base

    def test_layer_b_over_sdf_base_wraps(self) -> None:
        from hermes_cli.tui.anim_engines import CompositeEngine
        orch = self._orch_with_base()
        base = self._base_engine(orch)  # any non-sdf base used to stand in for SDF instance
        cfg = _make_cfg(animation="sdf_morph", layer_b="dna", blend_mode="overlay")
        # SDF base + non-sdf layer_b is permitted; only layer_b being sdf is excluded.
        # Here animation=sdf_morph, layer_b=dna (different) — wrap.
        wrapped = orch._maybe_layer(base, cfg)
        assert isinstance(wrapped, CompositeEngine)

    def test_layer_b_instance_cached_across_calls(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="perlin_flow", blend_mode="xor")
        w1 = orch._maybe_layer(base, cfg)
        w2 = orch._maybe_layer(base, cfg)
        # Layer B instance must be cached (same object across calls)
        assert w1.layers[1] is w2.layers[1]

    def test_layer_b_reset_clears_cache(self) -> None:
        orch = self._orch_with_base()
        base = self._base_engine(orch)
        cfg = _make_cfg(animation="dna", layer_b="perlin_flow", blend_mode="xor")
        orch._maybe_layer(base, cfg)
        assert orch._layer_b_instance is not None
        orch.reset()
        assert orch._layer_b_instance is None
        assert orch._layer_b_key == ""


# ── Cross-cutting: panel value caps ─────────────────────────────────────────


class TestPanelValueCaps:

    def _fmt(self, name: str, value: object, kind: str = "cycle") -> str:
        # Preload drawbraille_overlay to break the circular import that occurs
        # when anim_config_panel is imported first in test isolation.
        import hermes_cli.tui.drawbraille_overlay  # noqa: F401
        from hermes_cli.tui.widgets.anim_config_panel import (
            AnimConfigPanel, _PanelField,
        )
        f = _PanelField(name=name, label=name, kind=kind, value=value)
        # Method only uses `f`, not self — bypass instantiation.
        return AnimConfigPanel._format_field_value(None, f)  # type: ignore[arg-type]

    def test_layer_b_field_cap_fits_longest_key(self) -> None:
        result = self._fmt("layer_b", "strange_attractor")
        assert result == "strange_attractor"
        assert len(result) == 17

    def test_animation_field_cap_unchanged(self) -> None:
        # Animation badge prefixed → cap 24
        result = self._fmt("animation", "strange_attractor")
        assert len(result) <= 24

    def test_other_cycle_fields_cap_unchanged(self) -> None:
        # A non-animation, non-layer_b cycle field still caps at 16
        result = self._fmt("attractor_type", "a" * 30)
        assert result == "a" * 16
