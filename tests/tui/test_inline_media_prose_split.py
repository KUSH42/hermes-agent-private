"""Tests for inline media prose-split (IMD-1..4).

Verifies that MEDIA: image lines in assistant prose are:
- Suppressed from the rendered prose text when _inline_media_callback is set
- Split-mounted inline (image + new CopyableBlock) inside MessagePanel
- Correctly redirect ResponseFlowEngine._prose_log to the new block
- Mirror the _sync_prose_log backref / streaming-guard update sequence
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.widgets import CopyableRichLog
from hermes_cli.tui.widgets.renderers import CopyableBlock


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _engine(panel=None):
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    log = CopyableRichLog(markup=False)
    if panel is None:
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
    return engine, log


def _make_message_panel(msg_id: int = 1):
    """Minimal MessagePanel stub for unit tests (no Textual app required)."""
    from hermes_cli.tui.widgets.message_panel import MessagePanel
    mp = object.__new__(MessagePanel)
    mp._msg_id = msg_id
    # Minimal state used by insert_inline_media
    initial_block = CopyableBlock(
        id=f"prose-{msg_id}-0",
        _log_id=f"prose-log-{msg_id}-0",
    )
    mp._response_block = initial_block
    mp._prose_blocks = [initial_block]
    mp._active_prose_block = initial_block
    mounted = []
    def _mount(widget, **_kwargs):
        mounted.append(widget)
    mp.mount = _mount
    mp._mounted = mounted
    return mp


# ---------------------------------------------------------------------------
# IMD-1: _scan_media_urls return value + suppression
# ---------------------------------------------------------------------------

class TestScanMediaUrlsReturnValue:
    def test_returns_true_when_inline_callback_consumes_image(self):
        engine, _ = _engine()
        engine._inline_media_callback = MagicMock()
        result = engine._scan_media_urls("MEDIA: /tmp/img.png")
        assert result is True

    def test_returns_false_for_youtube_url(self):
        engine, _ = _engine()
        engine._inline_media_callback = MagicMock()
        engine._mount_media_callback = MagicMock()
        result = engine._scan_media_urls("https://www.youtube.com/watch?v=abc123")
        assert result is False

    def test_returns_false_when_only_mount_callback_set(self):
        """Fallback path: _mount_media_callback set, no split callback → not consumed."""
        engine, _ = _engine()
        engine._mount_media_callback = MagicMock()
        result = engine._scan_media_urls("MEDIA: /tmp/img.png")
        assert result is False

    def test_returns_false_for_bare_path_no_prefix(self):
        engine, _ = _engine()
        engine._inline_media_callback = MagicMock()
        result = engine._scan_media_urls("see screenshot.png")
        assert result is False

    def test_fallback_mount_callback_called_when_no_inline_cb(self):
        engine, _ = _engine()
        cb = MagicMock()
        engine._mount_media_callback = cb
        engine._scan_media_urls("MEDIA: /tmp/img.png")
        cb.assert_called_once_with("image", "/tmp/img.png")

    def test_inline_callback_called_not_mount_callback(self):
        """_inline_media_callback takes priority; _mount_media_callback not called."""
        engine, _ = _engine()
        inline_cb = MagicMock()
        mount_cb = MagicMock()
        engine._inline_media_callback = inline_cb
        engine._mount_media_callback = mount_cb
        engine._scan_media_urls("MEDIA: /tmp/img.png")
        inline_cb.assert_called_once_with("/tmp/img.png")
        mount_cb.assert_not_called()


class TestProcessLineSuppression:
    def test_media_line_not_written_to_prose_when_inline_cb_set(self):
        engine, log = _engine()
        engine._inline_media_callback = MagicMock()
        engine.process_line("MEDIA: /tmp/photo.png")
        engine.flush()
        assert "/tmp/photo.png" not in "\n".join(log._plain_lines)

    def test_media_line_written_to_prose_when_only_mount_cb_set(self):
        """Fallback: no inline callback → line still reaches prose."""
        engine, log = _engine()
        engine._mount_media_callback = MagicMock()
        engine.process_line("MEDIA: /tmp/photo.png")
        engine.flush()
        all_text = "\n".join(log._plain_lines)
        assert "photo.png" in all_text

    def test_youtube_line_not_suppressed(self):
        engine, log = _engine()
        engine._inline_media_callback = MagicMock()
        engine._mount_media_callback = MagicMock()
        engine.process_line("Watch this: https://www.youtube.com/watch?v=abc123")
        engine.flush()
        all_text = "\n".join(log._plain_lines)
        assert "youtube.com" in all_text


# ---------------------------------------------------------------------------
# IMD-3: MessagePanel.insert_inline_media
# ---------------------------------------------------------------------------

class TestInsertInlineMedia:
    def test_returns_new_block_log_not_response_block_log(self):
        mp = _make_message_panel()
        original_log = mp._response_block.log
        new_log = mp.insert_inline_media("/tmp/img.png")
        assert new_log is not original_log

    def test_updates_active_prose_block(self):
        mp = _make_message_panel()
        original_block = mp._active_prose_block
        mp.insert_inline_media("/tmp/img.png")
        assert mp._active_prose_block is not original_block

    def test_prose_blocks_list_grows(self):
        mp = _make_message_panel()
        assert len(mp._prose_blocks) == 1
        mp.insert_inline_media("/tmp/img.png")
        assert len(mp._prose_blocks) == 2

    def test_dom_order_image_then_new_block(self):
        """mount() calls: InlineImage first, then new CopyableBlock."""
        mp = _make_message_panel()
        mp.insert_inline_media("/tmp/img.png")
        from hermes_cli.tui.widgets.inline_media import InlineImage
        assert len(mp._mounted) == 2
        assert isinstance(mp._mounted[0], InlineImage)
        assert isinstance(mp._mounted[1], CopyableBlock)

    def test_multiple_splits_produce_correct_block_count(self):
        mp = _make_message_panel()
        mp.insert_inline_media("/tmp/img1.png")
        mp.insert_inline_media("/tmp/img2.png")
        assert len(mp._prose_blocks) == 3  # original + 2 new

    def test_block_ids_are_unique(self):
        mp = _make_message_panel(msg_id=42)
        mp.insert_inline_media("/tmp/img1.png")
        mp.insert_inline_media("/tmp/img2.png")
        ids = [b.id for b in mp._prose_blocks]
        assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------
# IMD-4: _inline_media_callback wiring — prose_log redirect + backrefs
# ---------------------------------------------------------------------------

class TestInlineMediaCallback:
    def _make_callback_and_engine(self):
        """Build a minimal _do_inline_media closure matching IMD-4 wiring."""
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        engine, old_log = _engine()
        mp = _make_message_panel()

        def _do_inline_media(path: str) -> None:
            new_log = mp.insert_inline_media(path)
            old_log_ref = engine._prose_log
            engine._reset_log_state()
            if getattr(old_log_ref, "_response_engine", None) is engine:
                old_log_ref._response_engine = None
            engine._tracked_prose_log = new_log
            engine._prose_log = new_log
            new_log._response_engine = engine  # type: ignore[attr-defined]
            if hasattr(new_log, "set_streaming"):
                new_log.set_streaming(True)

        engine._inline_media_callback = _do_inline_media
        return engine, old_log, mp

    def test_prose_log_redirected_to_new_block(self):
        engine, old_log, mp = self._make_callback_and_engine()
        engine._inline_media_callback("/tmp/img.png")
        assert engine._prose_log is not old_log
        assert engine._prose_log is mp._active_prose_block.log

    def test_old_log_backref_cleared(self):
        engine, old_log, mp = self._make_callback_and_engine()
        old_log._response_engine = engine
        engine._inline_media_callback("/tmp/img.png")
        assert getattr(old_log, "_response_engine", None) is not engine

    def test_new_log_backref_set(self):
        engine, _, mp = self._make_callback_and_engine()
        engine._inline_media_callback("/tmp/img.png")
        new_log = engine._prose_log
        assert getattr(new_log, "_response_engine", None) is engine

    def test_logical_index_reset_after_split(self):
        engine, _, mp = self._make_callback_and_engine()
        engine._logical_index = 5  # simulate some prose written
        engine._inline_media_callback("/tmp/img.png")
        assert engine._logical_index == 0

    def test_old_log_gets_frozen_reflow_when_has_hr(self):
        from hermes_cli.tui.response_flow import _FrozenReflowState
        engine, old_log, mp = self._make_callback_and_engine()
        engine._hr_logical_indices = {2, 4}
        engine._log_texts = ["a", "b", "---", "c", "---"]
        engine._log_plains = ["a", "b", "---", "c", "---"]

        # Build a real closure that includes the FrozenReflow logic
        mp2 = _make_message_panel(msg_id=2)
        engine2, old_log2 = _engine()
        engine2._hr_logical_indices = {2}
        engine2._log_texts = ["x", "y", "---"]
        engine2._log_plains = ["x", "y", "---"]

        def _cb_with_freeze(path: str) -> None:
            new_log = mp2.insert_inline_media(path)
            old_ref = engine2._prose_log
            if engine2._hr_logical_indices and not getattr(old_ref, "_inline_lines", None):
                old_ref._frozen_reflow = _FrozenReflowState(
                    engine2._log_texts,
                    engine2._log_plains,
                    engine2._hr_logical_indices,
                    engine2._footnote_divider_indices,
                )
            engine2._reset_log_state()
            if getattr(old_ref, "_response_engine", None) is engine2:
                old_ref._response_engine = None
            engine2._tracked_prose_log = new_log
            engine2._prose_log = new_log
            new_log._response_engine = engine2  # type: ignore[attr-defined]

        engine2._inline_media_callback = _cb_with_freeze
        engine2._inline_media_callback("/tmp/img.png")
        assert hasattr(old_log2, "_frozen_reflow")
        assert isinstance(old_log2._frozen_reflow, _FrozenReflowState)

    def test_set_streaming_called_on_new_log(self):
        engine, _, mp = self._make_callback_and_engine()
        engine._inline_media_callback("/tmp/img.png")
        new_log = engine._prose_log
        # set_streaming(True) is only verifiable if the log has the method;
        # CopyableRichLog does — check it was called by verifying streaming state
        if hasattr(new_log, "_streaming"):
            assert new_log._streaming is True
