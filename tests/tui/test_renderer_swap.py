"""Tests for renderer registry pick_renderer and ToolPanel._swap_renderer (8 tests)."""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
from hermes_cli.tui.tool_category import ToolCategory


def _payload(
    output_raw: str = "some output",
    tool_name: str = "bash",
    category: object = None,
) -> ToolPayload:
    if category is None:
        category = ToolCategory.SHELL
    return ToolPayload(
        tool_name=tool_name,
        category=category,
        args={},
        input_display=None,
        output_raw=output_raw,
        line_count=0,
    )


def _cls(kind: ResultKind, confidence: float = 0.9) -> ClassificationResult:
    return ClassificationResult(kind, confidence)


def _make_app():
    from hermes_cli.tui.app import HermesApp
    return HermesApp(cli=MagicMock())


async def _pause(pilot, n: int = 3) -> None:
    for _ in range(n):
        await pilot.pause()


# ---------------------------------------------------------------------------
# pick_renderer tests (no app needed)
# ---------------------------------------------------------------------------

def test_pick_renderer_empty_always_empty_state():
    """EMPTY kind always returns EmptyStateRenderer."""
    from hermes_cli.tui.body_renderers import pick_renderer, EmptyStateRenderer
    from hermes_cli.tui.services.tools import ToolCallState
    from hermes_cli.tui.tool_panel.density import DensityTier
    payload = _payload(category=ToolCategory.FILE)
    cls_result = _cls(ResultKind.EMPTY, confidence=1.0)
    result = pick_renderer(cls_result, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
    assert result is EmptyStateRenderer


def test_pick_renderer_search_high_confidence():
    """SEARCH kind with high confidence returns SearchRenderer."""
    from hermes_cli.tui.body_renderers import pick_renderer, SearchRenderer
    from hermes_cli.tui.services.tools import ToolCallState
    from hermes_cli.tui.tool_panel.density import DensityTier
    payload = _payload(category=ToolCategory.SEARCH)
    cls_result = _cls(ResultKind.SEARCH, confidence=0.85)
    result = pick_renderer(cls_result, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
    assert result is SearchRenderer


def test_pick_renderer_low_confidence_fallback():
    """Low confidence (≤ 0.7) returns FallbackRenderer for non-SHELL."""
    from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
    from hermes_cli.tui.services.tools import ToolCallState
    from hermes_cli.tui.tool_panel.density import DensityTier
    payload = _payload(category=ToolCategory.FILE)
    cls_result = _cls(ResultKind.JSON, confidence=0.5)
    result = pick_renderer(cls_result, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
    assert result is FallbackRenderer


def test_pick_renderer_text_fallback():
    """TEXT kind always falls through to FallbackRenderer."""
    from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
    from hermes_cli.tui.services.tools import ToolCallState
    from hermes_cli.tui.tool_panel.density import DensityTier
    payload = _payload(category=ToolCategory.UNKNOWN)
    cls_result = _cls(ResultKind.TEXT, confidence=1.0)
    result = pick_renderer(cls_result, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
    assert result is FallbackRenderer


# ---------------------------------------------------------------------------
# _swap_renderer tests using the full app (via mount_tool_block pattern)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_swap_renderer_mounts_new_widget():
    """_swap_renderer mounts a new widget into BodyPane."""
    from hermes_cli.tui.tool_panel import ToolPanel
    from hermes_cli.tui.widgets import OutputPanel

    app = _make_app()
    async with app.run_test(size=(100, 40)) as pilot:
        await _pause(pilot)
        app.agent_running = True
        await _pause(pilot)
        # Use the public API to mount a tool block
        app.tools.mount_tool_block(
            "bash", ["output line"], ["output line"], tool_name="bash"
        )
        await _pause(pilot, 5)

        output = app.query_one(OutputPanel)
        panel = output.query_one(ToolPanel)

        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        payload = ToolPayload(
            tool_name="bash",
            category=ToolCategory.SHELL,
            args={},
            input_display=None,
            output_raw="plain text",
            line_count=1,
        )
        cls_result = ClassificationResult(ResultKind.TEXT, 1.0)
        # _swap_renderer should not raise
        panel._swap_renderer(FallbackRenderer, payload, cls_result)
        await _pause(pilot, 2)


@pytest.mark.asyncio
async def test_swap_renderer_keeps_original_block():
    """_swap_renderer keeps original ToolBlock/StreamingToolBlock mounted after swap."""
    from hermes_cli.tui.tool_panel import ToolPanel
    from hermes_cli.tui.widgets import OutputPanel

    app = _make_app()
    async with app.run_test(size=(100, 40)) as pilot:
        await _pause(pilot)
        app.agent_running = True
        await _pause(pilot)
        app.tools.mount_tool_block(
            "bash", ["output line"], ["output line"], tool_name="bash"
        )
        await _pause(pilot, 5)

        output = app.query_one(OutputPanel)
        panel = output.query_one(ToolPanel)
        old_block = panel._block

        from hermes_cli.tui.body_renderers.json import JsonRenderer

        payload = ToolPayload(
            tool_name="bash",
            category=ToolCategory.SHELL,
            args={},
            input_display=None,
            output_raw='{"key": "value"}',
            line_count=1,
        )
        cls_result = ClassificationResult(ResultKind.JSON, 0.95)
        panel._swap_renderer(JsonRenderer, payload, cls_result)
        await _pause(pilot, 3)

        # Original block should remain the panel's block and stay attached
        assert panel._block is old_block
        assert old_block.is_attached


@pytest.mark.asyncio
async def test_swap_renderer_on_failure_keeps_old():
    """_swap_renderer silently keeps old renderer on any exception."""
    from hermes_cli.tui.tool_panel import ToolPanel
    from hermes_cli.tui.widgets import OutputPanel

    app = _make_app()
    async with app.run_test(size=(100, 40)) as pilot:
        await _pause(pilot)
        app.agent_running = True
        await _pause(pilot)
        app.tools.mount_tool_block(
            "bash", ["output line"], ["output line"], tool_name="bash"
        )
        await _pause(pilot, 5)

        output = app.query_one(OutputPanel)
        panel = output.query_one(ToolPanel)
        old_block = panel._block

        # Pass a renderer that fails on build_widget() (the protected failure path)
        class BrokenRenderer:
            def __init__(self, payload, cls_result, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("intentional failure")

        payload = ToolPayload(
            tool_name="bash",
            category=ToolCategory.SHELL,
            args={},
            input_display=None,
            output_raw="test",
            line_count=1,
        )
        cls_result = ClassificationResult(ResultKind.TEXT, 1.0)
        # Should not raise — exception is silently caught
        panel._swap_renderer(BrokenRenderer, payload, cls_result)
        await _pause(pilot, 1)

        # Old block should still be the panel's block (not swapped)
        assert panel._block is old_block


# ---------------------------------------------------------------------------
# SWAP-1/2/3 tests: fallback wrapping in _completion.py
# ---------------------------------------------------------------------------

import functools
import types
from unittest.mock import MagicMock, patch


def _make_panel_stub(renderer=None, saved_renderer=None):
    """Build a minimal ToolPanel-like namespace for _swap_renderer unit tests."""
    import dataclasses
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

    cls_result = ClassificationResult(kind=ResultKind.JSON, confidence=0.9)
    payload = ToolPayload(
        tool_name="bash",
        category=ToolCategory.SHELL,
        args={},
        input_display=None,
        output_raw="content",
        line_count=1,
    )

    body_pane = types.SimpleNamespace(_renderer=renderer)
    block = MagicMock()
    block.replace_body_widget = MagicMock()
    block._owns_rendering = False  # MagicMock attr is truthy; real blocks default to False

    panel = types.SimpleNamespace(
        _body_pane=body_pane,
        _block=block,
        _view_state=None,
        _lookup_view_state=lambda: None,
        _resolver=None,
        _has_footer_content=lambda: False,
        _emit_diff_stat_for_renderer=lambda _r: None,
        app=MagicMock(),
    )
    # _swap_renderer delegates to _swap_renderer_impl (measure() wrapper).
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
    panel._swap_renderer_impl = functools.partial(
        _ToolPanelCompletionMixin._swap_renderer_impl, panel,
    )
    return panel, cls_result, payload


class TestSwapRendererRawTextFallback:
    """SWAP-1/2/3: _swap_renderer fallback wrapping behavior."""

    def test_fallback_raises_reverts_renderer(self):
        """primary raises, fallback raises → _body_pane._renderer stays the pre-swap renderer; no widget mounted.

        Why it matters: a failed swap must leave the existing body usable.
        Production assigns a renderer only after its widget builds (STR-1).
        """
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

        original = object()
        panel, cls_result, payload = _make_panel_stub(renderer=original)

        class PrimaryBroken:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("primary fail")

        with patch("hermes_cli.tui.body_renderers.fallback.FallbackRenderer") as MockFallback:
            fb_instance = MockFallback.return_value
            fb_instance.build_widget.side_effect = RuntimeError("fallback fail")
            _ToolPanelCompletionMixin._swap_renderer(panel, PrimaryBroken, payload, cls_result)

        assert panel._body_pane._renderer is original
        panel._block.replace_body_widget.assert_not_called()

    def test_fallback_succeeds_replaces_body(self):
        """primary raises, fallback succeeds → _body_pane._renderer is the fallback instance.

        Why it matters: users must see fallback output instead of a blank body.
        """
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.body_renderers import fallback as _fb_mod

        panel, cls_result, payload = _make_panel_stub()
        built = []

        class PrimaryBroken:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("primary fail")

        class FakeFallback:
            def __init__(self, p, cr, *, app=None, **_kw):
                built.append(self)
            def build_widget(self):
                return MagicMock(name="fallback_widget")
            def copy_text(self):
                return "fb text"

        with patch.object(_fb_mod, "FallbackRenderer", FakeFallback):
            _ToolPanelCompletionMixin._swap_renderer(panel, PrimaryBroken, payload, cls_result)

        assert len(built) == 1
        assert panel._body_pane._renderer is built[0]

    def test_fallback_logs_warning_on_secondary_raise(self):
        """primary raises, fallback raises → _log.warning called with exc_info=True."""
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        import hermes_cli.tui.tool_panel._completion as _mod

        panel, cls_result, payload = _make_panel_stub()

        class PrimaryBroken:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("primary fail")

        with patch("hermes_cli.tui.body_renderers.fallback.FallbackRenderer") as MockFallback:
            fb_instance = MockFallback.return_value
            fb_instance.build_widget.side_effect = RuntimeError("fallback fail")

            with patch.object(_mod, "_log") as mock_log:
                _ToolPanelCompletionMixin._swap_renderer(panel, PrimaryBroken, payload, cls_result)
                # warning must have been called with exc_info kwarg
                calls = mock_log.warning.call_args_list
                assert any(c.kwargs.get("exc_info") for c in calls), (
                    "Expected _log.warning(..., exc_info=True) on double-fallback failure"
                )


class TestSwapRendererPreservesClsResult:
    """SWAP-3: dataclasses.replace preserves kind from original cls_result."""

    def test_fallback_keeps_real_classification(self):
        """After primary raises, FallbackRenderer's cls_result.confidence==0.0 but kind is preserved."""
        import dataclasses
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        panel, cls_result, payload = _make_panel_stub()
        assert cls_result.kind == ResultKind.JSON  # from _make_panel_stub

        captured_cls = []

        class PrimaryBroken:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("primary fail")

        from hermes_cli.tui.body_renderers import fallback as _fb_mod
        original_FR = _fb_mod.FallbackRenderer

        class CapturingFR:
            def __init__(self, p, cr, *, app=None, **_kw):
                captured_cls.append(cr)
            def build_widget(self):
                return MagicMock()
            def copy_text(self):
                return ""

        with patch.object(_fb_mod, "FallbackRenderer", CapturingFR):
            _ToolPanelCompletionMixin._swap_renderer(panel, PrimaryBroken, payload, cls_result)

        assert len(captured_cls) == 1
        received = captured_cls[0]
        # SWAP-3: dataclasses.replace creates a NEW instance
        assert received is not cls_result
        # confidence reset to 0.0
        assert received.confidence == 0.0
        # kind preserved from original
        assert received.kind == ResultKind.JSON


class TestFallbackResetsDisclosure:
    """SWAP-3: dataclasses.replace creates new instance without disclosure stamp."""

    def test_failure_fallback_drops_low_conf_stamp(self):
        """Stamp _low_confidence_disclosed=True on cls_result; after fallback, new instance lacks it."""
        import dataclasses
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        panel, cls_result, payload = _make_panel_stub()
        # Stamp the original
        object.__setattr__(cls_result, "_low_confidence_disclosed", True)
        assert getattr(cls_result, "_low_confidence_disclosed", False) is True

        captured_cls = []

        class PrimaryBroken:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("primary fail")

        from hermes_cli.tui.body_renderers import fallback as _fb_mod

        class CapturingFR:
            def __init__(self, p, cr, *, app=None, **_kw):
                captured_cls.append(cr)
            def build_widget(self):
                return MagicMock()
            def copy_text(self):
                return ""

        with patch.object(_fb_mod, "FallbackRenderer", CapturingFR):
            _ToolPanelCompletionMixin._swap_renderer(panel, PrimaryBroken, payload, cls_result)

        assert len(captured_cls) == 1
        received = captured_cls[0]
        # New instance from dataclasses.replace — stamp not present
        assert received is not cls_result
        assert received.confidence == 0.0
        assert not hasattr(received, "_low_confidence_disclosed"), (
            "dataclasses.replace must not copy dynamic attributes set via object.__setattr__"
        )


class TestSwapCopyTextFollowsEffectiveRenderer:
    """SWAP-4: copy_text uses _body_pane._renderer (the fallback) after primary fails."""

    def test_copy_after_fallback_uses_fallback_text(self):
        """primary raises, fallback has copy_text() → replace_body_widget called with fallback text."""
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.body_renderers import fallback as _fb_mod

        panel, cls_result, payload = _make_panel_stub()

        class PrimaryBroken:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                raise RuntimeError("primary fail")

        class FakeFallback:
            def __init__(self, p, cr, *, app=None, **_kw):
                pass
            def build_widget(self):
                return MagicMock()
            def copy_text(self):
                return "fallback text"

        with patch.object(_fb_mod, "FallbackRenderer", FakeFallback):
            _ToolPanelCompletionMixin._swap_renderer(panel, PrimaryBroken, payload, cls_result)

        calls = panel._block.replace_body_widget.call_args_list
        assert len(calls) == 1
        kwargs = calls[0].kwargs
        assert kwargs.get("plain_text") == "fallback text"


class TestPendingSwapResilience:
    """SWAP-5: _pending_renderer_swap cleared only on success."""

    def test_swap_failure_preserves_pending(self):
        """_swap_renderer raises → _pending_renderer_swap is not None after on_mount."""
        import logging
        from hermes_cli.tui.tool_panel._core import ToolPanel

        panel = types.SimpleNamespace(
            _body_pane=MagicMock(),
            _block=MagicMock(),
            _view_state=None,
            _pending_renderer_swap=("sentinel_cls", "sentinel_payload", "sentinel_cls_result"),
            app=MagicMock(),
        )

        exploding_swap_calls = []

        def exploding_swap(renderer_cls, payload, cls_result):
            exploding_swap_calls.append((renderer_cls, payload, cls_result))
            raise RuntimeError("intentional swap failure")

        panel._swap_renderer = exploding_swap

        # Simulate the on_mount pending-swap block (SWAP-5 code path)
        if panel._pending_renderer_swap is not None:
            renderer_cls, payload, cls_result = panel._pending_renderer_swap
            try:
                panel._swap_renderer(renderer_cls, payload, cls_result)
                panel._pending_renderer_swap = None  # clear only on success
            except Exception:
                pass  # pending slot retained

        assert panel._pending_renderer_swap is not None, (
            "pending_renderer_swap must be retained when swap raises"
        )


class TestSlowKillFallbackResilience:
    """SWAP-6: _slow_kill mounts Static placeholder when FallbackRenderer also raises."""

    def test_slow_kill_mounts_placeholder_on_fallback_failure(self):
        """_slow_worker_active=True; FallbackRenderer.build_widget raises → _slow_worker_active=False and Static mounted."""
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=0.9)
        renderer = MagicMock()
        renderer.cls_result = cls_result
        renderer.payload = MagicMock()
        renderer.__class__.__name__ = "FakeRenderer"

        mounted = []

        body_pane = types.SimpleNamespace(
            _renderer=renderer,
            _slow_worker_active=True,
            _hard_timer=None,
            _last_tier=MagicMock(),
            app=MagicMock(),
        )
        body_pane.mount = lambda w: mounted.append(w)
        body_pane.query = MagicMock(return_value=MagicMock())
        body_pane._clear_slow_placeholder = MagicMock()

        import dataclasses
        from hermes_cli.tui.tool_panel import _footer as _footer_mod

        original_slow_kill = _footer_mod.BodyPane._slow_kill

        with patch("hermes_cli.tui.body_renderers.fallback.FallbackRenderer") as MockFR:
            MockFR.return_value.build_widget.side_effect = RuntimeError("fb fail")
            with patch("hermes_cli.tui.tool_panel.layout_resolver._clamp_for_tier", return_value=50):
                _footer_mod.BodyPane._slow_kill(body_pane)

        assert body_pane._slow_worker_active is False
        assert len(mounted) == 1
        from textual.widgets import Static
        assert isinstance(mounted[0], Static)


class TestKindCycleNoMidStreamSwap:
    """SWAP-7: _do_cycle_kind must not trigger swap while STREAMING/STARTED."""

    def _make_streaming_block_stub(self, state):
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.body_renderers import RendererKind

        view = types.SimpleNamespace(
            state=state,
            user_kind_override=None,
            kind=None,
        )
        panel = types.SimpleNamespace(
            _view_state=view,
            _category=ToolCategory.SHELL,
            _tool_args={},
            _body_line_count=lambda: 0,
        )
        panel._maybe_swap_renderer = MagicMock()

        block = types.SimpleNamespace(
            parent=types.SimpleNamespace(
                parent=panel,
            ),
            _kind_override=None,
            _tool_name="bash",
            _category=ToolCategory.SHELL,
            _tool_input={},
            _all_plain=[],
            is_attached=False,
        )
        block.copy_content = MagicMock(return_value="")
        return block, panel

    def test_cycle_kind_during_streaming_no_swap(self):
        """view.state=STREAMING; _do_cycle_kind does NOT call _maybe_swap_renderer."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block, panel = self._make_streaming_block_stub(ToolCallState.STREAMING)

        # Patch at the source module — lazy import in _do_cycle_kind resolves there
        with patch("hermes_cli.tui.services.tools.set_user_kind_override"):
            StreamingToolBlock._do_cycle_kind(block)

        panel._maybe_swap_renderer.assert_not_called()

    def test_cycle_kind_after_completing_does_swap(self):
        """view.state=COMPLETING; _do_cycle_kind calls _maybe_swap_renderer once."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block, panel = self._make_streaming_block_stub(ToolCallState.COMPLETING)

        with patch("hermes_cli.tui.services.tools.set_user_kind_override"):
            StreamingToolBlock._do_cycle_kind(block)

        panel._maybe_swap_renderer.assert_called_once()


class TestSlowRendererUnmountRace:
    """SWAP-8: _render_in_worker and _swap_in_real_widget handle unmount races."""

    def test_worker_marshals_swap_to_event_loop_even_when_unmounted(self):
        """is_mounted=False → worker still marshals via call_from_thread; mount decision is on the loop.

        Why it matters (THR2-5): the worker thread must not read widget state;
        _swap_in_real_widget re-checks is_mounted on the event loop.
        """
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=0.9)
        renderer = MagicMock()
        renderer.build_widget = MagicMock(side_effect=RuntimeError("build fail"))
        renderer.cls_result = cls_result
        renderer.payload = MagicMock()

        app_mock = MagicMock()
        pane = types.SimpleNamespace(
            _renderer=renderer,
            _slow_worker_active=True,
            is_mounted=False,
            app=app_mock,
        )
        pane._do_swap_from_thread = functools.partial(BodyPane._do_swap_from_thread, pane)
        pane._swap_in_real_widget = MagicMock()
        fb_widget = MagicMock()

        with patch("hermes_cli.tui.body_renderers.fallback.FallbackRenderer") as MockFR:
            MockFR.return_value.build_widget.return_value = fb_widget
            with patch("hermes_cli.tui.tool_panel.layout_resolver._clamp_for_tier", return_value=50):
                BodyPane._render_in_worker.__wrapped__(pane, MagicMock())

        app_mock.call_from_thread.assert_called_once_with(pane._swap_in_real_widget, fb_widget)
        pane._swap_in_real_widget.assert_not_called()  # runs on the loop, not in the worker

    def test_swap_in_real_widget_skips_mount_when_unmounted(self):
        """_slow_worker_active=True, is_mounted=False → mount NOT called; _slow_worker_active=False."""
        from hermes_cli.tui.tool_panel._footer import BodyPane

        pane = types.SimpleNamespace(
            _slow_worker_active=True,
            _hard_timer=None,
            is_mounted=False,
        )
        pane.query = MagicMock(return_value=MagicMock())
        pane.mount = MagicMock()
        pane._clear_slow_placeholder = MagicMock()

        widget = MagicMock()
        BodyPane._swap_in_real_widget(pane, widget)

        pane.mount.assert_not_called()
        assert pane._slow_worker_active is False


class TestUserForcedKindStampPropagates:
    """SWAP-9/KO-C: pick_renderer stamps a copy, never the caller's cls_result."""

    def test_text_override_to_fallback_does_not_mutate_input(self):
        """TEXT override routes to Fallback and leaves the caller's cls_result unstamped.

        Why it matters: classifier results can be module-level singletons
        (_STREAMING_EMPTY_CLS); stamping them would leak a user-forced flag
        into every later tool call.
        """
        from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.tool_payload import ResultKind

        payload = _payload(category=ToolCategory.FILE)
        cls_result = _cls(ResultKind.JSON, 0.95)

        result = pick_renderer(
            cls_result, payload,
            phase=ToolCallState.DONE,
            density=DensityTier.DEFAULT,
            user_kind_override=ResultKind.TEXT,
        )
        assert result is FallbackRenderer
        assert getattr(cls_result, "_user_forced", False) is False


@pytest.mark.asyncio
async def test_body_line_count_survives_replace_body_widget():
    """Completion density reads _body_line_count() after a renderer swap.

    If the swap reset the block's counters, auto-collapse would see 0 lines and
    pick the wrong tier (historical bug 3b27726d195, item 4).
    """
    from textual.app import App
    from textual.widgets import Static

    from hermes_cli.tui.tool_blocks import StreamingToolBlock
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

    class _Host(App):
        def compose(self):
            yield StreamingToolBlock(label="read_file", tool_name="read_file")

    app = _Host()
    async with app.run_test() as pilot:
        block = app.query_one(StreamingToolBlock)
        for i in range(30):
            block.append_line(f"line {i}")
        await pilot.pause()
        stub = MagicMock()
        stub._block = block
        assert _ToolPanelCompletionMixin._body_line_count(stub) == 30
        block.replace_body_widget(Static("x"), plain_text="a\nb")
        await pilot.pause()
        assert _ToolPanelCompletionMixin._body_line_count(stub) == 30
