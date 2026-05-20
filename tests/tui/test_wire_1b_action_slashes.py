"""Tests for TUI-WIRE-1B — wire action / operational slash commands.

Covers WIRE-1B-SNAPSHOT, WIRE-1B-REDRAW, WIRE-1B-RELOAD, WIRE-1B-RELOAD-SKILLS,
WIRE-1B-COMPRESS, WIRE-1B-IMAGE, WIRE-1B-COPY, WIRE-1B-DEBUG, WIRE-1B-FAST —
9 commands across 10 dispatch tokens (snap alias). 34 tests total.

Note: /paste was specified by WIRE-1B but is already owned by WIRE-11
(PastePreviewModal) on the current branch. /paste wiring is deliberately
skipped — see services/commands.py WIRE-1B-PASTE comment block for rationale.

All tests stub `app` as a SimpleNamespace. ``run_worker`` is replaced with a
synchronous recorder so worker bodies execute inline.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.services.feedback import WARN as _WARN


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_app_stub() -> types.SimpleNamespace:
    app = types.SimpleNamespace()
    app._flash_hint = MagicMock()
    # Synchronous run_worker captures fn and kwargs; does NOT auto-invoke
    # (worker tests invoke the closure explicitly after stubbing
    # textual.worker.get_current_worker).
    app.run_worker = MagicMock()
    app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
    app.refresh = MagicMock()
    app.cli = MagicMock()
    return app


def _make_service(app):
    from hermes_cli.tui.services.commands import CommandsService
    svc = CommandsService.__new__(CommandsService)
    svc.app = app
    svc._revert_timers = []
    return svc


def _dispatch(text: str, app=None):
    app = app if app is not None else _make_app_stub()
    svc = _make_service(app)
    result = svc.handle_tui_command(text)
    return app, svc, result


@pytest.fixture
def patch_worker(monkeypatch):
    """Patch textual.worker.get_current_worker + safe_call_from_thread.

    - textual.worker.get_current_worker → non-cancelled stub (worker closures
      use `from textual.worker import get_current_worker` at function-body
      scope; only patching the source module attribute is picked up).
    - safe_call_from_thread → inline invocation (no event loop in unit tests).
    """
    monkeypatch.setattr(
        "textual.worker.get_current_worker",
        lambda: types.SimpleNamespace(is_cancelled=False),
    )
    def _inline(_app, fn, *args, **kwargs):
        fn(*args, **kwargs)
    monkeypatch.setattr(
        "hermes_cli.tui.services.commands.safe_call_from_thread",
        _inline,
    )


# ---------------------------------------------------------------------------
# WIRE-1B-SNAPSHOT — /snapshot + /snap
# ---------------------------------------------------------------------------


class TestWire1bSnapshot:
    def test_snapshot_dispatches_to_cli_handler(self):
        app, _svc, result = _dispatch("/snapshot create")
        assert result is True
        app.cli._handle_snapshot_command.assert_called_once_with("/snapshot create")

    def test_snap_alias_normalised_to_snapshot(self):
        app, _svc, result = _dispatch("/snap")
        assert result is True
        app.cli._handle_snapshot_command.assert_called_once_with("/snapshot")

    def test_snap_alias_with_subcommand_normalises(self):
        app, _svc, result = _dispatch("/snap restore abc123")
        assert result is True
        app.cli._handle_snapshot_command.assert_called_once_with("/snapshot restore abc123")

    def test_snapshot_no_arg_consumed_and_dispatched(self):
        app, _svc, result = _dispatch("/snapshot")
        assert result is True
        app.cli._handle_snapshot_command.assert_called_once_with("/snapshot")
        # No WARN flash — usage text is the handler's responsibility
        for call in app._flash_hint.call_args_list:
            assert call.kwargs.get("level") is not _WARN

    def test_snapshot_handler_exception_flashes_warning(self):
        app = _make_app_stub()
        app.cli._handle_snapshot_command.side_effect = RuntimeError("boom")
        _, _, result = _dispatch("/snapshot create", app=app)
        assert result is True
        app._flash_hint.assert_called_once()
        args, kwargs = app._flash_hint.call_args
        assert "/snapshot failed" in args[0]
        assert kwargs.get("level") is _WARN


# ---------------------------------------------------------------------------
# WIRE-1B-REDRAW — /redraw
# ---------------------------------------------------------------------------


class TestWire1bRedraw:
    def test_redraw_calls_app_refresh_with_repaint_and_layout(self):
        app, _svc, result = _dispatch("/redraw")
        assert result is True
        app.refresh.assert_called_once_with(repaint=True, layout=True)

    def test_redraw_does_not_call_force_full_redraw(self):
        app, _svc, _ = _dispatch("/redraw")
        # _force_full_redraw is an attribute on the MagicMock cli; assert it
        # was NOT accessed-then-called.
        assert not app.cli._force_full_redraw.called

    def test_redraw_flashes_confirmation_on_success(self):
        app, _svc, _ = _dispatch("/redraw")
        app._flash_hint.assert_called_once()
        args, _kw = app._flash_hint.call_args
        assert "redrawn" in args[0].lower()
        assert args[1] == 1.5


# ---------------------------------------------------------------------------
# WIRE-1B-RELOAD — /reload
# ---------------------------------------------------------------------------


class TestWire1bReload:
    def test_reload_calls_reload_env(self, monkeypatch):
        reload_env_mock = MagicMock(return_value=3)
        monkeypatch.setattr("hermes_cli.config.reload_env", reload_env_mock)
        app, _svc, result = _dispatch("/reload")
        assert result is True
        reload_env_mock.assert_called_once_with()
        args, _kw = app._flash_hint.call_args
        assert "3 var(s)" in args[0]

    def test_reload_zero_vars_still_flashes(self, monkeypatch):
        monkeypatch.setattr("hermes_cli.config.reload_env", lambda: 0)
        app, _svc, result = _dispatch("/reload")
        assert result is True
        args, _kw = app._flash_hint.call_args
        assert "0 var(s)" in args[0]

    def test_reload_exception_flashes_warning(self, monkeypatch):
        def _boom():
            raise OSError("env unreadable")
        monkeypatch.setattr("hermes_cli.config.reload_env", _boom)
        app, _svc, result = _dispatch("/reload")
        assert result is True
        args, kwargs = app._flash_hint.call_args
        assert "/reload failed" in args[0]
        assert kwargs.get("level") is _WARN


# ---------------------------------------------------------------------------
# WIRE-1B-RELOAD-SKILLS — /reload-skills
# ---------------------------------------------------------------------------


class TestWire1bReloadSkills:
    def test_reload_skills_schedules_worker_thread(self):
        app, _svc, result = _dispatch("/reload-skills")
        assert result is True
        app.run_worker.assert_called_once()
        _args, kwargs = app.run_worker.call_args
        assert kwargs.get("thread") is True
        assert kwargs.get("group") == "reload-skills"
        assert kwargs.get("exclusive") is True

    def test_reload_skills_flashes_pending_message(self):
        app, _svc, _ = _dispatch("/reload-skills")
        # Outer pending flash fires synchronously
        pending = [c for c in app._flash_hint.call_args_list if "Reloading" in c.args[0]]
        assert len(pending) == 1
        assert pending[0].args[1] == 1.5

    def test_reload_skills_worker_success_calls_from_thread(self, patch_worker):
        app, _svc, _ = _dispatch("/reload-skills")
        closure = app.run_worker.call_args.args[0]
        closure()  # invoke worker body
        # Success flash invoked through safe_call_from_thread (patched inline)
        assert any(
            "Skills reloaded" in c.args[0]
            for c in app._flash_hint.call_args_list
        )

    def test_reload_skills_worker_exception_flashes_warning(self, patch_worker):
        app = _make_app_stub()
        app.cli._reload_skills.side_effect = RuntimeError("boom")
        _dispatch("/reload-skills", app=app)
        closure = app.run_worker.call_args.args[0]
        closure()
        warn_calls = [
            c for c in app._flash_hint.call_args_list
            if c.kwargs.get("level") is _WARN
        ]
        assert len(warn_calls) == 1
        assert "/reload-skills failed" in warn_calls[0].args[0]


# ---------------------------------------------------------------------------
# WIRE-1B-COMPRESS — /compress
# ---------------------------------------------------------------------------


class TestWire1bCompress:
    def test_compress_schedules_worker_thread(self):
        app, _svc, result = _dispatch("/compress")
        assert result is True
        _a, kwargs = app.run_worker.call_args
        assert kwargs.get("thread") is True
        assert kwargs.get("group") == "compress"
        assert kwargs.get("exclusive") is True

    def test_compress_flashes_pending_message(self):
        app, _svc, _ = _dispatch("/compress")
        pending = [c for c in app._flash_hint.call_args_list if "Compressing" in c.args[0]]
        assert len(pending) == 1
        assert pending[0].args[1] == 1.5

    def test_compress_worker_success_passes_full_args(self, patch_worker):
        app, _svc, _ = _dispatch("/compress fix bug")
        closure = app.run_worker.call_args.args[0]
        closure()
        app.cli._manual_compress.assert_called_once_with("/compress fix bug")
        assert any(
            "Context compressed" in c.args[0]
            for c in app._flash_hint.call_args_list
        )

    def test_compress_worker_exception_flashes_warning(self, patch_worker):
        app = _make_app_stub()
        app.cli._manual_compress.side_effect = RuntimeError("boom")
        _dispatch("/compress", app=app)
        closure = app.run_worker.call_args.args[0]
        closure()
        warn_calls = [
            c for c in app._flash_hint.call_args_list
            if c.kwargs.get("level") is _WARN
        ]
        assert len(warn_calls) == 1
        assert "/compress failed" in warn_calls[0].args[0]

    def test_compress_mid_stream_still_consumes_slash(self):
        app = _make_app_stub()
        app.cli.agent = MagicMock()  # simulate mid-stream
        _, _, result = _dispatch("/compress", app=app)
        assert result is True
        app.run_worker.assert_called_once()


# ---------------------------------------------------------------------------
# WIRE-1B-IMAGE — /image <path>
# ---------------------------------------------------------------------------


class TestWire1bImage:
    def test_image_with_path_calls_handler(self):
        app, _svc, result = _dispatch("/image /tmp/foo.png")
        assert result is True
        app.cli._handle_image_command.assert_called_once_with("/image /tmp/foo.png")
        args, _kw = app._flash_hint.call_args
        assert "Image attached" in args[0]

    def test_image_bare_no_clipboard_image_still_consumes_slash(self):
        app, _svc, result = _dispatch("/image")
        assert result is True
        app.cli._handle_image_command.assert_called_once_with("/image")

    def test_image_exception_flashes_warning(self):
        app = _make_app_stub()
        app.cli._handle_image_command.side_effect = FileNotFoundError("nope")
        _, _, result = _dispatch("/image /tmp/missing.png", app=app)
        assert result is True
        args, kwargs = app._flash_hint.call_args
        assert "/image failed" in args[0]
        assert kwargs.get("level") is _WARN

    def test_image_success_flashes_confirmation(self):
        app, _svc, _ = _dispatch("/image /tmp/foo.png")
        args, _kw = app._flash_hint.call_args
        assert args[0] == "✓ Image attached"
        assert args[1] == 1.5


# ---------------------------------------------------------------------------
# WIRE-1B-COPY — /copy
# ---------------------------------------------------------------------------


class TestWire1bCopy:
    def test_copy_calls_handler_with_args(self):
        app, _svc, result = _dispatch("/copy 2")
        assert result is True
        app.cli._handle_copy_command.assert_called_once_with("/copy 2")
        args, _kw = app._flash_hint.call_args
        assert "Copied to clipboard" in args[0]

    def test_copy_no_prior_response_still_consumes_slash(self):
        app, _svc, result = _dispatch("/copy")
        assert result is True
        app.cli._handle_copy_command.assert_called_once_with("/copy")

    def test_copy_exception_flashes_warning(self):
        app = _make_app_stub()
        app.cli._handle_copy_command.side_effect = RuntimeError("boom")
        _, _, result = _dispatch("/copy", app=app)
        assert result is True
        args, kwargs = app._flash_hint.call_args
        assert "/copy failed" in args[0]
        assert kwargs.get("level") is _WARN


# ---------------------------------------------------------------------------
# WIRE-1B-DEBUG — /debug
# ---------------------------------------------------------------------------


class TestWire1bDebug:
    def test_debug_schedules_worker_thread(self):
        app, _svc, result = _dispatch("/debug")
        assert result is True
        _a, kwargs = app.run_worker.call_args
        assert kwargs.get("thread") is True
        assert kwargs.get("group") == "debug"
        assert kwargs.get("exclusive") is True

    def test_debug_flashes_pending_message(self):
        app, _svc, _ = _dispatch("/debug")
        pending = [c for c in app._flash_hint.call_args_list if "Uploading" in c.args[0]]
        assert len(pending) == 1
        assert pending[0].args[1] == 2.0

    def test_debug_worker_exception_flashes_warning(self, patch_worker):
        app = _make_app_stub()
        app.cli._handle_debug_command.side_effect = RuntimeError("net down")
        _dispatch("/debug", app=app)
        closure = app.run_worker.call_args.args[0]
        closure()
        warn_calls = [
            c for c in app._flash_hint.call_args_list
            if c.kwargs.get("level") is _WARN
        ]
        assert len(warn_calls) == 1
        assert "/debug failed" in warn_calls[0].args[0]


# ---------------------------------------------------------------------------
# WIRE-1B-FAST — /fast
# ---------------------------------------------------------------------------


class TestWire1bFast:
    def test_fast_bare_calls_handler_with_keyword_only(self):
        app, _svc, result = _dispatch("/fast")
        assert result is True
        app.cli._handle_fast_command.assert_called_once_with("/fast")

    def test_fast_status_passes_subcommand(self):
        app, _svc, result = _dispatch("/fast status")
        assert result is True
        app.cli._handle_fast_command.assert_called_once_with("/fast status")

    def test_fast_on_non_opus_model_still_consumes_slash(self):
        # Handler returns normally (no raise); slash consumed; no WARN flash.
        app, _svc, result = _dispatch("/fast on")
        assert result is True
        app.cli._handle_fast_command.assert_called_once_with("/fast on")
        # No WARN flash issued
        warn = [c for c in app._flash_hint.call_args_list if c.kwargs.get("level") is _WARN]
        assert warn == []

    def test_fast_exception_flashes_warning(self):
        app = _make_app_stub()
        app.cli._handle_fast_command.side_effect = RuntimeError("boom")
        _, _, result = _dispatch("/fast", app=app)
        assert result is True
        args, kwargs = app._flash_hint.call_args
        assert "/fast failed" in args[0]
        assert kwargs.get("level") is _WARN
