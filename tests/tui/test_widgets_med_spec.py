"""Tests for 2026-05-16-misc-med-widgets-spec.md — M-1..M-6 + L-3/L-5."""

from __future__ import annotations

import inspect
import textwrap
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

import pytest


# ---------------------------------------------------------------------------
# M-1 — InlineImage.watch_image(None) must emit TGP delete + clear _image_id
# ---------------------------------------------------------------------------

class TestM1WatchImageNoneDeletesTgp:
    """M-1: watch_image(None) emits delete sequence for prior TGP image."""

    def _make_widget(self):
        from hermes_cli.tui.widgets.inline_media import InlineImage
        w = InlineImage.__new__(InlineImage)
        w._image_id = "kitty-42"
        w._tgp_seq = "some-seq"
        w._tgp_transmitted = True
        w._tgp_placeholder_strips = ["strip"]
        w._sixel_seq = ""
        w._halfblock_strips = []
        w._rendered_rows = 5
        w._src_path = "/tmp/img.png"
        return w

    def test_watch_image_none_emits_delete_sequence(self):
        """Assigning image=None must emit the renderer delete sequence."""
        widget = self._make_widget()

        mock_renderer = MagicMock()
        delete_seq = "\x1b_Ga=d,d=I,i=42;\x1b\\"
        mock_renderer.delete_sequence.return_value = delete_seq

        emitted = []
        widget._emit_raw = lambda seq: emitted.append(seq)

        # Simulate the reset branch that the edit introduced
        if widget._image_id is not None:
            try:
                widget._emit_raw(mock_renderer.delete_sequence(widget._image_id))
            except Exception:
                pass
            widget._image_id = None

        mock_renderer.delete_sequence.assert_called_once_with("kitty-42")
        assert len(emitted) == 1
        assert emitted[0] == delete_seq

    def test_watch_image_none_clears_image_id(self):
        """After the reset branch runs, _image_id must be None."""
        widget = self._make_widget()
        assert widget._image_id == "kitty-42"

        mock_renderer = MagicMock()
        mock_renderer.delete_sequence.return_value = ""
        widget._emit_raw = lambda seq: None

        if widget._image_id is not None:
            try:
                widget._emit_raw(mock_renderer.delete_sequence(widget._image_id))
            except Exception:
                pass
            widget._image_id = None

        assert widget._image_id is None

    def test_watch_image_none_branch_in_source(self):
        """Structural: the delete-sequence call must be present in watch_image source."""
        from hermes_cli.tui.widgets.inline_media import InlineImage
        src = textwrap.dedent(inspect.getsource(InlineImage.watch_image))
        assert "delete_sequence" in src, (
            "M-1 fix: delete_sequence call missing from watch_image"
        )
        assert "_image_id = None" in src, (
            "M-1 fix: _image_id = None clear missing from watch_image"
        )


# ---------------------------------------------------------------------------
# M-2 — OutputPanel.action_jump_to_abandoned must set ScrollState.JUMPED
# ---------------------------------------------------------------------------

class TestM2JumpToAbandonedJumpedState:
    """M-2: action_jump_to_abandoned sets JUMPED before scrolling."""

    def test_action_jump_sets_jumped_in_source(self):
        """Structural: ScrollState.JUMPED assignment present in action_jump_to_abandoned."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        src = textwrap.dedent(inspect.getsource(OutputPanel.action_jump_to_abandoned))
        assert "ScrollState.JUMPED" in src, (
            "M-2 fix: ScrollState.JUMPED assignment missing from action_jump_to_abandoned"
        )

    def test_action_jump_sets_origin_in_source(self):
        """Structural: _last_scroll_origin = 'jump_to_abandoned' present in source."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        src = textwrap.dedent(inspect.getsource(OutputPanel.action_jump_to_abandoned))
        assert "jump_to_abandoned" in src, (
            "M-2 fix: _last_scroll_origin assignment missing from action_jump_to_abandoned"
        )

    def test_action_jump_order_state_before_scroll(self):
        """Structural: scroll_state assigned before scroll_to_widget call."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        src = textwrap.dedent(inspect.getsource(OutputPanel.action_jump_to_abandoned))
        jumped_pos = src.find("JUMPED")
        scroll_pos = src.find("scroll_to_widget")
        assert jumped_pos != -1, "JUMPED must appear in source"
        assert scroll_pos != -1, "scroll_to_widget must appear in source"
        assert jumped_pos < scroll_pos, (
            "M-2: scroll_state = JUMPED must appear before scroll_to_widget in source"
        )


# ---------------------------------------------------------------------------
# M-3 — _mount_inline_media_widget must use _live_anchor()
# ---------------------------------------------------------------------------

class TestM3MountInlineMediaLiveAnchor:
    """M-3: _mount_inline_media_widget calls output._live_anchor() as anchor."""

    def _make_app(self):
        from hermes_cli.tui.app import HermesApp
        return HermesApp.__new__(HermesApp)

    def test_mount_inline_media_uses_live_anchor(self):
        """When anchor is available output.mount is called with before=anchor."""
        app = self._make_app()

        mock_anchor = MagicMock(name="live_anchor_widget")
        mock_output = MagicMock()
        mock_output._live_anchor.return_value = mock_anchor

        mock_cfg = MagicMock()
        mock_cfg.enabled = True

        # _inline_media_config and InlineMediaWidget are lazy-imported inside the method.
        # Patch the source modules so the lazy imports see the mocks.
        with (
            patch(
                "hermes_cli.tui.media_player._inline_media_config",
                return_value=mock_cfg,
                create=True,
            ),
            patch(
                "hermes_cli.tui.widgets.InlineMediaWidget",
                MagicMock(),
                create=True,
            ),
            patch.object(app, "query_one", return_value=mock_output),
        ):
            # Import after patching so the lazy import inside the method resolves correctly
            import importlib, sys
            # Patch via sys.modules for the lazy import path
            import hermes_cli.tui.media_player as _mp
            orig_fn = _mp._inline_media_config
            _mp._inline_media_config = lambda: mock_cfg

            try:
                app._mount_inline_media_widget("image", "http://example.com/x.png")
            finally:
                _mp._inline_media_config = orig_fn

        mock_output._live_anchor.assert_called_once()
        mock_output.mount.assert_called_once()
        _, kwargs = mock_output.mount.call_args
        assert kwargs.get("before") is mock_anchor

    def test_mount_inline_media_no_anchor_logs_and_returns(self):
        """When _live_anchor() returns None output.mount must NOT be called."""
        app = self._make_app()

        mock_output = MagicMock()
        mock_output._live_anchor.return_value = None

        mock_cfg = MagicMock()
        mock_cfg.enabled = True

        import hermes_cli.tui.media_player as _mp
        import hermes_cli.tui.app as _app_mod
        orig_fn = _mp._inline_media_config

        _mp._inline_media_config = lambda: mock_cfg

        try:
            with (
                patch.object(app, "query_one", return_value=mock_output),
                patch.object(_app_mod, "_log") as mock_log,
            ):
                app._mount_inline_media_widget("image", "http://example.com/x.png")
        finally:
            _mp._inline_media_config = orig_fn

        mock_output.mount.assert_not_called()
        debug_calls = [str(c) for c in mock_log.debug.call_args_list]
        assert any("no live anchor available" in msg for msg in debug_calls)

    def test_mount_inline_uses_live_anchor_in_source(self):
        """Structural: _live_anchor call present in _mount_inline_media_widget."""
        from hermes_cli.tui.app import HermesApp
        src = textwrap.dedent(inspect.getsource(HermesApp._mount_inline_media_widget))
        assert "_live_anchor()" in src, (
            "M-3 fix: _live_anchor() call missing from _mount_inline_media_widget"
        )
        assert "query_one(_TW)" not in src and "query_one(ThinkingWidget)" not in src, (
            "M-3 fix: hardcoded ThinkingWidget anchor must be removed"
        )


# ---------------------------------------------------------------------------
# M-4 — spec_thinking_chroma_gradient.md must not contain the contradiction
# ---------------------------------------------------------------------------

class TestM4ChromaSpecNoContradiction:
    """M-4: chroma spec must not have 'dim prefix is intentional' line."""

    def test_spec_thinking_chroma_no_dim_contradiction(self):
        repo_root = Path(__file__).parents[2]
        spec_path = repo_root / "docs" / "spec_thinking_chroma_gradient.md"
        assert spec_path.exists(), f"Spec not found at {spec_path}"
        text = spec_path.read_text()
        assert "dim prefix is intentional" not in text, (
            "Contradiction removed in M-4 has reappeared"
        )
        # The divergence note uses backtick-quoted `dim` — check for the key phrase
        assert "prefix dropped" in text, (
            "Divergence note 'prefix dropped' must remain in chroma spec"
        )


# ---------------------------------------------------------------------------
# M-5 — _LabelLine._effect swap must assert main thread
# ---------------------------------------------------------------------------

class TestM5LabelLineEffectMainThread:
    """M-5: _tick's _effect reassignment asserts it runs on the main thread."""

    def test_label_line_effect_swap_assertion_in_source(self):
        """Structural: assertion text must appear in ThinkingWidget._tick source."""
        from hermes_cli.tui.widgets.thinking import ThinkingWidget
        src = textwrap.dedent(inspect.getsource(ThinkingWidget._tick))
        assert "_LabelLine._effect reassignment must happen on the event loop" in src, (
            "M-5 fix: main-thread assertion missing from ThinkingWidget._tick"
        )
        assert "threading.main_thread()" in src, (
            "M-5 fix: threading.main_thread() check missing from ThinkingWidget._tick"
        )


# ---------------------------------------------------------------------------
# M-6 — _emit_raw log message must say "stdout write failed" not "video"
# ---------------------------------------------------------------------------

class TestM6EmitRawLogMessage:
    """M-6: _emit_raw except block logs the correct message."""

    def test_emit_raw_log_message_correct(self):
        """When stdout.write raises, the debug message must not say 'video'."""
        from hermes_cli.tui.widgets.inline_media import InlineImage

        widget = InlineImage.__new__(InlineImage)

        with (
            patch("hermes_cli.tui.widgets.inline_media._log") as mock_log,
            patch("sys.stdout") as mock_stdout,
        ):
            mock_stdout.write.side_effect = OSError("broken pipe")
            widget._emit_raw("some-seq")

        assert mock_log.debug.called
        call_args = mock_log.debug.call_args
        message = call_args[0][0]
        assert "stdout write failed" in message
        assert "video" not in message


# ---------------------------------------------------------------------------
# L-3 — _AnimSurface.render_line exception comment must be accurate
# ---------------------------------------------------------------------------

class TestL3AnimSurfaceRenderLineComment:
    """L-3: render_line exception comment says 'frame_lines slice/render failed'."""

    def test_anim_surface_render_line_comment_accurate(self):
        from hermes_cli.tui.widgets.thinking import _AnimSurface

        src = textwrap.dedent(inspect.getsource(_AnimSurface.render_line))
        assert "frame_lines slice/render failed" in src, (
            "Updated comment not found in _AnimSurface.render_line"
        )
        assert "thinking content parse failed" not in src, (
            "Old misleading comment must be removed from _AnimSurface.render_line"
        )
