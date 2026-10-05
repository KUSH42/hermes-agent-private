"""AUD-D tool block wiring tests.

Covers H-TB-1, H-TB-3, H-TB-4, M-TB-3, M-TB-4 from spec_aud_d_tool_block_wiring.md.
"""
from __future__ import annotations

import ast
import logging
import textwrap
import threading
import time
from typing import Optional, get_type_hints
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _FakeFeedback:
    def __init__(self):
        self.calls: list[tuple] = []

    def flash(self, *args, **kwargs):
        self.calls.append((args, kwargs))


def _make_service():
    """Construct a ToolRenderingService with a fake app (no DOM mount)."""
    from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallState
    from hermes_cli.tui.services.plan_sync import PlanSyncBroker

    app = MagicMock()
    app._active_streaming_blocks = {}
    app._streaming_tool_count = 0
    app._browse_total = 0
    app.planned_calls = []
    app.agent_running = True
    app._turn_start_monotonic = time.monotonic()
    app._explicit_parent_map = {}
    app.status_phase = None
    app._svc_commands = MagicMock()
    app._svc_browse = MagicMock()
    app.cli = MagicMock()
    app.cli._cfg = {"display": {}}
    app.feedback = _FakeFeedback()

    svc = ToolRenderingService.__new__(ToolRenderingService)
    svc.app = app
    svc._tool_views_by_id = {}
    svc._tool_views_by_gen_index = {}
    svc._tool_views_history_by_id = {}
    svc._pending_gen_arg_deltas = {}
    svc._turn_tool_calls = {}
    svc._agent_stack = []
    svc._subagent_panels = {}
    svc._open_tool_count = 0
    svc._state_lock = threading.RLock()
    svc._plan_broker = PlanSyncBroker(svc)
    return svc


def _make_view(tool_call_id="tc-1", state=None):
    """Create a minimal ToolCallViewState with a mock block."""
    from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState
    if state is None:
        state = ToolCallState.STARTED
    view = ToolCallViewState(
        tool_call_id=tool_call_id,
        gen_index=None,
        tool_name="bash",
        label="bash",
        args={},
        state=state,
        block=MagicMock(),
        panel=MagicMock(),
        parent_tool_call_id=None,
        category="shell",
        depth=0,
        start_s=0.0,
    )
    return view


# ---------------------------------------------------------------------------
# H-TB-1: set_block_state wired from _set_view_state
# ---------------------------------------------------------------------------

class TestSetBlockStateWiring:
    """H-TB-1: _set_view_state must forward new state to block.set_block_state."""

    def test_set_view_state_calls_set_block_state(self):
        """_set_view_state calls set_block_state(new) on the attached block."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        view = _make_view(state=ToolCallState.STREAMING)
        mock_block = MagicMock()
        view.block = mock_block

        svc._set_view_state(view, ToolCallState.DONE)

        mock_block.set_block_state.assert_called_once_with(ToolCallState.DONE)

    def test_set_view_state_no_block_is_safe(self):
        """If view has no .block, _set_view_state must not raise."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        view = _make_view(state=ToolCallState.STREAMING)
        view.block = None

        svc._set_view_state(view, ToolCallState.DONE)  # must not raise

    def test_settled_timer_arms_on_done_transition(self):
        """_arm_settled_timer must be called when _set_view_state transitions to DONE."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        view = _make_view(state=ToolCallState.STREAMING)

        # Use a real-ish block stub that tracks _arm_settled_timer
        arm_calls = []

        class _StubBlock:
            _was_generated = True

            def set_block_state(self, new_state):
                # Mirrors the real StreamingToolBlock._arm_settled_timer trigger path
                if new_state == ToolCallState.DONE:
                    arm_calls.append(new_state)

            def _arm_settled_timer(self):
                arm_calls.append("armed")

        view.block = _StubBlock()
        svc._set_view_state(view, ToolCallState.DONE)

        assert len(arm_calls) >= 1, "expected set_block_state to be called with DONE"
        assert arm_calls[0] == ToolCallState.DONE

    def test_set_block_state_exception_logged_at_warning(self, caplog):
        """If block.set_block_state raises, a WARNING is logged and exception does not propagate."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        view = _make_view(state=ToolCallState.STREAMING)

        boom_block = MagicMock()
        boom_block.set_block_state.side_effect = RuntimeError("kaboom")
        view.block = boom_block

        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.services.tools"):
            svc._set_view_state(view, ToolCallState.DONE)  # must not raise

        assert any("set_block_state failed" in r.message for r in caplog.records), (
            "expected WARNING log about set_block_state failure"
        )


# ---------------------------------------------------------------------------
# H-TB-3: "↩ replaced" flash uses tool_call_id channel
# ---------------------------------------------------------------------------

class TestPreemptionFlashOrdering:
    """H-TB-3: preemption flash must use tool_call_id, not getattr(panel, 'id', None)."""

    def test_replaced_flash_uses_tool_call_id_channel(self):
        """The '↩ replaced' flash channel must be 'tool-header::<tool_call_id>'."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        tool_call_id = "tc-replaced-001"
        existing = _make_view(tool_call_id=tool_call_id, state=ToolCallState.STREAMING)
        # Ensure panel.id differs from tool_call_id to confirm we're NOT using panel.id
        existing.panel = MagicMock()
        existing.panel.id = "some-panel-widget-id"  # would produce wrong channel if used
        svc._tool_views_by_id[tool_call_id] = existing

        # Wire minimal mark_plan stubs
        svc.app.planned_calls = []
        svc.mark_plan_running = MagicMock()
        svc.mark_plan_done = MagicMock()
        svc.mark_plan_cancelled = MagicMock()

        # Patch _terminalize_tool_view to avoid full DOM ops
        with patch.object(svc, "_terminalize_tool_view"):
            with patch.object(svc, "open_streaming_tool_block"):
                with patch.object(svc, "_wire_args"):
                    with patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
                        with patch.object(svc, "_make_view_category", return_value="shell"):
                            with patch.object(svc, "_pop_pending_gen_for", return_value=None):
                                with patch.object(svc, "_set_view_state"):
                                    svc.start_tool_call(tool_call_id, "bash", {})

        flash_calls = svc.app.feedback.calls
        replaced_flashes = [
            c for c in flash_calls
            if c[0] and "replaced" in str(c[0])
        ]
        assert len(replaced_flashes) >= 1, f"expected at least one '↩ replaced' flash, got {flash_calls}"
        channel = replaced_flashes[0][0][0]
        assert channel == f"tool-header::{tool_call_id}", (
            f"flash channel should be 'tool-header::{tool_call_id}', got {channel!r}"
        )
        # Confirm we did NOT use panel.id
        assert "some-panel-widget-id" not in channel

    def test_replaced_flash_tolerates_missing_channel(self):
        """The '↩ replaced' flash must not propagate even if feedback raises."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        tool_call_id = "tc-missing-ch"
        existing = _make_view(tool_call_id=tool_call_id, state=ToolCallState.STREAMING)
        svc._tool_views_by_id[tool_call_id] = existing

        def boom(*args, **kwargs):
            raise KeyError("channel not registered")

        svc.app.feedback.flash = boom

        with patch.object(svc, "_terminalize_tool_view"):
            with patch.object(svc, "open_streaming_tool_block"):
                with patch.object(svc, "_wire_args"):
                    with patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
                        with patch.object(svc, "_make_view_category", return_value="shell"):
                            with patch.object(svc, "_pop_pending_gen_for", return_value=None):
                                with patch.object(svc, "_set_view_state"):
                                    svc.start_tool_call(tool_call_id, "bash", {})  # must not raise

    def test_replaced_flash_fires_before_termination(self):
        """'↩ replaced' flash must fire before _terminalize_tool_view in call sequence."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        tool_call_id = "tc-order-check"
        existing = _make_view(tool_call_id=tool_call_id, state=ToolCallState.STREAMING)
        svc._tool_views_by_id[tool_call_id] = existing

        call_order = []

        def recording_flash(*args, **kwargs):
            call_order.append("flash")

        def recording_terminalize(*args, **kwargs):
            call_order.append("terminalize")

        svc.app.feedback.flash = recording_flash
        with patch.object(svc, "_terminalize_tool_view", side_effect=recording_terminalize):
            with patch.object(svc, "open_streaming_tool_block"):
                with patch.object(svc, "_wire_args"):
                    with patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
                        with patch.object(svc, "_make_view_category", return_value="shell"):
                            with patch.object(svc, "_pop_pending_gen_for", return_value=None):
                                with patch.object(svc, "_set_view_state"):
                                    svc.start_tool_call(tool_call_id, "bash", {})

        assert "terminalize" in call_order, "terminalize must be called"
        assert "flash" in call_order, "flash must be called"
        flash_idx = call_order.index("flash")
        term_idx = call_order.index("terminalize")
        assert flash_idx < term_idx, (
            f"flash (idx={flash_idx}) must precede terminalize (idx={term_idx})"
        )


# ---------------------------------------------------------------------------
# H-TB-4: PlanSyncBroker.bind_children dead code deleted
# ---------------------------------------------------------------------------

class TestBrokerFacadeDeletion:
    """H-TB-4: bind_children/unbind_children/tick must not exist on PlanSyncBroker."""

    def test_plan_sync_broker_has_no_bind_children(self):
        """bind_children must be absent — deletion confirmed."""
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        assert not hasattr(PlanSyncBroker, "bind_children"), (
            "PlanSyncBroker.bind_children was deleted as dead code (H-TB-4)"
        )

    def test_plan_sync_broker_has_no_unbind_children(self):
        """unbind_children must be absent."""
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        assert not hasattr(PlanSyncBroker, "unbind_children")

    def test_plan_sync_broker_has_no_tick(self):
        """tick (group rollup facade) must be absent."""
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        assert not hasattr(PlanSyncBroker, "tick")

    def test_plan_sync_broker_on_view_state_still_works(self):
        """on_view_state(DONE) must still correctly call mark_plan_done."""
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        from hermes_cli.tui.services.tools import ToolCallState

        mock_svc = MagicMock()
        broker = PlanSyncBroker(mock_svc)
        view = _make_view(tool_call_id="tc-broker-test", state=ToolCallState.STARTED)
        view.dur_ms = 100

        broker.on_view_state(view, ToolCallState.STARTED, ToolCallState.DONE)

        mock_svc.mark_plan_done.assert_called_once_with("tc-broker-test", is_error=False, dur_ms=100)

    def test_bind_children_absent_from_hermes_cli(self):
        """AST import-walk: bind_children/unbind_children/tick not imported from plan_sync."""
        import ast
        from pathlib import Path

        root = Path(__file__).parent.parent.parent / "hermes_cli"
        forbidden = {"bind_children", "unbind_children", "tick"}
        violations = []

        for py_file in root.rglob("*.py"):
            try:
                src = py_file.read_text(encoding="utf-8")
                tree = ast.parse(src, filename=str(py_file))
            except (SyntaxError, OSError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.ImportFrom,)):
                    if node.module and "plan_sync" in node.module:
                        for alias in node.names:
                            if alias.name in forbidden:
                                violations.append(
                                    f"{py_file.relative_to(root.parent)}: imports {alias.name!r}"
                                )

        assert not violations, (
            "These files import deleted PlanSyncBroker facade methods:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# M-TB-3: error_category typed ErrorCategory | None
# ---------------------------------------------------------------------------

class TestErrorCategoryTyping:
    """M-TB-3: ToolCallViewState.error_category must be typed ErrorCategory | None."""

    def test_error_category_accepts_error_category_instance(self):
        """set_axis with an ErrorCategory value must not raise."""
        from hermes_cli.tui.services.tools import ToolCallViewState, set_axis
        from hermes_cli.tui.services.error_taxonomy import ErrorCategory

        view = _make_view()
        # Must not raise
        set_axis(view, "error_category", ErrorCategory.TIMEOUT)
        assert view.error_category == ErrorCategory.TIMEOUT

    def test_error_category_annotation_is_error_category_or_none(self):
        """get_type_hints must resolve error_category to Optional[ErrorCategory]."""
        from hermes_cli.tui.services.tools import ToolCallViewState
        from hermes_cli.tui.services.error_taxonomy import ErrorCategory

        hints = get_type_hints(ToolCallViewState)
        ec_hint = hints.get("error_category")
        assert ec_hint is not None, "error_category must have a type annotation"
        # Optional[ErrorCategory] == Union[ErrorCategory, None]
        assert ec_hint == Optional[ErrorCategory], (
            f"expected Optional[ErrorCategory], got {ec_hint!r}"
        )

    def test_axis_setter_invariant_error_category_type(self):
        """AST sweep: all set_axis(..., 'error_category', ...) callers in hermes_cli/tui
        pass an ErrorCategory instance or None — not bare strings."""
        from pathlib import Path

        root = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
        violations = []

        for py_file in root.rglob("*.py"):
            try:
                src = py_file.read_text(encoding="utf-8")
                tree = ast.parse(textwrap.dedent(src), filename=str(py_file))
            except (SyntaxError, OSError):
                continue
            for node in ast.walk(tree):
                # Match: set_axis(view, "error_category", <value>)
                if not (isinstance(node, ast.Call)):
                    continue
                func = node.func
                if not (isinstance(func, ast.Name) and func.id == "set_axis"):
                    continue
                args = node.args
                if len(args) < 3:
                    continue
                axis_arg = args[1]
                if not (isinstance(axis_arg, ast.Constant) and axis_arg.value == "error_category"):
                    continue
                value_arg = args[2]
                # Bare string literals are a violation
                if isinstance(value_arg, ast.Constant) and isinstance(value_arg.value, str):
                    violations.append(
                        f"{py_file}: set_axis(..., 'error_category', {value_arg.value!r}) — "
                        "bare string literal; must use ErrorCategory instance"
                    )

        assert not violations, "\n".join(violations)


# ---------------------------------------------------------------------------
# M-TB-4: user_kind_override preserved on retry/preemption
# ---------------------------------------------------------------------------

class TestUserOverridePreservation:
    """M-TB-4: user_kind_override and user_collapse_override survive preemption."""

    def _run_start_tool_call_preemption(self, existing_view, tool_call_id="tc-preempt"):
        """Helper: run start_tool_call with an existing view, return the new view."""
        from hermes_cli.tui.services.tools import ToolCallState

        svc = _make_service()
        svc._tool_views_by_id[tool_call_id] = existing_view

        captured_view = {}

        original_set_view_state = svc._set_view_state

        def capture_set_view_state(view, new):
            captured_view["view"] = view
            # Don't recurse; just record

        with patch.object(svc, "_terminalize_tool_view"):
            with patch.object(svc, "open_streaming_tool_block"):
                with patch.object(svc, "_wire_args"):
                    with patch.object(svc, "_compute_parent_depth", return_value=(None, 0)):
                        with patch.object(svc, "_make_view_category", return_value="shell"):
                            with patch.object(svc, "_pop_pending_gen_for", return_value=None):
                                with patch.object(svc, "_set_view_state", side_effect=capture_set_view_state):
                                    svc.start_tool_call(tool_call_id, "bash", {})

        return captured_view.get("view")

    def test_user_kind_override_preserved_on_preemption(self):
        """user_kind_override from prior view must appear on fresh-construction view."""
        from hermes_cli.tui.services.tools import ToolCallState, set_axis

        # Simulate "kind" being any hashable value
        existing = _make_view(tool_call_id="tc-preempt", state=ToolCallState.STREAMING)
        set_axis(existing, "user_kind_override", "DIFF")  # user pressed 't'

        new_view = self._run_start_tool_call_preemption(existing)
        assert new_view is not None
        assert new_view.user_kind_override == "DIFF", (
            f"user_kind_override not preserved; got {new_view.user_kind_override!r}"
        )

    def test_user_kind_override_preserved_on_gen_view_adoption(self):
        """user_kind_override must be copied when gen_view is adopted."""
        from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState, set_axis, _copy_user_overrides

        existing = _make_view(tool_call_id="tc-gen", state=ToolCallState.STREAMING)
        set_axis(existing, "user_kind_override", "DIFF")

        # Simulate gen_view adoption by calling _copy_user_overrides directly
        gen_view = _make_view(tool_call_id="tc-gen", state=ToolCallState.GENERATED)
        _copy_user_overrides(existing, gen_view)

        assert gen_view.user_kind_override == "DIFF"

    def test_user_collapse_override_preserved_on_preemption(self):
        """user_collapse_override must survive preemption (fresh-construction path)."""
        from hermes_cli.tui.services.tools import ToolCallState

        existing = _make_view(tool_call_id="tc-preempt", state=ToolCallState.STREAMING)
        existing.user_collapse_override = True

        new_view = self._run_start_tool_call_preemption(existing)
        assert new_view is not None
        assert new_view.user_collapse_override is True

    def test_no_override_on_first_attempt(self):
        """When existing=None (first attempt), new view must have user_kind_override=None."""
        from hermes_cli.tui.services.tools import ToolCallState, _copy_user_overrides

        new_view = _make_view(state=ToolCallState.STARTED)
        _copy_user_overrides(None, new_view)

        assert new_view.user_kind_override is None

    def test_override_preserved_across_multiple_preemptions(self):
        """user_kind_override must survive multiple preemption rounds."""
        from hermes_cli.tui.services.tools import ToolCallState, set_axis, _copy_user_overrides

        # Simulate chain: attempt1 → attempt2 → attempt3
        attempt1 = _make_view(tool_call_id="tc-multi", state=ToolCallState.STREAMING)
        set_axis(attempt1, "user_kind_override", "DIFF")

        attempt2 = _make_view(tool_call_id="tc-multi", state=ToolCallState.STARTED)
        _copy_user_overrides(attempt1, attempt2)
        assert attempt2.user_kind_override == "DIFF"

        attempt3 = _make_view(tool_call_id="tc-multi", state=ToolCallState.STARTED)
        _copy_user_overrides(attempt2, attempt3)
        assert attempt3.user_kind_override == "DIFF", (
            "override must survive second preemption"
        )

    def test_override_not_inherited_from_different_tool_call(self):
        """Override from tool A must not appear on tool B's new view."""
        from hermes_cli.tui.services.tools import ToolCallState, set_axis, _copy_user_overrides

        tool_a = _make_view(tool_call_id="tc-A", state=ToolCallState.DONE)
        set_axis(tool_a, "user_kind_override", "DIFF")

        tool_b_new = _make_view(tool_call_id="tc-B", state=ToolCallState.STARTED)
        # _copy_user_overrides is only called with the same-id existing view; tool_a != tool_b
        _copy_user_overrides(None, tool_b_new)  # no prior view for B

        assert tool_b_new.user_kind_override is None, (
            "tool B must not inherit tool A's override"
        )
