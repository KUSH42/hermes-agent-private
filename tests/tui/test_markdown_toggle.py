"""/markdown [on|off] toggle.

Why it matters: users who copy replies need plain text; the toggle must reach
the prose pipeline per line (no restart) and must persist across sessions.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from tests.tui.test_response_flow_audit import _make_engine


def _svc(enabled: bool = True):
    from hermes_cli.tui.services.commands import CommandsService
    host = MagicMock()
    host._markdown_enabled = enabled
    svc = CommandsService.__new__(CommandsService)
    svc.app = host
    return svc, host


class TestMarkdownCommand:
    def test_off_sets_flag_and_persists(self) -> None:
        """Off must persist, or the next launch silently re-enables styling."""
        svc, host = _svc(True)
        cfg: dict = {}
        with patch("hermes_cli.config.read_raw_config", return_value=cfg), \
             patch("hermes_cli.config.save_config") as save:
            svc.handle_markdown_command("off")
        assert host._markdown_enabled is False
        assert cfg["display"]["markdown"] is False
        save.assert_called_once_with(cfg)

    def test_on_sets_flag(self) -> None:
        svc, host = _svc(False)
        with patch("hermes_cli.config.read_raw_config", return_value={}), \
             patch("hermes_cli.config.save_config"):
            svc.handle_markdown_command("ON")
        assert host._markdown_enabled is True

    def test_bad_arg_leaves_flag_and_shows_usage(self) -> None:
        svc, host = _svc(True)
        with patch("hermes_cli.config.save_config") as save:
            svc.handle_markdown_command("maybe")
        assert host._markdown_enabled is True
        save.assert_not_called()
        assert "Usage" in host._flash_hint.call_args[0][0]

    def test_no_arg_reports_state_without_change(self) -> None:
        svc, host = _svc(False)
        svc.handle_markdown_command("")
        assert host._markdown_enabled is False
        assert "off" in host._flash_hint.call_args[0][0]

    @pytest.mark.parametrize("text", ["/markdown off", "/md off"])
    def test_routing_reaches_handler_for_name_and_alias(self, text: str) -> None:
        """/md is registered as an alias, so both words must dispatch."""
        svc, host = _svc(True)
        svc.handle_markdown_command = MagicMock()
        assert svc.handle_tui_command(text) is True
        svc.handle_markdown_command.assert_called_once_with("off")


class TestRegistry:
    def test_markdown_registered_with_md_alias(self) -> None:
        from hermes_cli.commands import COMMAND_REGISTRY
        cmd = next(c for c in COMMAND_REGISTRY if c.name == "markdown")
        assert "md" in cmd.aliases

    def test_config_default_is_on(self) -> None:
        from hermes_cli.config import DEFAULT_CONFIG
        assert DEFAULT_CONFIG["display"]["markdown"] is True


class TestEngineGate:
    def _bold(self, enabled: bool) -> str:
        eng, _ = _make_engine()
        eng._panel.app = MagicMock(_markdown_enabled=enabled)
        return eng._style_prose_line("some **bold** text")

    def test_on_styles_line(self) -> None:
        assert "\x1b[" in self._bold(True)

    def test_off_returns_line_unchanged(self) -> None:
        """Off must keep the literal markers, not just drop colour."""
        assert self._bold(False) == "some **bold** text"

    def test_missing_app_defaults_to_on(self) -> None:
        eng, _ = _make_engine()
        eng._panel.app = None
        assert "\x1b[" in eng._style_prose_line("some **bold** text")
