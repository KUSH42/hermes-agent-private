"""Spec B — SAER-1 (cli.py dispatch) and SAER-2 (ToolRenderingService stub)."""
from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fake_app(*, svc=None, call_from_thread_raises=None):
    """SimpleNamespace mimicking HermesApp for these tests.

    call_from_thread executes the callable synchronously so the service mock
    receives the call in the same frame.
    """
    def _call_from_thread(fn, *args, **kw):
        if call_from_thread_raises is not None:
            raise call_from_thread_raises
        return fn(*args, **kw)

    return SimpleNamespace(
        call_from_thread=Mock(side_effect=_call_from_thread),
        _svc_tools=svc if svc is not None else Mock(),
    )


def _make_session():
    """Build a minimal HermesCLI-like object with _on_tool_progress accessible."""
    import cli as cli_module
    session = SimpleNamespace(
        _voice_mode=False,
        _tool_start_time=0.0,
        _pending_tool_info={},
        _last_scrollback_tool=None,
        tool_progress_mode="none",
        _invalidate=Mock(),
    )
    # Bind the unbound method to our minimal session
    session._on_tool_progress = lambda *a, **kw: cli_module.HermesCLI._on_tool_progress(
        session, *a, **kw
    )
    return session


def _dispatch(event_type, function_name=None, preview=None, function_args=None, **kwargs):
    """Fire _on_tool_progress with a controlled fake_app and return (fake_app, svc)."""
    import cli as cli_module
    mock_svc = Mock()
    fake_app = _make_fake_app(svc=mock_svc)
    orig = cli_module._hermes_app
    try:
        cli_module._hermes_app = fake_app
        _make_session()._on_tool_progress(event_type, function_name, preview, function_args, **kwargs)
    finally:
        cli_module._hermes_app = orig
    return fake_app, mock_svc


def _dispatch_with_app(event_type, fake_app, function_name=None, preview=None,
                       function_args=None, **kwargs):
    import cli as cli_module
    orig = cli_module._hermes_app
    try:
        cli_module._hermes_app = fake_app
        _make_session()._on_tool_progress(event_type, function_name, preview, function_args, **kwargs)
    finally:
        cli_module._hermes_app = orig
    return fake_app


# ---------------------------------------------------------------------------
# SAER-1: cli.py dispatch
# ---------------------------------------------------------------------------

_ALL_SUBAGENT_EVENTS = [
    "subagent.spawn_requested",
    "subagent.start",
    "subagent.complete",
    "subagent.thinking",
    "subagent.reasoning_open",
    "subagent.reasoning_delta",
    "subagent.reasoning_close",
    "subagent.tool",
    "subagent.tool_complete",
    "subagent.progress",
    "subagent_progress",
]


class TestSAER1CliDispatch:

    def test_subagent_start_routed_to_service(self):
        fake_app, svc = _dispatch("subagent.start", "delegate_task", subagent_id="s1")
        svc.handle_subagent_event.assert_called_once()
        call = svc.handle_subagent_event.call_args
        assert call.args[0] == "subagent.start"

    @pytest.mark.parametrize("evt", _ALL_SUBAGENT_EVENTS)
    def test_each_subagent_event_routes(self, evt):
        _, svc = _dispatch(evt)
        svc.handle_subagent_event.assert_called_once()

    def test_dispatch_uses_call_from_thread(self):
        mock_svc = Mock()
        fake_app = _make_fake_app(svc=mock_svc)
        _dispatch_with_app("subagent.start", fake_app)
        fake_app.call_from_thread.assert_called_once()

    def test_no_tui_returns_silently(self):
        import cli as cli_module
        orig = cli_module._hermes_app
        try:
            cli_module._hermes_app = None
            _make_session()._on_tool_progress("subagent.start")
        finally:
            cli_module._hermes_app = orig

    def test_no_service_returns_silently(self):
        import cli as cli_module
        fake_app = SimpleNamespace(
            call_from_thread=Mock(),
            _svc_tools=None,
        )
        orig = cli_module._hermes_app
        try:
            cli_module._hermes_app = fake_app
            _make_session()._on_tool_progress("subagent.start")
        finally:
            cli_module._hermes_app = orig
        fake_app.call_from_thread.assert_not_called()

    def test_existing_tool_started_unchanged(self):
        _, svc = _dispatch("tool.started", "read_file", "path=/tmp/x", {"path": "/tmp/x"})
        svc.handle_subagent_event.assert_not_called()

    def test_existing_tool_completed_unchanged(self):
        _, svc = _dispatch("tool.completed", "read_file", duration=0.5, is_error=False)
        svc.handle_subagent_event.assert_not_called()

    def test_kwargs_propagated_verbatim(self):
        _, svc = _dispatch(
            "subagent.tool", "bash", None, None,
            tool_call_id="abc", model="opus", subagent_id="s1",
        )
        svc.handle_subagent_event.assert_called_once()
        # payload is the 5th positional arg (index 4)
        call = svc.handle_subagent_event.call_args
        payload = call.args[4]
        assert payload["tool_call_id"] == "abc"
        assert payload["model"] == "opus"
        assert payload["subagent_id"] == "s1"

    def test_function_args_none_safe(self):
        _, svc = _dispatch("subagent.tool", "bash", None, None)
        svc.handle_subagent_event.assert_called_once()

    def test_function_args_is_passed_by_reference(self):
        """Documents that function_args is passed without a defensive copy."""
        import cli as cli_module
        caller_args = {"file": "/tmp/x"}
        mock_svc = Mock()

        def _mutating_handler(et, tn, p, fa, kw):
            if fa is not None:
                fa.update({"injected": True})

        mock_svc.handle_subagent_event.side_effect = _mutating_handler
        fake_app = _make_fake_app(svc=mock_svc)
        _dispatch_with_app("subagent.tool", fake_app, "read_file", None, caller_args,
                           tool_call_id="tc1")
        assert caller_args.get("injected") is True

    def test_runtime_error_during_shutdown_swallowed(self):
        import cli as cli_module
        fake_app = _make_fake_app(
            call_from_thread_raises=RuntimeError("App is not running"),
        )
        orig = cli_module._hermes_app
        try:
            cli_module._hermes_app = fake_app
            # Must not propagate
            _make_session()._on_tool_progress("subagent.tool", "bash")
        finally:
            cli_module._hermes_app = orig

    def test_voice_beep_not_played_for_subagent_events(self):
        import cli as cli_module
        mock_svc = Mock()
        fake_app = _make_fake_app(svc=mock_svc)
        orig = cli_module._hermes_app
        try:
            cli_module._hermes_app = fake_app
            session = _make_session()
            session._voice_mode = True
            with patch("threading.Thread") as mock_thread:
                session._on_tool_progress("subagent.tool", "bash")
            mock_thread.assert_not_called()
        finally:
            cli_module._hermes_app = orig


# ---------------------------------------------------------------------------
# SAER-2: ToolRenderingService stub
# ---------------------------------------------------------------------------

class TestSAER2ServiceStub:

    def _make_svc(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        svc = object.__new__(ToolRenderingService)
        svc.app = MagicMock()
        svc._subagent_panels = {}
        svc._nested_child_panels_by_tool_call_id = {}
        return svc

    def test_handle_subagent_event_signature(self):
        import inspect
        from hermes_cli.tui.services.tools import ToolRenderingService
        sig = inspect.signature(ToolRenderingService.handle_subagent_event)
        params = list(sig.parameters)
        assert "event_type" in params
        assert "tool_name" in params
        assert "preview" in params
        assert "args" in params
        assert "kwargs" in params

    def test_handle_subagent_event_safe_on_minimal_args(self, caplog):
        svc = self._make_svc()
        with caplog.at_level(logging.DEBUG):
            svc.handle_subagent_event("subagent.start", None, None, None, {})
        debug_lines = [r for r in caplog.records if r.levelno == logging.DEBUG
                       and "subagent event" in r.message]
        assert len(debug_lines) == 1

    def test_nested_child_panels_dict_initialised(self):
        svc = self._make_svc()
        assert hasattr(svc, "_nested_child_panels_by_tool_call_id")
        assert isinstance(svc._nested_child_panels_by_tool_call_id, dict)
