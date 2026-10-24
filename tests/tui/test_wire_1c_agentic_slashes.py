"""Tests for TUI-WIRE-1C — agentic / runtime-config slash commands.

Covers WIRE-1C-VOICE, WIRE-1C-GOAL, WIRE-1C-SUBGOAL, WIRE-1C-TOPIC,
WIRE-1C-STEER, WIRE-1C-BG, WIRE-1C-PERSONALITY, WIRE-1C-EFFECTS,
WIRE-1C-EASTEREGG, WIRE-1C-CODEX, WIRE-1C-STATUSBAR, WIRE-1C-BUSY,
WIRE-1C-INDICATOR, WIRE-1C-FOOTER.

All commands flash an ack hint then return False so the CLI pipeline can
execute the real work. The TUI handler never mutates agent / session state.

Note: /effects and /easteregg list/named arg paths are dispatched by the
existing WIRE-13/14/15 three-branch block in commands.py (already merged).
This file exercises that block to confirm WIRE-1C-EFFECTS semantics hold.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock

from hermes_cli.tui.services.feedback import WARN as _WARN


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_app_stub(voice_mode: bool = False) -> types.SimpleNamespace:
    app = types.SimpleNamespace()
    app._flash_hint = MagicMock()
    app.voice_mode = voice_mode
    app.ctx = types.SimpleNamespace(dismiss_all_info_overlays=MagicMock())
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


def _flash_first_arg(app) -> str:
    """Return the first positional arg of the most-recent _flash_hint call."""
    return app._flash_hint.call_args.args[0]


def _flash_level(app):
    return app._flash_hint.call_args.kwargs.get("level")


# ---------------------------------------------------------------------------
# WIRE-1C-VOICE
# ---------------------------------------------------------------------------


class TestWireVoice:
    def test_voice_no_arg_flashes_toggle_hint(self):
        app, _svc, result = _dispatch("/voice")
        assert _flash_first_arg(app) == "Voice → on"
        assert result is False

    def test_voice_on_flashes_on(self):
        app, _svc, result = _dispatch("/voice on")
        assert _flash_first_arg(app) == "Voice mode ON"
        assert result is False

    def test_voice_off_flashes_off(self):
        app, _svc, result = _dispatch("/voice off")
        assert _flash_first_arg(app) == "Voice mode OFF"
        assert result is False

    def test_voice_status_reads_reactive(self):
        app = _make_app_stub(voice_mode=True)
        _, _svc, result = _dispatch("/voice status", app=app)
        assert _flash_first_arg(app) == "Voice: on"
        assert result is False

    def test_voice_returns_false_to_forward(self):
        # Confirms the handler defers to CLI dispatch.
        _app, _svc, result = _dispatch("/voice tts")
        assert result is False

    def test_voice_handler_does_not_mutate_reactive(self):
        # LOW-VOICE-RACE-1: TUI handler is read-only on app.voice_mode.
        for sub in ("", "on", "off", "tts", "status"):
            app = _make_app_stub(voice_mode=False)
            _dispatch(f"/voice {sub}".strip(), app=app)
            assert app.voice_mode is False
            app2 = _make_app_stub(voice_mode=True)
            _dispatch(f"/voice {sub}".strip(), app=app2)
            assert app2.voice_mode is True


# ---------------------------------------------------------------------------
# WIRE-1C-GOAL / WIRE-1C-SUBGOAL
# ---------------------------------------------------------------------------


class TestWireGoalSubgoal:
    def test_goal_text_flashes_set(self):
        app, _svc, result = _dispatch("/goal ship the thing")
        assert _flash_first_arg(app) == "Goal set: ship the thing"
        assert result is False

    def test_goal_pause_flashes_pause(self):
        app, _svc, result = _dispatch("/goal pause")
        assert _flash_first_arg(app) == "Goal: pause"
        assert result is False

    def test_goal_no_arg_flashes_usage(self):
        app, _svc, result = _dispatch("/goal")
        assert "Usage" in _flash_first_arg(app)
        assert _flash_level(app) is _WARN
        assert result is False

    def test_subgoal_text_flashes_added(self):
        app, _svc, result = _dispatch("/subgoal write the test")
        assert _flash_first_arg(app) == "Subgoal added: write the test"
        assert result is False

    def test_subgoal_remove_flashes_index(self):
        app, _svc, result = _dispatch("/subgoal remove 2")
        assert _flash_first_arg(app) == "Removing subgoal 2"
        assert result is False

    def test_subgoal_clear_flashes_cleared(self):
        app, _svc, result = _dispatch("/subgoal clear")
        assert _flash_first_arg(app) == "Subgoals cleared"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-TOPIC / WIRE-1C-STEER
# ---------------------------------------------------------------------------


class TestWireTopicSteer:
    def test_topic_text_flashes_topic(self):
        app, _svc, result = _dispatch("/topic the merge")
        assert _flash_first_arg(app) == "Topic: the merge"
        assert result is False

    def test_steer_with_arg_flashes_queued(self):
        app, _svc, result = _dispatch("/steer focus on tests")
        assert _flash_first_arg(app) == "Steering queued — will inject after next tool call"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-BG — /background, /bg, /btw, /queue, /q
# ---------------------------------------------------------------------------


class TestWireBackground:
    def test_background_with_arg_flashes_backgrounding(self):
        app, _svc, result = _dispatch("/background sweep logs")
        assert _flash_first_arg(app) == "Backgrounding prompt…"
        assert result is False

    def test_bg_alias_dispatches_via_alias_branch(self):
        # MED-NORM-1: /bg dispatches via the literal "/bg" tuple entry, not
        # via canonicalisation. cmd_parts[0] arrives as "/bg" unchanged.
        app, _svc, result = _dispatch("/bg do the thing")
        assert _flash_first_arg(app) == "Backgrounding prompt…"
        assert result is False

    def test_btw_alias_dispatches_same(self):
        app, _svc, result = _dispatch("/btw look this up")
        assert _flash_first_arg(app) == "Backgrounding prompt…"
        assert result is False

    def test_queue_with_arg_flashes_queued(self):
        app, _svc, result = _dispatch("/queue ship the thing")
        assert _flash_first_arg(app) == "Queued for next turn"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-PERSONALITY
# ---------------------------------------------------------------------------


class TestWirePersonality:
    def test_personality_name_flashes_name(self):
        app, _svc, result = _dispatch("/personality archivist")
        assert _flash_first_arg(app) == "Personality: archivist"
        assert result is False

    def test_personality_no_arg_warns(self):
        app, _svc, result = _dispatch("/personality")
        assert "Usage" in _flash_first_arg(app)
        assert _flash_level(app) is _WARN
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-CODEX
# ---------------------------------------------------------------------------


class TestWireCodexRuntime:
    def test_codex_runtime_arg_flashes_value(self):
        app, _svc, result = _dispatch("/codex-runtime auto")
        assert _flash_first_arg(app) == "Codex runtime: auto"
        assert result is False

    def test_codex_runtime_no_arg_flashes_status(self):
        # LOW-EMPTY-ARG-1: no-arg path is "status" — codex_runtime_switch
        # parse_args("") returns (None, []) and apply(new_value=None) reports
        # current state without mutating.
        app, _svc, result = _dispatch("/codex-runtime")
        assert _flash_first_arg(app) == "Codex runtime: status"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-STATUSBAR
# ---------------------------------------------------------------------------


class TestWireStatusbar:
    def test_statusbar_flashes_toggled(self):
        app, _svc, result = _dispatch("/statusbar")
        assert _flash_first_arg(app) == "Status bar toggled"
        assert result is False

    def test_sb_alias_dispatches_same(self):
        app, _svc, result = _dispatch("/sb")
        assert _flash_first_arg(app) == "Status bar toggled"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-BUSY / WIRE-1C-INDICATOR
# ---------------------------------------------------------------------------


class TestWireBusyIndicator:
    def test_busy_valid_sub_flashes_mode(self):
        app, _svc, result = _dispatch("/busy queue")
        assert _flash_first_arg(app) == "Busy-mode: queue"
        assert result is False

    def test_busy_invalid_warns(self):
        app, _svc, result = _dispatch("/busy nonsense")
        assert "Usage" in _flash_first_arg(app)
        assert _flash_level(app) is _WARN
        assert result is False

    def test_indicator_valid_sub_flashes_style(self):
        app, _svc, result = _dispatch("/indicator kaomoji")
        assert _flash_first_arg(app) == "Indicator: kaomoji"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-FOOTER
# ---------------------------------------------------------------------------


class TestWireFooter:
    def test_footer_on_flashes_on(self):
        app, _svc, result = _dispatch("/footer on")
        assert _flash_first_arg(app) == "Footer: on"
        assert result is False


# ---------------------------------------------------------------------------
# WIRE-1C-EFFECTS / WIRE-1C-EASTEREGG — handled by WIRE-13/14/15 block
# ---------------------------------------------------------------------------


class TestWireEffects:
    def test_effects_named_flashes_effect(self):
        # Existing WIRE-13/14/15 three-branch block returns True (TUI fully
        # owns the dispatch here; effects playback owned by CLI pipeline via
        # subsequent invocation, but flash is the user-facing ack).
        app, _svc, result = _dispatch("/effects matrix")
        assert _flash_first_arg(app) == "Effect: matrix"
        # WIRE-15 block returns True (own dispatch); WIRE-1C ack is the flash.
        assert result is True

    def test_effects_list_flashes_listing(self):
        app, _svc, result = _dispatch("/effects list")
        assert _flash_first_arg(app) == "Listing effects…"
        assert result is True

    def test_easteregg_alias_dispatches_same(self):
        app, _svc, result = _dispatch("/easteregg matrix")
        assert _flash_first_arg(app) == "Effect: matrix"
        assert result is True
