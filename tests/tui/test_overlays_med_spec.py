"""Tests for 2026-05-16-misc-med-overlays-spec.md — M-1..M-5 + L-3/L-4."""
from __future__ import annotations

import inspect
import textwrap
from unittest.mock import MagicMock, patch, call

import pytest
from rich.style import Style
from rich.text import Text


# ---------------------------------------------------------------------------
# M-1: Redundant sdf_morph guard removed from pick_carousel_candidate
# ---------------------------------------------------------------------------


class TestM1RedundantSdfMorphGuard:
    def test_carousel_picker_no_sdf_morph_guard(self) -> None:
        """pick_carousel_candidate source must not contain `k != "sdf_morph"` guards."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator

        src = inspect.getsource(AnimOrchestrator.pick_carousel_candidate)
        assert '"sdf_morph"' not in src, (
            'pick_carousel_candidate still contains an explicit `k != "sdf_morph"` guard; '
            "M-1 fix not applied"
        )


# ---------------------------------------------------------------------------
# M-2: Trailing-newline parity between gradient and multi-color paths
# ---------------------------------------------------------------------------


class TestM2TrailingNewlineParity:
    """Gradient render path must not append a trailing newline after the last row."""

    def _make_renderer(self):
        from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer

        r = DrawbrailleRenderer.__new__(DrawbrailleRenderer)
        # Seed the minimum attributes needed by render_frame
        r._resolved_multi_colors = None
        r._resolved_multi_color_rgbs = None
        r._multi_color_row_buf = []
        r._resolved_color = "#00ff88"
        r._resolved_color_b = "#0088ff"
        r._fade_state = "stable"
        r._fade_step = 0
        r._fade_alpha = 1.0
        return r

    def test_gradient_render_no_trailing_newline(self) -> None:
        """Gradient path: rendered Text.plain must not end with '\\n'."""
        r = self._make_renderer()
        frame = "row0\nrow1\nrow2"
        result: Text = r.render_frame(
            frame, t=0.0, cfg=None, visibility_state="active",
            gradient=True, hue_shift_speed=0.0
        )
        assert result is not None
        assert not result.plain.endswith("\n"), (
            f"Gradient render produced trailing newline. plain={result.plain!r}"
        )

    def test_gradient_and_multi_color_same_height(self) -> None:
        """Gradient and multi-color paths must produce the same number of lines."""
        r = self._make_renderer()
        frame = "abc\ndef\nghi"

        # Gradient path
        grad_result: Text = r.render_frame(
            frame, t=0.0, cfg=None, visibility_state="active",
            gradient=True, hue_shift_speed=0.0
        )
        assert grad_result is not None
        grad_lines = grad_result.plain.split("\n")

        # Multi-color path — reset and set multi-color attrs
        r._resolved_multi_colors = ["#00ff88", "#0088ff"]
        r._resolved_multi_color_rgbs = [(0, 255, 136), (0, 136, 255)]
        mc_result: Text = r.render_frame(
            frame, t=0.0, cfg=None, visibility_state="active",
            gradient=False, hue_shift_speed=0.0
        )
        assert mc_result is not None
        mc_lines = mc_result.plain.split("\n")

        assert len(grad_lines) == len(mc_lines), (
            f"Line count mismatch: gradient={len(grad_lines)}, multi_color={len(mc_lines)}"
        )


# ---------------------------------------------------------------------------
# M-3: _NON_CAROUSEL_ENGINES constant and init_carousel uses it
# ---------------------------------------------------------------------------


class TestM3NonCarouselEngines:
    def test_non_carousel_engines_constant_excludes_sdf_morph(self) -> None:
        """_NON_CAROUSEL_ENGINES must exist and contain 'sdf_morph'."""
        from hermes_cli.tui.anim_engines.registry import _NON_CAROUSEL_ENGINES

        assert isinstance(_NON_CAROUSEL_ENGINES, frozenset)
        assert "sdf_morph" in _NON_CAROUSEL_ENGINES

    def test_init_carousel_skips_non_carousel(self) -> None:
        """After init_carousel, _carousel_engines must not contain sdf_morph."""
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        from hermes_cli.tui.anim_engines.registry import _NON_CAROUSEL_ENGINES

        orch = AnimOrchestrator.__new__(AnimOrchestrator)
        orch._carousel_engines = []
        orch._carousel_idx = 0
        orch._carousel_last_switch = 0.0
        orch._carousel_crossfade = None
        orch._carousel_key = ""
        orch._current_engine_instance = None
        orch._current_engine_key = ""
        orch._overlay = MagicMock()

        cfg = MagicMock()
        cfg.carousel = True

        orch.init_carousel(cfg)

        assert "sdf_morph" not in orch._carousel_engines, (
            "init_carousel still includes sdf_morph in _carousel_engines"
        )
        # Premium category is fully removed — no engine in carousel should have it
        from hermes_cli.tui.anim_engines.registry import _RAW_ENGINE_META
        for k in orch._carousel_engines:
            meta = _RAW_ENGINE_META.get(k, {})
            assert meta.get("category") != "Premium", (
                f"Engine {k!r} still has category='Premium' in _RAW_ENGINE_META"
            )


# ---------------------------------------------------------------------------
# M-4: super().on_mount MRO walk past ModalOverlayMixin in 5 overlays
# ---------------------------------------------------------------------------


def _get_overlay_classes():
    """Return the 5 overlay classes that M-4 targets."""
    from hermes_cli.tui.context_menu import ContextMenu
    from hermes_cli.tui.overlays.reference import ReferenceModal
    from hermes_cli.tui.overlays.config import ConfigOverlay
    from hermes_cli.tui.overlays._legacy import SessionOverlay, ToolPanelHelpOverlay
    return [ContextMenu, ReferenceModal, ConfigOverlay, SessionOverlay, ToolPanelHelpOverlay]


class TestM4OverlayOnMountSuperWalk:
    """M-4: on_mount in each of the 5 overlays walks past ModalOverlayMixin via MRO."""

    @pytest.mark.parametrize("cls", _get_overlay_classes())
    def test_overlay_on_mount_walks_past_modal_mixin(self, cls) -> None:
        """on_mount source must contain the MRO-walk pattern past ModalOverlayMixin."""
        src = inspect.getsource(cls.on_mount)
        assert "super(ModalOverlayMixin, self)" in src, (
            f"{cls.__name__}.on_mount is missing the "
            "`super(ModalOverlayMixin, self)` MRO-walk pattern (M-4 fix not applied)"
        )

    @pytest.mark.parametrize("cls", _get_overlay_classes())
    def test_overlay_on_mount_does_not_call_modal_mixin_on_mount(self, cls) -> None:
        """ModalOverlayMixin.on_mount must NOT be directly called (intentional bypass holds)."""
        import re

        src = inspect.getsource(cls.on_mount)
        # Match actual call sites only (not comment lines starting with #)
        # A call site is any non-comment line containing ModalOverlayMixin.on_mount()
        non_comment_lines = [
            ln for ln in src.splitlines()
            if not ln.lstrip().startswith("#")
        ]
        direct_calls = [
            ln for ln in non_comment_lines
            if re.search(r"ModalOverlayMixin\.on_mount\(\)", ln)
        ]
        assert not direct_calls, (
            f"{cls.__name__}.on_mount has a direct ModalOverlayMixin.on_mount() call "
            "on a non-comment line — the intentional bypass is broken"
        )


# ---------------------------------------------------------------------------
# M-5: No unused Label import in skill_picker
# ---------------------------------------------------------------------------


class TestM5SkillPickerNoLabelImport:
    def test_skill_picker_no_unused_label_import(self) -> None:
        """skill_picker.py must not import Label from textual.widgets."""
        import importlib
        import importlib.util
        import pathlib

        path = pathlib.Path(__file__).parents[2] / "hermes_cli/tui/overlays/skill_picker.py"
        source = path.read_text()
        # The import line must not contain Label
        import_lines = [ln for ln in source.splitlines() if "from textual.widgets import" in ln]
        for line in import_lines:
            assert "Label" not in line, (
                f"skill_picker.py still imports Label: {line!r}"
            )


# ---------------------------------------------------------------------------
# L-3: ModalOverlayMixin.dismiss_overlay documents the tri-name contract
# ---------------------------------------------------------------------------


class TestL3DismissTriNameDocumented:
    def test_modal_mixin_documents_tri_name_dismiss(self) -> None:
        """dismiss_overlay source must contain the tri-name contract comment."""
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

        src = inspect.getsource(ModalOverlayMixin.dismiss_overlay)
        assert "three names by design" in src, (
            "ModalOverlayMixin.dismiss_overlay is missing the tri-name contract comment "
            "(L-3 fix not applied or comment text changed)"
        )


# ---------------------------------------------------------------------------
# L-4: dismiss_overlay catches (NoMatches, RuntimeError) only — not broad Exception
# ---------------------------------------------------------------------------


class TestL4DismissOverlayNarrowCatch:
    def _make_mixin_instance(self):
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        from textual.widget import Widget

        class _StubOverlay(ModalOverlayMixin, Widget):
            pass

        inst = object.__new__(_StubOverlay)
        return inst

    def test_dismiss_overlay_swallows_nomatches(self) -> None:
        """dismiss_overlay must swallow NoMatches without propagating."""
        from textual.css.query import NoMatches

        inst = self._make_mixin_instance()

        def raise_nomatches():
            raise NoMatches("already removed")

        inst.remove = raise_nomatches  # type: ignore[attr-defined]
        # Must not raise
        inst.dismiss_overlay()

    def test_dismiss_overlay_propagates_other_exceptions(self) -> None:
        """dismiss_overlay must NOT swallow ValueError (broad catch removed)."""
        inst = self._make_mixin_instance()

        def raise_value_error():
            raise ValueError("unexpected error")

        inst.remove = raise_value_error  # type: ignore[attr-defined]
        with pytest.raises(ValueError):
            inst.dismiss_overlay()
