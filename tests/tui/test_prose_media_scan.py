"""Prose-side MEDIA: detection.

Verifies that ResponseFlowEngine._scan_media_urls picks up MEDIA: <image>
lines emitted in assistant prose (model fallback when the python tool's
auto-capture did not produce one) and routes them through
_mount_media_callback exactly once.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from hermes_cli.tui.widgets import CopyableRichLog


def _engine():
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    log = CopyableRichLog(markup=False)
    panel = MagicMock()
    panel._msg_id = 1
    panel._prose_blocks = []
    panel.response_log = log
    panel.app.get_css_variables.return_value = {
        "preview-syntax-theme": "monokai",
        "app-bg": "#1e1e1e",
    }
    engine = ResponseFlowEngine(panel=panel)
    engine._prose_log = log
    return engine


def test_media_image_line_in_prose_triggers_image_mount():
    engine = _engine()
    cb = MagicMock()
    engine._mount_media_callback = cb

    engine.process_line("MEDIA: /tmp/foo.png")
    engine.flush()

    cb.assert_called_once_with("image", "/tmp/foo.png")


def test_media_image_line_in_prose_mounted_once_across_duplicates():
    """Same path repeated must not double-mount (idempotent dedup set)."""
    engine = _engine()
    cb = MagicMock()
    engine._mount_media_callback = cb

    engine.process_line("MEDIA: /tmp/chart.png")
    engine.process_line("some other prose")
    engine.process_line("MEDIA: /tmp/chart.png")
    engine.flush()

    image_calls = [c for c in cb.call_args_list if c.args[0] == "image"]
    assert len(image_calls) == 1
    assert image_calls[0].args == ("image", "/tmp/chart.png")


def test_media_non_image_extension_does_not_mount():
    """MEDIA: /tmp/foo.txt is not an image — no callback."""
    engine = _engine()
    cb = MagicMock()
    engine._mount_media_callback = cb

    engine.process_line("MEDIA: /tmp/notes.txt")
    engine.flush()

    image_calls = [c for c in cb.call_args_list if c.args[0] == "image"]
    assert image_calls == []


def test_bare_image_path_in_prose_does_not_mount():
    """Bare paths in prose ('see foo.png') are too noisy — only strict MEDIA: prefix counts."""
    engine = _engine()
    cb = MagicMock()
    engine._mount_media_callback = cb

    engine.process_line("see /tmp/foo.png for the chart")
    engine.process_line("/tmp/standalone.png")
    engine.flush()

    image_calls = [c for c in cb.call_args_list if c.args[0] == "image"]
    assert image_calls == []


def test_no_callback_does_not_crash():
    """Default _mount_media_callback=None — scan must no-op safely."""
    engine = _engine()
    assert engine._mount_media_callback is None
    engine.process_line("MEDIA: /tmp/foo.png")
    engine.flush()
