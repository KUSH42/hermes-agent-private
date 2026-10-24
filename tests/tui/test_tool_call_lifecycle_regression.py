"""TCL-HIGH-01/02 + TCL-MED-01/02 lifecycle regression tests.

Test layout:
    TestLiveOutputLifecycle      — TCL-HIGH-01: streaming callback → append_tool_output
    TestCompletionLifecycle      — TCL-HIGH-02: complete_tool_call single terminal path
    TestPanelArgumentWiring      — TCL-MED-01: _panel_for_block helper + panel wiring
    TestRendererExceptionLogging — TCL-MED-02: bare swallows replaced with debug logs
"""
from __future__ import annotations

import logging
import threading
import time
import types
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.services.tools import (
    ToolCallState,
    ToolCallViewState,
    ToolRenderingService,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_mock_app(**kwargs):
    app = MagicMock()
    app._active_streaming_blocks = {}
    app._browse_total = 0
    app.planned_calls = []
    app.agent_running = True
    app._turn_start_monotonic = time.monotonic()
    app.status_phase = None
    app._svc_commands = MagicMock()
    for k, v in kwargs.items():
        setattr(app, k, v)
    return app


def _make_service(app=None, **app_kwargs):
    if app is None:
        app = _make_mock_app(**app_kwargs)
    svc = ToolRenderingService.__new__(ToolRenderingService)
    svc.app = app
    svc._streaming_map = {}
    svc._turn_tool_calls = {}
    svc._subagent_panels = {}
    svc._tool_views_by_id = {}
    svc._tool_views_by_gen_index = {}
    svc._tool_views_history_by_id = {}
    svc._pending_gen_arg_deltas = {}
    svc._retry_inflight = set()
    svc._pending_retry = {}
    svc._state_lock = threading.RLock()
    from hermes_cli.tui.services.plan_sync import PlanSyncBroker
    svc._plan_broker = PlanSyncBroker(svc)
    return svc


def _started_view(tool_call_id: str, tool_name: str = "terminal") -> ToolCallViewState:
    return ToolCallViewState(
        tool_call_id=tool_call_id,
        gen_index=None,
        tool_name=tool_name,
        label=tool_name,
        args={},
        state=ToolCallState.STARTED,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="shell",
        depth=0,
        start_s=0.0,
    )


# ---------------------------------------------------------------------------
# TCL-HIGH-01: Live output lifecycle
# ---------------------------------------------------------------------------

class TestLiveOutputLifecycle:
    """TCL-HIGH-01: streaming callback must target append_tool_output."""

    def test_terminal_stream_callback_uses_append_tool_output(self):
        """_on_tool_start registers append_tool_output, not append_streaming_line."""
        import cli as _cli_mod

        captured_callbacks = []

        def fake_reg_cb(tid, fn):
            # TERM-8: registry takes (tool_call_id, callback).
            captured_callbacks.append(fn)

        fake_tui = MagicMock()
        fake_tui._stream_ingress = None
        fake_tui.call_from_thread = MagicMock()

        with patch.object(_cli_mod, "_hermes_app", fake_tui), \
             patch("tools.terminal_tool.register_streaming_callback", fake_reg_cb):
            inst = _cli_mod.HermesCLI.__new__(_cli_mod.HermesCLI)
            inst._pending_edit_snapshots = {}
            inst._stream_start_times = {}
            inst._active_stream_tool_ids = set()
            inst._pending_gen_index = {}
            inst._pending_gen_identity = {}
            inst._gen_state_lock = threading.Lock()
            inst._gen_response_id = None
            inst._last_closed_response_id = None

            inst._on_tool_start("tid-1", "terminal", {"command": "ls"})

        assert len(captured_callbacks) == 1
        cb = captured_callbacks[0]
        cb("hello\n")

        assert fake_tui.call_from_thread.called
        args = fake_tui.call_from_thread.call_args
        # First positional arg must be append_tool_output, not append_streaming_line
        assert args[0][0] == fake_tui.append_tool_output
        assert args[0][0] != fake_tui.append_streaming_line

    def test_append_tool_output_transitions_started_to_streaming(self):
        """First output line transitions view from STARTED to STREAMING."""
        svc = _make_service()
        svc.app._svc_transcript = None
        view = _started_view("tid-2")
        svc._tool_views_by_id["tid-2"] = view

        mock_block = MagicMock()
        svc.app._active_streaming_blocks["tid-2"] = mock_block
        svc.app.query_one = MagicMock(return_value=MagicMock(_user_scrolled_up=False))

        svc.append_tool_output("tid-2", "output line")

        assert view.state == ToolCallState.STREAMING
        mock_block.append_line.assert_called_once_with("output line")

    def test_append_tool_output_terminal_state_noops(self):
        """append_tool_output on a DONE view does not append to block."""
        svc = _make_service()
        view = _started_view("tid-3")
        view.state = ToolCallState.DONE
        svc._tool_views_by_id["tid-3"] = view

        mock_block = MagicMock()
        svc.app._active_streaming_blocks["tid-3"] = mock_block

        svc.append_tool_output("tid-3", "late line")

        mock_block.append_line.assert_not_called()


# ---------------------------------------------------------------------------
# TCL-HIGH-02: Completion lifecycle
# ---------------------------------------------------------------------------

class TestCompletionLifecycle:
    """TCL-HIGH-02: complete_tool_call single terminal path regression guards."""

    def test_cli_completion_off_mode_uses_complete_tool_call_once(self):
        """Off-mode schedules only complete_tool_call — no direct close calls."""
        import cli as _cli_mod

        fake_tui = MagicMock()
        scheduled_mock_names = []

        def _capture(fn, *a, **kw):
            name = getattr(fn, "_mock_name", None) or getattr(fn, "__name__", "")
            scheduled_mock_names.append(name)

        fake_tui.call_from_thread.side_effect = _capture

        with patch.object(_cli_mod, "_hermes_app", fake_tui):
            inst = _cli_mod.HermesCLI.__new__(_cli_mod.HermesCLI)
            inst._pending_edit_snapshots = {}
            inst._stream_start_times = {}
            inst._active_stream_tool_ids = set()
            inst._stream_callback_tokens = {}
            inst.tool_progress_mode = "off"

            inst._on_tool_complete("tid-off", "web_search", {}, '{"result": "ok"}')

        assert "complete_tool_call" in scheduled_mock_names
        assert "close_streaming_tool_block" not in scheduled_mock_names
        assert "close_streaming_tool_block_with_diff" not in scheduled_mock_names

    def test_cli_completion_diff_mode_passes_diff_to_complete_tool_call(self):
        """File diff path passes diff_lines, header_stats, summary, duration."""
        import cli as _cli_mod

        fake_tui = MagicMock()
        complete_kwargs_list = []

        def _capture(fn, *a, **kw):
            name = getattr(fn, "_mock_name", None) or getattr(fn, "__name__", "")
            if name == "complete_tool_call":
                complete_kwargs_list.append(kw)

        fake_tui.call_from_thread.side_effect = _capture

        diff_lines = ["+added line", "-removed line"]

        def _fake_render(diff_text, print_fn=None, prefix=""):
            if print_fn is not None:
                for l in diff_lines:
                    print_fn(l)

        with patch.object(_cli_mod, "_hermes_app", fake_tui), \
             patch("agent.display.extract_edit_diff", return_value="+added line\n-removed line\n"), \
             patch("agent.display.render_captured_diff_preview", side_effect=_fake_render):
            inst = _cli_mod.HermesCLI.__new__(_cli_mod.HermesCLI)
            inst._pending_edit_snapshots = {"tid-diff": MagicMock()}
            inst._stream_start_times = {"tid-diff": time.monotonic() - 1.0}
            inst._active_stream_tool_ids = {"tid-diff"}
            inst._stream_callback_tokens = {}
            inst.tool_progress_mode = "normal"
            inst._code_highlight_enabled = False

            inst._on_tool_complete("tid-diff", "patch", {"path": "/x.py"}, '{"success": true}')

        assert len(complete_kwargs_list) >= 1
        kw = complete_kwargs_list[-1]
        assert "duration" in kw

    def test_cli_completion_search_web_passes_result_lines(self):
        """Search/web result arrives as a blob; result_lines kwarg is set."""
        import cli as _cli_mod

        fake_tui = MagicMock()
        complete_kwargs = {}

        def _capture(fn, *a, **kw):
            name = getattr(fn, "_mock_name", None) or getattr(fn, "__name__", "")
            if name == "complete_tool_call":
                complete_kwargs.update(kw)

        fake_tui.call_from_thread.side_effect = _capture

        result_blob = "line one\nline two\nline three"

        with patch.object(_cli_mod, "_hermes_app", fake_tui), \
             patch("agent.display.extract_edit_diff", return_value=None), \
             patch("agent.display.render_captured_diff_preview", return_value=None):
            inst = _cli_mod.HermesCLI.__new__(_cli_mod.HermesCLI)
            inst._pending_edit_snapshots = {}
            inst._stream_start_times = {"tid-web": time.monotonic() - 0.5}
            inst._active_stream_tool_ids = {"tid-web"}
            inst._stream_callback_tokens = {}
            inst.tool_progress_mode = "normal"
            inst._code_highlight_enabled = False

            inst._on_tool_complete("tid-web", "web_search", {"query": "test"}, result_blob)

        assert complete_kwargs.get("result_lines") == result_blob.splitlines()

    def test_complete_tool_call_removes_active_view_and_records_turn_metadata(self):
        """complete_tool_call() removes active view from _tool_views_by_id via _terminalize_tool_view."""
        svc = _make_service()
        svc.app._svc_transcript = None
        view = _started_view("tid-done")
        view.state = ToolCallState.STREAMING
        svc._tool_views_by_id["tid-done"] = view

        mock_block = MagicMock()
        svc.app._active_streaming_blocks["tid-done"] = mock_block
        svc.app.query_one = MagicMock(return_value=MagicMock(_user_scrolled_up=False))

        # R3-AXIS-03: removal happens in _terminalize_tool_view (called by real
        # close_streaming_tool_block). Don't patch close — let helper run.
        with patch.object(svc, "_get_output_panel", return_value=None), \
             patch.object(svc, "mark_plan_done"):
            svc.complete_tool_call(
                "tid-done", "terminal", {}, "result",
                is_error=False, summary=None,
            )

        assert "tid-done" not in svc._tool_views_by_id
        assert view.state == ToolCallState.DONE

    def test_complete_tool_call_unknown_id_marks_plan_done(self):
        """Missing view still triggers mark_plan_done (plan row must not stay pending)."""
        svc = _make_service()
        svc.app._active_streaming_blocks = {}
        svc.app.planned_calls = []

        with patch.object(svc, "mark_plan_done") as mock_done, \
             patch.object(svc, "close_streaming_tool_block"), \
             patch.object(svc, "close_streaming_tool_block_with_diff"):
            svc.complete_tool_call(
                "unknown-tid", "web_search", {}, "result",
                is_error=False, summary=None,
            )

        mock_done.assert_called_once()


# ---------------------------------------------------------------------------
# TCL-MED-01: Panel argument wiring
# ---------------------------------------------------------------------------

class TestPanelArgumentWiring:
    """TCL-MED-01: _panel_for_block helper and panel wiring."""

    def test_generated_tool_start_sets_panel_tool_args(self):
        """Adopted generated block wires args into the panel via set_tool_args."""
        svc = _make_service()
        svc.app._svc_transcript = None

        mock_panel = MagicMock()
        mock_panel.set_tool_args = MagicMock()
        mock_panel._plan_tool_call_id = None
        mock_panel._has_affordances = False

        mock_block = MagicMock()
        mock_block._tool_panel = mock_panel
        mock_block._tool_input = None

        view = ToolCallViewState(
            tool_call_id=None,
            gen_index=0,
            tool_name="web_search",
            label="web_search",
            args={},
            state=ToolCallState.GENERATED,
            block=mock_block,
            panel=mock_panel,
            parent_tool_call_id=None,
            category="search",
            depth=0,
            start_s=0.0,
        )
        svc._tool_views_by_gen_index[0] = view

        with patch.object(svc, "mark_plan_running"), \
             patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
            svc.start_tool_call("tcl-gen-1", "web_search", {"query": "hello"})

        mock_panel.set_tool_args.assert_called()
        call_args = mock_panel.set_tool_args.call_args[0][0]
        assert call_args.get("query") == "hello"

    def test_direct_start_sets_panel_tool_args(self):
        """No-generation path wires args into the panel via _wire_args."""
        svc = _make_service()
        svc.app._svc_transcript = None

        mock_panel = MagicMock()
        mock_panel.set_tool_args = MagicMock()
        mock_block = MagicMock()
        mock_block._tool_panel = mock_panel
        mock_block._tool_input = None

        svc.app._active_streaming_blocks["tcl-direct-1"] = mock_block

        with patch.object(svc, "open_streaming_tool_block"), \
             patch.object(svc, "mark_plan_running"), \
             patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
            svc.start_tool_call("tcl-direct-1", "web_search", {"query": "world"})

        mock_panel.set_tool_args.assert_called()
        call_args = mock_panel.set_tool_args.call_args[0][0]
        assert call_args.get("query") == "world"

    @pytest.mark.parametrize("panel_cls_name", ["ToolPanel", "ChildPanel"])
    def test_panel_for_block_traverses_parent_chain(self, panel_cls_name):
        """_panel_for_block finds ToolPanel and ChildPanel ancestors so generated blocks bind to their panel."""
        from hermes_cli.tui.tool_panel import ToolPanel
        from hermes_cli.tui.tool_panel._child import ChildPanel
        cls = {"ToolPanel": ToolPanel, "ChildPanel": ChildPanel}[panel_cls_name]
        svc = _make_service()

        real_panel = cls.__new__(cls)  # isinstance needs a real type; skip Widget init

        mock_block = MagicMock(spec=[])  # no _tool_panel attr
        mock_block.parent = real_panel

        assert svc._panel_for_block(mock_block) is real_panel

    def test_panel_for_block_handles_unmounted_block_without_warning(self, caplog):
        """_panel_for_block returns None for unmounted block and logs no warning."""
        svc = _make_service()

        mock_block = MagicMock(spec=[])  # no _tool_panel attr
        mock_block.parent = None

        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.services.tools"):
            result = svc._panel_for_block(mock_block)

        assert result is None
        assert len(caplog.records) == 0


# ---------------------------------------------------------------------------
# TCL-MED-02: Renderer exception logging
# ---------------------------------------------------------------------------

class TestRendererExceptionLogging:
    """TCL-MED-02: bare swallows in _completion.py replaced with debug logs."""

    def _make_panel_mixin(self):
        """Return a minimal _ToolPanelCompletionMixin instance with stubs."""
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

        class FakePanel(_ToolPanelCompletionMixin):
            _block = None
            _body_pane = None
            _tool_name = "web_search"
            _category = None
            _tool_args = {}
            _result_summary_v4 = None

        inst = FakePanel.__new__(FakePanel)
        inst._block = None
        inst._body_pane = None
        inst._tool_name = "web_search"
        inst._category = None
        inst._tool_args = {}
        inst._result_summary_v4 = None
        inst.app = MagicMock()
        inst._lookup_view_state = lambda: None
        return inst

    def test_classifier_exception_logs_debug_exc_info(self, caplog):
        """A forced classifier failure logs one debug record with exception info."""
        panel = self._make_panel_mixin()

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.tool_panel._completion"), \
             patch("hermes_cli.tui.content_classifier.classify_content", side_effect=RuntimeError("boom")):
            panel._update_kind_from_classifier(5)

        debug_records = [r for r in caplog.records if r.levelno == logging.DEBUG]
        assert len(debug_records) >= 1
        assert debug_records[0].exc_info is not None

    def test_renderer_swap_exception_logs_debug_exc_info(self, caplog):
        """A forced renderer swap failure is caught by _maybe_swap_renderer with debug log."""
        from hermes_cli.tui.tool_payload import ResultKind
        panel = self._make_panel_mixin()

        mock_body_pane = MagicMock()
        mock_body_pane._err_body_locked = False  # TB3-6 gate must be falsey to enter swap path
        panel._body_pane = mock_body_pane

        mock_result = MagicMock()
        # Use a non-TEXT/EMPTY kind so the renderer swap path executes
        mock_result.kind = MagicMock()

        mock_payload = MagicMock()

        # Make pick_renderer return a class whose instantiation raises
        bad_renderer_cls = MagicMock(side_effect=RuntimeError("swap failed"))

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.tool_panel._completion"), \
             patch("hermes_cli.tui.body_renderers.pick_renderer", return_value=bad_renderer_cls), \
             patch("hermes_cli.tui.body_renderers.FallbackRenderer", MagicMock()):
            panel._maybe_swap_renderer(mock_result, mock_payload)

        debug_records = [r for r in caplog.records if r.levelno == logging.DEBUG]
        assert len(debug_records) >= 1
        assert debug_records[0].exc_info is not None

    def test_renderer_swap_failure_keeps_old_block(self):
        """After a swap failure, _block still points to the original block."""
        from hermes_cli.tui.tool_payload import ResultKind
        panel = self._make_panel_mixin()

        original_block = MagicMock()
        panel._block = original_block

        mock_body_pane = MagicMock()
        panel._body_pane = mock_body_pane

        mock_result = MagicMock()
        mock_result.kind = MagicMock()  # non-TEXT/EMPTY kind

        bad_renderer_cls = MagicMock(side_effect=RuntimeError("instantiation failed"))

        with patch("hermes_cli.tui.body_renderers.pick_renderer", return_value=bad_renderer_cls), \
             patch("hermes_cli.tui.body_renderers.FallbackRenderer", MagicMock()):
            panel._maybe_swap_renderer(mock_result, MagicMock())

        # block unchanged — fallback is the existing body
        assert panel._block is original_block


# ---------------------------------------------------------------------------
# TLW-1: guardrail banner does not break normal lifecycle
# ---------------------------------------------------------------------------

class TestGuardrailBannerLifecycle:
    def test_guardrail_banner_does_not_break_close_streaming_tool_block(self):
        """Banner attached, then close_streaming_tool_block runs — no exception, block completes."""
        import time
        from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallState

        app = _make_mock_app()
        svc = _make_service(app)

        block = MagicMock()
        block._bytes_received = 10
        block._stream_started_at = time.monotonic() - 0.5
        app._active_streaming_blocks["tc-g"] = block

        # Attach a fake guardrail banner tracking entry
        banner = MagicMock()
        app._guardrail_banners = {("idempotent_no_progress_warning", "tc-g"): banner}
        app._emitted_guardrail_keys = {("idempotent_no_progress_warning", "tc-g")}

        # close_streaming_tool_block should complete normally
        svc.close_streaming_tool_block("tc-g", "200ms", is_error=False)

        block.complete.assert_called_once()
        # Banner tracking is untouched by close_streaming_tool_block
        assert ("idempotent_no_progress_warning", "tc-g") in app._guardrail_banners

    def test_guardrail_banner_cleared_on_turn_end(self):
        """FeedbackService.lc_dismiss_turn_warning_banner at turn-end clears guardrail state."""
        from hermes_cli.tui.services.feedback import FeedbackService

        mock_app = MagicMock()
        b1 = MagicMock()
        mock_app._guardrail_banners = {("same_tool_failure_halt", "tc-x"): b1}
        mock_app._emitted_guardrail_keys = {("same_tool_failure_halt", "tc-x")}
        mock_app._turn_warning_banner = None
        mock_app._banner_dismissed_this_turn = False

        svc = FeedbackService.__new__(FeedbackService)
        svc.app = mock_app
        svc.lc_dismiss_turn_warning_banner()

        b1.remove.assert_called_once()
        assert mock_app._guardrail_banners == {}
        assert mock_app._emitted_guardrail_keys == set()


# ---------------------------------------------------------------------------
# TDB-F F-5: error_category set for empty stderr
# ---------------------------------------------------------------------------

class TestPhaseCorrectnessRegressions:
    def test_error_category_set_for_empty_stderr(self):
        """F-5: error_category is set for error completions even when stderr is empty."""
        from unittest.mock import patch, MagicMock

        svc = _make_service()
        svc.app._svc_transcript = None
        view = _started_view("tc-f5")
        view.state = ToolCallState.STARTED
        svc._tool_views_by_id["tc-f5"] = view

        summary = MagicMock()
        summary.stderr_tail = ""
        summary.exit_code = 1

        with patch.object(svc, "close_streaming_tool_block"), \
             patch.object(svc, "open_streaming_tool_block"), \
             patch.object(svc, "_terminalize_tool_view"):
            svc.complete_tool_call("tc-f5", "bash", {}, "", is_error=True, summary=summary)

        assert view.error_category is not None, (
            "error_category must be set for error completions even when stderr is empty"
        )


# ---------------------------------------------------------------------------
# N1: read_file completion forwards decoded content into the started block
# ---------------------------------------------------------------------------

class _RecordingBlock:
    """Stands in for a started StreamingToolBlock; records the mounted body."""

    def __init__(self):
        self._bytes_received = 0
        self._content_lines: list[str] = []

    def append_line(self, line: str) -> None:
        self._content_lines.append(line)
        self._bytes_received += len(line)

    def complete(self, duration, is_error=False) -> None:
        pass


def _complete_started_read(result: str, mode: str):
    """Run real _on_tool_complete into a real service; return (kwargs, block)."""
    import cli as _cli_mod

    svc = _make_service()
    svc.app._svc_transcript = None
    view = _started_view("tid-read", "read_file")
    view.state = ToolCallState.STREAMING
    svc._tool_views_by_id["tid-read"] = view
    block = _RecordingBlock()
    svc.app._active_streaming_blocks["tid-read"] = block

    fake_tui = MagicMock()
    kwargs: dict = {}

    def _run(fn, *a, **kw):
        if getattr(fn, "__name__", "") == "complete_tool_call":
            kwargs.update(kw)
            fn(*a, **kw)

    fake_tui.call_from_thread.side_effect = _run
    fake_tui.complete_tool_call = svc.complete_tool_call

    with patch.object(_cli_mod, "_hermes_app", fake_tui), \
         patch("agent.display.extract_edit_diff", return_value=None), \
         patch("agent.display.render_captured_diff_preview", return_value=None), \
         patch.object(svc, "_get_output_panel", return_value=None), \
         patch.object(svc, "current_message_panel", return_value=None), \
         patch.object(svc, "mark_plan_done"):
        inst = _cli_mod.HermesCLI.__new__(_cli_mod.HermesCLI)
        inst._pending_edit_snapshots = {}
        inst._stream_start_times = {"tid-read": time.monotonic() - 0.5}
        inst._active_stream_tool_ids = {"tid-read"}
        inst._stream_callback_tokens = {}
        inst.tool_progress_mode = mode
        inst._code_highlight_enabled = mode == "verbose"
        inst._on_tool_complete("tid-read", "read_file", {"path": "/x.txt"}, result)
    return kwargs, block


class TestReadForwarding:
    @pytest.mark.parametrize("mode", ["normal", "verbose"])
    def test_started_read_keeps_content_available_for_inspection(self, mode):
        """A successful read must show file text in the started block, else the body stays empty."""
        import json

        envelope = json.dumps({"content": "alpha\nbeta", "total_lines": 2})
        kwargs, block = _complete_started_read(envelope, mode)

        assert kwargs["result_lines"] == ["alpha", "beta"]
        assert block._content_lines == ["alpha", "beta"]

    def test_empty_read_does_not_expose_its_transport_envelope(self):
        """An empty file must render an empty body, not the JSON wrapper the user never wrote."""
        import json

        kwargs, block = _complete_started_read(json.dumps({"content": "", "total_lines": 0}), "normal")

        assert kwargs["result_lines"] == []
        assert block._content_lines == []
        assert "total_lines" not in "\n".join(block._content_lines)

    @pytest.mark.parametrize(
        "result,is_error",
        [
            ("{not json", False),
            ('{"total_lines": 3}', False),
            ('{"content": 42}', False),
            ('{"error": "File not found", "content": "stale"}', True),
        ],
        ids=["malformed", "missing-content", "non-string-content", "error-result"],
    )
    def test_invalid_read_envelope_preserves_existing_error_behavior(self, result, is_error):
        """Bad envelopes must not leak as file text, and error results must stay errors."""
        kwargs, block = _complete_started_read(result, "normal")

        assert kwargs["result_lines"] is None
        assert block._content_lines == []
        assert kwargs["is_error"] is is_error


# ---------------------------------------------------------------------------
# Stale-event spec: attempt identity (2026-10-08-tool-rendering-lifecycle-stale-events)
# ---------------------------------------------------------------------------

def _new_token() -> str:
    from agent.attempt_token import new_attempt_token
    return new_attempt_token()


def _svc_start(svc, tid, attempt=None, name="web_search"):
    with patch.object(svc, "open_streaming_tool_block"), \
         patch.object(svc, "mark_plan_running"), \
         patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
        svc.start_tool_call(tid, name, {}, attempt=attempt)


class TestAttemptIdentityService:
    def test_old_attempt_cannot_write_or_finish_its_replacement(self):
        """A replayed old output/completion must not corrupt a reused call ID (stale-event spec C6)."""
        svc = _make_service()
        svc.app._svc_transcript = None
        old, new = _new_token(), _new_token()
        _svc_start(svc, "tid-r", old)
        _svc_start(svc, "tid-r", new)
        live = svc.live_by_id("tid-r")
        assert live is not None and live.attempt == new
        state_before = live.state
        with patch.object(svc, "append_streaming_line") as app_line, \
             patch.object(svc, "mark_plan_done") as plan_done, \
             patch.object(svc, "close_streaming_tool_block") as close_blk:
            svc.append_tool_output("tid-r", "stale line", attempt=old)
            svc.complete_tool_call("tid-r", "web_search", {}, "r", is_error=False,
                                   summary=None, attempt=old)
        app_line.assert_not_called()
        plan_done.assert_not_called()
        close_blk.assert_not_called()
        assert svc.live_by_id("tid-r") is live
        assert live.state == state_before

    def test_current_attempt_still_completes_after_stale_events(self):
        """Dropping stale events must not block the current attempt from finishing."""
        svc = _make_service()
        svc.app._svc_transcript = None
        old, new = _new_token(), _new_token()
        _svc_start(svc, "tid-c", old)
        _svc_start(svc, "tid-c", new)
        svc.app._active_streaming_blocks["tid-c"] = MagicMock()
        svc.app.query_one = MagicMock(return_value=MagicMock(_user_scrolled_up=False))
        view = svc.live_by_id("tid-c")
        with patch.object(svc, "_get_output_panel", return_value=None), \
             patch.object(svc, "mark_plan_done"):
            svc.complete_tool_call("tid-c", "web_search", {}, "r", is_error=False,
                                   summary=None, attempt=old)
            assert view.state != ToolCallState.DONE
            svc.complete_tool_call("tid-c", "web_search", {}, "r", is_error=False,
                                   summary=None, attempt=new)
        assert view.state == ToolCallState.DONE

    def test_missing_attempt_identity_never_mutates_a_reused_call(self):
        """A tokenless output/completion against a tokened view is dropped (legacy producers keep first-use only)."""
        svc = _make_service()
        svc.app._svc_transcript = None
        _svc_start(svc, "tid-m", _new_token())
        view = svc.live_by_id("tid-m")
        with patch.object(svc, "append_streaming_line") as app_line, \
             patch.object(svc, "mark_plan_done") as plan_done:
            svc.append_tool_output("tid-m", "x")
            svc.complete_tool_call("tid-m", "web_search", {}, "r", is_error=False, summary=None)
        app_line.assert_not_called()
        plan_done.assert_not_called()
        assert svc.live_by_id("tid-m") is view

    def test_first_use_id_accepts_missing_token(self):
        """Q3: producers outside the executor never send tokens; first use must still work."""
        svc = _make_service()
        svc.app._svc_transcript = None
        _svc_start(svc, "tid-f")
        view = svc.live_by_id("tid-f")
        assert view is not None and view.attempt is None
        with patch.object(svc, "mark_plan_done") as plan_done:
            svc.complete_tool_call("never-started", "web_search", {}, "r", is_error=False, summary=None)
        plan_done.assert_called_once()

    def test_service_drops_start_matching_live_or_history_token(self):
        """A replayed old start must not preempt the replacement (C6 late-duplicate rule)."""
        svc = _make_service()
        svc.app._svc_transcript = None
        old, new = _new_token(), _new_token()
        _svc_start(svc, "tid-d", old)
        _svc_start(svc, "tid-d", new)
        live = svc.live_by_id("tid-d")
        _svc_start(svc, "tid-d", old)   # old token sits in history
        assert svc.live_by_id("tid-d") is live
        _svc_start(svc, "tid-d", new)   # live token
        assert svc.live_by_id("tid-d") is live


def _cli_inst():
    import cli as _cli_mod
    inst = _cli_mod.HermesCLI.__new__(_cli_mod.HermesCLI)
    inst._pending_edit_snapshots = {}
    inst._stream_start_times = {}
    inst._active_stream_tool_ids = set()
    inst._pending_gen_index = {}
    inst._pending_gen_identity = {}
    inst._gen_state_lock = threading.Lock()
    inst._gen_response_id = None
    inst._last_closed_response_id = None
    inst.tool_progress_mode = "off"
    return inst


class TestAttemptIdentityCli:
    def _run(self, fn):
        import cli as _cli_mod
        fake_tui = MagicMock()
        fake_tui.call_from_thread = MagicMock()
        with patch.object(_cli_mod, "_hermes_app", fake_tui):
            fn()
        return fake_tui

    def test_stale_start_does_not_replace_cli_record(self):
        """A replayed old start must leave the replacement's record and closure alone."""
        inst = _cli_inst()
        old, new = _new_token(), _new_token()
        reg = {}
        with patch("tools.terminal_tool.register_streaming_callback", lambda t, f: reg.__setitem__(t, f)):
            self._run(lambda: inst._on_tool_start("t1", "terminal", {"command": "x"}, attempt=old))
            self._run(lambda: inst._on_tool_start("t1", "terminal", {"command": "x"}, attempt=new))
            rec = inst._tool_attempts["t1"]
            tui = self._run(lambda: inst._on_tool_start("t1", "terminal", {"command": "x"}, attempt=old))
        assert inst._tool_attempts["t1"] is rec
        assert rec[0] == new and rec[1] is reg["t1"]
        tui.call_from_thread.assert_not_called()

    def test_duplicate_completion_after_retire_is_dropped(self):
        """A second completion with a retired token must not render or reach the service."""
        inst = _cli_inst()
        tok = _new_token()
        with patch("tools.terminal_tool.register_streaming_callback", lambda t, f: None):
            self._run(lambda: inst._on_tool_start("t2", "terminal", {}, attempt=tok))
            self._run(lambda: inst._on_tool_complete("t2", "terminal", {}, "ok", attempt=tok))
            tui = self._run(lambda: inst._on_tool_complete("t2", "terminal", {}, "ok", attempt=tok))
        assert "t2" not in inst._tool_attempts
        assert tok in inst._retired_attempts
        tui.call_from_thread.assert_not_called()

    def test_progress_mode_off_completion_forwards_attempt(self):
        """The 'off' branch must pass the token, or the service drops the completion."""
        inst = _cli_inst()
        tok = _new_token()
        with patch("tools.terminal_tool.register_streaming_callback", lambda t, f: None):
            self._run(lambda: inst._on_tool_start("t3", "terminal", {}, attempt=tok))
            tui = self._run(lambda: inst._on_tool_complete("t3", "terminal", {}, "ok", attempt=tok))
        calls = [c for c in tui.call_from_thread.call_args_list if c.args and c.args[0] is tui.complete_tool_call]
        assert calls and calls[0].kwargs.get("attempt") == tok

    def test_cb_orphan_line_dropped_after_retire(self):
        """A late streamed line from a completed attempt must be dropped (C4 _cb rule)."""
        inst = _cli_inst()
        tok = _new_token()
        reg = {}
        with patch("tools.terminal_tool.register_streaming_callback", lambda t, f: reg.__setitem__(t, f)):
            self._run(lambda: inst._on_tool_start("t4", "terminal", {}, attempt=tok))
            cb = reg["t4"]
            self._run(lambda: inst._on_tool_complete("t4", "terminal", {}, "ok", attempt=tok))
            tui = self._run(lambda: cb("late"))
        tui.call_from_thread.assert_not_called()
        assert not inst._stream_lines_emitted.get("t4")

    def test_start_rewrite_is_compare_and_set(self):
        """A later start must keep its record when the earlier start's closure rewrite runs late."""
        inst = _cli_inst()
        old, new = _new_token(), _new_token()
        reg = {}
        unregistered = []

        fired = []

        def late_reg(tid, fn):
            reg[tid] = fn
            if not fired:
                fired.append(True)
                # Simulate the later start landing between register and rewrite.
                inst._on_tool_start("t5", "terminal", {}, attempt=new)

        with patch("tools.terminal_tool.register_streaming_callback", late_reg), \
             patch("tools.terminal_tool.unregister_streaming_callback",
                   lambda t, expected=None: unregistered.append(expected)):
            self._run(lambda: inst._on_tool_start("t5", "terminal", {}, attempt=old))
        assert inst._tool_attempts["t5"][0] == new
        assert unregistered, "earlier closure must be unregistered with expected="

    def test_retired_token_eviction_accepts_first_use(self):
        """Q4: CLI-level residual risk — a token evicted from the retired deque is accepted as first use."""
        from hermes_cli.tui.services.tools import _HISTORY_MAX_IDS
        inst = _cli_inst()
        first = _new_token()
        with patch("tools.terminal_tool.register_streaming_callback", lambda t, f: None):
            self._run(lambda: inst._on_tool_start("t6", "terminal", {}, attempt=first))
            self._run(lambda: inst._on_tool_complete("t6", "terminal", {}, "ok", attempt=first))
            for i in range(_HISTORY_MAX_IDS):
                inst._retired_attempts.append(_new_token())
            assert first not in inst._retired_attempts
            tui = self._run(lambda: inst._on_tool_start("t6", "terminal", {}, attempt=first))
        assert tui.call_from_thread.called


# ---------------------------------------------------------------------------
# L-R1: bind an error panel to its own view
# ---------------------------------------------------------------------------

def _bare_panel(cls=None):
    """A real ToolPanel/ChildPanel instance with Widget init skipped (isinstance-safe)."""
    from hermes_cli.tui.tool_panel import ToolPanel
    cls = cls or ToolPanel
    panel = cls.__new__(cls)
    panel._view_state = None
    panel._footer_pane = MagicMock()
    panel._pending_layout_decisions = []
    panel._axis_watcher_registered = False
    panel.set_tool_args = MagicMock()
    panel._attach_axis_watcher = MagicMock()
    return panel


def _lr1_view(tool_call_id="tc-1", block=None, state=ToolCallState.STARTED, args=None):
    view = _started_view(tool_call_id)
    view.block = block
    view.state = state
    view.args = args if args is not None else {"path": "a.txt"}
    return view


def _action_retry_panel(view, live_view):
    """Panel stub for action_retry: real mixin method, recording app services."""
    from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
    panel = MagicMock()
    panel._result_summary_v4 = MagicMock(is_error=True)
    panel._view_state = view
    panel.app._svc_tools.live_by_id.return_value = live_view
    panel._flash_header = MagicMock()
    return panel, lambda: _ToolPanelActionsMixin.action_retry(panel)


def test_error_retry_targets_its_tool_instead_of_the_turn():
    """r on a failed tool must retry that tool by call ID; a session-turn retry reruns unrelated work."""
    svc = _make_service()
    block = MagicMock(spec=[])
    panel = _bare_panel()
    block.parent = panel
    view = _lr1_view(block=block, state=ToolCallState.ERROR)
    svc._associate_tool_panel(view)
    assert panel._view_state is view and view.panel is panel

    ui, press = _action_retry_panel(view, live_view=view)
    press()
    # L-R2: the route now receives the bound view so it retries that attempt, not the newest.
    ui.app._svc_tools.retry_tool_call.assert_called_once_with("tc-1", view=view)
    ui.app._svc_commands.initiate_retry.assert_not_called()


def test_error_retry_routes_view_to_runtime_or_falls_back_to_turn_retry():
    """L-R2: r on an archived ERROR view must reach the route (which owns the flash); no-ID panels still fall back to the turn retry."""
    # case 1: archived view (no live view) with a call ID reaches the route with its view
    view = _lr1_view()
    ui, press = _action_retry_panel(view, live_view=None)
    press()
    ui.app._svc_tools.retry_tool_call.assert_called_once_with("tc-1", view=view)
    ui.app._svc_commands.initiate_retry.assert_not_called()

    # case 2: bound view without a call ID falls back to the turn retry
    ui, press = _action_retry_panel(_lr1_view(tool_call_id=None), live_view=None)
    press()
    ui.app._svc_commands.initiate_retry.assert_called_once_with()

    # case 3: panel with no view falls back to the turn retry
    ui, press = _action_retry_panel(None, live_view=None)
    press()
    ui.app._svc_commands.initiate_retry.assert_called_once_with()


def test_reused_id_keeps_prior_panel_bound_to_retained_evidence():
    """A reused call ID must not rebind the earlier panel, or its retained error evidence is lost."""
    svc = _make_service()
    b1, b2 = MagicMock(spec=[]), MagicMock(spec=[])
    p1, p2 = _bare_panel(), _bare_panel()
    b1.parent, b2.parent = p1, p2
    v1 = _lr1_view(block=b1, state=ToolCallState.ERROR)
    v2 = _lr1_view(block=b2)
    svc._associate_tool_panel(v1)
    svc._associate_tool_panel(v2)
    assert p1._view_state is v1 and p2._view_state is v2 and v1 is not v2
    # a stray association of the old panel with the new view is rejected
    svc._associate_tool_panel(v2, panel=p1)
    assert p1._view_state is v1 and v2.panel is p2


@pytest.mark.parametrize("panel_cls_name", ["ToolPanel", "ChildPanel"])
def test_generated_write_and_code_bind_their_own_mounted_panel(panel_cls_name):
    """Generated blocks sit inside BodyPane; the adopted view must still bind its panel or r retries the turn."""
    from hermes_cli.tui.tool_panel._child import ChildPanel
    from hermes_cli.tui.tool_panel import ToolPanel
    panel = _bare_panel({"ToolPanel": ToolPanel, "ChildPanel": ChildPanel}[panel_cls_name])
    panel._pending_layout_decisions = []
    panel._replay_pending_layout = MagicMock()
    body_pane = MagicMock(spec=[])
    body_pane.parent = panel
    block = MagicMock(spec=[])
    block.parent = body_pane
    svc = _make_service()
    view = _lr1_view(block=block, state=ToolCallState.STARTED, args={"path": "x"})
    svc._associate_tool_panel(view)
    svc._associate_tool_panel(view)  # idempotent
    assert panel._view_state is view and view.panel is panel
    panel.set_tool_args.assert_called_with({"path": "x"})
    assert panel._plan_tool_call_id == "tc-1"
    panel._replay_pending_layout.assert_called_with(view)
    assert panel._footer_pane._is_streaming is True


def test_adoption_before_mount_keeps_the_same_view_binding():
    """Association before mount must survive later mount and reused IDs, or the panel binds the wrong attempt."""
    svc = _make_service()
    block = MagicMock(spec=[])  # unmounted: no parent yet
    view = _lr1_view(block=block, state=ToolCallState.GENERATED)
    svc._bind_block_view(block, view)
    svc._associate_tool_panel(view)  # no panel yet: no-op
    assert view.panel is None
    # adoption moves to STARTED; a reused ID gets a different block/view
    view.state = ToolCallState.STARTED
    other = _lr1_view(block=MagicMock(spec=[]))
    svc._bind_block_view(block, other)  # rejected: block keeps its first view
    assert block._tool_call_view_state is view
    # mount: panel reads the block attribute and binds the original view
    panel = _bare_panel()
    block.parent = panel
    panel._replay_pending_layout = MagicMock()
    svc._associate_tool_panel(block._tool_call_view_state, panel=panel)
    assert panel._view_state is view
    assert panel._footer_pane._is_streaming is True
    # axis change routes through the single footer rule
    from hermes_cli.tui.tool_panel import ToolPanel
    with patch.object(ToolPanel, "_sync_footer_streaming") as sync:
        ToolPanel._on_view_axis_change(panel, view, "state", ToolCallState.STARTED, ToolCallState.STREAMING)
    sync.assert_called_once_with(view)


@pytest.mark.parametrize("path", ["direct", "adopted"])
def test_agent_panel_start_and_adoption_keep_their_existing_panel_api(path):
    """SubAgentPanel is not a ToolPanel; ToolPanel-only hooks on it would raise AttributeError mid-turn."""
    from hermes_cli.tui.sub_agent_panel import SubAgentPanel
    agent_panel = SubAgentPanel.__new__(SubAgentPanel)
    agent_panel.set_tool_args = MagicMock()
    for name in ("_attach_axis_watcher", "_replay_pending_layout", "_sync_footer_streaming"):
        setattr(agent_panel, name, MagicMock())
    block = MagicMock(spec=[])
    block.parent = agent_panel
    svc = _make_service()
    view = _lr1_view(block=block)
    if path == "adopted":
        view.state = ToolCallState.GENERATED
    svc._associate_tool_panel(view)
    svc._associate_tool_panel(view, panel=agent_panel)
    assert view.panel is None
    for name in ("set_tool_args", "_attach_axis_watcher", "_replay_pending_layout", "_sync_footer_streaming"):
        getattr(agent_panel, name).assert_not_called()
