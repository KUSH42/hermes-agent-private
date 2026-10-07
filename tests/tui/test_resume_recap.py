"""Mid-session /resume must show a recap of prior messages after the panel clears."""
from unittest.mock import MagicMock, patch

import cli as cli_mod


def test_regression_resume_recap_printed_after_panel_clear():
    """User saw an empty panel after /resume; recap must follow handle_session_resume."""
    order = []
    fake = MagicMock()
    fake.session_id = "old"
    fake.agent = None
    fake._session_db.get_session.return_value = {"title": "t", "message_count": 2}
    fake._session_db.resolve_resume_session_id.side_effect = lambda s: s
    fake._session_db.get_messages_as_conversation.return_value = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    tui = MagicMock()
    tui.call_from_thread.side_effect = lambda *a, **k: order.append("clear")
    fake._display_resumed_history.side_effect = lambda: order.append("recap")
    with patch("hermes_cli.main._resolve_session_by_name_or_id", return_value="new"), \
         patch.object(cli_mod, "_hermes_app", tui), \
         patch.object(cli_mod, "_cprint"):
        cli_mod.HermesCLI._handle_resume_command(fake, "/resume new")
    assert fake.conversation_history[-1]["content"] == "hello"
    assert order == ["clear", "recap"]


def test_regression_sessions_service_workers_dispatch_without_domnode():
    """Enter in the session overlay did nothing: @work asserted self is a DOMNode."""
    from hermes_cli.tui.services.sessions import SessionsService

    app = MagicMock()
    svc = SessionsService(app)
    svc.resume_session("sess-1")
    app.run_worker.assert_called_once()
    assert app.run_worker.call_args.kwargs["thread"] is True


def test_regression_resume_recap_flushes_typewriter():
    """Recap lines typed out one by one on resume; the flush sentinel must follow the print."""
    order = []
    fake = MagicMock()
    fake.conversation_history = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    fake.resume_display = "full"
    fake._console_print.side_effect = lambda *a, **k: order.append("print")
    tui = MagicMock()
    tui.io.flush_output.side_effect = lambda: order.append("flush")
    with patch.object(cli_mod, "_hermes_app", tui):
        cli_mod.HermesCLI._display_resumed_history(fake)
    assert order == ["print", "flush"]


def test_regression_resume_recap_without_tui_skips_flush():
    """Classic CLI has no TUI app; recap must not touch it."""
    fake = MagicMock()
    fake.conversation_history = [{"role": "user", "content": "hi"}]
    fake.resume_display = "full"
    with patch.object(cli_mod, "_hermes_app", None):
        cli_mod.HermesCLI._display_resumed_history(fake)
    fake._console_print.assert_called_once()
