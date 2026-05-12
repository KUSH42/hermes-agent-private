"""KO-1..KO-4: User KIND override on tool blocks.

17 tests across:
- TestViewStateField (KO-1, 1 test)
- TestPickRendererOverride (KO-2, 4 tests)
- TestSwapRendererOverride (KO-3, 5 tests)
- TestActionCycleKind (KO-4, 7 tests)
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.tool_payload import (
    ClassificationResult,
    ResultKind,
    ToolPayload,
)
from hermes_cli.tui.tool_category import ToolCategory
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _payload(category: object = None, output_raw: str = "out") -> ToolPayload:
    if category is None:
        category = ToolCategory.FILE
    return ToolPayload(
        tool_name="bash",
        category=category,
        args={},
        input_display=None,
        output_raw=output_raw,
        line_count=1,
    )


def _cls(kind: ResultKind, confidence: float = 0.9) -> ClassificationResult:
    return ClassificationResult(kind, confidence)


def _attach_view_stub(panel, *, state: ToolCallState = ToolCallState.DONE,
                      override: "ResultKind | None" = None,
                      stamped_kind: "ClassificationResult | None" = None) -> None:
    panel._view_state = SimpleNamespace(
        state=state,
        kind=stamped_kind,
        density=DensityTier.DEFAULT,
        user_kind_override=override,
    )


def _make_panel(tool_name: str = "bash"):
    from hermes_cli.tui.tool_panel import ToolPanel
    block_mock = MagicMock()
    block_mock._total_received = 0
    block_mock._all_plain = ["line"]
    panel = ToolPanel(block=block_mock, tool_name=tool_name)
    panel._header_bar = None
    panel._body_pane = None
    panel._tool_args = {}
    return panel


# ---------------------------------------------------------------------------
# KO-1: TestViewStateField
# ---------------------------------------------------------------------------

class TestViewStateField:

    def test_view_state_user_kind_override_defaults_none(self):
        view = ToolCallViewState(
            tool_call_id="tc1",
            gen_index=0,
            tool_name="bash",
            label="bash",
            args={},
            state=ToolCallState.GENERATED,
            block=None,
            panel=None,
            parent_tool_call_id=None,
            category="shell",
            depth=0,
            start_s=0.0,
        )
        assert view.user_kind_override is None


# ---------------------------------------------------------------------------
# KO-2: TestPickRendererOverride
# ---------------------------------------------------------------------------

class TestPickRendererOverride:

    def test_pick_renderer_override_replaces_kind(self):
        from hermes_cli.tui.body_renderers import pick_renderer, CodeRenderer

        result = pick_renderer(
            _cls(ResultKind.TEXT, 1.0), _payload(),
            phase=ToolCallState.DONE, density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.CODE,
        )
        assert result is CodeRenderer

    def test_pick_renderer_override_text_returns_fallback(self):
        from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer

        result = pick_renderer(
            _cls(ResultKind.JSON, 0.9), _payload(),
            phase=ToolCallState.DONE, density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.TEXT,
        )
        assert result is FallbackRenderer

    def test_pick_renderer_override_beats_shell_rule(self):
        from hermes_cli.tui.body_renderers import pick_renderer, CodeRenderer

        result = pick_renderer(
            _cls(ResultKind.TEXT, 1.0),
            _payload(category=ToolCategory.SHELL, output_raw="echo hi"),
            phase=ToolCallState.DONE, density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.CODE,
        )
        assert result is CodeRenderer

    def test_pick_renderer_override_ignored_in_streaming(self):
        from hermes_cli.tui.body_renderers import pick_renderer, CodeRenderer

        result = pick_renderer(
            _cls(ResultKind.TEXT, 0.0), _payload(),
            phase=ToolCallState.STREAMING, density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.CODE,
        )
        assert result is not CodeRenderer


# ---------------------------------------------------------------------------
# KO-3: TestSwapRendererOverride
# ---------------------------------------------------------------------------

def _make_completion_stub(*, view_state=None, category=ToolCategory.FILE):
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

    class _Stub(_ToolPanelCompletionMixin):
        _block = None
        _body_pane = None
        _tool_name = "test_tool"
        _tool_args = {}
        _view_state = None

        def __init__(self):
            self._view_state = view_state
            self._category = category
            self._swapped: list = []

        def _lookup_view_state(self):
            return None

        def remove_class(self, _cls_name):
            pass

        def _swap_renderer(self, renderer_cls, payload, cls_result):
            self._swapped.append(renderer_cls)

    return _Stub()


class TestSwapRendererOverride:

    def test_maybe_swap_renderer_threads_override(self):
        from hermes_cli.tui.body_renderers import CodeRenderer

        view = SimpleNamespace(
            state=ToolCallState.DONE,
            kind=None,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.CODE,
        )
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT, 1.0), _payload())
        assert stub._swapped == [CodeRenderer]

    def test_maybe_swap_renderer_override_on_shell_swaps(self):
        from hermes_cli.tui.body_renderers import CodeRenderer

        view = SimpleNamespace(
            state=ToolCallState.DONE,
            kind=None,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.CODE,
        )
        stub = _make_completion_stub(view_state=view, category=ToolCategory.SHELL)
        stub._maybe_swap_renderer(
            _cls(ResultKind.TEXT, 1.0),
            _payload(category=ToolCategory.SHELL),
        )
        assert stub._swapped == [CodeRenderer]

    def test_maybe_swap_renderer_override_text_swaps_to_fallback(self):
        from hermes_cli.tui.body_renderers import FallbackRenderer

        view = SimpleNamespace(
            state=ToolCallState.DONE,
            kind=None,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.TEXT,
        )
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(_cls(ResultKind.JSON, 0.9), _payload())
        assert stub._swapped == [FallbackRenderer]

    def test_maybe_swap_renderer_view_none_falls_through(self):
        # No view_state, no override → existing TEXT/EMPTY/SHELL early-returns fire.
        stub = _make_completion_stub(view_state=None)
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT, 1.0), _payload())
        assert stub._swapped == []  # early-returned on TEXT, no swap

    def test_maybe_swap_renderer_override_persists_across_reswaps(self):
        from hermes_cli.tui.body_renderers import CodeRenderer

        view = SimpleNamespace(
            state=ToolCallState.DONE,
            kind=None,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.CODE,
        )
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT, 1.0), _payload())
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT, 1.0), _payload())
        assert stub._swapped == [CodeRenderer, CodeRenderer]


# ---------------------------------------------------------------------------
# KO-4: TestActionCycleKind
# ---------------------------------------------------------------------------

class TestActionCycleKind:

    def test_action_cycle_kind_advances_override(self):
        panel = _make_panel()
        _attach_view_stub(panel)

        with patch.object(panel, "_swap_renderer"):
            panel.action_cycle_kind()
        assert panel._view_state.user_kind_override == ResultKind.CODE

        # Cycle 6 more times to wrap to None (7-stop cycle: None+6 kinds).
        # Reset debounce timestamp before each call to bypass 150ms window.
        with patch.object(panel, "_swap_renderer"):
            for _ in range(6):
                panel._cycle_kind_last_fired = 0.0
                panel.action_cycle_kind()
        assert panel._view_state.user_kind_override is None

    @pytest.mark.parametrize("state", [
        ToolCallState.GENERATED,
        ToolCallState.STARTED,
        ToolCallState.STREAMING,
        ToolCallState.REMOVED,
    ])
    def test_action_cycle_kind_streaming_noop(self, state):
        panel = _make_panel()
        _attach_view_stub(panel, state=state)

        with patch.object(panel, "_swap_renderer") as swap:
            panel.action_cycle_kind()
        assert panel._view_state.user_kind_override is None
        swap.assert_not_called()

    def test_action_cycle_kind_generated_noop(self):
        panel = _make_panel()
        _attach_view_stub(panel, state=ToolCallState.GENERATED)
        with patch.object(panel, "_swap_renderer") as swap:
            panel.action_cycle_kind()
        swap.assert_not_called()
        assert panel._view_state.user_kind_override is None

    def test_action_cycle_kind_triggers_swap(self):
        from hermes_cli.tui.body_renderers import CodeRenderer

        panel = _make_panel()
        _attach_view_stub(panel)
        with patch.object(panel, "_swap_renderer") as swap:
            panel.action_cycle_kind()
        assert swap.called
        # First positional arg = renderer class.
        renderer_cls = swap.call_args[0][0]
        assert renderer_cls is CodeRenderer

    def test_force_renderer_writes_view_state(self):
        from hermes_cli.tui.body_renderers import JsonRenderer

        panel = _make_panel()
        _attach_view_stub(panel)
        with patch.object(panel, "_swap_renderer") as swap:
            panel.force_renderer(ResultKind.JSON)
        assert panel._view_state.user_kind_override == ResultKind.JSON
        renderer_cls = swap.call_args[0][0]
        assert renderer_cls is JsonRenderer

    def test_force_renderer_none_clears_override(self):
        panel = _make_panel()
        _attach_view_stub(panel, override=ResultKind.CODE)
        with patch.object(panel, "_swap_renderer") as swap:
            panel.force_renderer(None)
        assert panel._view_state.user_kind_override is None
        assert swap.called  # active entry-point: replays swap unconditionally

    def test_action_cycle_kind_snaps_to_none_for_off_cycle_value(self):
        panel = _make_panel()
        _attach_view_stub(panel, override=ResultKind.EMPTY)
        with patch.object(panel, "_swap_renderer"):
            panel.action_cycle_kind()
        # idx=-1 + 1 → 0 → cycle[0] is None
        assert panel._view_state.user_kind_override is None


# ---------------------------------------------------------------------------
# TB-M3 — KO-2 skip-list correctness
# ---------------------------------------------------------------------------

class TestKO2SkipList:
    """pick_renderer skip-list (FallbackRenderer + ShellOutputRenderer) does not
    intercept kind overrides that have a dedicated specialized renderer.
    """

    def test_empty_override_short_circuits_to_fallback(self):
        """EMPTY kind short-circuits to FallbackRenderer without entering REGISTRY walk."""
        from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer

        result = pick_renderer(
            _cls(ResultKind.TEXT),
            _payload(category=ToolCategory.FILE, output_raw=""),
            phase=ToolCallState.DONE,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.EMPTY,
        )
        assert result is FallbackRenderer

    def test_skip_list_does_not_intercept_log_override(self):
        """LOG override reaches LogRenderer, not FallbackRenderer or ShellOutputRenderer."""
        from hermes_cli.tui.body_renderers import pick_renderer, LogRenderer

        result = pick_renderer(
            _cls(ResultKind.TEXT),
            _payload(category=ToolCategory.FILE, output_raw=""),
            phase=ToolCallState.DONE,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.LOG,
        )
        assert result is LogRenderer


# ---------------------------------------------------------------------------
# Helpers for new spec tests
# ---------------------------------------------------------------------------

def _make_view_state(
    *,
    state: ToolCallState = ToolCallState.DONE,
    user_kind_override: "ResultKind | None" = None,
    kind: "ClassificationResult | None" = None,
) -> ToolCallViewState:
    return ToolCallViewState(
        tool_call_id="tc-test",
        gen_index=None,
        tool_name="bash",
        label="bash",
        args={},
        state=state,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="shell",
        depth=0,
        start_s=0.0,
        user_kind_override=user_kind_override,
        kind=kind,
    )


# ---------------------------------------------------------------------------
# TestViewKindAssignment — TB-M1 (4 tests)
# ---------------------------------------------------------------------------

class TestViewKindAssignment:

    def test_view_kind_assigned_after_classification(self):
        """view.kind is set after first _maybe_swap_renderer call."""
        cls_result = _cls(ResultKind.CODE, 0.9)
        view = _make_view_state()
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(cls_result, _payload())
        assert view.kind is cls_result

    def test_density_re_dispatch_reads_view_kind(self):
        """After swap, view.kind holds the ClassificationResult for re-dispatch."""
        from hermes_cli.tui.body_renderers import pick_renderer, CodeRenderer

        cls_result = _cls(ResultKind.CODE, 0.9)
        view = _make_view_state()
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(cls_result, _payload())

        # Simulate re-dispatch: pick_renderer with the stored view.kind
        renderer = pick_renderer(
            view.kind, _payload(),
            phase=ToolCallState.DONE, density=DensityTier.DEFAULT,
            user_kind_override=None,
        )
        assert renderer is CodeRenderer

    def test_header_caption_reads_view_kind(self):
        """view.kind is populated and not None after classification."""
        cls_result = _cls(ResultKind.JSON, 0.95)
        view = _make_view_state()
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(cls_result, _payload())
        assert view.kind is not None
        assert view.kind.kind == ResultKind.JSON

    def test_set_axis_kind_updates_watchers(self):
        """set_axis('kind', ...) fires any registered watcher once."""
        from hermes_cli.tui.services.tools import set_axis, add_axis_watcher

        calls: list = []
        view = _make_view_state()
        add_axis_watcher(view, lambda v, axis, old, new: calls.append((axis, new)))

        cls_result = _cls(ResultKind.DIFF, 0.8)
        set_axis(view, "kind", cls_result)

        assert len(calls) == 1
        assert calls[0] == ("kind", cls_result)


# ---------------------------------------------------------------------------
# TestCycleKindWritesViewState — TB-H1 (6 tests)
# ---------------------------------------------------------------------------

def _make_streaming_block_stub(view_state=None, panel=None):
    """Minimal StreamingToolBlock-like stub with parent-walk returning panel."""
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

    class _FakeBodyPane:
        parent = panel

    class _Stub:
        _kind_override = None
        _tool_name = "bash"
        _category = ToolCategory.SHELL
        _tool_input = {}
        _all_plain = ["line"]
        _is_unmounted = False

        def __init__(self):
            # Compose a fake DOM parent walk: self.parent → body_pane → panel
            self.parent = _FakeBodyPane()

        def copy_content(self):
            return "line"

        def is_attached(self):
            return False

        def post_message(self, _msg):
            pass

    stub = _Stub()
    stub.parent = _FakeBodyPane()
    # Bind _do_cycle_kind from StreamingToolBlock
    stub._do_cycle_kind = StreamingToolBlock._do_cycle_kind.__get__(stub, type(stub))
    stub._get_renderer_kind_map = StreamingToolBlock._get_renderer_kind_map.__func__.__get__(
        stub, type(stub)
    )
    return stub


class _MinimalPanel:
    """Minimal ToolPanel-like stub for TB-H1 tests."""

    def __init__(self, view_state):
        self._view_state = view_state
        self._swapped: list = []
        self._maybe_calls: list = []

    def _maybe_swap_renderer(self, cls_result, payload):
        self._maybe_calls.append((cls_result, payload))


class TestCycleKindWritesViewState:

    def test_t_press_calls_set_user_kind_override(self):
        """_do_cycle_kind calls set_user_kind_override with a ResultKind."""
        from hermes_cli.tui.services.tools import set_user_kind_override

        view = _make_view_state()
        panel = _MinimalPanel(view)

        class _FakeBodyPane:
            parent = panel

        class _FakeBlock:
            _kind_override = None
            _tool_name = "bash"
            _category = ToolCategory.SHELL
            _tool_input = {}
            _all_plain = ["line"]
            is_attached = False

            def copy_content(self):
                return "line"

            def post_message(self, _m):
                pass

        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block = _FakeBlock()
        block.parent = _FakeBodyPane()

        with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_suo:
            mock_suo.side_effect = set_user_kind_override  # real impl
            StreamingToolBlock._do_cycle_kind(block)

        assert view.user_kind_override is not None

    def test_t_press_updates_view_user_kind_override(self):
        """After _do_cycle_kind, view.user_kind_override holds the cycled ResultKind."""
        view = _make_view_state()
        panel = _MinimalPanel(view)

        class _FakeBodyPane:
            parent = panel

        class _FakeBlock:
            _kind_override = None
            _tool_name = "bash"
            _category = ToolCategory.SHELL
            _tool_input = {}
            _all_plain = []
            is_attached = False

            def copy_content(self):
                return ""

            def post_message(self, _m):
                pass

        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block = _FakeBlock()
        block.parent = _FakeBodyPane()
        StreamingToolBlock._do_cycle_kind(block)

        # First cycle from None → DIFF (first RendererKind) → mapped to ResultKind.DIFF
        assert view.user_kind_override is not None

    def test_t_press_triggers_swap_renderer(self):
        """_do_cycle_kind calls panel._maybe_swap_renderer."""
        view = _make_view_state(kind=_cls(ResultKind.CODE, 0.9))
        panel = _MinimalPanel(view)

        class _FakeBodyPane:
            parent = panel

        class _FakeBlock:
            _kind_override = None
            _tool_name = "bash"
            _category = ToolCategory.SHELL
            _tool_input = {}
            _all_plain = ["line"]
            is_attached = False

            def copy_content(self):
                return "line"

            def post_message(self, _m):
                pass

        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block = _FakeBlock()
        block.parent = _FakeBodyPane()
        StreamingToolBlock._do_cycle_kind(block)

        assert len(panel._maybe_calls) == 1

    def test_T_revert_clears_view_override(self):
        """After _do_cycle_kind twice, reverting via set_user_kind_override(None) clears view."""
        view = _make_view_state(user_kind_override=ResultKind.CODE)
        from hermes_cli.tui.services.tools import set_user_kind_override
        set_user_kind_override(view, None)
        assert view.user_kind_override is None

    def test_kind_override_persists_across_density_change(self):
        """Override survives a density re-dispatch."""
        from hermes_cli.tui.body_renderers import pick_renderer, CodeRenderer

        view = _make_view_state(
            user_kind_override=ResultKind.CODE,
            kind=_cls(ResultKind.TEXT, 1.0),
        )
        # Simulate density change: _maybe_swap_renderer re-invoked.
        stub = _make_completion_stub(view_state=view)
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT, 1.0), _payload())
        # Override must still be CODE after the re-dispatch.
        assert view.user_kind_override == ResultKind.CODE
        # And renderer selected must be CodeRenderer.
        assert stub._swapped == [CodeRenderer]

    def test_t_press_no_panel_returns_early(self):
        """_do_cycle_kind with no panel (parent=None) raises no exception."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        class _IsolatedBlock:
            _kind_override = None
            _tool_name = "bash"
            _category = ToolCategory.SHELL
            _tool_input = {}
            _all_plain = []
            parent = None  # No panel
            is_attached = False

            def copy_content(self):
                return ""

            def post_message(self, _m):
                pass

        block = _IsolatedBlock()
        with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_suo:
            StreamingToolBlock._do_cycle_kind(block)
        # set_user_kind_override must NOT be called when no view is available.
        mock_suo.assert_not_called()


# ---------------------------------------------------------------------------
# TestToolPanelActions — TB-H2 (4 tests)
# ---------------------------------------------------------------------------

class TestToolPanelActions:

    def test_action_cycle_kind_exists_on_tool_panel(self):
        from hermes_cli.tui.tool_panel import ToolPanel
        assert hasattr(ToolPanel, "action_cycle_kind")

    def test_action_kind_revert_exists_on_tool_panel(self):
        from hermes_cli.tui.tool_panel import ToolPanel
        assert hasattr(ToolPanel, "action_kind_revert")

    def test_action_kind_revert_calls_helper_with_none(self):
        """action_kind_revert sets view.user_kind_override=None."""
        panel = _make_panel()
        _attach_view_stub(panel, override=ResultKind.CODE)
        with patch.object(panel, "_swap_renderer"):
            with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_suo:
                panel.action_kind_revert()
        mock_suo.assert_called_once()
        _, kwargs = mock_suo.call_args
        call_args = mock_suo.call_args
        # set_user_kind_override(view, None, source_widget=panel)
        assert call_args.args[1] is None

    def test_user_kind_override_helper_is_called(self):
        """set_user_kind_override reachable and mutates view.user_kind_override."""
        from hermes_cli.tui.services.tools import (
            ToolCallViewState, set_user_kind_override, ToolCallState
        )
        view = _make_view_state()
        set_user_kind_override(view, ResultKind.JSON)
        assert view.user_kind_override == ResultKind.JSON
        set_user_kind_override(view, None)
        assert view.user_kind_override is None


# ---------------------------------------------------------------------------
# TestPopPendingGenFifoFallback — TB-M2 (3 tests)
# ---------------------------------------------------------------------------

class TestPopPendingGenFifoFallback:

    def _make_service(self):
        """Minimal ToolRenderingService with two GENERATED entries."""
        from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallState

        class _MockApp:
            _turn_start_monotonic = None
            _browse_total = 0
            _active_streaming_blocks = {}
            _streaming_tool_count = 0
            _active_tool_name = ""
            _current_turn_tool_count = 0
            _explicit_parent_map = {}
            agent_running = False

        svc = ToolRenderingService.__new__(ToolRenderingService)
        svc._tool_views_by_gen_index = {}
        svc._tool_views_by_id = {}
        svc._tool_views_history_by_id = {}
        svc._pending_gen_arg_deltas = {}
        svc._streaming_map = {}
        svc._turn_tool_calls = {}
        svc._agent_stack = []
        svc._subagent_panels = {}
        svc._open_tool_count = 0
        svc._plan_broker = None
        import threading
        svc._state_lock = threading.RLock()
        return svc

    def _add_generated_view(self, svc, gen_index: int, tool_name: str):
        from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState
        view = ToolCallViewState(
            tool_call_id=None,
            gen_index=gen_index,
            tool_name=tool_name,
            label=tool_name,
            args={},
            state=ToolCallState.GENERATED,
            block=None,
            panel=None,
            parent_tool_call_id=None,
            category="file",
            depth=0,
            start_s=0.0,
        )
        svc._tool_views_by_gen_index[gen_index] = view
        return view

    def test_pop_pending_gen_exact_match_wins(self):
        """Exact gen_index match returns the correct entry."""
        svc = self._make_service()
        v1 = self._add_generated_view(svc, gen_index=10, tool_name="bash")
        v2 = self._add_generated_view(svc, gen_index=11, tool_name="bash")

        result = svc._pop_pending_gen_for("bash", gen_index=10)
        assert result is v1
        assert 10 not in svc._tool_views_by_gen_index
        assert 11 in svc._tool_views_by_gen_index

    def test_pop_pending_gen_mismatch_falls_back_fifo(self):
        """Non-matching gen_index falls back to oldest GENERATED entry."""
        svc = self._make_service()
        v_old = self._add_generated_view(svc, gen_index=5, tool_name="bash")
        v_new = self._add_generated_view(svc, gen_index=6, tool_name="bash")

        # gen_index=99 doesn't exist → FIFO fallback returns oldest (gen_index=5)
        result = svc._pop_pending_gen_for("bash", gen_index=99)
        assert result is v_old
        assert 5 not in svc._tool_views_by_gen_index
        assert 6 in svc._tool_views_by_gen_index

    def test_pop_pending_gen_none_uses_fifo(self):
        """gen_index=None uses FIFO walk (current behaviour)."""
        svc = self._make_service()
        v_old = self._add_generated_view(svc, gen_index=1, tool_name="bash")
        v_new = self._add_generated_view(svc, gen_index=2, tool_name="bash")

        result = svc._pop_pending_gen_for("bash", gen_index=None)
        assert result is v_old
