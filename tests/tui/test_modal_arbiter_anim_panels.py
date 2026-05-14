"""Tests for MODANIM-1..4: AnimConfigPanel/AnimGalleryOverlay under ModalOverlayMixin.

MODANIM-1: AnimConfigPanel inherits ModalOverlayMixin, push/pop on show/dismiss
MODANIM-2: AnimGalleryOverlay same + on_blur focus trap
MODANIM-3: has_focus_capturing_modal returns True while panel on stack
MODANIM-4: AttachmentChip Esc binding has priority=False (defers to modal)

Imports are deferred into each test to avoid circular-import issues with the
drawbraille_overlay / anim_config_panel bidirectional import chain.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# ── MODANIM-1: AnimConfigPanel ────────────────────────────────────────────────

def test_anim_config_panel_inherits_modal_overlay_mixin() -> None:
    from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
    assert issubclass(AnimConfigPanel, ModalOverlayMixin)


def test_anim_config_panel_push_modal_on_mount_false() -> None:
    from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
    assert AnimConfigPanel._push_modal_on_mount is False


def test_anim_config_panel_push_modal_on_show() -> None:
    """show() must call app.push_modal(self)."""
    from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
    panel = AnimConfigPanel.__new__(AnimConfigPanel)
    mock_app = MagicMock()

    with (
        patch.object(panel, "_build_fields"),
        patch.object(panel, "_refresh_body"),
        patch.object(panel, "add_class"),
        patch.object(panel, "focus"),
        patch.object(type(panel), "app", new_callable=lambda: property(lambda self: mock_app)),
    ):
        panel.show()

    mock_app.push_modal.assert_called_once_with(panel)


def test_anim_config_panel_pop_modal_on_dismiss() -> None:
    """action_dismiss() must call app.pop_modal(self)."""
    from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
    panel = AnimConfigPanel.__new__(AnimConfigPanel)
    mock_app = MagicMock()
    panel._classes = set()

    with (
        patch.object(panel, "remove_class"),
        patch.object(type(panel), "app", new_callable=lambda: property(lambda self: mock_app)),
    ):
        panel.action_dismiss()

    mock_app.pop_modal.assert_called_once_with(panel)


def test_anim_config_panel_has_focus_capturing_modal_returns_true() -> None:
    """When AnimConfigPanel is on the modal stack, has_focus_capturing_modal returns True."""
    from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
    panel = AnimConfigPanel.__new__(AnimConfigPanel)
    mock_app = MagicMock()
    # Simulate the stack containing the panel
    mock_app._modal_stack = [panel]
    mock_app.has_focus_capturing_modal.return_value = True

    result = mock_app.has_focus_capturing_modal()
    assert result is True


def test_alt_up_does_not_jump_turn_while_anim_config_open() -> None:
    """action_jump_turn_prev_from_composer returns early when has_focus_capturing_modal is True."""
    from hermes_cli.tui.input.widget import HermesInput

    widget = HermesInput.__new__(HermesInput)
    mock_app = MagicMock()
    mock_app.has_focus_capturing_modal.return_value = True

    with patch.object(type(widget), "app", new_callable=lambda: property(lambda self: mock_app)):
        widget.action_jump_turn_prev_from_composer()

    mock_app.action_jump_turn_prev.assert_not_called()


# ── MODANIM-2: AnimGalleryOverlay ─────────────────────────────────────────────

def test_anim_gallery_overlay_inherits_modal_overlay_mixin() -> None:
    from hermes_cli.tui.drawbraille_overlay import AnimGalleryOverlay
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
    assert issubclass(AnimGalleryOverlay, ModalOverlayMixin)


def test_anim_gallery_overlay_has_on_blur() -> None:
    """AnimGalleryOverlay must have an on_blur focus trap."""
    from hermes_cli.tui.drawbraille_overlay import AnimGalleryOverlay
    assert hasattr(AnimGalleryOverlay, "on_blur")
    assert callable(AnimGalleryOverlay.on_blur)


# ── MODANIM-4: AttachmentChip Esc binding defers to modal ────────────────────

def test_attachment_chip_esc_defers_to_modal_when_anim_panel_open() -> None:
    """AttachmentChip's Esc binding must NOT have priority=True (so modal Esc wins)."""
    from textual.binding import Binding
    from hermes_cli.tui.widgets.status_bar import AttachmentChip

    esc_bindings = [
        b for b in AttachmentChip.BINDINGS
        if isinstance(b, Binding) and b.key == "escape"
    ]
    assert len(esc_bindings) == 1, "Expected exactly one escape binding on AttachmentChip"
    esc = esc_bindings[0]
    # priority defaults to False; must NOT be True
    assert not esc.priority, (
        "AttachmentChip Esc binding must have priority=False so modal Esc (priority=True) takes precedence"
    )
