"""Tests for WIRE-11 (PastePreview modal + paste gate) and WIRE-12 (ErrorDetail
modal + flash history + entry points).

All tests use targeted mocks; no full Textual app is mounted. Modal DOM tests
construct the modal class and inspect `compose()` yield order or call the
action methods directly, mirroring the pattern in `test_apv_open_proposed.py`.
"""
from __future__ import annotations

import time
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_app_stub() -> types.SimpleNamespace:
    """Minimal app stub for command-dispatch tests."""
    from collections import deque
    app = types.SimpleNamespace()
    app._flash_hint = MagicMock()
    app._svc_clipboard = MagicMock()
    app._svc_context = MagicMock()
    app.push_screen = MagicMock()
    app._flash_history = deque(maxlen=20)
    app.run_worker = MagicMock()
    app.ctx = MagicMock()
    app.cli = MagicMock()
    app.cli.agent = None
    app._clear_animation_in_progress = False
    return app


def _make_ctx_service(app):
    """Construct a real ContextMenuService bound to the stub app."""
    from hermes_cli.tui.services.context_menu import ContextMenuService
    svc = ContextMenuService(app)
    return svc


def _make_cmd_service(app):
    from hermes_cli.tui.services.commands import CommandsService
    return CommandsService(app)


# ===========================================================================
# WIRE-11-OVERLAY-NEW — PastePreviewModal
# ===========================================================================


class TestPastePreviewModal:
    def test_modal_dismisses_with_none_on_escape(self):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        m = PastePreviewModal(text="abc")
        m.dismiss = MagicMock()
        m.action_cancel()
        m.dismiss.assert_called_once_with(None)

    def test_enter_commits_text(self):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        m = PastePreviewModal(text="abc")
        m.dismiss = MagicMock()
        m.action_commit()
        m.dismiss.assert_called_once_with("abc")

    @pytest.mark.asyncio
    async def test_modal_renders_text_preview_first_40_lines(self):
        """Payload > 40 lines is truncated for display."""
        from textual.app import App
        from textual.widgets import Static
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal, _PREVIEW_LINE_CAP
        assert _PREVIEW_LINE_CAP == 40
        text = "\n".join(f"line{i}" for i in range(100))

        class _App(App):
            def on_mount(self) -> None:
                self.push_screen(PastePreviewModal(text=text))

        async with _App().run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = pilot.app.screen
            body = screen.query_one("#ppv-body", Static)
            assert "more lines" in str(body.render())


def _walk_widgets(widgets):
    """Yield each widget; expand container children for compose() inspection."""
    for w in widgets:
        yield w
        children = getattr(w, "_nodes", None) or getattr(w, "children", None) or []
        for c in children:
            yield c


# ===========================================================================
# WIRE-11-PASTE-GATE
# ===========================================================================


class TestPasteGate:
    def test_small_text_bypasses_preview(self):
        app = _make_app_stub()
        # Provide a fake input widget for query_one.
        inp = MagicMock()
        app.query_one = MagicMock(return_value=inp)
        svc = _make_ctx_service(app)
        svc._paste_text_into_input("hello " * 10)  # ~60 chars
        # Direct commit path: insert_text called, no push_screen.
        inp.insert_text.assert_called_once()
        app.push_screen.assert_not_called()

    def test_large_text_opens_preview(self):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        app = _make_app_stub()
        app.query_one = MagicMock()
        svc = _make_ctx_service(app)
        big = "x" * 9000  # > _PASTE_PREVIEW_THRESHOLD (8000)
        svc._paste_text_into_input(big)
        # push_screen called with PastePreviewModal instance + callback
        assert app.push_screen.called
        args, _ = app.push_screen.call_args
        assert isinstance(args[0], PastePreviewModal)
        assert args[1] == svc._on_paste_preview_result

    def test_preview_commit_inserts_text(self):
        app = _make_app_stub()
        inp = MagicMock()
        app.query_one = MagicMock(return_value=inp)
        svc = _make_ctx_service(app)
        svc._on_paste_preview_result("foo")
        inp.insert_text.assert_called_once_with("foo")

    def test_preview_cancel_flashes_hint(self):
        app = _make_app_stub()
        svc = _make_ctx_service(app)
        svc._on_paste_preview_result(None)
        app._flash_hint.assert_called_once()
        args, kwargs = app._flash_hint.call_args
        assert "cancel" in args[0].lower()


# ===========================================================================
# WIRE-11-IMAGE-PREVIEW
# ===========================================================================


class TestImagePreview:
    def test_image_payload_opens_preview_with_image_path(self, tmp_path):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        p = tmp_path / "img.png"
        p.write_bytes(b"\x89PNG\r\n\x1a\n")
        m = PastePreviewModal(image_path=p)
        assert m._image_path == p
        assert m._text is None

    def test_image_commit_dispatches_image_path(self, tmp_path):
        """Commit path returns the original image_path via _text (none for image),
        but the modal stores and exposes the image_path attribute for callers."""
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        p = tmp_path / "img.png"
        p.write_bytes(b"\x89PNG")
        m = PastePreviewModal(image_path=p)
        m.dismiss = MagicMock()
        m.action_commit()
        # image-mode modals dismiss with None text — caller inspects image_path
        m.dismiss.assert_called_once_with(None)
        assert m._image_path == p

    def test_image_cancel_returns_none(self, tmp_path):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        p = tmp_path / "img.png"
        p.write_bytes(b"\x89PNG")
        m = PastePreviewModal(image_path=p)
        m.dismiss = MagicMock()
        m.action_cancel()
        m.dismiss.assert_called_once_with(None)


# ===========================================================================
# WIRE-11-COMMIT-CANCEL — Commit / Cancel buttons
# ===========================================================================


class TestCommitCancelButtons:
    def test_commit_button_pressed_dismisses_with_text(self):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        m = PastePreviewModal(text="hi")
        m.dismiss = MagicMock()
        event = MagicMock()
        event.button.id = "commit"
        m.on_button_pressed(event)
        m.dismiss.assert_called_once_with("hi")

    def test_cancel_button_pressed_dismisses_with_none(self):
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
        m = PastePreviewModal(text="hi")
        m.dismiss = MagicMock()
        event = MagicMock()
        event.button.id = "cancel"
        m.on_button_pressed(event)
        m.dismiss.assert_called_once_with(None)

    @pytest.mark.asyncio
    async def test_buttons_present_in_compose(self):
        from textual.app import App
        from textual.widgets import Button
        from hermes_cli.tui.overlays.paste_preview import PastePreviewModal

        class _App(App):
            def on_mount(self) -> None:
                self.push_screen(PastePreviewModal(text="hi"))

        async with _App().run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = pilot.app.screen
            assert len(screen.query("#commit")) == 1
            assert len(screen.query("#cancel")) == 1
            assert isinstance(screen.query_one("#commit"), Button)
            assert isinstance(screen.query_one("#cancel"), Button)


# ===========================================================================
# WIRE-11-SLASH-ENTRY — /paste
# ===========================================================================


class TestPasteSlash:
    def test_slash_paste_invokes_force_preview(self):
        app = _make_app_stub()
        # Capture the read_text callback
        captured_cb = {}
        def _read_text(cb, *a, **k):
            captured_cb["cb"] = cb
        app._svc_clipboard.read_text = _read_text
        svc = _make_cmd_service(app)
        handled = svc.handle_tui_command("/paste")
        assert handled is True
        # Now invoke the callback with payload
        captured_cb["cb"]("payload-text-here")
        app._svc_context._paste_text_into_input.assert_called_once_with(
            "payload-text-here", force_preview=True
        )

    def test_slash_paste_empty_clipboard_flashes_hint(self):
        app = _make_app_stub()
        captured_cb = {}
        def _read_text(cb, *a, **k):
            captured_cb["cb"] = cb
        app._svc_clipboard.read_text = _read_text
        svc = _make_cmd_service(app)
        svc.handle_tui_command("/paste")
        captured_cb["cb"]("")
        # Empty path flashes "clipboard empty", does NOT call _paste_text_into_input
        flashed = " ".join(str(c.args[0]) for c in app._flash_hint.call_args_list)
        assert "clipboard empty" in flashed.lower()
        app._svc_context._paste_text_into_input.assert_not_called()


# ===========================================================================
# WIRE-12-OVERLAY-NEW — ErrorDetailModal
# ===========================================================================


class TestErrorDetailModal:
    def test_modal_dismisses_on_escape(self):
        from hermes_cli.tui.overlays.error_detail import ErrorDetailModal
        from hermes_cli.tui._flash_event import FlashEvent
        events = [FlashEvent(timestamp=time.time(), message="oops", level=30, traceback="T")]
        m = ErrorDetailModal(events)
        m.dismiss = MagicMock()
        m.action_dismiss()
        m.dismiss.assert_called_once_with(None)

    @pytest.mark.asyncio
    async def test_list_renders_one_item_per_event(self):
        from textual.app import App
        from textual.widgets import ListView
        from hermes_cli.tui.overlays.error_detail import ErrorDetailModal, _ErrorListItem
        from hermes_cli.tui._flash_event import FlashEvent
        events = [
            FlashEvent(timestamp=time.time(), message=f"e{i}", level=30, traceback=None)
            for i in range(5)
        ]

        class _App(App):
            def on_mount(self) -> None:
                self.push_screen(ErrorDetailModal(events))

        async with _App().run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = pilot.app.screen
            lv = screen.query_one("#edm-list", ListView)
            items = [c for c in lv.children if isinstance(c, _ErrorListItem)]
            assert len(items) == 5

    def test_selecting_event_renders_traceback_in_detail_pane(self):
        from hermes_cli.tui.overlays.error_detail import ErrorDetailModal, _ErrorListItem
        from hermes_cli.tui._flash_event import FlashEvent
        ev = FlashEvent(timestamp=time.time(), message="oops", level=30, traceback="FULL_TB")
        m = ErrorDetailModal([ev])
        # Stub the detail pane and dispatch a highlight message.
        m._detail_pane = MagicMock()
        item = _ErrorListItem(ev)
        msg = MagicMock()
        msg.item = item
        m.on_list_view_highlighted(msg)
        m._detail_pane.update.assert_called_once_with("FULL_TB")


# ===========================================================================
# WIRE-12-FLASH-HISTORY
# ===========================================================================


class TestFlashHistory:
    def _make_real_app_for_flash(self):
        """Build a tiny shim that calls the real HermesApp._flash_hint logic.

        We bind the method to a plain object that has the required attrs to
        avoid importing the full HermesApp (which would mount Textual).
        """
        from collections import deque
        from hermes_cli.tui.app import HermesApp
        obj = types.SimpleNamespace()
        obj._flash_history = deque(maxlen=20)
        obj.feedback = MagicMock()
        # Bind the unbound method.
        obj._flash_hint = HermesApp._flash_hint.__get__(obj, type(obj))
        return obj

    def test_flash_hint_appends_event(self):
        app = self._make_real_app_for_flash()
        app._flash_hint("x", level=30)
        assert len(app._flash_history) == 1
        ev = app._flash_history[0]
        assert ev.level == 30
        assert ev.message == "x"

    def test_flash_history_respects_maxlen(self):
        app = self._make_real_app_for_flash()
        for i in range(25):
            app._flash_hint(f"e{i}", level=30)
        assert len(app._flash_history) == 20
        # Oldest dropped — first kept is e5
        assert app._flash_history[0].message == "e5"

    def test_flash_event_captures_timestamp(self):
        app = self._make_real_app_for_flash()
        t0 = time.time()
        app._flash_hint("x", level=30)
        assert abs(app._flash_history[0].timestamp - t0) < 0.5

    def test_flash_event_no_prefix_in_stored_message(self):
        app = self._make_real_app_for_flash()
        app._flash_hint("x", level=30)
        # Stored message is raw "x", not "✗ x"
        assert app._flash_history[0].message == "x"

    def test_flash_hint_accepts_traceback_kwarg(self):
        app = self._make_real_app_for_flash()
        app._flash_hint("e", level=30, traceback="T")
        assert app._flash_history[0].traceback == "T"


# ===========================================================================
# WIRE-12-F-KEY-BINDING — F10
# ===========================================================================


class TestFKeyBinding:
    def test_f10_binding_present_in_app(self):
        from hermes_cli.tui.app import HermesApp
        keys = [b.key for b in HermesApp.BINDINGS]
        assert "f10" in keys

    def test_f10_with_error_in_history_opens_overlay(self):
        from collections import deque
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui._flash_event import FlashEvent
        from hermes_cli.tui.overlays.error_detail import ErrorDetailModal

        obj = types.SimpleNamespace()
        obj._flash_history = deque([FlashEvent(time.time(), "boom", 30, "T")], maxlen=20)
        obj.push_screen = MagicMock()
        HermesApp.action_show_errors(obj)
        assert obj.push_screen.called
        args, _ = obj.push_screen.call_args
        assert isinstance(args[0], ErrorDetailModal)

    def test_f10_with_no_errors_is_noop(self):
        from collections import deque
        from hermes_cli.tui.app import HermesApp
        obj = types.SimpleNamespace()
        obj._flash_history = deque(maxlen=20)
        obj.push_screen = MagicMock()
        HermesApp.action_show_errors(obj)
        obj.push_screen.assert_not_called()

    def test_f10_with_only_info_history_is_noop(self):
        from collections import deque
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui._flash_event import FlashEvent
        obj = types.SimpleNamespace()
        obj._flash_history = deque([FlashEvent(time.time(), "hi", 0, None)], maxlen=20)
        obj.push_screen = MagicMock()
        HermesApp.action_show_errors(obj)
        obj.push_screen.assert_not_called()


# ===========================================================================
# WIRE-12-RIGHTCLICK — HintBar
# ===========================================================================


class TestRightClickHintBar:
    def test_rightclick_on_error_bar_opens_overlay(self):
        from collections import deque
        from hermes_cli.tui.widgets.status_bar import HintBar
        from hermes_cli.tui._flash_event import FlashEvent
        # Build a stub that satisfies the on_mouse_down logic without mounting.
        stub = types.SimpleNamespace()
        stub.app = types.SimpleNamespace()
        stub.app._flash_history = deque([FlashEvent(time.time(), "boom", 30, None)], maxlen=20)
        stub.app.action_show_errors = MagicMock()
        event = MagicMock()
        event.button = 3
        HintBar.on_mouse_down(stub, event)
        stub.app.action_show_errors.assert_called_once()

    def test_rightclick_on_info_bar_is_noop(self):
        from collections import deque
        from hermes_cli.tui.widgets.status_bar import HintBar
        from hermes_cli.tui._flash_event import FlashEvent
        stub = types.SimpleNamespace()
        stub.app = types.SimpleNamespace()
        stub.app._flash_history = deque([FlashEvent(time.time(), "hi", 0, None)], maxlen=20)
        stub.app.action_show_errors = MagicMock()
        event = MagicMock()
        event.button = 3
        HintBar.on_mouse_down(stub, event)
        stub.app.action_show_errors.assert_not_called()

    def test_leftclick_is_ignored_by_error_handler(self):
        from collections import deque
        from hermes_cli.tui.widgets.status_bar import HintBar
        from hermes_cli.tui._flash_event import FlashEvent
        stub = types.SimpleNamespace()
        stub.app = types.SimpleNamespace()
        stub.app._flash_history = deque([FlashEvent(time.time(), "boom", 30, None)], maxlen=20)
        stub.app.action_show_errors = MagicMock()
        event = MagicMock()
        event.button = 1  # left
        HintBar.on_mouse_down(stub, event)
        stub.app.action_show_errors.assert_not_called()


# ===========================================================================
# WIRE-12-SLASH-ENTRY — /errors
# ===========================================================================


class TestErrorsSlash:
    def test_slash_errors_opens_overlay_when_history_nonempty(self):
        from hermes_cli.tui._flash_event import FlashEvent
        from hermes_cli.tui.overlays.error_detail import ErrorDetailModal
        app = _make_app_stub()
        app._flash_history.append(FlashEvent(time.time(), "boom", 30, None))
        svc = _make_cmd_service(app)
        svc.handle_tui_command("/errors")
        assert app.push_screen.called
        args, _ = app.push_screen.call_args
        assert isinstance(args[0], ErrorDetailModal)

    def test_slash_errors_flashes_hint_when_history_empty(self):
        app = _make_app_stub()
        svc = _make_cmd_service(app)
        svc.handle_tui_command("/errors")
        app.push_screen.assert_not_called()
        flashed = " ".join(str(c.args[0]) for c in app._flash_hint.call_args_list)
        assert "no errors" in flashed.lower()
