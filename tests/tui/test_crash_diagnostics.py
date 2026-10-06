"""Keep mount failures and terminal shutdown distinct from user cancellation."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from textual.css.query import NoMatches

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.input import HermesInput
from hermes_cli.tui.tool_blocks import StreamingToolBlock, _VISIBLE_CAP, _LINE_BYTE_CAP
from hermes_cli.tui.widgets import OutputPanel


@pytest.mark.asyncio
@pytest.mark.parametrize("config, expected", [
    ({"display": {"tool_visible_cap": 37, "tool_line_byte_cap": 113}}, (37, 113)),
    ({}, (_VISIBLE_CAP, _LINE_BYTE_CAP)),
])
async def test_tool_mount_uses_cli_caps_without_missing_app_config(config, expected, caplog):
    """Tool calls must honor configured limits without a missing-app-attribute error."""
    app = HermesApp(cli=SimpleNamespace(config=config))
    async with app.run_test(size=(80, 24)) as pilot:
        output = app.query_one(OutputPanel)
        panel = output.current_message or output.new_message()
        block = StreamingToolBlock(label="read_file", tool_name="read_file")
        await panel.mount(block)
        await pilot.pause()
        assert (block._visible_cap, block._line_byte_cap) == expected
    assert not any(record.exc_info and isinstance(record.exc_info[1], AttributeError)
                   for record in caplog.records)


def test_missing_path_provider_during_shutdown_is_expected(caplog):
    """A provider removed before the input must not produce a shutdown traceback."""
    app = SimpleNamespace(query_one=lambda *args: (_ for _ in ()).throw(NoMatches("removed")))
    inp = HermesInput()
    with patch.object(HermesInput, "app", new=property(lambda self: app)):
        inp.on_unmount()
    assert not any("path-search cancellation failed" in record.message for record in caplog.records)


def test_unexpected_path_cancellation_error_keeps_traceback(caplog):
    """Unexpected worker failures must remain visible after the screen closes."""
    error = RuntimeError("synthetic worker failure")
    app = SimpleNamespace(query_one=lambda *args: (_ for _ in ()).throw(error))
    inp = HermesInput()
    with patch.object(HermesInput, "app", new=property(lambda self: app)):
        inp.on_unmount()
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


@pytest.mark.asyncio
async def test_fatal_tui_error_is_logged_before_textual_shutdown(caplog):
    """Fatal exceptions must survive terminal restoration for crash diagnosis."""
    app = HermesApp(cli=SimpleNamespace(config={}))
    with pytest.raises(RuntimeError, match="synthetic fatal render failure"):
        async with app.run_test(size=(80, 24)) as pilot:
            try:
                raise RuntimeError("synthetic fatal render failure")
            except RuntimeError as error:
                # Textual retains the error and re-raises it when run_test closes.
                app._handle_exception(error)
            await pilot.pause()
    record = next(record for record in caplog.records if record.message == "Fatal TUI error")
    assert isinstance(record.exc_info[1], RuntimeError)
    assert record.exc_info[2] is not None
