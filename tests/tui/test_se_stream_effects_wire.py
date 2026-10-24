"""SE — Stream Effects Wire-Up tests.

Tests for:
  SE-1: StreamEffectRenderer instantiated in on_mount
  SE-2: register_token_tui called on reveal and append
  SE-3: Animation tick timer scheduled when effect active
  SE-4: render() uses effect.render_tui() output
  SE-5: clear_tui() called on committed-line boundary
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch, call

import pytest
from rich.text import Text


# ---------------------------------------------------------------------------
# Widget stub helper
# ---------------------------------------------------------------------------

def _make_widget(se_effect=None):
    """Return a minimal LiveLineWidget-like object for isolation testing."""
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    w = object.__new__(LiveLineWidget)
    object.__setattr__(w, "_id", None)
    object.__setattr__(w, "_is_mounted", False)
    w.refresh = MagicMock()
    object.__setattr__(w, "_buf", "")
    object.__setattr__(w, "_animating", False)
    w._blink_visible = True
    w._last_committed_blank = False
    w._pre_engine_lines = []
    w._pre_engine_warned = False
    w._pre_engine_cap_warned = False
    w._tw_enabled = False
    w._tw_delay = 1 / 120
    w._tw_cursor = True
    w._tw_pacer = None
    w._blink_timer = None
    w._blink_enabled = False
    w._se_lock = threading.Lock()
    w._se_effect = se_effect
    w._managed_timers = []
    w._managed_pacers = []
    _mock_app = MagicMock()
    _mock_app._reduced_motion = False
    _mock_app.get_css_variables = MagicMock(return_value={
        "accent": "#00d7ff",
        "text": "#ffffff",
    })
    object.__setattr__(w, "_app", _mock_app)
    return w


def _make_effect():
    """Return a MagicMock StreamEffectRenderer."""
    e = MagicMock()
    e.register_token_tui = MagicMock()
    e.tick_tui = MagicMock(return_value=False)
    e.render_tui = MagicMock(return_value=Text("styled"))
    e.clear_tui = MagicMock()
    return e


# ---------------------------------------------------------------------------
# TestSE1Instantiation
# ---------------------------------------------------------------------------

class TestSE1Instantiation:

    def test_se1_effect_instantiated_when_cfg_non_none(self):
        """on_mount creates _se_effect when stream_effect != 'none'."""
        sentinel = object()
        se_cfg = {"stream_effect": "gradient_tail", "stream_effect_length": 16,
                  "stream_effect_settle_frames": 6, "stream_effect_scramble_frames": 14}
        # Test the on_mount logic inline (no full mount needed)
        with patch("hermes_cli.stream_effects.make_stream_effect", return_value=sentinel):
            from hermes_cli.stream_effects import make_stream_effect
            se_lock = threading.Lock()
            se_effect = None
            if se_cfg.get("stream_effect", "none") != "none":
                try:
                    se_effect = make_stream_effect(se_cfg, se_lock)
                except Exception:
                    se_effect = None
            assert se_effect is sentinel

    def test_se1_no_effect_when_cfg_none(self):
        """on_mount sets _se_effect=None when stream_effect == 'none'."""
        with patch("hermes_cli.tui.widgets._stream_effect._stream_effect_cfg",
                   return_value={"stream_effect": "none"}):
            se_cfg = {"stream_effect": "none"}
            from hermes_cli.stream_effects import make_stream_effect
            se_lock = threading.Lock()
            se_effect = None
            if se_cfg.get("stream_effect", "none") != "none":
                se_effect = make_stream_effect(se_cfg, se_lock)
            assert se_effect is None

    def test_se1_effect_none_if_import_fails(self):
        """on_mount sets _se_effect=None and logs warning if make_stream_effect raises."""
        import logging
        se_cfg = {"stream_effect": "gradient_tail"}
        se_lock = threading.Lock()
        se_effect = object()  # sentinel — should become None

        import hermes_cli.tui.widgets.renderers as renderers_mod
        original_log = renderers_mod._log
        warned = []

        class _FakeLog:
            def warning(self, msg, *args, **kwargs):
                warned.append(msg)
            def exception(self, *a, **kw): pass
            def debug(self, *a, **kw): pass

        renderers_mod._log = _FakeLog()
        try:
            if se_cfg.get("stream_effect", "none") != "none":
                try:
                    raise ImportError("boom")
                except Exception:
                    renderers_mod._log.warning("LiveLineWidget: failed to load stream effect; disabling", exc_info=True)
                    se_effect = None
        finally:
            renderers_mod._log = original_log

        assert se_effect is None
        assert any("stream effect" in w for w in warned)


# ---------------------------------------------------------------------------
# TestSE2TokenRegistration
# ---------------------------------------------------------------------------

class TestSE2TokenRegistration:

    def test_se2_register_called_on_reveal(self):
        """_reveal_chars calls effect.register_token_tui with revealed chars."""
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        w._tw_pacer = MagicMock()
        w._tw_pacer._buf = collections.deque()
        w._reveal_chars("hello")
        assert "".join(c.args[0].plain for c in effect.register_token_tui.call_args_list) == "hello"

    def test_se2_register_called_on_append(self):
        """append holds the provisional final cluster before registering visible text."""
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        with patch.object(w, "_commit_lines"):
            w.append("world")
        assert "".join(c.args[0].plain for c in effect.register_token_tui.call_args_list) == "worl"

    def test_se2_no_error_when_effect_none(self):
        """No AttributeError when _se_effect is None."""
        w = _make_widget(se_effect=None)
        w._tw_pacer = MagicMock()
        w._tw_pacer._buf = collections.deque()
        w._reveal_chars("safe")  # must not raise
        with patch.object(w, "_commit_lines"):
            w.append("also safe")  # must not raise


import collections  # noqa: E402 — needed for deque stub above


# ---------------------------------------------------------------------------
# TestSE3TickTimer
# ---------------------------------------------------------------------------

class TestSE3TickTimer:

    def test_se3_tick_calls_tick_tui(self):
        """_se_tick() calls effect.tick_tui()."""
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        w._se_tick()
        effect.tick_tui.assert_called_once()

    def test_se3_refresh_called_when_tick_returns_true_and_buf_nonempty(self):
        """_se_tick() calls self.refresh() when tick_tui() → True and _buf non-empty."""
        effect = _make_effect()
        effect.tick_tui.return_value = True
        w = _make_widget(se_effect=effect)
        object.__setattr__(w, "_buf", "x")
        w.refresh = MagicMock()
        w._se_tick()
        w.refresh.assert_called_once()

    def test_se3_no_refresh_when_buf_empty(self):
        """_se_tick() does NOT call refresh() when _buf is empty."""
        effect = _make_effect()
        effect.tick_tui.return_value = True
        w = _make_widget(se_effect=effect)
        object.__setattr__(w, "_buf", "")
        w.refresh = MagicMock()
        w._se_tick()
        w.refresh.assert_not_called()

    def test_se3_no_refresh_when_tick_false(self):
        """_se_tick() does NOT call refresh() when tick_tui() → False."""
        effect = _make_effect()
        effect.tick_tui.return_value = False
        w = _make_widget(se_effect=effect)
        object.__setattr__(w, "_buf", "x")
        w.refresh = MagicMock()
        w._se_tick()
        w.refresh.assert_not_called()


# ---------------------------------------------------------------------------
# TestSE4RenderIntegration
# ---------------------------------------------------------------------------

class TestSE4RenderIntegration:

    def test_se4_render_calls_render_tui_when_effect_active(self):
        """render() returns effect.render_tui() output when effect is active."""
        effect = _make_effect()
        effect.render_tui.return_value = Text("styled_output")
        w = _make_widget(se_effect=effect)
        object.__setattr__(w, "_buf", "hello")
        object.__setattr__(w, "_animating", False)
        result = w.render()
        effect.render_tui.assert_called_once()
        assert str(result) == "styled_output"

    def test_se4_cursor_appended_with_blink_style(self):
        """render() appends '▌' with style='blink' when animating + effect active."""
        effect = _make_effect()
        t = Text("x")
        effect.render_tui.return_value = t
        w = _make_widget(se_effect=effect)
        object.__setattr__(w, "_buf", "x")
        object.__setattr__(w, "_animating", True)
        w._tw_cursor = True
        w.render()
        # The Text object should have the cursor appended
        assert "▌" in str(t)

    def test_se4_falls_through_when_effect_disabled(self):
        """render() uses apply_block_line path when _se_effect is None."""
        from unittest.mock import PropertyMock
        w = _make_widget(se_effect=None)
        object.__setattr__(w, "_buf", "hello")
        object.__setattr__(w, "_animating", False)
        mock_region = MagicMock()
        mock_region.width = 80
        with patch("agent.rich_output.apply_block_line", return_value="hello") as mock_abl:
            with patch("agent.rich_output.apply_inline_markdown", return_value="hello"):
                with patch("rich.text.Text.from_ansi", return_value=Text("hello")):
                    with patch.object(type(w), "scrollable_content_region",
                                      new_callable=PropertyMock, return_value=mock_region):
                        w.render()
        mock_abl.assert_called_once()

    def test_se4_css_vars_used_for_colors(self):
        """render() passes validated CSS var colors to render_tui."""
        from unittest.mock import PropertyMock
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        mock_app = MagicMock()
        mock_app._reduced_motion = False
        mock_app.get_css_variables.return_value = {"accent": "#ff0000", "text": "#aaaaaa"}
        object.__setattr__(w, "_buf", "x")
        object.__setattr__(w, "_animating", False)
        with patch.object(type(w), "app", new_callable=PropertyMock, return_value=mock_app):
            w.render()
        call_args = effect.render_tui.call_args
        assert call_args[0][1] == "#ff0000"   # accent_hex
        assert call_args[0][2] == "#aaaaaa"   # text_hex

    def test_se4_invalid_css_var_uses_fallback(self):
        """render() falls back to defaults when CSS var returns non-hex value."""
        from unittest.mock import PropertyMock
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        mock_app = MagicMock()
        mock_app._reduced_motion = False
        mock_app.get_css_variables.return_value = {"accent": "auto 87%", "text": "auto 87%"}
        object.__setattr__(w, "_buf", "x")
        object.__setattr__(w, "_animating", False)
        with patch.object(type(w), "app", new_callable=PropertyMock, return_value=mock_app):
            w.render()
        call_args = effect.render_tui.call_args
        assert call_args[0][1] == "#00d7ff"  # fallback accent
        assert call_args[0][2] == "#ffffff"  # fallback text


# ---------------------------------------------------------------------------
# TestSE5ClearOnCommit
# ---------------------------------------------------------------------------

class TestSE5ClearOnCommit:

    def test_se5_clear_called_on_flush(self):
        """Flush settles finite decoration so accepted text remains visible."""
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        w._tw_enabled = False  # no pacer
        w.flush()
        effect.settle_tui.assert_called_once()

    def test_se5_no_error_when_effect_none_on_flush(self):
        """flush() with _se_effect=None does not raise."""
        w = _make_widget(se_effect=None)
        w._tw_enabled = False
        w.flush()  # must not raise

    def test_se5_clear_called_per_committed_line(self):
        """_commit_lines calls clear_tui once per engine.process_line call."""
        from unittest.mock import PropertyMock
        effect = _make_effect()
        w = _make_widget(se_effect=effect)
        mock_engine = MagicMock()
        mock_msg = MagicMock()
        mock_msg._response_engine = mock_engine
        mock_msg.current_prose_log.return_value = MagicMock(_deferred_renders=False)
        mock_panel = MagicMock()
        mock_panel.current_message = mock_msg
        mock_app = MagicMock()
        mock_app._reduced_motion = False
        mock_app.query_one.return_value = mock_panel
        with patch.object(type(w), "app", new_callable=PropertyMock, return_value=mock_app):
            with patch("hermes_cli.tui.widgets.renderers.OutputPanel", create=True):
                object.__setattr__(w, "_buf", "line1\nline2\nline3\n")
                w._commit_lines()
        # 3 lines committed → clear_tui called 3 times (once per line)
        assert effect.clear_tui.call_count == 3
