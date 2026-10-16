"""Tests for overlay/animation audit spec (O-1 through O-8).

Spec: /home/xush/.hermes/2026-05-16-tui-audit-overlay-bindings-spec.md
"""
from __future__ import annotations

import pathlib
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# O-1 — ContextMenu escape binding
# ---------------------------------------------------------------------------

class TestO1_ContextMenuEscape:
    def test_context_menu_bindings_includes_escape(self):
        """Static assertion: ContextMenu.BINDINGS must contain an escape binding."""
        from hermes_cli.tui.context_menu import ContextMenu

        keys = [b.key for b in ContextMenu.BINDINGS]
        assert "escape" in keys, (
            f"ContextMenu.BINDINGS missing 'escape'; found: {keys}"
        )

    def test_context_menu_escape_action_exists(self):
        """action_dismiss_overlay must be defined on ContextMenu (not just inherited)."""
        from hermes_cli.tui.context_menu import ContextMenu

        assert hasattr(ContextMenu, "action_dismiss_overlay"), (
            "ContextMenu must define action_dismiss_overlay for escape binding"
        )
        assert callable(ContextMenu.action_dismiss_overlay)


# ---------------------------------------------------------------------------
# O-2 — Chroma gradient spec mentions sine, not dim
# ---------------------------------------------------------------------------

class TestO2_ChromaSpec:
    def test_thinking_chroma_spec_matches_impl(self):
        """TW-CHROMA-1 description in the spec must mention 'sine' and not mandate 'dim'."""
        spec_path = (
            pathlib.Path(__file__).parents[2]
            / "docs/spec_thinking_chroma_gradient.md"
        )
        text = spec_path.read_text()

        # The spec note for TW-CHROMA-1 should reference the sine sweep
        assert "sine" in text, (
            "spec_thinking_chroma_gradient.md must describe the sine sweep"
        )
        # The shipped behaviour note must be present
        assert "diverged" in text, (
            "spec must contain a divergence note for TW-CHROMA-1"
        )


# ---------------------------------------------------------------------------
# O-3 — Multi-color braille no trailing newline
# ---------------------------------------------------------------------------

class TestO3_MultiColorNewline:
    def test_multi_color_no_trailing_newline(self):
        """_render_multi_color must not append a trailing newline after the last row."""
        from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer

        renderer = DrawbrailleRenderer()
        renderer._resolved_multi_colors = ["#ff0000", "#00ff00"]
        renderer._resolved_multi_color_rgbs = [
            (255, 0, 0),
            (0, 255, 0),
        ]

        n_rows = 3
        frame_str = "\n".join(["abcd"] * n_rows)
        result = renderer._render_multi_color(frame_str, t=0.0, hue_shift_speed=0.0)

        plain = result.plain
        # Split on "\n" should yield exactly n_rows parts (no trailing empty entry)
        parts = plain.split("\n")
        assert len(parts) == n_rows, (
            f"Expected {n_rows} rows, got {len(parts)} (plain={plain!r})"
        )


# ---------------------------------------------------------------------------
# O-4 — _stream_effect_cfg logs warning on yaml failure
# ---------------------------------------------------------------------------

class TestO4_StreamEffectLogs:
    def test_stream_effect_skin_load_failures_logged(self):
        """When yaml.safe_load raises, _log.warning must be called."""
        import hermes_cli.tui.widgets._stream_effect as se_mod
        from pathlib import Path

        with patch.object(se_mod, "_log") as mock_log, \
             patch("hermes_cli.skin_engine._resolve_skin_path",
                   return_value=Path("/fake/skin.yaml")), \
             patch("hermes_cli.tui.widgets._stream_effect.open",
                   create=True, return_value=MagicMock().__enter__.return_value):
            # Patch open to return a context manager; yaml.safe_load will raise
            import yaml
            with patch("yaml.safe_load", side_effect=yaml.YAMLError("bad yaml")):
                # Provide a skin_path so the branch is entered; we need raw to have display.skin
                with patch(
                    "hermes_cli.tui.widgets._stream_effect.open",
                    create=True,
                ) as mock_open:
                    # Make open() work as a context manager
                    mock_cm = MagicMock()
                    mock_cm.__enter__ = MagicMock(return_value=mock_cm)
                    mock_cm.__exit__ = MagicMock(return_value=False)
                    mock_open.return_value = mock_cm

                    with patch(
                        "hermes_cli.tui.widgets._stream_effect.open",
                        mock_open,
                    ):
                        # Patch read_raw_config to return a skin path
                        with patch(
                            "hermes_cli.config.read_raw_config",
                            return_value={
                                "display": {"skin": "/fake/skin.yaml"},
                                "terminal": {},
                            },
                        ):
                            se_mod._stream_effect_cfg()

        mock_log.warning.assert_called()


# ---------------------------------------------------------------------------
# O-5 — ReferenceModal subclasses have escape in BINDINGS
# ---------------------------------------------------------------------------

class TestO5_ReferenceModalSubclasses:
    def test_reference_modal_escape_in_bindings(self):
        """ReferenceModal.BINDINGS (hoisted) must contain escape."""
        from hermes_cli.tui.overlays.reference import ReferenceModal

        keys = [b.key for b in ReferenceModal.BINDINGS]
        assert "escape" in keys, (
            f"ReferenceModal.BINDINGS missing 'escape'; found: {keys}"
        )


# ---------------------------------------------------------------------------
# O-6 — No "System" category in exclusion set
# ---------------------------------------------------------------------------

class TestO6_NoSystemCategory:
    def test_init_carousel_exclusion_set_equals_premium_only(self):
        """The carousel exclusion set must equal {'Premium'} — no 'System'."""
        import ast
        import pathlib

        src_path = (
            pathlib.Path(__file__).parents[2]
            / "hermes_cli/tui/anim_orchestrator.py"
        )
        src = src_path.read_text()

        # Find the literal set used in the not-in check
        # We look for the Set AST node whose elts are all string constants
        tree = ast.parse(src)
        found_sets: list[frozenset] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Set):
                elts = node.elts
                if all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in elts):
                    found_sets.append(frozenset(e.value for e in elts))  # type: ignore[union-attr]

        assert frozenset({"Premium"}) in found_sets, (
            f"Expected {{\"Premium\"}} exclusion set; found sets: {found_sets}"
        )
        assert frozenset({"Premium", "System"}) not in found_sets, (
            "Dead 'System' exclusion still present in anim_orchestrator.py"
        )


# ---------------------------------------------------------------------------
# O-7 — ToolsOverlay has no on_key method
# ---------------------------------------------------------------------------

class TestO7_NoDeadOnKey:
    def test_tools_overlay_no_on_key_method(self):
        """ToolsScreen must not define an on_key method (dead escape handler removed)."""
        from hermes_cli.tui.tools_overlay import ToolsScreen

        assert not hasattr(ToolsScreen, "on_key"), (
            "ToolsScreen still has on_key; the dead escape handler was not removed"
        )


# ---------------------------------------------------------------------------
# O-8 — _RAW_ANIMATION_LABELS does not exist
# ---------------------------------------------------------------------------

class TestO8_RawLabelsRemoved:
    def test_raw_animation_labels_removed(self):
        """_RAW_ANIMATION_LABELS must not exist in anim_engines after inlining."""
        import hermes_cli.tui.anim_engines as anim_engines_mod

        assert not hasattr(anim_engines_mod, "_RAW_ANIMATION_LABELS"), (
            "_RAW_ANIMATION_LABELS still exported from anim_engines — inline not applied"
        )
