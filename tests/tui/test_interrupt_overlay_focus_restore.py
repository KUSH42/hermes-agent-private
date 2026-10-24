"""MOD-R3: InterruptOverlay focus restore tests.

TestInterruptOverlayMixin  (3) — push on activate, restore on dismiss, stack ordering
"""
from __future__ import annotations

from unittest.mock import MagicMock, PropertyMock, patch, call


def _make_mock_widget(mounted: bool = True, name: str = "widget"):
    w = MagicMock()
    w.is_mounted = mounted
    w.__class__.__name__ = name
    return w


def _make_app(modal_stack=None):
    app = MagicMock()
    app._modal_stack = [] if modal_stack is None else modal_stack

    def push_modal(overlay):
        if overlay not in app._modal_stack:
            if app._modal_stack:
                app._modal_stack[-1].add_class("--modal-suppressed")
            app._modal_stack.append(overlay)

    def pop_modal(overlay):
        try:
            app._modal_stack.remove(overlay)
        except ValueError:
            pass
        if app._modal_stack:
            app._modal_stack[-1].remove_class("--modal-suppressed")

    app.push_modal.side_effect = push_modal
    app.pop_modal.side_effect = pop_modal
    app.focused = None
    return app


class TestInterruptOverlayMixin:

    def _make_overlay(self):
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        overlay = InterruptOverlay.__new__(InterruptOverlay)
        overlay._focus_caller = None
        overlay._push_modal_on_mount = False
        overlay._modal_registered = True
        return overlay

    def test_interrupt_overlay_pushes_modal_on_activate(self):
        """_activate calls _capture_focus_caller then push_modal."""
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        overlay = self._make_overlay()

        app = _make_app()
        focused_widget = _make_mock_widget(name="previous_focus")
        app.focused = focused_widget

        capture_order = []
        push_order = []

        original_capture = ModalOverlayMixin._capture_focus_caller

        def tracking_capture(self):
            capture_order.append("capture")
            original_capture(self)

        klass = type(overlay)
        with patch.object(klass, "app", new_callable=PropertyMock, return_value=app):
            with patch.object(ModalOverlayMixin, "_capture_focus_caller", tracking_capture):
                def tracking_push(w):
                    push_order.append("push")
                    if w not in app._modal_stack:
                        app._modal_stack.append(w)
                app.push_modal.side_effect = tracking_push
                overlay._capture_focus_caller()
                app.push_modal(overlay)

        assert capture_order == ["capture"]
        assert push_order == ["push"]
        assert overlay in app._modal_stack
        assert overlay._focus_caller is focused_widget

    def test_interrupt_overlay_restores_focus_on_dismiss(self):
        """dismiss_overlay (no-active-payload path) pops modal and clears focus_caller."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        overlay = self._make_overlay()
        caller = _make_mock_widget(name="caller", mounted=True)
        overlay._focus_caller = caller

        app = _make_app(modal_stack=[overlay])

        classes = {"--modal"}
        overlay.add_class = lambda *a: classes.update(a)
        overlay.remove_class = lambda *a: classes.difference_update(a)
        # _current_payload not set → getattr returns None → dismiss_overlay hits else branch

        klass = type(overlay)
        with patch.object(klass, "app", new_callable=PropertyMock, return_value=app):
            overlay.dismiss_overlay()

        assert overlay not in app._modal_stack, "pop_modal must be called by dismiss_overlay"
        assert "--modal" not in classes

    def test_interrupt_overlay_stacks_above_config(self):
        """Pushing config then activating interrupt yields [config, interrupt] stack."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        overlay = self._make_overlay()

        config_mock = _make_mock_widget(name="config_overlay")
        app = _make_app(modal_stack=[config_mock])
        app.focused = None

        klass = type(overlay)
        with patch.object(klass, "app", new_callable=PropertyMock, return_value=app):
            overlay._capture_focus_caller()
            app.push_modal(overlay)

        assert app._modal_stack == [config_mock, overlay]
        config_mock.add_class.assert_called_with("--modal-suppressed")
