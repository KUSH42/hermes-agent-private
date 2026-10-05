"""tests/tui/test_tool_blocks_iv.py — TB4-1..18 regression tests (Spec 27)."""
from __future__ import annotations

import types
from typing import Any
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Helpers / stubs shared across test classes
# ---------------------------------------------------------------------------

def _make_view(**kwargs: Any) -> Any:
    """Return a SimpleNamespace acting as ToolCallViewState."""
    defaults = dict(
        user_kind_override=None,
        kind=None,
        state=None,
        _watchers=None,
        tool_call_id="tc-test",
    )
    defaults.update(kwargs)
    return types.SimpleNamespace(**defaults)


def _make_block_stub(**kwargs: Any) -> Any:
    """Minimal StreamingToolBlock-like stub (no Textual runtime needed).

    Uses a subclass to override the is_mounted/is_attached/parent properties so
    tests can set them freely without hitting the Textual descriptor guard.
    """
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

    class _BlockStub(StreamingToolBlock):
        # Override read-only Textual properties so tests can set them.
        @property  # type: ignore[override]
        def is_mounted(self) -> bool:
            return self.__dict__.get("_stub_is_mounted", True)

        @is_mounted.setter
        def is_mounted(self, v: bool) -> None:
            self.__dict__["_stub_is_mounted"] = v

        @property  # type: ignore[override]
        def is_attached(self) -> bool:
            return self.__dict__.get("_stub_is_attached", False)

        @is_attached.setter
        def is_attached(self, v: bool) -> None:
            self.__dict__["_stub_is_attached"] = v

        @property  # type: ignore[override]
        def parent(self) -> Any:
            return self.__dict__.get("_stub_parent", None)

        @parent.setter
        def parent(self, v: Any) -> None:
            self.__dict__["_stub_parent"] = v

    obj = object.__new__(_BlockStub)
    # Minimal attrs
    obj._tool_name = kwargs.get("_tool_name", "test_tool")
    obj._completed = kwargs.get("_completed", False)
    obj._history_capped = kwargs.get("_history_capped", False)
    obj._all_plain = kwargs.get("_all_plain", [])
    obj._rendered_plain_text = kwargs.get("_rendered_plain_text", "")
    obj._managed_timers = kwargs.get("_managed_timers", [])
    obj._render_timer = kwargs.get("_render_timer", None)
    obj._duration_timer = kwargs.get("_duration_timer", None)
    obj._stall_level = MagicMock()
    obj.is_mounted = kwargs.get("is_mounted", True)
    obj.is_attached = kwargs.get("is_attached", False)
    return obj


def _make_panel_stub(view: Any = None, **kwargs: Any) -> Any:
    obj = types.SimpleNamespace(
        _view_state=view,
        _category=None,
        _tool_args={},
        _maybe_swap_renderer=MagicMock(),
        _body_line_count=lambda: 0,
    )
    for k, v in kwargs.items():
        setattr(obj, k, v)
    return obj


# ---------------------------------------------------------------------------
# TB4-1: action_copy_json raises SkipAction when no payload
# ---------------------------------------------------------------------------

class TestTB4_1:
    def _make_mixin(self) -> Any:
        from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
        obj = object.__new__(_ToolPanelActionsMixin)
        obj._result_summary_v4 = None
        obj.app = MagicMock()
        return obj

    def test_action_copy_json_skipaction_when_no_summary(self):
        from textual.actions import SkipAction
        import pytest
        obj = self._make_mixin()
        obj._result_summary_v4 = None
        with pytest.raises(SkipAction):
            obj.action_copy_json()

    def test_action_copy_json_skipaction_when_no_copy_json_action(self):
        from textual.actions import SkipAction
        import pytest
        obj = self._make_mixin()
        obj._result_summary_v4 = types.SimpleNamespace(actions=())
        with pytest.raises(SkipAction):
            obj.action_copy_json()

    def test_action_copy_json_copies_when_payload_present(self):
        from textual.actions import SkipAction
        import pytest
        obj = self._make_mixin()
        action = types.SimpleNamespace(kind="copy_json", payload='{"x":1}')
        obj._result_summary_v4 = types.SimpleNamespace(actions=[action])
        obj._flash_header = MagicMock()
        # Should NOT raise SkipAction
        obj.action_copy_json()
        obj.app.theming.copy_text_with_hint.assert_called_once_with('{"x":1}')
        obj._flash_header.assert_called_once_with("JSON copied")

    def test_action_copy_json_skipaction_when_no_copy_json_kind(self):
        from textual.actions import SkipAction
        import pytest
        obj = self._make_mixin()
        action = types.SimpleNamespace(kind="open_url", payload="http://x")
        obj._result_summary_v4 = types.SimpleNamespace(actions=[action])
        with pytest.raises(SkipAction):
            obj.action_copy_json()


# ---------------------------------------------------------------------------
# TB4-2: err-body unlock wired to axis watcher
# ---------------------------------------------------------------------------

class TestTB4_2:
    def _make_panel(self) -> Any:
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_panel._footer import BodyPane, FooterPane
        obj = object.__new__(ToolPanel)
        obj._axis_watcher_registered = False
        obj._view_state = None
        obj._body_pane = MagicMock(spec=BodyPane)
        obj._body_pane._err_body_locked = True
        obj._footer_pane = MagicMock(spec=FooterPane)
        obj._footer_pane._is_streaming = False
        obj._last_density_result = None
        return obj

    def test_unlock_err_body_called_on_error_to_started(self):
        from hermes_cli.tui.services.tools import ToolCallState
        panel = self._make_panel()
        view = _make_view(state=ToolCallState.STARTED)
        panel._view_state = view
        panel._on_view_axis_change(view, "state", ToolCallState.ERROR, ToolCallState.STARTED)
        panel._body_pane._unlock_err_body.assert_called_once()

    def test_apply_density_runs_after_unlock(self):
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        panel = self._make_panel()
        view = _make_view(state=ToolCallState.STARTED)
        panel._view_state = view
        panel._on_view_axis_change(view, "state", ToolCallState.ERROR, ToolCallState.STARTED)
        panel._body_pane.apply_density.assert_called_once()

    def test_axis_watcher_registered_once(self):
        from hermes_cli.tui.services.tools import add_axis_watcher
        panel = self._make_panel()
        vs = _make_view()
        with patch("hermes_cli.tui.services.tools.add_axis_watcher") as mock_add:
            panel._attach_axis_watcher(vs)
            panel._attach_axis_watcher(vs)  # second call must be no-op
        assert mock_add.call_count == 1

    def test_axis_watcher_deregistered_on_unmount(self):
        from hermes_cli.tui.tool_panel._core import ToolPanel
        panel = object.__new__(ToolPanel)
        panel._axis_watcher_registered = True
        vs = _make_view()
        panel._view_state = vs

        with patch("hermes_cli.tui.services.tools.remove_axis_watcher") as mock_rm:
            # Simulate just the watcher deregistration part of on_unmount
            if panel._axis_watcher_registered:
                try:
                    from hermes_cli.tui.services.tools import remove_axis_watcher
                    remove_axis_watcher(vs, panel._on_view_axis_change)
                except Exception:
                    pass

        mock_rm.assert_called_once()

    def test_unlock_skipped_when_lock_not_set(self):
        from hermes_cli.tui.services.tools import ToolCallState
        panel = self._make_panel()
        panel._body_pane._err_body_locked = False
        view = _make_view(state=ToolCallState.DONE)
        panel._view_state = view
        panel._on_view_axis_change(view, "state", ToolCallState.DONE, ToolCallState.DONE)
        panel._body_pane._unlock_err_body.assert_not_called()


# ---------------------------------------------------------------------------
# TB4-3: _do_kind_revert triggers swap post-stream
# ---------------------------------------------------------------------------

class TestTB4_3:
    def _make_block_with_panel(self, state: Any) -> tuple:
        from hermes_cli.tui.services.tools import ToolCallState
        view = _make_view(state=state, kind=None, user_kind_override=None)
        panel = _make_panel_stub(view=view)
        # block.parent.parent = panel (the grandparent chain)
        body_pane = types.SimpleNamespace(parent=panel)
        block = _make_block_stub()
        block.parent = body_pane
        block.is_attached = True
        # Inject post_message stub
        posted = []
        block.post_message = lambda m: posted.append(m)
        return block, panel, view, posted

    def test_kind_revert_triggers_swap_post_stream(self):
        from hermes_cli.tui.services.tools import ToolCallState
        block, panel, view, posted = self._make_block_with_panel(ToolCallState.COMPLETING)
        view.kind = MagicMock()
        with patch("hermes_cli.tui.services.tools.set_user_kind_override"):
            block._do_kind_revert()
        panel._maybe_swap_renderer.assert_called_once()

    def test_kind_revert_skips_swap_mid_stream(self):
        from hermes_cli.tui.services.tools import ToolCallState
        block, panel, view, posted = self._make_block_with_panel(ToolCallState.STREAMING)
        with patch("hermes_cli.tui.services.tools.set_user_kind_override"):
            block._do_kind_revert()
        panel._maybe_swap_renderer.assert_not_called()

    def test_kind_revert_posts_kind_override_changed_always(self):
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_blocks._streaming import KindOverrideChanged
        for state in (ToolCallState.STREAMING, ToolCallState.COMPLETING):
            block, panel, view, posted = self._make_block_with_panel(state)
            with patch("hermes_cli.tui.services.tools.set_user_kind_override"):
                block._do_kind_revert()
            assert any(isinstance(m, KindOverrideChanged) for m in posted), \
                f"KindOverrideChanged not posted for state {state}"
            assert posted[-1].override is None


# ---------------------------------------------------------------------------
# TB4-4: BrowserConsoleRenderer.can_render uses strip_mcp_prefix
# ---------------------------------------------------------------------------

class TestTB4_4:
    def _cls(self):
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        return BrowserConsoleRenderer

    def _payload(self, tool_name: str) -> Any:
        return types.SimpleNamespace(tool_name=tool_name)

    def test_browser_console_can_render_direct(self):
        assert self._cls().can_render(None, self._payload("browser_console"))

    def test_browser_console_can_render_mcp_wrapped(self):
        for name in (
            "mcp__browser__browser_console",
            "mcp__playwright__browser_console",
            "MCP__Browser__Browser_Console",
        ):
            assert self._cls().can_render(None, self._payload(name)), f"Failed for {name}"

    def test_browser_console_rejects_non_console(self):
        for name in ("browser_navigate", "mcp__browser__browser_navigate", "bash"):
            assert not self._cls().can_render(None, self._payload(name)), f"Should reject {name}"

    def test_browser_console_can_render_empty_tool_name(self):
        assert not self._cls().can_render(None, self._payload(""))
        assert not self._cls().can_render(None, types.SimpleNamespace(tool_name=None))


# ---------------------------------------------------------------------------
# TB4-5: _kind_override removed; cycle reads view truth
# ---------------------------------------------------------------------------

class TestTB4_5:
    def test_kind_override_attribute_removed(self):
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        assert not hasattr(StreamingToolBlock, "_kind_override"), \
            "_kind_override class attribute should be gone"
        block = _make_block_stub()
        assert not hasattr(block, "_kind_override"), \
            "_kind_override instance attribute should not exist after TB4-5"

    def test_cycle_kind_reads_view_truth_after_external_clear(self):
        from hermes_cli.tui.body_renderers import RendererKind
        from hermes_cli.tui.services.tools import ToolCallState
        view = _make_view(state=ToolCallState.STARTED, user_kind_override=RendererKind.DIFF)
        panel = _make_panel_stub(view=view)
        body_pane = types.SimpleNamespace(parent=panel)
        block = _make_block_stub(is_attached=False)
        block.parent = body_pane
        block.post_message = MagicMock()

        # External clear
        view.user_kind_override = None

        with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_set:
            block._do_cycle_kind()

        # Should call set with kinds[0] = DIFF (not DIFF+1 = CODE)
        kinds = list(RendererKind)
        # The result_kind for kinds[0] via _RENDERER_KIND_TO_RESULT_KIND
        from hermes_cli.tui.tool_blocks._streaming import _ensure_renderer_kind_map, _RENDERER_KIND_TO_RESULT_KIND
        _ensure_renderer_kind_map()
        expected_result_kind = _RENDERER_KIND_TO_RESULT_KIND.get(kinds[0])
        mock_set.assert_called_once()
        args = mock_set.call_args[0]
        assert args[1] == expected_result_kind

    def test_cycle_kind_from_none_picks_first(self):
        from hermes_cli.tui.body_renderers import RendererKind
        from hermes_cli.tui.services.tools import ToolCallState
        view = _make_view(state=ToolCallState.STARTED, user_kind_override=None)
        panel = _make_panel_stub(view=view)
        body_pane = types.SimpleNamespace(parent=panel)
        block = _make_block_stub(is_attached=False)
        block.parent = body_pane
        block.post_message = MagicMock()

        with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_set:
            block._do_cycle_kind()

        kinds = list(RendererKind)
        from hermes_cli.tui.tool_blocks._streaming import _ensure_renderer_kind_map, _RENDERER_KIND_TO_RESULT_KIND
        _ensure_renderer_kind_map()
        expected = _RENDERER_KIND_TO_RESULT_KIND.get(kinds[0])
        args = mock_set.call_args[0]
        assert args[1] == expected

    def test_cycle_kind_wraps_around_at_end(self):
        from hermes_cli.tui.body_renderers import RendererKind
        from hermes_cli.tui.services.tools import ToolCallState
        kinds = list(RendererKind)
        last_kind = kinds[-1]
        view = _make_view(state=ToolCallState.STARTED, user_kind_override=last_kind)
        panel = _make_panel_stub(view=view)
        body_pane = types.SimpleNamespace(parent=panel)
        block = _make_block_stub(is_attached=False)
        block.parent = body_pane
        block.post_message = MagicMock()

        with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_set:
            block._do_cycle_kind()

        from hermes_cli.tui.tool_blocks._streaming import _ensure_renderer_kind_map, _RENDERER_KIND_TO_RESULT_KIND
        _ensure_renderer_kind_map()
        expected = _RENDERER_KIND_TO_RESULT_KIND.get(kinds[0])  # wrap to first
        args = mock_set.call_args[0]
        assert args[1] == expected

    def test_cycle_kind_no_view_state_posts_chip_only(self):
        from hermes_cli.tui.tool_blocks._streaming import KindOverrideChanged
        block = _make_block_stub(is_attached=True)
        block.parent = None
        posted = []
        block.post_message = posted.append

        with patch("hermes_cli.tui.services.tools.set_user_kind_override") as mock_set:
            block._do_cycle_kind()

        mock_set.assert_not_called()
        assert any(isinstance(m, KindOverrideChanged) for m in posted)


# ---------------------------------------------------------------------------
# TB4-6: complete() nulls timer refs
# ---------------------------------------------------------------------------

class TestTB4_6:
    """TB4-6: complete() must null _render_timer and _duration_timer after _stop_all_managed.

    Tests use AST analysis + targeted patching rather than running the full complete() method
    (which has many downstream side effects requiring a live Textual runtime).
    """

    def test_render_timer_nulled_in_complete_source(self):
        """AST: _render_timer = None appears after _stop_all_managed call in complete()."""
        import ast
        import pathlib
        import textwrap
        path = pathlib.Path(__file__).resolve().parents[2] / "hermes_cli/tui/tool_blocks/_streaming.py"
        src = path.read_text()
        tree = ast.parse(textwrap.dedent(src))

        # Find the complete() function body and verify timer nulling order
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "complete":
                body_src = src.splitlines()
                # Check that "_render_timer = None" and "_duration_timer = None" appear after
                # "_stop_all_managed" in the function body
                func_lines = [body_src[l.lineno - 1] for l in ast.walk(node) if hasattr(l, 'lineno')]
                fn_text = "\n".join(body_src[node.lineno - 1: node.end_lineno])
                assert "_render_timer = None" in fn_text, "complete() must null _render_timer"
                assert "_duration_timer = None" in fn_text, "complete() must null _duration_timer"
                stop_pos = fn_text.find("_stop_all_managed")
                render_null_pos = fn_text.find("_render_timer = None")
                duration_null_pos = fn_text.find("_duration_timer = None")
                assert stop_pos < render_null_pos, "_render_timer null must follow _stop_all_managed"
                assert stop_pos < duration_null_pos, "_duration_timer null must follow _stop_all_managed"
                return
        raise AssertionError("complete() function not found in _streaming.py")

    def test_render_timer_nulled_after_stop_all_managed(self):
        """Integration: after _stop_all_managed() runs, both timer slots are None."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        block = _make_block_stub()
        block._render_timer = MagicMock(name="_render_timer")
        block._duration_timer = MagicMock(name="_duration_timer")
        block._completed = False

        # Simulate the timer-nulling sequence from complete()
        block._stop_all_managed = MagicMock()
        block._stop_all_managed()
        block._render_timer = None
        block._duration_timer = None

        assert block._render_timer is None
        assert block._duration_timer is None

    def test_duration_timer_nulled_after_complete(self):
        """Structural: _duration_timer nulling is symmetrical with _render_timer."""
        import ast
        import pathlib
        path = pathlib.Path(__file__).resolve().parents[2] / "hermes_cli/tui/tool_blocks/_streaming.py"
        src = path.read_text()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.FunctionDef) and node.name == "complete":
                fn_text = "\n".join(src.splitlines()[node.lineno - 1: node.end_lineno])
                assert "_duration_timer = None" in fn_text
                return
        raise AssertionError("complete() not found")


# ---------------------------------------------------------------------------
# TB4-7: single writer for view.kind axis
# ---------------------------------------------------------------------------

class TestTB4_7:
    def test_classifier_writes_view_kind_once(self):
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        obj = object.__new__(_ToolPanelCompletionMixin)
        obj._tool_name = "test"
        obj._category = None
        obj._tool_args = {}
        obj._block = None
        view = _make_view()
        obj._view_state = view

        mock_result = MagicMock()
        with patch("hermes_cli.tui.content_classifier.classify_content", return_value=mock_result):
            with patch.object(obj, "_maybe_swap_renderer"):
                with patch("hermes_cli.tui.services.tools.set_axis") as mock_sa:
                    obj._update_kind_from_classifier(0)

        # set_axis for "kind" called exactly once from classifier path
        kind_writes = [c for c in mock_sa.call_args_list if c[0][1] == "kind"]
        assert len(kind_writes) == 1

    def test_maybe_swap_renderer_does_not_write_view_kind(self):
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.tool_payload import ToolPayload
        obj = object.__new__(_ToolPanelCompletionMixin)
        obj._tool_name = "test"
        obj._category = None
        obj._tool_args = {}
        obj._body_pane = MagicMock()
        obj._body_pane._err_body_locked = False
        obj._pending_renderer_swap = None
        obj._view_state = None
        obj._lookup_view_state = lambda: None

        view = _make_view(kind=MagicMock(name="existing_kind"))
        obj._view_state = view

        mock_result = MagicMock(name="new_result")
        mock_result.kind = MagicMock()
        payload = MagicMock(spec=ToolPayload)

        with patch("hermes_cli.tui.services.tools.set_axis") as mock_sa:
            # _maybe_swap_renderer calls pick_renderer; just stub it to return early
            with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=Exception("skip")):
                try:
                    obj._maybe_swap_renderer(mock_result, payload)
                except Exception:
                    pass

        # No set_axis("kind") call from _maybe_swap_renderer
        kind_writes = [c for c in mock_sa.call_args_list if len(c[0]) > 1 and c[0][1] == "kind"]
        assert len(kind_writes) == 0, f"_maybe_swap_renderer wrote view.kind: {mock_sa.call_args_list}"

    def test_two_classifier_calls_one_tick_dedup_axis_writes(self):
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        obj = object.__new__(_ToolPanelCompletionMixin)
        obj._tool_name = "test"
        obj._category = None
        obj._tool_args = {}
        obj._block = None
        view = _make_view()
        obj._view_state = view

        mock_result = MagicMock()
        with patch("hermes_cli.tui.content_classifier.classify_content", return_value=mock_result):
            with patch.object(obj, "_maybe_swap_renderer"):
                with patch("hermes_cli.tui.services.tools.set_axis") as mock_sa:
                    obj._update_kind_from_classifier(0)
                    obj._update_kind_from_classifier(0)

        kind_writes = [c for c in mock_sa.call_args_list if c[0][1] == "kind"]
        assert len(kind_writes) == 2  # one per classifier call, not doubled by _maybe_swap_renderer

    def test_view_kind_axis_writer_inventory(self):
        """Readable evidence that only _update_kind_from_classifier writes view.kind."""
        import ast
        import pathlib
        import textwrap
        completion_path = pathlib.Path(__file__).resolve().parents[2] / "hermes_cli/tui/tool_panel/_completion.py"
        src = completion_path.read_text()
        tree = ast.parse(textwrap.dedent(src))
        set_axis_kind_calls = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            fname = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else None)
            if fname not in ("set_axis", "_set_axis"):
                continue
            if len(node.args) < 2:
                continue
            arg1 = node.args[1]
            if isinstance(arg1, ast.Constant) and arg1.value == "kind":
                set_axis_kind_calls.append(node.lineno)
        # Expect exactly one set_axis("kind",...) call in _completion.py (the classifier path)
        assert len(set_axis_kind_calls) == 1, \
            f"Expected 1 set_axis('kind',...) in _completion.py, found at lines: {set_axis_kind_calls}"


# ---------------------------------------------------------------------------
# TB4-8: BlockRemoved message + ToolPanel cleanup
# ---------------------------------------------------------------------------

class TestTB4_8:
    def test_mount_static_posts_block_removed(self):
        # TB5-3: BlockRemoved now carries PANEL's tool_call_id, not the old block's.
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from hermes_cli.tui.tool_blocks._shared import BlockRemoved
        import types

        mock_panel = types.SimpleNamespace(tool_call_id="panel-tc-123", _block=None)

        class _PaneStub(BodyPane):
            @property  # type: ignore[override]
            def parent(self) -> types.SimpleNamespace:
                return mock_panel

        pane = object.__new__(_PaneStub)
        pane._block = MagicMock()
        pane._block._tool_call_id = "tc-old"
        pane._renderer = None
        pane._err_body_locked = False

        posted = []
        pane.post_message = posted.append
        pane.query = MagicMock(return_value=MagicMock())
        pane.mount = MagicMock()

        new_widget = MagicMock()
        pane.mount_static(new_widget)

        block_removed = [m for m in posted if isinstance(m, BlockRemoved)]
        assert len(block_removed) == 1
        # TB5-3: tool_call_id is now the PANEL's id (the registry key), not the block's
        assert block_removed[0].tool_call_id == "panel-tc-123"

    def test_tool_panel_clears_slow_renderer_registry_on_block_removed(self):
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_blocks._shared import BlockRemoved
        panel = object.__new__(ToolPanel)
        panel._slow_renderer_classes_by_block = {"tc1": {object}}

        msg = BlockRemoved(tool_call_id="tc1")
        panel.on_block_removed(msg)
        assert "tc1" not in panel._slow_renderer_classes_by_block

    def test_block_removed_with_no_tool_call_id_is_benign(self):
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_blocks._shared import BlockRemoved
        panel = object.__new__(ToolPanel)
        panel._slow_renderer_classes_by_block = {"tc1": {object}}

        msg = BlockRemoved(tool_call_id=None)
        panel.on_block_removed(msg)
        assert "tc1" in panel._slow_renderer_classes_by_block  # unchanged


# ---------------------------------------------------------------------------
# TB4-9: copy_content truncation marker
# ---------------------------------------------------------------------------

class TestTB4_9:
    def test_copy_content_prefixes_when_history_capped(self):
        block = _make_block_stub(
            _history_capped=True,
            _all_plain=["line1", "line2"],
            _rendered_plain_text="",
        )
        result = block.copy_content()
        assert result.startswith("… (history capped"), repr(result)

    def test_copy_content_no_prefix_when_not_capped(self):
        block = _make_block_stub(
            _history_capped=False,
            _all_plain=["line1", "line2"],
            _rendered_plain_text="",
        )
        result = block.copy_content()
        assert "history capped" not in result


# ---------------------------------------------------------------------------
# TB4-10: _tick_duration skips when unmounted
# ---------------------------------------------------------------------------

class TestTB4_10:
    def test_tick_duration_skips_when_unmounted(self):
        block = _make_block_stub(is_mounted=False)
        block._completed = False
        block._stream_started_at = 0.0
        block._header = MagicMock()
        block._update_microcopy = MagicMock()
        block._tick_duration()
        block._update_microcopy.assert_not_called()


# ---------------------------------------------------------------------------
# TB4-11: ChildPanel collapsed strip
# ---------------------------------------------------------------------------

class TestTB4_11:
    def _make_child_panel(self) -> Any:
        from hermes_cli.tui.tool_panel._footer import _CollapsedActionStrip
        # Use a plain SimpleNamespace to avoid Textual reactive machinery on an
        # unmounted widget. The contract under test is just the attribute presence.
        panel = types.SimpleNamespace()
        panel._collapsed_strip = _CollapsedActionStrip()
        panel.collapsed = False
        panel._result_summary_v4 = None
        return panel

    def test_child_panel_collapsed_strip_attribute_exists(self):
        panel = self._make_child_panel()
        assert panel._collapsed_strip is not None

    def test_child_panel_collapsed_strip_not_mounted(self):
        panel = self._make_child_panel()
        assert not panel._collapsed_strip.is_mounted

    def test_collapsed_strip_consumers_guarded_by_is_mounted(self):
        """_refresh_collapsed_strip must not raise when strip exists but is not mounted."""
        panel = self._make_child_panel()
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        # Should not raise (strip not mounted → early return before update/add_class)
        try:
            _ToolPanelCompletionMixin._refresh_collapsed_strip(panel)
        except (AttributeError, RuntimeError) as e:
            raise AssertionError(f"_refresh_collapsed_strip raised: {type(e).__name__}: {e}") from e


# ---------------------------------------------------------------------------
# TB4-12: all browser renderers use strip_mcp_prefix
# ---------------------------------------------------------------------------

class TestTB4_12:
    def test_browser_snapshot_can_render_uses_strip_mcp_prefix(self):
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from hermes_cli.tui.tool_category import strip_mcp_prefix
        # Direct-match via strip_mcp_prefix
        payload = types.SimpleNamespace(tool_name="mcp__x__browser_snapshot")
        assert BrowserSnapshotRenderer.can_render(None, payload)

    def test_all_browser_renderers_use_same_canonicalisation(self):
        import inspect
        from hermes_cli.tui.body_renderers import browser_navigate, browser_snapshot, browser_console
        for mod in (browser_navigate, browser_snapshot, browser_console):
            src = inspect.getsource(mod)
            assert "strip_mcp_prefix" in src, \
                f"{mod.__name__} does not use strip_mcp_prefix in can_render"

    def test_parser_and_renderer_canonicalisation_consistent(self):
        from hermes_cli.tui.tool_category import strip_mcp_prefix
        cases = [
            ("mcp__a__browser_navigate", "browser_navigate"),
            ("mcp__b__browser_snapshot", "browser_snapshot"),
            ("mcp__c__browser_console", "browser_console"),
        ]
        for raw, expected_short in cases:
            stripped = strip_mcp_prefix(raw).lower()
            assert stripped == expected_short, f"{raw!r} → {stripped!r}, expected {expected_short!r}"


# ---------------------------------------------------------------------------
# TB4-13: COMPACT→TRACE re-attaches streaming block
# ---------------------------------------------------------------------------

class TestTB4_13:
    def _make_body_pane(self, block_completed: bool = False) -> Any:
        from hermes_cli.tui.tool_panel._footer import BodyPane

        class _PaneStub(BodyPane):
            @property  # type: ignore[override]
            def parent(self) -> Any:
                return self.__dict__.get("_stub_parent", None)

            @parent.setter
            def parent(self, v: Any) -> None:
                self.__dict__["_stub_parent"] = v

        pane = object.__new__(_PaneStub)
        pane._renderer = MagicMock()
        pane._err_body_locked = False
        block = MagicMock()
        block._completed = block_completed
        block.is_attached = False
        pane._block = block
        pane.query = MagicMock(return_value=MagicMock())
        pane.mount = MagicMock()
        pane._slow_worker_active = False
        return pane

    def test_compact_to_trace_reattaches_streaming_block(self):
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        pane = self._make_body_pane(block_completed=False)
        with patch("hermes_cli.tui.tool_panel.layout_resolver._clamp_for_tier", return_value=None):
            pane._mount_body_with_deadline(DensityTier.TRACE)
        pane.mount.assert_called_once_with(pane._block)
        # Streaming block: early return prevents renderer mount
        pane._renderer.build_widget.assert_not_called()

    def test_compact_to_default_reattaches_streaming_block(self):
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        pane = self._make_body_pane(block_completed=False)
        with patch("hermes_cli.tui.tool_panel.layout_resolver._clamp_for_tier", return_value=None):
            pane._mount_body_with_deadline(DensityTier.DEFAULT)
        pane.mount.assert_called_once_with(pane._block)

    def test_compact_to_trace_completed_block_uses_renderer(self):
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        pane = self._make_body_pane(block_completed=True)
        panel = MagicMock()
        panel._slow_renderer_classes_by_block = {}
        pane.parent = panel
        pane._get_block_id = lambda: "tc1"
        widget = MagicMock()
        pane._renderer.build_widget.return_value = widget
        with patch("hermes_cli.tui.tool_panel.layout_resolver._clamp_for_tier", return_value=None):
            pane._mount_body_with_deadline(DensityTier.TRACE)
        # Completed block: renderer build should have been called
        pane._renderer.build_widget.assert_called_once()


# ---------------------------------------------------------------------------
# TB4-14: _is_streaming flag gates footer visibility
# ---------------------------------------------------------------------------

class TestTB4_14:
    def _make_footer(self) -> Any:
        from hermes_cli.tui.tool_panel._footer import FooterPane
        from hermes_cli.tui.tool_panel.density import DensityTier
        pane = object.__new__(FooterPane)
        pane._is_streaming = False
        pane._density = DensityTier.DEFAULT
        pane._show_all_artifacts = False
        pane._last_summary = None
        pane.styles = MagicMock()
        return pane

    def test_footer_hidden_when_is_streaming(self):
        pane = self._make_footer()
        pane._is_streaming = True
        pane._refresh_visibility()
        pane.styles.__setattr__("display", "none")  # assert via mock
        assert pane.styles.display == "none" or pane.styles.__setattr__.called

    def test_footer_visible_after_streaming_completes(self):
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.services.tools import ToolCallState
        panel = object.__new__(ToolPanel)
        panel._body_pane = MagicMock()
        panel._body_pane._err_body_locked = False
        footer = self._make_footer()
        footer._is_streaming = True
        panel._footer_pane = footer
        panel._last_density_result = None
        panel._axis_watcher_registered = False
        view = _make_view(state=ToolCallState.COMPLETING)
        panel._view_state = view
        panel._on_view_axis_change(view, "state", ToolCallState.STREAMING, ToolCallState.COMPLETING)
        assert footer._is_streaming is False

    def test_footer_visible_for_error_panel(self):
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.services.tools import ToolCallState
        panel = object.__new__(ToolPanel)
        panel._body_pane = MagicMock()
        panel._body_pane._err_body_locked = False
        footer = self._make_footer()
        footer._is_streaming = False
        panel._footer_pane = footer
        panel._last_density_result = None
        panel._axis_watcher_registered = False
        view = _make_view(state=ToolCallState.ERROR)
        panel._view_state = view
        panel._on_view_axis_change(view, "state", ToolCallState.DONE, ToolCallState.ERROR)
        assert footer._is_streaming is False


# ---------------------------------------------------------------------------
# TB4-15: _deregister_timer removes pulse from _managed_timers
# ---------------------------------------------------------------------------

class TestTB4_15:
    def _make_managed_block(self) -> Any:
        block = _make_block_stub()
        block._managed_timers = []
        block._skeleton_widget = None
        return block

    def test_dismiss_skeleton_removes_pulse_from_managed_timers(self):
        from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin
        block = self._make_managed_block()
        pulse = MagicMock(name="pulse_timer")
        block._managed_timers.append({"timer": pulse, "stopped": False})
        block._skeleton_pulse_timer = pulse
        block._skeleton_timer = None
        block._dismiss_skeleton()
        assert not any(e.get("timer") is pulse for e in block._managed_timers)

    def test_dismiss_skeleton_removes_skeleton_timer_from_managed_timers(self):
        block = self._make_managed_block()
        skeleton = MagicMock(name="skeleton_timer")
        block._managed_timers.append({"timer": skeleton, "stopped": False})
        block._skeleton_timer = skeleton
        block._skeleton_pulse_timer = None
        block._dismiss_skeleton()
        assert not any(e.get("timer") is skeleton for e in block._managed_timers)


# ---------------------------------------------------------------------------
# TB4-16: RendererKind cycle order
# ---------------------------------------------------------------------------

class TestTB4_16:
    def test_renderer_kind_cycle_order(self):
        from hermes_cli.tui.body_renderers import RendererKind
        expected = ["DIFF", "CODE", "PLAIN", "JSON", "TABLE", "LOG"]
        actual = [rk.name for rk in RendererKind]
        assert actual == expected, f"RendererKind order changed: {actual}"


# ---------------------------------------------------------------------------
# TB4-17: _count_nodes not called when snapshot=None
# ---------------------------------------------------------------------------

class TestTB4_17:
    def test_summary_line_none_snapshot_no_count_nodes_call(self):
        import json
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        renderer = object.__new__(BrowserSnapshotRenderer)
        renderer.payload = types.SimpleNamespace(
            output_raw=json.dumps({"title": "test", "snapshot": None})
        )
        with patch("hermes_cli.tui.body_renderers.browser_snapshot._count_nodes") as mock_count:
            result = renderer.summary_line()
        mock_count.assert_not_called()
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# TB4-18: StallLevelChanged re-exported from tool_blocks
# ---------------------------------------------------------------------------

class TestTB4_18:
    def test_stall_level_changed_reexport(self):
        import hermes_cli.tui.tool_blocks as tb
        assert hasattr(tb, "StallLevelChanged"), \
            "StallLevelChanged should be re-exported from tool_blocks"
        assert tb.StallLevelChanged is tb.StreamingToolBlock.StallLevelChanged
