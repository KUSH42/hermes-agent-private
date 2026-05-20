"""Tests for TUI-WIRE-1A — wire status/info slash commands.

Covers WIRE-1A-WHOAMI, WIRE-1A-AGENTS, WIRE-1A-INSIGHTS, WIRE-1A-HISTORY,
WIRE-1A-SAVE, WIRE-1A-HANDOFF, WIRE-1A-BRANCH, WIRE-1A-TITLE — 8 commands
across 11 dispatch tokens. 28 tests total.

All tests stub `app` as a SimpleNamespace. ``run_worker`` is replaced with a
synchronous recorder so worker bodies execute inline. ``safe_call_from_thread``
is monkeypatched module-side so its calls invoke their target synchronously.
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
    """Minimal app stub for handle_tui_command dispatch tests."""
    app = types.SimpleNamespace()
    app._flash_hint = MagicMock()
    # Synchronous run_worker: invoke the callable inline so worker logic runs.
    app.run_worker = MagicMock(side_effect=lambda fn, **kw: fn())
    app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
    app.ctx = MagicMock()
    app.cli = MagicMock()
    app.cli.agent = None
    app.cli._session_db = None
    app.active_model = "claude-opus"
    app.status_model = "claude-opus"
    app.session_label = ""
    # Sessions service stub
    app._svc_sessions = MagicMock()
    app._svc_sessions.get_active_session_id = MagicMock(return_value="sess-abc123")
    app._svc_sessions.open_new_session_overlay = MagicMock()
    # Bash service stub
    app._svc_bash = types.SimpleNamespace(is_running=False)
    # action_open_history_search
    app.action_open_history_search = MagicMock()
    # Defensive defaults
    app._clear_animation_in_progress = False
    return app


def _make_service(app):
    """Construct a CommandsService bound to the stub app, bypassing __init__."""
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


@pytest.fixture(autouse=True)
def _patch_scft(monkeypatch):
    """Monkeypatch safe_call_from_thread to run target inline (no event loop)."""
    def _inline(_app, fn, *args, **kwargs):
        fn(*args, **kwargs)
    monkeypatch.setattr(
        "hermes_cli.tui.services.commands.safe_call_from_thread",
        _inline,
    )


# ---------------------------------------------------------------------------
# WIRE-1A-WHOAMI — /whoami + /profile
# ---------------------------------------------------------------------------


class TestWireWhoami:
    def test_whoami_flashes_profile_summary(self, monkeypatch):
        monkeypatch.setattr(
            "hermes_cli.profiles.get_active_profile_name", lambda: "dev"
        )
        monkeypatch.setattr(
            "hermes_constants.display_hermes_home", lambda: "~/.hermes"
        )
        app, _svc, result = _dispatch("/whoami")
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "dev" in text
        assert "~/.hermes" in text
        assert "claude-opus" in text

    def test_profile_alias_uses_same_arm(self, monkeypatch):
        monkeypatch.setattr(
            "hermes_cli.profiles.get_active_profile_name", lambda: "dev"
        )
        monkeypatch.setattr(
            "hermes_constants.display_hermes_home", lambda: "~/.hermes"
        )
        app, _svc, result = _dispatch("/profile")
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "dev" in text and "~/.hermes" in text

    def test_whoami_profile_load_failure_warns(self, monkeypatch):
        def _boom():
            raise OSError("active_profile unreadable")
        monkeypatch.setattr(
            "hermes_cli.profiles.get_active_profile_name", _boom
        )
        app, _svc, result = _dispatch("/whoami")
        assert result is True
        _args, kwargs = app._flash_hint.call_args
        assert "unavailable" in _args[0]
        assert kwargs.get("level") == _WARN


# ---------------------------------------------------------------------------
# WIRE-1A-AGENTS — /agents + /tasks
# ---------------------------------------------------------------------------


class TestWireAgents:
    def test_agents_flashes_bash_state_and_placeholder(self):
        app, _svc, result = _dispatch("/agents")
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "Bash: 0 active" in text
        assert "not tracked" in text

    def test_tasks_alias_same_arm(self):
        app, _svc, result = _dispatch("/tasks")
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "Bash: 0 active" in text
        assert "not tracked" in text

    def test_agents_with_bash_running_shows_one(self):
        app = _make_app_stub()
        app._svc_bash = types.SimpleNamespace(is_running=True)
        _, _, result = _dispatch("/agents", app=app)
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "Bash: 1 active" in text


# ---------------------------------------------------------------------------
# WIRE-1A-INSIGHTS — /insights [days]
# ---------------------------------------------------------------------------


class TestWireInsights:
    def _patch_engine(self, monkeypatch, report):
        """Patch InsightsEngine + SessionDB to return given report."""
        fake_engine = MagicMock()
        fake_engine.generate.return_value = report
        fake_engine_cls = MagicMock(return_value=fake_engine)
        monkeypatch.setattr("agent.insights.InsightsEngine", fake_engine_cls)
        fake_db = MagicMock()
        monkeypatch.setattr("hermes_state.SessionDB", MagicMock(return_value=fake_db))
        return fake_engine, fake_engine_cls, fake_db

    def test_insights_no_arg_uses_default_days(self, monkeypatch):
        fake_engine, _, _ = self._patch_engine(
            monkeypatch,
            {"empty": True, "overview": {}},
        )
        app, _svc, result = _dispatch("/insights")
        assert result is True
        fake_engine.generate.assert_called_once_with(days=7)

    def test_insights_with_days_arg_parses_int(self, monkeypatch):
        fake_engine, _, _ = self._patch_engine(
            monkeypatch,
            {"empty": True, "overview": {}},
        )
        app, _svc, result = _dispatch("/insights 30")
        assert result is True
        fake_engine.generate.assert_called_once_with(days=30)

    def test_insights_bad_days_warns(self, monkeypatch):
        self._patch_engine(monkeypatch, {"empty": True, "overview": {}})
        app, _svc, result = _dispatch("/insights abc")
        assert result is True
        # Worker should NOT be scheduled when arg parsing fails
        app.run_worker.assert_not_called()
        _args, kwargs = app._flash_hint.call_args
        assert "Usage:" in _args[0]
        assert kwargs.get("level") == _WARN

    def test_insights_engine_failure_warns(self, monkeypatch):
        fake_engine = MagicMock()
        fake_engine.generate.side_effect = RuntimeError("schema broken")
        monkeypatch.setattr(
            "agent.insights.InsightsEngine", MagicMock(return_value=fake_engine)
        )
        monkeypatch.setattr(
            "hermes_state.SessionDB", MagicMock(return_value=MagicMock())
        )
        app, _svc, result = _dispatch("/insights")
        assert result is True
        # safe_call_from_thread (now inline) routed the WARN flash
        _args, kwargs = app._flash_hint.call_args
        assert "unavailable" in _args[0]
        assert kwargs.get("level") == _WARN

    def test_insights_reads_keys_under_overview(self, monkeypatch):
        self._patch_engine(
            monkeypatch,
            {
                "empty": False,
                "overview": {
                    "total_sessions": 3,
                    "total_messages": 42,
                    "total_tokens": 12345,
                    "total_tool_calls": 7,
                },
            },
        )
        app, _svc, result = _dispatch("/insights")
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "3 sessions" in text
        assert "42 messages" in text
        assert "7 tool calls" in text
        assert "12,345 tokens" in text


# ---------------------------------------------------------------------------
# WIRE-1A-HISTORY — /history
# ---------------------------------------------------------------------------


class TestWireHistory:
    def test_history_slash_opens_overlay(self):
        app, _svc, result = _dispatch("/history")
        assert result is True
        app.action_open_history_search.assert_called_once_with()

    def test_history_in_registry_flipped_to_info(self):
        from hermes_cli.commands import resolve_command
        cd = resolve_command("history")
        assert cd is not None
        assert cd.category == "Info"
        assert cd.tui_only is True
        assert cd.cli_only is False
        assert cd.keybind_hint == "Ctrl+F"

    def test_history_only_one_registry_entry(self):
        from hermes_cli.commands import COMMAND_REGISTRY
        assert [c.name for c in COMMAND_REGISTRY].count("history") == 1


# ---------------------------------------------------------------------------
# WIRE-1A-SAVE — /save
# ---------------------------------------------------------------------------


class TestWireSave:
    def test_save_in_registry_description_updated(self):
        from hermes_cli.commands import resolve_command, COMMAND_REGISTRY
        cd = resolve_command("save")
        assert cd is not None
        assert cd.category == "Session"
        assert cd.cli_only is True
        assert "auto-save" in cd.description.lower()
        assert [c.name for c in COMMAND_REGISTRY].count("save") == 1

    def test_save_flashes_pointer_to_rollback(self):
        app, _svc, result = _dispatch("/save")
        assert result is True
        text = app._flash_hint.call_args[0][0]
        assert "/rollback" in text
        assert "/snapshot" in text

    def test_save_does_not_forward(self):
        app, _svc, result = _dispatch("/save")
        assert result is True


# ---------------------------------------------------------------------------
# WIRE-1A-HANDOFF — /handoff
# ---------------------------------------------------------------------------


class TestWireHandoff:
    def test_handoff_warns_cli_only(self):
        app, _svc, result = _dispatch("/handoff telegram")
        assert result is True
        _args, kwargs = app._flash_hint.call_args
        assert "CLI-only" in _args[0]
        assert kwargs.get("level") == _WARN

    def test_handoff_bare_also_warns(self):
        app, _svc, result = _dispatch("/handoff")
        assert result is True
        _args, kwargs = app._flash_hint.call_args
        assert "CLI-only" in _args[0]
        assert kwargs.get("level") == _WARN


# ---------------------------------------------------------------------------
# WIRE-1A-BRANCH — /branch + /fork
# ---------------------------------------------------------------------------


class TestWireBranch:
    def test_branch_opens_new_session_overlay(self):
        app, _svc, result = _dispatch("/branch")
        assert result is True
        app._svc_sessions.open_new_session_overlay.assert_called_once_with()
        text = app._flash_hint.call_args[0][0]
        assert "new-session" in text

    def test_fork_alias_same_arm(self):
        app, _svc, result = _dispatch("/fork")
        assert result is True
        app._svc_sessions.open_new_session_overlay.assert_called_once_with()

    def test_branch_with_arg_still_opens_overlay_and_warns(self):
        app, _svc, result = _dispatch("/branch myfeature")
        assert result is True
        app._svc_sessions.open_new_session_overlay.assert_called_once_with()
        _args, kwargs = app._flash_hint.call_args
        assert "Branch name 'myfeature' ignored" in _args[0]
        assert kwargs.get("level") == _WARN


# ---------------------------------------------------------------------------
# WIRE-1A-TITLE — /title <name>
# ---------------------------------------------------------------------------


class TestWireTitle:
    def test_title_no_arg_warns(self):
        app, _svc, result = _dispatch("/title")
        assert result is True
        _args, kwargs = app._flash_hint.call_args
        assert "Usage:" in _args[0]
        assert kwargs.get("level") == _WARN
        # No worker scheduled
        app.run_worker.assert_not_called()

    def test_title_writes_to_db(self):
        app = _make_app_stub()
        fake_db = MagicMock()
        fake_db.set_session_title = MagicMock(return_value=True)
        app.cli._session_db = fake_db
        _dispatch("/title foo", app=app)
        fake_db.set_session_title.assert_called_once_with("sess-abc123", "foo")

    def test_title_updates_session_label_reactive(self):
        app = _make_app_stub()
        fake_db = MagicMock()
        fake_db.set_session_title = MagicMock(return_value=True)
        app.cli._session_db = fake_db
        _dispatch("/title MyTitle", app=app)
        assert app.session_label == "MyTitle"

    def test_title_db_failure_warns(self):
        app = _make_app_stub()
        fake_db = MagicMock()
        fake_db.set_session_title = MagicMock(return_value=False)
        app.cli._session_db = fake_db
        _dispatch("/title broken", app=app)
        # session_label unchanged on failed write
        assert app.session_label == ""
        # Last flash is the WARN failure path
        _args, kwargs = app._flash_hint.call_args
        assert kwargs.get("level") == _WARN
        assert "db rejected" in _args[0]


# ---------------------------------------------------------------------------
# Cross-cutting tests
# ---------------------------------------------------------------------------


class TestWireCrossCutting:
    def test_unknown_slash_still_warns(self):
        """Regression pin: new arms must not swallow unrelated slashes."""
        app, _svc, result = _dispatch("/notacommand")
        # WIRE-UNK-A: handle_tui_command returns False on no-match;
        # caller site (keys.py) owns the flash. Confirm we did NOT claim it.
        assert result is False

    @pytest.mark.parametrize("text", [
        "/whoami",
        "/profile",
        "/agents",
        "/tasks",
        "/insights",
        "/history",
        "/save",
        "/handoff",
        "/branch",
        "/fork",
        "/title foo",
    ])
    def test_all_dispatch_tokens_return_true(self, monkeypatch, text):
        # Patch backends that some tokens reach
        monkeypatch.setattr(
            "hermes_cli.profiles.get_active_profile_name", lambda: "dev"
        )
        monkeypatch.setattr(
            "hermes_constants.display_hermes_home", lambda: "~/.hermes"
        )
        fake_engine = MagicMock()
        fake_engine.generate.return_value = {"empty": True, "overview": {}}
        monkeypatch.setattr(
            "agent.insights.InsightsEngine", MagicMock(return_value=fake_engine)
        )
        monkeypatch.setattr(
            "hermes_state.SessionDB", MagicMock(return_value=MagicMock())
        )
        app = _make_app_stub()
        fake_db = MagicMock()
        fake_db.set_session_title = MagicMock(return_value=True)
        app.cli._session_db = fake_db
        _, _, result = _dispatch(text, app=app)
        assert result is True, f"{text!r} should be handled in TUI"
