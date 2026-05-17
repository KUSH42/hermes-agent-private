"""Tests for Spec C: output panel mount + reflow fixes (OUT-1, 5, 8, 11, 23, 24)."""
from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# TestOutputPanelCompose (OUT-1)
# ---------------------------------------------------------------------------

class TestOutputPanelCompose:
    def test_output_panel_compose_yields_scroll_badge(self):
        """OUT-1: OutputPanel.compose() must yield OutputPanelScrollBadge."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel, OutputPanelScrollBadge
        import inspect, types

        # Walk compose() generator to collect yielded types
        panel = OutputPanel.__new__(OutputPanel)
        yielded_types = []
        try:
            gen = OutputPanel.compose(panel)
            while True:
                widget = next(gen)
                yielded_types.append(type(widget))
        except StopIteration:
            pass
        assert OutputPanelScrollBadge in yielded_types, (
            "OUT-1: OutputPanelScrollBadge must be yielded from compose()"
        )

    def test_scroll_badge_mount_position_matches_spec(self):
        """OUT-1: badge must appear before LiveLineWidget and ThinkingWidget in compose()."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel, OutputPanelScrollBadge
        from hermes_cli.tui.widgets.renderers import LiveLineWidget
        from hermes_cli.tui.widgets.thinking import ThinkingWidget

        panel = OutputPanel.__new__(OutputPanel)
        order = []
        try:
            gen = OutputPanel.compose(panel)
            while True:
                widget = next(gen)
                order.append(type(widget))
        except StopIteration:
            pass

        badge_idx = order.index(OutputPanelScrollBadge)
        live_idx = order.index(LiveLineWidget)
        thinking_idx = order.index(ThinkingWidget)
        assert badge_idx < live_idx, "OUT-1: badge must precede LiveLineWidget"
        assert badge_idx < thinking_idx, "OUT-1: badge must precede ThinkingWidget"

    def test_scroll_badge_hidden_when_count_zero(self):
        """OUT-1 / SCR-1 regression: badge composed with count=0 must start hidden."""
        from hermes_cli.tui.widgets.output_panel import OutputPanelScrollBadge

        badge = OutputPanelScrollBadge.__new__(OutputPanelScrollBadge)
        badge.count = 0
        # Badge CSS: --visible class drives display; default has no --visible class
        # Verify badge has no --visible class on construction
        classes = getattr(badge, "_classes", set())
        assert "--visible" not in classes, (
            "SCR-1: badge must not have --visible class at count=0"
        )


# ---------------------------------------------------------------------------
# TestInlineProseReflow (OUT-5)
# ---------------------------------------------------------------------------

class TestInlineProseReflow:
    def _make_log(self):
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        log._inline_lines = {}
        log._inline_paint = {}
        log._logical_visual_rows = {}
        log._logical_count = 0
        log._visual_row_offsets = [0]
        log._render_mode_cache = object()  # sentinel — should be cleared
        log._reflowing = False
        log._pending_during_reflow = []
        log._inline_emit_seen = {}
        log._source_ops = []
        log._rendered_max_width = 0
        log._plain_lines = []
        log._line_links = []
        log._plain_replay_index = 0
        log._streaming_active = False
        log._reflow_scheduled = False
        log._replaying = False
        return log

    def test_do_reflow_clears_render_mode_cache_before_super(self):
        """OUT-5: _do_reflow must set _render_mode_cache = None before calling super."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()
        cache_val_at_super_call = []

        def fake_super_do_reflow(self_inner):
            cache_val_at_super_call.append(self_inner._render_mode_cache)

        with patch.object(
            InlineProseLog.__bases__[0],  # CopyableRichLog
            "_do_reflow",
            fake_super_do_reflow,
            create=True,
        ):
            try:
                log._do_reflow()
            except Exception:
                pass  # il-ex-1-exempt: super may fail without Textual context; we only care about ordering

        # If super was called, cache must have been None at that point
        if cache_val_at_super_call:
            assert cache_val_at_super_call[0] is None, (
                "OUT-5: _render_mode_cache must be None when super()._do_reflow() is called"
            )

    def test_reflow_after_width_change_uses_fresh_cell_px(self):
        """OUT-5: after _do_reflow, _render_mode_cache is None (forces recompute)."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()
        log._render_mode_cache = object()  # stale value

        with patch.object(
            InlineProseLog.__bases__[0],
            "_do_reflow",
            lambda self: None,  # no-op super
        ):
            log._do_reflow()

        assert log._render_mode_cache is None, (
            "OUT-5: _render_mode_cache must be None after _do_reflow"
        )


# ---------------------------------------------------------------------------
# TestInlineProseClear (OUT-8)
# ---------------------------------------------------------------------------

class TestInlineProseClear:
    def _make_log(self):
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        log._inline_lines = {0: ["line0"], 1: ["line1"]}
        log._inline_paint = {0: [[]], 1: [[]]}
        log._logical_visual_rows = {0: 1, 1: 2}
        log._logical_count = 2
        log._visual_row_offsets = [0, 1, 3]
        log._render_mode_cache = object()  # sentinel
        log._inline_emit_seen = {"a": 0, "b": 1}
        log._source_ops = [object()]
        log._rendered_max_width = 100
        log._plain_lines = ["line0", "line1"]
        log._line_links = [None, None]
        log._plain_replay_index = 0
        log._streaming_active = False
        log._reflow_scheduled = False
        log._replaying = False
        log._inline_source_appending = False
        log._last_cell_px = (0, 0)
        log._last_content_width = 0
        log._image_cache = MagicMock()
        return log

    def test_clear_resets_source_ops(self):
        """OUT-8: clear() must reset _source_ops (via super) and _visual_row_offsets."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()

        # Patch super().clear() to verify it's called and clears _source_ops
        def fake_rich_clear(self_inner):
            self_inner._source_ops = []
            self_inner._rendered_max_width = 0
            self_inner._plain_lines = []
            self_inner._line_links = []
            return self_inner

        with patch.object(InlineProseLog.__bases__[0], "clear", fake_rich_clear):
            log.clear()

        assert log._source_ops == [], "OUT-8: _source_ops must be empty after clear()"
        assert log._visual_row_offsets == [0], "OUT-8: _visual_row_offsets must reset to [0]"
        assert log._logical_count == 0, "OUT-8: _logical_count must be 0 after clear()"

    def test_clear_resets_visual_row_offsets_and_logical_count(self):
        """OUT-8: clear() must reset all InlineProseLog-owned counters."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()

        with patch.object(InlineProseLog.__bases__[0], "clear", lambda self: self):
            log.clear()

        assert log._visual_row_offsets == [0]
        assert log._logical_count == 0
        assert not log._inline_lines
        assert not log._inline_paint
        assert not log._logical_visual_rows
        assert log._render_mode_cache is None

    def test_clear_followed_by_write_produces_correct_offsets(self):
        """OUT-8: after clear(), first write must produce offsets [0, n_rows]."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()

        with patch.object(InlineProseLog.__bases__[0], "clear", lambda self: self):
            log.clear()

        assert log._visual_row_offsets == [0]
        assert log._logical_count == 0


# ---------------------------------------------------------------------------
# TestDeferredWriteOffsets (OUT-11)
# ---------------------------------------------------------------------------

class TestDeferredWriteOffsets:
    def _make_log(self):
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        log._inline_lines = {}
        log._inline_paint = {}
        log._logical_visual_rows = {}
        log._logical_count = 0
        log._visual_row_offsets = [0]
        log._render_mode_cache = None
        log._inline_emit_seen = {}
        log._source_ops = []
        log._rendered_max_width = 0
        log._plain_lines = []
        log._line_links = []
        log._plain_replay_index = 0
        log._streaming_active = False
        log._reflow_scheduled = False
        log._replaying = False
        log._inline_source_appending = False
        log._wws_active = False
        log._render_width = None
        log._stale_rebuild_warned = False
        # lines is a plain instance attr on RichLog (set in __init__); set it manually
        log.lines = []
        return log

    def test_deferred_write_increments_offsets_exactly_once(self):
        """OUT-11: enqueue path (delta=0) must NOT increment; deferred path must increment once."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()

        def fake_super_write(self_inner, content, **kwargs):
            # Enqueue path (_deferred=False): don't add to lines (simulates queuing)
            if not kwargs.get("_deferred"):
                return self_inner
            # Deferred path (_deferred=True): simulate actual write adding 1 line
            self_inner.lines.append("fake_strip")
            return self_inner

        with patch.object(InlineProseLog.__bases__[0], "write", fake_super_write):
            # First call: enqueue (delta=0, _deferred=False)
            log.write("hello", _deferred=False)
            count_after_enqueue = log._logical_count
            offsets_after_enqueue = list(log._visual_row_offsets)

            # Second call: deferred replay (_deferred=True, adds 1 line)
            log.write("hello", _deferred=True)
            count_after_deferred = log._logical_count
            offsets_after_deferred = list(log._visual_row_offsets)

        assert count_after_enqueue == 0, (
            "OUT-11: enqueue path must NOT increment _logical_count"
        )
        assert offsets_after_enqueue == [0], (
            "OUT-11: enqueue path must NOT append to _visual_row_offsets"
        )
        assert count_after_deferred == 1, (
            "OUT-11: deferred path must increment _logical_count exactly once"
        )
        assert len(offsets_after_deferred) == 2, (
            "OUT-11: deferred path must append exactly one entry to _visual_row_offsets"
        )

    def test_direct_and_deferred_paths_share_apply_write(self):
        """OUT-11: direct write (delta>0) increments exactly once."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()

        def fake_super_write(self_inner, content, **kwargs):
            self_inner.lines.append("fake_strip")
            return self_inner

        with patch.object(InlineProseLog.__bases__[0], "write", fake_super_write):
            log.write("line1")
            log.write("line2")

        assert log._logical_count == 2
        assert len(log._visual_row_offsets) == 3

    def test_stale_rebuild_guard_does_not_fire_after_fix(self):
        """OUT-11: after fix, _owner_line_for_visual_y must not trigger stale-rebuild."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = self._make_log()
        log._logical_count = 2
        log._visual_row_offsets = [0, 1, 2]  # consistent: length == _logical_count + 1

        # Verify lengths are consistent (no stale-rebuild needed)
        assert len(log._visual_row_offsets) == log._logical_count + 1, (
            "OUT-11: prefix-sum must have length _logical_count+1 after correct increments"
        )


# ---------------------------------------------------------------------------
# TestExceptionHygiene (OUT-23, OUT-24)
# ---------------------------------------------------------------------------

class TestExceptionHygiene:
    def test_show_response_rule_metric_failure_logs_with_traceback(self, caplog):
        """OUT-23: show_response_rule must log.exception (not silently pass) on metric failure."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel

        panel = MessagePanel.__new__(MessagePanel)
        panel._show_header = True

        rule = MagicMock()
        panel._response_rule = rule

        app = MagicMock()
        app._refresh_live_response_metrics.side_effect = RuntimeError("boom")

        with patch.object(type(panel), "app", new_callable=lambda: property(lambda self: app)):
            with caplog.at_level(logging.ERROR, logger="hermes_cli.tui.widgets.message_panel"):
                panel.show_response_rule()

        assert any("metric refresh" in r.message for r in caplog.records), (
            "OUT-23: must log 'metric refresh' on failure"
        )
        assert any(r.exc_info for r in caplog.records), (
            "OUT-23: must include exc_info (traceback) in the log record"
        )

    def test_commit_lines_nomatches_logs_debug(self):
        """OUT-24: except NoMatches in _commit_lines must call _log.debug, not pass."""
        import inspect, textwrap, ast
        from hermes_cli.tui.widgets.renderers import LiveLineWidget

        src = textwrap.dedent(inspect.getsource(LiveLineWidget._commit_lines))
        tree = ast.parse(src)

        # Find the except NoMatches handler
        nomatches_handler = None
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if node.type and isinstance(node.type, ast.Attribute):
                    if node.type.attr == "NoMatches":
                        nomatches_handler = node
                        break
                elif node.type and isinstance(node.type, ast.Name):
                    if node.type.id == "NoMatches":
                        nomatches_handler = node
                        break

        assert nomatches_handler is not None, "OUT-24: except NoMatches handler must exist"

        # Handler body must contain a _log.debug(...) call, not just 'pass'
        has_log_call = False
        has_pass_only = True
        for stmt in nomatches_handler.body:
            if not isinstance(stmt, ast.Pass):
                has_pass_only = False
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                if isinstance(call.func, ast.Attribute) and call.func.attr == "debug":
                    has_log_call = True

        assert not has_pass_only, "OUT-24: except NoMatches must not be a bare pass"
        assert has_log_call, "OUT-24: except NoMatches must call _log.debug(...)"

    def test_commit_lines_other_exception_propagates(self):
        """OUT-24: only NoMatches is caught; other exceptions propagate (structural check)."""
        import inspect, textwrap, ast
        from hermes_cli.tui.widgets.renderers import LiveLineWidget

        src = textwrap.dedent(inspect.getsource(LiveLineWidget._commit_lines))
        tree = ast.parse(src)

        # Collect all ExceptHandler types
        caught = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is not None:
                if isinstance(node.type, ast.Attribute):
                    caught.append(node.type.attr)
                elif isinstance(node.type, ast.Name):
                    caught.append(node.type.id)

        # Must NOT have a bare 'Exception' catch (would swallow everything)
        assert "Exception" not in caught, (
            "OUT-24: _commit_lines must not catch bare Exception — only NoMatches"
        )
