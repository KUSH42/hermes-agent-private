"""Tests for TUI-WIRE-3 — wire `/skills` slash entry to SkillPickerOverlay.

Covers WIRE-SKL-1 (base + browse), WIRE-SKL-2 (search), WIRE-SKL-3 (inspect),
WIRE-SKL-4 (install worker). 20 tests total.

All tests stub `app` as a SimpleNamespace with the methods/attrs the dispatch
chain touches. No full app runs. The install-worker tests monkeypatch
``hermes_cli.skills_hub.do_install`` to a parametrised fake (the contract is:
positional ``identifier``, kw-only ``console=``, kw ``skip_confirm=True``) and
invoke ``_install_skill_worker`` directly (synchronous; bypasses run_worker).
``safe_call_from_thread`` is monkeypatched to a synchronous recorder so the
HIGH-3 marshalling is observable.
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
    """Minimal app stub for handle_tui_command dispatch tests.

    Populates _open_skill_picker, _flash_hint, run_worker, ctx, cli — the
    surface that the /skills branch touches. _flash_hint signature mirrors
    app.py:2587 (positional text+duration, kw-only level).
    """
    app = types.SimpleNamespace()
    app._open_skill_picker = MagicMock(return_value=True)
    app._flash_hint = MagicMock()
    app.run_worker = MagicMock()
    app.ctx = MagicMock()
    app.cli = MagicMock()
    app.cli.agent = None
    # Used by /clear branch (not reached, but defensive)
    app._clear_animation_in_progress = False
    return app


def _make_service(app):
    """Construct a CommandsService bound to the stub app."""
    from hermes_cli.tui.services.commands import CommandsService
    svc = CommandsService.__new__(CommandsService)
    svc.app = app
    svc._revert_timers = []
    return svc


def _dispatch(text: str):
    app = _make_app_stub()
    svc = _make_service(app)
    result = svc.handle_tui_command(text)
    return app, svc, result


# ---------------------------------------------------------------------------
# WIRE-SKL-1 — base /skills + /skills browse, case, no-forward, blocked
# ---------------------------------------------------------------------------


class TestWireSkl1Base:
    def test_slash_skills_opens_picker(self):
        app, _svc, result = _dispatch("/skills")
        assert result is True
        app._open_skill_picker.assert_called_once_with(seed_filter="", trigger_source="slash")

    def test_slash_skills_browse_opens_picker(self):
        app, _svc, result = _dispatch("/skills browse")
        assert result is True
        app._open_skill_picker.assert_called_once_with(seed_filter="", trigger_source="slash")

    def test_slash_skills_case_insensitive(self):
        # Head token is lowercased by _normalize_slash_key; subcommand by our parse.
        for text in ("/SKILLS", "/Skills browse", "/SKILLS BROWSE"):
            app, _svc, result = _dispatch(text)
            assert result is True, f"{text!r} should be handled"
            app._open_skill_picker.assert_called_once()

    def test_slash_skills_no_agent_forward(self):
        app, _svc, result = _dispatch("/skills")
        # True ⇒ handled; the CLI agent-send pipeline must see zero submissions.
        assert result is True
        # cli.agent stub never called for submit
        assert not app.cli.method_calls or all(
            "submit" not in str(c) for c in app.cli.method_calls
        )

    def test_slash_skills_blocked_by_modal_returns_true(self):
        # LOW-5: _open_skill_picker returns False (blocked); handler still True.
        app = _make_app_stub()
        app._open_skill_picker = MagicMock(return_value=False)
        svc = _make_service(app)
        result = svc.handle_tui_command("/skills")
        assert result is True
        # No flash emitted on the blocked path (silent — picker logs it).
        app._flash_hint.assert_not_called()


# ---------------------------------------------------------------------------
# WIRE-SKL-2 — /skills search <query>
# ---------------------------------------------------------------------------


class TestWireSkl2Search:
    def test_slash_skills_search_pre_fills_filter(self):
        app, _svc, result = _dispatch("/skills search foo")
        assert result is True
        app._open_skill_picker.assert_called_once_with(seed_filter="foo", trigger_source="slash")

    def test_slash_skills_search_multi_word(self):
        # MED-1 pass 2: rest preserves user case + spaces.
        app, _svc, result = _dispatch("/skills search auth flow")
        assert result is True
        app._open_skill_picker.assert_called_once_with(seed_filter="auth flow", trigger_source="slash")

    def test_slash_skills_search_empty_flashes_usage(self):
        app, _svc, result = _dispatch("/skills search")
        assert result is True
        app._open_skill_picker.assert_not_called()
        # Flash at WARN level with the usage string.
        assert app._flash_hint.call_count == 1
        args, kwargs = app._flash_hint.call_args
        assert args[0] == "Usage: /skills search <query>"
        assert kwargs.get("level") == _WARN


# ---------------------------------------------------------------------------
# WIRE-SKL-3 — /skills inspect <name>
# ---------------------------------------------------------------------------


class TestWireSkl3Inspect:
    def test_slash_skills_inspect_highlights_row(self):
        """_focus_named_row sets option_list.highlighted when id matches."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        overlay = SkillPickerOverlay.__new__(SkillPickerOverlay)
        overlay._focus_name = "foo"
        # Stub OptionList: 3 candidates, foo at index 1.
        option_list = types.SimpleNamespace()
        option_list.option_count = 3
        opts = [types.SimpleNamespace(id="alpha"),
                types.SimpleNamespace(id="foo"),
                types.SimpleNamespace(id="beta")]
        option_list.get_option_at_index = lambda i: opts[i]
        option_list.highlighted = None
        overlay.query_one = MagicMock(return_value=option_list)
        overlay._refresh_detail = MagicMock()

        overlay._focus_named_row()

        assert option_list.highlighted == 1
        overlay._refresh_detail.assert_called_once()

    def test_slash_skills_inspect_strips_dollar_prefix(self):
        app, _svc, result = _dispatch("/skills inspect $foo")
        assert result is True
        app._open_skill_picker.assert_called_once_with(
            seed_filter="foo", trigger_source="slash", focus_name="foo"
        )

    def test_slash_skills_inspect_unknown_flashes(self):
        """_focus_named_row flashes when name not in option list; overlay stays mounted."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        overlay = SkillPickerOverlay.__new__(SkillPickerOverlay)
        overlay._focus_name = "nope"
        option_list = types.SimpleNamespace()
        option_list.option_count = 2
        opts = [types.SimpleNamespace(id="alpha"),
                types.SimpleNamespace(id="beta")]
        option_list.get_option_at_index = lambda i: opts[i]
        option_list.highlighted = None
        overlay.query_one = MagicMock(return_value=option_list)
        overlay._refresh_detail = MagicMock()
        flash = MagicMock()
        # `app` is a read-only property on Widget; set via __dict__ to override.
        overlay.__dict__["app"] = types.SimpleNamespace(_flash_hint=flash)

        overlay._focus_named_row()

        flash.assert_called_once_with("Skill not found: nope", 2.5, level=_WARN)
        # No highlight set.
        assert option_list.highlighted is None

    def test_slash_skills_inspect_empty_flashes_usage(self):
        app, _svc, result = _dispatch("/skills inspect")
        assert result is True
        app._open_skill_picker.assert_not_called()
        args, kwargs = app._flash_hint.call_args
        assert args[0] == "Usage: /skills inspect <name>"
        assert kwargs.get("level") == _WARN


# ---------------------------------------------------------------------------
# WIRE-SKL-4 — /skills install <name>
# ---------------------------------------------------------------------------


def _make_fake_do_install(line_to_print: str, raises: Exception | None = None):
    """MED-5: parametrised fake for hermes_cli.skills_hub.do_install."""
    def fake(identifier, *, console=None, skip_confirm=False, **_kw):
        if raises is not None:
            raise raises
        assert console is not None, "worker must pass a console=..."
        assert skip_confirm is True, "TUI install must be non-interactive"
        console.print(line_to_print)
        return None
    return fake


@pytest.fixture
def recorder(monkeypatch):
    """Replace safe_call_from_thread with a synchronous recorder."""
    calls: list[tuple] = []

    def fake_scft(app, fn, *args, **kwargs):
        calls.append((fn, args, kwargs))
    monkeypatch.setattr(
        "hermes_cli.tui.services.commands.safe_call_from_thread",
        fake_scft,
    )
    return calls


class TestWireSkl4Install:
    def test_slash_skills_install_schedules_worker(self):
        app, _svc, result = _dispatch("/skills install foo")
        assert result is True
        # "Installing skill: foo…" flash emitted first (on the event loop thread)
        first_flash = app._flash_hint.call_args_list[0]
        assert "Installing skill: foo" in first_flash.args[0]
        # run_worker called with thread=True + exclusive group
        app.run_worker.assert_called_once()
        _args, kwargs = app.run_worker.call_args
        assert kwargs["thread"] is True
        assert kwargs["group"] == "skills_install"
        assert kwargs["exclusive"] is True

    def test_slash_skills_install_empty_flashes_usage(self):
        app, _svc, result = _dispatch("/skills install")
        assert result is True
        app.run_worker.assert_not_called()
        args, kwargs = app._flash_hint.call_args
        assert args[0] == "Usage: /skills install <name>"
        assert kwargs.get("level") == _WARN

    def test_slash_skills_install_strips_dollar_prefix(self):
        # $foo → "foo"
        app, _svc, result = _dispatch("/skills install $foo")
        assert result is True
        app.run_worker.assert_called_once()
        # $ alone → empty → usage flash, no worker
        app2, _svc2, result2 = _dispatch("/skills install $")
        assert result2 is True
        app2.run_worker.assert_not_called()
        args, kwargs = app2._flash_hint.call_args
        assert args[0] == "Usage: /skills install <name>"
        assert kwargs.get("level") == _WARN

    def test_slash_skills_install_failure_flashes_warn(self, monkeypatch, recorder):
        # Stub do_install module attribute.
        import hermes_cli.skills_hub as _hub
        monkeypatch.setattr(
            _hub, "do_install",
            _make_fake_do_install("[bold red]Error:[/] Could not fetch 'foo'"),
        )
        app = _make_app_stub()
        svc = _make_service(app)
        svc._install_skill_worker("foo")
        # Exactly one flash recorded; WARN-level; contains failure detail.
        assert len(recorder) == 1
        fn, args, kwargs = recorder[0]
        assert fn is app._flash_hint
        assert args[0].startswith("Install failed:")
        assert "Could not fetch 'foo'" in args[0]
        # Rich markup stripped.
        assert "[bold red]" not in args[0]
        assert kwargs.get("level") == _WARN

    def test_slash_skills_install_success_flashes_default(self, monkeypatch, recorder):
        import hermes_cli.skills_hub as _hub
        monkeypatch.setattr(
            _hub, "do_install",
            _make_fake_do_install("[bold green]Installed:[/] foo"),
        )
        rescan = MagicMock()
        # Patch the *target* symbol: agent.skill_commands.scan_skill_commands
        import agent.skill_commands as _sc
        monkeypatch.setattr(_sc, "scan_skill_commands", rescan)

        app = _make_app_stub()
        svc = _make_service(app)
        svc._install_skill_worker("foo")

        assert len(recorder) == 1
        fn, args, kwargs = recorder[0]
        assert fn is app._flash_hint
        assert args[0] == "Installed foo"
        assert args[1] == 3.0
        # No `level=` keyword on success (default).
        assert "level" not in kwargs
        rescan.assert_called_once()

    def test_slash_skills_install_already_installed_flashes_warn(self, monkeypatch, recorder):
        # MED-2: yellow Warning, no green sentinel, no red marker.
        import hermes_cli.skills_hub as _hub
        monkeypatch.setattr(
            _hub, "do_install",
            _make_fake_do_install(
                "[yellow]Warning:[/] 'foo' is already installed at /tmp/foo"
            ),
        )
        rescan = MagicMock()
        import agent.skill_commands as _sc
        monkeypatch.setattr(_sc, "scan_skill_commands", rescan)

        app = _make_app_stub()
        svc = _make_service(app)
        svc._install_skill_worker("foo")

        assert len(recorder) == 1
        fn, args, kwargs = recorder[0]
        assert fn is app._flash_hint
        assert args[0] == "Skill foo is already installed (use --force to reinstall)"
        assert kwargs.get("level") == _WARN
        # No on-disk change ⇒ no rescan.
        rescan.assert_not_called()

    def test_slash_skills_install_case_insensitive(self):
        # MED-1: /skills INSTALL foo lowercases only parts[1]; rest="foo"
        app, _svc, result = _dispatch("/skills INSTALL foo")
        assert result is True
        app.run_worker.assert_called_once()
        # Second positional flash is the "Installing skill: foo…" one.
        first = app._flash_hint.call_args_list[0]
        assert "Installing skill: foo" in first.args[0]

    def test_slash_skills_install_exclusive_worker_group(self):
        # MED-4: two rapid invocations both use group=skills_install + exclusive=True.
        app = _make_app_stub()
        svc = _make_service(app)
        svc.handle_tui_command("/skills install foo")
        svc.handle_tui_command("/skills install foo")
        assert app.run_worker.call_count == 2
        for call in app.run_worker.call_args_list:
            assert call.kwargs["group"] == "skills_install"
            assert call.kwargs["exclusive"] is True
            assert call.kwargs["thread"] is True
