"""Output history has one display mode (OHM-1..OHM-4): the archive display."""
from __future__ import annotations

import inspect
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.services.transcript import TranscriptService
from hermes_cli.tui.transcript import policy as policy_module
from hermes_cli.tui.transcript.policy import POLICY, TranscriptPolicy
from hermes_cli.tui.transcript.window import TranscriptWindowController
from hermes_cli.tui.widgets import OutputPanel
from tests.tui._non_archive import make_non_archive_app
from tests.tui.test_transcript_window import WindowApp, WindowStore, setup_window

DOCS = Path(__file__).resolve().parents[2] / "docs"


class TestPolicyWithoutMode:
    def test_ohm_1_policy_has_no_mode_field(self):
        """The removed setting must not reappear in newly written config files."""
        assert "mode" not in TranscriptPolicy().config_defaults()
        assert not hasattr(policy_module, "MODES")

    def test_regression_ohm_1_legacy_mode_value_keeps_custom_limits(self, caplog):
        """Removing a key must not reset a user's other limits."""
        config = {"display": {"output_history": {"mode": "legacy", "read_page_bytes": 131072}}}
        with caplog.at_level(logging.WARNING):
            service = TranscriptService(SimpleNamespace(cli=SimpleNamespace(config=config)))
        assert service.enabled is True
        assert service.policy.read_page_bytes == 131072
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1 and "legacy" in warnings[0].getMessage()

    def test_ohm_1_windowed_mode_value_accepted_silently(self, caplog):
        """Earlier default configs wrote mode: windowed, so it must not warn."""
        with caplog.at_level(logging.WARNING):
            assert TranscriptPolicy.from_config({"mode": "windowed"}) == POLICY
        assert caplog.records == []

    def test_ohm_1_empty_output_history_section_does_not_crash(self, caplog):
        """YAML `output_history:` with no value yields None."""
        with caplog.at_level(logging.WARNING):
            assert TranscriptPolicy.from_config(None) == POLICY
        assert len(caplog.records) == 1


class TestWindowPaging:
    @pytest.mark.asyncio
    async def test_ohm_2_scroll_changed_reads_no_mode(self):
        """Reader-follow paging must run without any mode setting."""
        assert "mode" not in inspect.getsource(TranscriptWindowController.scroll_changed)
        async with WindowApp().run_test() as pilot:
            window, _ = await setup_window(pilot.app, WindowStore(3))
            window.cursor, window.direction = None, "backward"
            window._refill_soon = Mock()
            window.scroll_changed(0, 5)
            window._refill_soon.assert_called_once_with()


class TestDocsAndDefaults:
    def test_ohm_3_docs_have_no_mode_instruction(self):
        """Users must not be told to set a removed key."""
        for name in ("output-history-a.md", "output-history-b.md", "output-history-c.md"):
            lines = (DOCS / name).read_text(encoding="utf-8").splitlines()
            assert [line for line in lines if "output_history.mode" in line] == [], name

    def test_ohm_3_config_default_has_no_mode(self):
        """config.py copies the policy owner, so it must carry no mode."""
        from hermes_cli.config import DEFAULT_CONFIG
        assert "mode" not in DEFAULT_CONFIG["display"]["output_history"]


class TestNonArchiveHelper:
    @pytest.mark.asyncio
    async def test_ohm_4_non_archive_helper_skips_capture(self):
        """Non-archive tests must still reach the path they test until the follow-up deletes it."""
        app = make_non_archive_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            panel = app.query_one(OutputPanel)
            panel.new_message()
            await pilot.pause()
            app.write_output("Synthetic reply\n")
            for _ in range(5):
                await pilot.pause()
            app.flush_output()
            await pilot.pause()
            assert app._svc_transcript.enabled is False
            assert panel.current_message.response_log._plain_lines
