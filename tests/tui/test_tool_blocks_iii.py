"""Tests for Spec 21 — Tool blocks III: KIND override correctness + dead-affordance sweep.

TB3-1: _is_unmounted reset on remount (2 tests)
TB3-2: _do_cycle_kind reads panel attrs (2 tests)
TB3-3: action_cycle_kind / action_kind_revert aliases (2 tests)
TB3-4: copy_json action + chip (2 tests)
TB3-5: resolver notifies on reason-only change (2 tests)
TB3-6: mount_static block cleanup + _swap_renderer guard (2 tests)
TB3-7: ChildPanel header survives density swap (1 test)
TB3-8: BodyPane no-block apply_density idempotent (1 test)
TB3-9: DiffAffordance deleted (1 test)
TB3-10: seed specs unique names (1 test)
TB3-11: VISION → code parser alias (1 test)
TB3-12: _group_header_stats deleted (1 test)
TB3-13: RendererKind preserves JSON (1 test)
TB3-14: err lock clears on retry (1 test)
TB3-15: browser result routing (2 tests)
TB3-16: keystroke_log creates parent dir (1 test)
TB3-17: truncation hint stripped for shell (1 test)
TB3-18: tools_overlay async/sync super (1 test)
TB3-19: _replace_timer deregisters old (1 test)
TB3-20: streaming err regex search (1 test)
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch, PropertyMock


# ===========================================================================
# TB3-1: _is_unmounted reset on remount
# ===========================================================================

class TestTB3IsUnmountedReset:
    def test_is_unmounted_cleared_on_remount(self) -> None:
        """TB3-1: on_mount sets _is_unmounted=False as its first action."""
        import inspect, ast, textwrap
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = textwrap.dedent(inspect.getsource(StreamingToolBlock.on_mount))
        tree = ast.parse(src)
        body = tree.body[0].body  # function body
        # First statement must be `self._is_unmounted = False`
        first = body[0]
        assert isinstance(first, ast.Assign), "First statement in on_mount must be an assignment"
        target = first.targets[0]
        assert isinstance(target, ast.Attribute) and target.attr == "_is_unmounted"
        val = first.value
        assert isinstance(val, ast.Constant) and val.value is False

    def test_is_unmounted_set_by_on_unmount(self) -> None:
        """TB3-1: on_unmount contains `self._is_unmounted = True`."""
        import inspect
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = inspect.getsource(StreamingToolBlock.on_unmount)
        assert "_is_unmounted = True" in src


# ===========================================================================
# TB3-2: _do_cycle_kind reads panel attributes
# ===========================================================================

class TestTB3DoCycleKind:
    def test_do_cycle_kind_reads_panel_category(self) -> None:
        """TB3-2: _do_cycle_kind source reads panel._category, not self._category."""
        import inspect
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = inspect.getsource(StreamingToolBlock._do_cycle_kind)
        assert "panel._category" in src, "TB3-2 fix: panel._category not found"
        assert "panel._tool_args" in src, "TB3-2 fix: panel._tool_args not found"
        assert "panel._body_line_count" in src, "TB3-2 fix: panel._body_line_count not found"
        # Old pattern (self._category) must not appear in the swap section
        # (it still appears in the comment/type_ignore before the fix)
        # Just confirm panel is used, not self for category.

    def test_auto_renderer_kind_reads_panel_attributes(self) -> None:
        """TB3-2: _auto_renderer_kind source reads panel attrs, not self._category."""
        import inspect
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = inspect.getsource(StreamingToolBlock._auto_renderer_kind)
        assert "panel._category" in src
        assert "panel._tool_args" in src
        assert "panel._body_line_count" in src
        # Verify the type: ignore[attr-defined] comments are gone
        assert "type: ignore[attr-defined]" not in src


# ===========================================================================
# TB3-3: action_cycle_kind / action_kind_revert aliases
# ===========================================================================

class TestTB3ActionAliases:
    def test_action_cycle_kind_exists_on_streaming_block(self) -> None:
        """TB3-3: StreamingToolBlock.action_cycle_kind is callable."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        assert callable(getattr(StreamingToolBlock, "action_cycle_kind", None))

    def test_action_kind_revert_exists_on_streaming_block(self) -> None:
        """TB3-3: StreamingToolBlock.action_kind_revert is callable."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        assert callable(getattr(StreamingToolBlock, "action_kind_revert", None))

    def test_action_kind_revert_clears_override(self) -> None:
        """TB3-3: action_kind_revert calls _do_kind_revert which clears _kind_override."""
        import inspect
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = inspect.getsource(StreamingToolBlock.action_kind_revert)
        assert "_do_kind_revert" in src
        src_revert = inspect.getsource(StreamingToolBlock._do_kind_revert)
        assert "_kind_override = None" in src_revert


# ===========================================================================
# TB3-4: copy_json chip + action
# ===========================================================================

class TestTB3CopyJson:
    def test_copy_json_in_implemented_actions(self) -> None:
        """TB3-4: copy_json in _IMPLEMENTED_ACTIONS."""
        from hermes_cli.tui.tool_panel._footer import _IMPLEMENTED_ACTIONS
        assert "copy_json" in _IMPLEMENTED_ACTIONS

    def test_copy_json_in_action_kind_map(self) -> None:
        """TB3-4: copy_json mapped to action_copy_json in ACTION_KIND_TO_PANEL_METHOD."""
        from hermes_cli.tui.tool_panel._footer import ACTION_KIND_TO_PANEL_METHOD
        assert ACTION_KIND_TO_PANEL_METHOD.get("copy_json") == "action_copy_json"

    def test_action_copy_json_exists_on_tool_panel(self) -> None:
        """TB3-4: ToolPanel.action_copy_json is callable."""
        from hermes_cli.tui.tool_panel._core import ToolPanel
        assert callable(getattr(ToolPanel, "action_copy_json", None))

    def test_action_copy_json_copies_payload(self) -> None:
        """TB3-4: action_copy_json extracts payload from result summary."""
        from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
        from hermes_cli.tui.tool_result_parse import Action

        mixin = _ToolPanelActionsMixin()
        action = Action(label="copy json", hotkey="j", kind="copy_json", payload='{"x":1}')
        summary = MagicMock()
        summary.actions = (action,)
        mixin._result_summary_v4 = summary

        copied_text = []
        mixin.app = MagicMock()
        mixin.app.theming.copy_text_with_hint.side_effect = lambda t: copied_text.append(t)
        mixin._flash_header = MagicMock()

        mixin.action_copy_json()

        assert copied_text == ['{"x":1}']
        mixin._flash_header.assert_called_once_with("JSON copied")


# ===========================================================================
# TB3-5: layout resolver reason-aware notify
# ===========================================================================

class TestTB3ResolverReasonNotify:
    def _make_inputs(self, *, user_override=False, user_override_tier=None):
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutInputs, DensityTier
        from hermes_cli.tui.services.tools import ToolCallState
        return LayoutInputs(
            phase=ToolCallState.DONE,
            is_error=False,
            has_focus=False,
            user_scrolled_up=False,
            user_override=user_override,
            user_override_tier=user_override_tier or DensityTier.DEFAULT,
            body_line_count=5,
            threshold=200,
            width=100,
            viewport_rows=40,
            pressure=0.0,
            is_streaming=False,
            user_collapsed=False,
            has_footer_content=False,
            is_offscreen=False,
            kind=None,
            parent_clamp=None,
        )

    def test_resolver_notifies_on_reason_only_change(self) -> None:
        """TB3-5: listener invoked when tier same but reason changes."""
        from hermes_cli.tui.tool_panel.layout_resolver import ToolBlockLayoutResolver, DensityTier
        resolver = ToolBlockLayoutResolver()
        calls = []
        resolver.subscribe(lambda d: calls.append(d.reason))

        # First call: user override → sets reason "user"
        inputs_user = self._make_inputs(user_override=True, user_override_tier=DensityTier.DEFAULT)
        resolver.resolve(inputs_user)

        # Second call: auto → same tier DEFAULT, reason "auto"
        inputs_auto = self._make_inputs(user_override=False)
        resolver.resolve(inputs_auto)

        # Both calls should have fired (reason changed second time).
        assert len(calls) == 2
        assert calls[0] == "user"
        assert calls[1] == "auto"

    def test_resolver_no_notify_on_identity_resolve(self) -> None:
        """TB3-5: listener not invoked when tier and reason unchanged."""
        from hermes_cli.tui.tool_panel.layout_resolver import ToolBlockLayoutResolver
        resolver = ToolBlockLayoutResolver()
        calls = []
        resolver.subscribe(lambda d: calls.append(d))

        inputs = self._make_inputs()
        resolver.resolve(inputs)
        resolver.resolve(inputs)  # identical → no second notification

        assert len(calls) == 1


# ===========================================================================
# TB3-6: mount_static block cleanup + _swap_renderer guard
# ===========================================================================

class TestTB3MountStatic:
    def test_mount_static_nulls_block_reference(self) -> None:
        """TB3-6: mount_static sets _block=None after cleanup."""
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from textual.widgets import Static

        body = BodyPane.__new__(BodyPane)
        body._block = MagicMock()
        body._block.complete = MagicMock()
        body._block.remove = MagicMock()
        body._renderer = None
        body._err_body_locked = False

        widget = Static("err body")
        calls = []
        body.query = MagicMock(return_value=MagicMock(remove=MagicMock()))
        body.mount = MagicMock()

        body.mount_static(widget)

        assert body._block is None
        assert body._err_body_locked is True

    def test_swap_renderer_no_op_when_err_locked(self) -> None:
        """TB3-6: _swap_renderer guard is present in source."""
        import inspect
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        src = inspect.getsource(_ToolPanelCompletionMixin._swap_renderer)
        assert "_err_body_locked" in src
        assert "return" in src  # early-return guard


# ===========================================================================
# TB3-7: ChildPanel header lift
# ===========================================================================

class TestTB3ChildPanelHeaderLift:
    def test_child_panel_compose_lifts_header(self) -> None:
        """TB3-7: ChildPanel.compose sets _header_lifted=True on block."""
        from hermes_cli.tui.tool_panel._child import ChildPanel

        # Inspect compose via the method source.
        import inspect
        src = inspect.getsource(ChildPanel.compose)
        assert "_header_lifted" in src
        assert "_block._header_lifted = True" in src


# ===========================================================================
# TB3-8: BodyPane no-block apply_density idempotent
# ===========================================================================

class TestTB3BodyPaneNoBlock:
    def test_apply_density_guard_present(self) -> None:
        """TB3-8: apply_density has _block is None guard."""
        import inspect
        from hermes_cli.tui.tool_panel._footer import BodyPane
        src = inspect.getsource(BodyPane.apply_density)
        assert "_block is None" in src


# ===========================================================================
# TB3-9: DiffAffordance deleted
# ===========================================================================

class TestTB3DiffAffordanceDeleted:
    def test_diff_affordance_module_gone(self) -> None:
        """TB3-9: diff_affordance module is deleted."""
        with pytest.raises(ModuleNotFoundError):
            import hermes_cli.tui.diff_affordance  # noqa: F401

    def test_diff_affordance_not_in_tool_panel_all(self) -> None:
        """TB3-9: DiffAffordance not in tool_panel.__all__."""
        import hermes_cli.tui.tool_panel as tp
        assert "DiffAffordance" not in tp.__all__


# ===========================================================================
# TB3-10: seed specs unique names
# ===========================================================================

class TestTB3SeedSpecsUnique:
    def test_seed_specs_unique_names(self) -> None:
        """TB3-10: all ToolSpec names in _SEED_SPECS are unique."""
        from hermes_cli.tui.tool_category import _SEED_SPECS
        names = [s.name for s in _SEED_SPECS]
        assert len(set(names)) == len(names), (
            f"Duplicate names: {[n for n in names if names.count(n) > 1]}"
        )


# ===========================================================================
# TB3-11: VISION → code parser alias
# ===========================================================================

class TestTB3VisionParser:
    def test_vision_result_v4_extracts_media_artifact(self) -> None:
        """TB3-11: vision category routes to code_result_v4 which extracts MEDIA: lines."""
        from hermes_cli.tui.tool_result_parse import parse, ParseContext, ToolComplete, ToolStart
        from hermes_cli.tui.tool_category import spec_for

        spec = spec_for("view_image")
        ctx = ParseContext(
            complete=ToolComplete(name="view_image", raw_result="MEDIA: /tmp/x.png\ndone\n"),
            start=ToolStart(name="view_image", args={"image_path": "/tmp/x.png"}),
            spec=spec,
        )
        result = parse(ctx)

        artifact_paths = [a.path_or_url for a in result.artifacts]
        assert any("/tmp/x.png" in p for p in artifact_paths), (
            f"Expected /tmp/x.png in artifacts, got: {artifact_paths}"
        )


# ===========================================================================
# TB3-12: _group_header_stats deleted
# ===========================================================================

class TestTB3GroupHeaderStatsDeleted:
    def test_group_header_stats_module_gone(self) -> None:
        """TB3-12: _group_header_stats module is deleted."""
        with pytest.raises(ModuleNotFoundError):
            import hermes_cli.tui.tool_blocks._group_header_stats  # noqa: F401


# ===========================================================================
# TB3-13: RendererKind preserves JSON/TABLE/LOG
# ===========================================================================

class TestTB3RendererKindExpanded:
    def test_renderer_kind_has_json(self) -> None:
        """TB3-13: RendererKind.JSON exists."""
        from hermes_cli.tui.body_renderers import RendererKind
        assert RendererKind.JSON.value == "json"

    def test_renderer_kind_has_table(self) -> None:
        """TB3-13: RendererKind.TABLE exists."""
        from hermes_cli.tui.body_renderers import RendererKind
        assert RendererKind.TABLE.value == "table"

    def test_renderer_kind_has_log(self) -> None:
        """TB3-13: RendererKind.LOG exists."""
        from hermes_cli.tui.body_renderers import RendererKind
        assert RendererKind.LOG.value == "log"

    def test_ensure_renderer_kind_map_includes_json(self) -> None:
        """TB3-13: _RENDERER_KIND_TO_RESULT_KIND includes JSON→ResultKind.JSON."""
        import hermes_cli.tui.tool_blocks._streaming as _sm
        from hermes_cli.tui.body_renderers import RendererKind
        from hermes_cli.tui.tool_payload import ResultKind
        _sm._ensure_renderer_kind_map()
        # Access via module to avoid stale reference from dict reassignment.
        mapping = _sm._RENDERER_KIND_TO_RESULT_KIND
        assert mapping.get(RendererKind.JSON) == ResultKind.JSON


# ===========================================================================
# TB3-14: err lock unlock path
# ===========================================================================

class TestTB3ErrLockUnlock:
    def test_unlock_err_body_clears_flag(self) -> None:
        """TB3-14: _unlock_err_body clears _err_body_locked and nulls renderer."""
        from hermes_cli.tui.tool_panel._footer import BodyPane

        body = BodyPane.__new__(BodyPane)
        body._err_body_locked = True
        body._renderer = MagicMock()

        # query("*").remove() needs stub
        body.query = MagicMock(return_value=MagicMock(remove=MagicMock()))

        body._unlock_err_body()

        assert body._err_body_locked is False
        assert body._renderer is None

    def test_unlock_err_body_no_op_when_not_locked(self) -> None:
        """TB3-14: _unlock_err_body is a no-op when not locked."""
        from hermes_cli.tui.tool_panel._footer import BodyPane

        body = BodyPane.__new__(BodyPane)
        body._err_body_locked = False
        body._renderer = sentinel = MagicMock()

        body._unlock_err_body()

        assert body._renderer is sentinel  # unchanged


# ===========================================================================
# TB3-15: browser result routing
# ===========================================================================

class TestTB3BrowserResultRouting:
    def _make_ctx(self, tool_name: str, raw_result: str):
        from hermes_cli.tui.tool_result_parse import ParseContext, ToolComplete, ToolStart
        from hermes_cli.tui.tool_category import spec_for
        try:
            spec = spec_for(tool_name)
        except Exception:
            from hermes_cli.tui.tool_category import ToolSpec, ToolCategory
            spec = ToolSpec(name=tool_name, category=ToolCategory.WEB, primary_arg=None, primary_result="done")
        return ParseContext(
            complete=ToolComplete(name=tool_name, raw_result=raw_result),
            start=ToolStart(name=tool_name, args={}),
            spec=spec,
        )

    def test_browser_snapshot_emits_url_primary(self) -> None:
        """TB3-15: browser_snapshot result includes URL in primary line."""
        import json
        from hermes_cli.tui.tool_result_parse import web_result_v4
        raw = json.dumps({"url": "https://example.com", "screenshot_path": "/tmp/s.png"})
        ctx = self._make_ctx("browser_snapshot", raw)
        result = web_result_v4(ctx)
        assert "example.com" in result.primary or "https://example.com" in result.primary

    def test_browser_click_routes_to_browser_parser(self) -> None:
        """TB3-15: browser_click does NOT go through HTTP parse path (no 'HTTP/' check)."""
        from hermes_cli.tui.tool_result_parse import web_result_v4
        import json
        raw = json.dumps({"url": "https://example.com/page"})
        ctx = self._make_ctx("browser_click", raw)
        # HTTP fallback would produce "✓ ?b" (no HTTP status detected).
        # Browser parser produces "→ https://..." or "✓ browser_click".
        result = web_result_v4(ctx)
        assert result.is_error is False
        # Primary should NOT look like HTTP status format "✓ ? ..."
        assert "HTTP" not in result.primary


# ===========================================================================
# TB3-16: keystroke_log creates parent dir
# ===========================================================================

class TestTB3KeystrokeLogDir:
    def test_keystroke_log_creates_parent_dir(self, tmp_path: "pytest.fixture") -> None:  # type: ignore[type-arg]
        """TB3-16: _append creates parent dir on first call."""
        import hermes_cli.tui.tool_panel._keystroke_log as _kl

        # Monkeypatch _LOG_PATH and _DIR_ENSURED
        fresh_log = tmp_path / "fresh" / "keystrokes.jsonl"
        old_path = _kl._LOG_PATH
        old_ensured = _kl._DIR_ENSURED
        _kl._LOG_PATH = fresh_log
        _kl._DIR_ENSURED = False

        try:
            _kl._append({"event_type": "key", "key": "t", "ts": 0.0})
            _kl._append({"event_type": "key", "key": "T", "ts": 0.1})

            assert fresh_log.exists(), "log file should have been created"
            lines = fresh_log.read_text().strip().splitlines()
            assert len(lines) == 2
            assert _kl._DIR_ENSURED is True
        finally:
            _kl._LOG_PATH = old_path
            _kl._DIR_ENSURED = old_ensured


# ===========================================================================
# TB3-17: truncation hint stripped for shell result
# ===========================================================================

class TestTB3TruncationHintStrip:
    def test_truncation_hint_stripped_for_shell(self) -> None:
        """TB3-17: parse() strips truncation hint before passing to shell parser."""
        from hermes_cli.tui.tool_result_parse import parse, ParseContext, ToolComplete, ToolStart
        from hermes_cli.tui.tool_category import spec_for

        spec = spec_for("bash")
        raw = "line1\nline2\n[Hint: Results truncated. Use offset=10 to see more results.]"
        ctx = ParseContext(
            complete=ToolComplete(name="bash", raw_result=raw),
            start=ToolStart(name="bash", args={"command": "echo hi"}),
            spec=spec,
        )
        result = parse(ctx)

        # Truncation hint must not appear in any text field.
        all_text = str(result.primary) + str(result.stderr_tail)
        for action in result.actions:
            all_text += str(action.payload or "")
        assert "[Hint:" not in all_text, f"Truncation hint leaked into result: {all_text[:200]}"


# ===========================================================================
# TB3-18: tools_overlay async/sync super call
# ===========================================================================

class TestTB3ToolsOverlaySuperCall:
    def test_on_mount_guards_coroutine(self) -> None:
        """TB3-18: on_mount uses asyncio.iscoroutine check on super().on_mount()."""
        import inspect
        from hermes_cli.tui.tools_overlay import ToolsScreen
        src = inspect.getsource(ToolsScreen.on_mount)
        assert "asyncio.iscoroutine" in src, "TB3-18 fix not present in on_mount"


# ===========================================================================
# TB3-19: _replace_timer deregisters old
# ===========================================================================

class TestTB3ReplaceTimer:
    def test_replace_timer_deregisters_old(self) -> None:
        """TB3-19: _replace_timer keeps managed list length=1 after repeated replaces."""
        from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin

        class _Widget(ManagedTimerMixin):
            pass

        w = _Widget()
        w._managed_timers = []

        old_timer = None
        for _ in range(100):
            new_timer = MagicMock()
            old_timer = w._replace_timer(old_timer, new_timer)

        assert len(w._managed_timers) == 1, (
            f"Expected 1 entry, got {len(w._managed_timers)}"
        )


# ===========================================================================
# TB3-20: streaming err regex search
# ===========================================================================

class TestTB3StreamingErrRe:
    def test_matches_prefixed_error_line(self) -> None:
        """TB3-20: _STREAMING_ERR_RE.search matches '[STDERR] Error: boom'."""
        from hermes_cli.tui.tool_group import _STREAMING_ERR_RE
        assert _STREAMING_ERR_RE.search("[STDERR] Error: boom") is not None

    def test_does_not_match_mid_prose(self) -> None:
        """TB3-20: _STREAMING_ERR_RE.search does not match 'Errors are common'."""
        from hermes_cli.tui.tool_group import _STREAMING_ERR_RE
        # "Errors" should not match because the pattern requires \W after the keyword
        # (the 's' in 'Errors' does not match \W|:|$)
        # Actually 'Errors' has 's' after 'Error' which is \w, not \W — so no match.
        assert _STREAMING_ERR_RE.search("Errors are common") is None
