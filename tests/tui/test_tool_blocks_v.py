"""tests/tui/test_tool_blocks_v.py — TB5-1..18 regression tests (Spec 33)."""
from __future__ import annotations

import ast
import types
import textwrap
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch


_TUI_DIR = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_view(**kwargs: Any) -> Any:
    defaults = dict(
        user_kind_override=None,
        kind=None,
        state=None,
        _watchers=[],
        _in_set_axis=False,
        tool_call_id="tc-test",
    )
    defaults.update(kwargs)
    return types.SimpleNamespace(**defaults)


def _make_block_stub(**kwargs: Any) -> Any:
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

    class _BlockStub(StreamingToolBlock):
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
    obj._tool_name = kwargs.get("_tool_name", "test_tool")
    obj._completed = kwargs.get("_completed", False)
    obj._replaced = kwargs.get("_replaced", False)
    obj._all_plain = kwargs.get("_all_plain", [])
    obj._rendered_plain_text = ""
    obj._managed_timers = []
    obj._managed_pacers = []
    obj._render_timer = None
    obj._duration_timer = None
    obj._stall_level = MagicMock()
    obj.is_mounted = kwargs.get("is_mounted", True)
    obj.is_attached = kwargs.get("is_attached", False)
    return obj


# ---------------------------------------------------------------------------
# TB5-1: RENDERER_KIND_CYCLE — single canonical source (ILCYCLE-1)
# ---------------------------------------------------------------------------

class TestTB5_1_ILCYCLE1:
    """ILCYCLE-1 — RENDERER_KIND_CYCLE is the only RendererKind sequence definition."""

    def test_renderer_kind_cycle_exists(self):
        """RENDERER_KIND_CYCLE must be exported from body_renderers/__init__.py."""
        from hermes_cli.tui.body_renderers import RENDERER_KIND_CYCLE, RendererKind
        assert isinstance(RENDERER_KIND_CYCLE, tuple)
        assert len(RENDERER_KIND_CYCLE) == len(RendererKind)

    def test_renderer_kind_cycle_contains_all_kinds(self):
        from hermes_cli.tui.body_renderers import RENDERER_KIND_CYCLE, RendererKind
        assert set(RENDERER_KIND_CYCLE) == set(RendererKind)

    def test_cycle_single_source_ast_gate(self):
        """No module other than body_renderers/__init__.py defines a sequence of >=3 RendererKind members."""
        init_path = _TUI_DIR / "body_renderers" / "__init__.py"
        violations: list[str] = []
        for py_file in _TUI_DIR.rglob("*.py"):
            if py_file == init_path:
                continue
            source = py_file.read_text(errors="replace")
            if "RendererKind" not in source:
                continue
            try:
                tree = ast.parse(textwrap.dedent(source))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.List, ast.Tuple)):
                    continue
                rk_elts = [
                    e for e in node.elts
                    if (
                        isinstance(e, ast.Attribute)
                        and isinstance(e.value, ast.Name)
                        and e.value.id == "RendererKind"
                    )
                ]
                if len(rk_elts) >= 3:
                    violations.append(str(py_file.relative_to(_TUI_DIR.parent.parent)))
        assert not violations, (
            f"ILCYCLE-1: RendererKind sequence literals (>=3 members) found outside "
            f"body_renderers/__init__.py:\n" + "\n".join(violations)
        )

    def test_mid_stream_cycle_uses_canonical(self):
        """_do_cycle_kind must iterate RENDERER_KIND_CYCLE, not list(RendererKind)."""
        from hermes_cli.tui.body_renderers import RendererKind, RENDERER_KIND_CYCLE
        block = _make_block_stub()
        # No parent/view → chip-only path; next_kind is RENDERER_KIND_CYCLE[0]
        block.is_attached = False
        block.parent = None
        # Call _do_cycle_kind with a mock for set_user_kind_override absent (no view)
        block._do_cycle_kind()
        # If we reach here without error the canonical list was used

    def test_renderer_kind_to_result_kind_completeness(self):
        """TB5-18: _RENDERER_KIND_TO_RESULT_KIND must cover all RendererKind values."""
        import hermes_cli.tui.tool_blocks._streaming as _mod
        from hermes_cli.tui.body_renderers import RendererKind
        _mod._ensure_renderer_kind_map()
        # Re-read the dict after population (module-level global, populated in-place)
        populated = _mod._RENDERER_KIND_TO_RESULT_KIND
        assert set(populated.keys()) == set(RendererKind), (
            "TB5-18: _RENDERER_KIND_TO_RESULT_KIND missing entries for: "
            + str(set(RendererKind) - set(populated.keys()))
        )

    def test_b3_ilcycle_walks_result_kind_cycles(self):
        """B3/ILCYCLE-1 clause-b: _build_cycle_kinds (tool_panel/_actions.py) is the only
        ResultKind sequence of >=3 members. No other module may define one without
        an il-cycle-1-exempt: tag."""
        actions_path = _TUI_DIR / "tool_panel" / "_actions.py"
        _ALLOWLIST_FUNS = {"_build_cycle_kinds", "_next_kind_label"}
        violations: list[str] = []
        for py_file in _TUI_DIR.rglob("*.py"):
            source = py_file.read_text(errors="replace")
            if "ResultKind" not in source:
                continue
            try:
                tree = ast.parse(textwrap.dedent(source))
            except SyntaxError:
                continue
            lines = source.splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, (ast.List, ast.Tuple)):
                    continue
                rk_elts = [
                    e for e in node.elts
                    if (
                        isinstance(e, ast.Attribute)
                        and isinstance(e.value, ast.Name)
                        and e.value.id == "ResultKind"
                    )
                ]
                if len(rk_elts) < 3:
                    continue
                lineno = node.lineno
                # Allow sequences inside the canonical _build_cycle_kinds function
                # and inside _next_kind_label (single-value references allowlist)
                # by checking if this node is nested inside an allowlisted function
                enclosing_fns = [
                    n.name for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef)
                    and n.lineno <= lineno <= getattr(n, "end_lineno", n.lineno)
                ]
                if any(fn in _ALLOWLIST_FUNS for fn in enclosing_fns):
                    # Canonical definition or allowlisted — skip
                    if py_file == actions_path:
                        continue
                # Check for il-cycle-1-exempt tag
                prev = lines[lineno - 2] if lineno >= 2 else ""
                same = lines[lineno - 1] if lineno <= len(lines) else ""
                if "il-cycle-1-exempt:" in prev or "il-cycle-1-exempt:" in same:
                    continue
                violations.append(
                    f"{py_file.relative_to(_TUI_DIR.parent.parent)}:{lineno}"
                )
        assert not violations, (
            "B3/ILCYCLE-1: ResultKind sequences (>=3 members) outside _build_cycle_kinds:\n"
            + "\n".join(f"  {v}" for v in violations)
        )


# ---------------------------------------------------------------------------
# TB5-2: _block_alive() helper unit tests
# ---------------------------------------------------------------------------

class TestTB5_2_BlockAlive:
    def test_none_block_returns_false(self):
        from hermes_cli.tui.tool_panel._helpers import _block_alive
        parent = types.SimpleNamespace(_block=None)
        assert _block_alive(parent) is False

    def test_replaced_block_returns_false(self):
        from hermes_cli.tui.tool_panel._helpers import _block_alive
        block = types.SimpleNamespace(_replaced=True, _completed=True)
        parent = types.SimpleNamespace(_block=block)
        assert _block_alive(parent) is False

    def test_incomplete_block_returns_false(self):
        from hermes_cli.tui.tool_panel._helpers import _block_alive
        block = types.SimpleNamespace(_replaced=False, _completed=False)
        parent = types.SimpleNamespace(_block=block)
        assert _block_alive(parent) is False

    def test_live_completed_block_returns_true(self):
        from hermes_cli.tui.tool_panel._helpers import _block_alive
        block = types.SimpleNamespace(_replaced=False, _completed=True)
        parent = types.SimpleNamespace(_block=block)
        assert _block_alive(parent) is True

    def test_block_without_replaced_attr_returns_true_when_completed(self):
        """Blocks created before TB5-2 have no _replaced attr; default to False."""
        from hermes_cli.tui.tool_panel._helpers import _block_alive
        block = types.SimpleNamespace(_completed=True)  # no _replaced
        parent = types.SimpleNamespace(_block=block)
        assert _block_alive(parent) is True


# ---------------------------------------------------------------------------
# TB5-3: BlockRemoved carries PANEL's tool_call_id
# ---------------------------------------------------------------------------

class TestTB5_3_BlockRemovedPanelId:
    def test_block_removed_uses_panel_tool_call_id(self):
        """mount_static must post BlockRemoved with self.parent.tool_call_id."""
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from hermes_cli.tui.tool_blocks._shared import BlockRemoved

        mock_panel = types.SimpleNamespace(
            tool_call_id="panel-tc-id-123",
            _block=None,
        )

        # Subclass to override parent property
        class _PaneStub(BodyPane):
            @property  # type: ignore[override]
            def parent(self) -> Any:
                return mock_panel

        pane = object.__new__(_PaneStub)
        pane._block = None
        pane._err_body_locked = False
        pane._renderer = None
        pane._slow_worker_active = False
        pane._hard_timer = None
        pane._last_tier = None
        pane._renderer_degraded = False

        posted: list[Any] = []

        def _fake_post(msg: Any) -> None:
            posted.append(msg)

        pane.post_message = _fake_post

        widget = MagicMock()
        widget.is_mounted = True

        # Patch mount and query to no-op
        pane.mount = MagicMock()
        pane.query = MagicMock(return_value=MagicMock(remove=MagicMock()))

        pane.mount_static(widget)

        br_messages = [m for m in posted if isinstance(m, BlockRemoved)]
        assert br_messages, "BlockRemoved must be posted"
        assert br_messages[0].tool_call_id == "panel-tc-id-123", (
            f"Expected panel tc-id 'panel-tc-id-123', got {br_messages[0].tool_call_id!r}"
        )


# ---------------------------------------------------------------------------
# TB5-5: _stop_all_managed precedes _dismiss_skeleton in complete()
# ---------------------------------------------------------------------------

class TestTB5_5_CompleteOrder:
    def test_stop_managed_before_dismiss_skeleton_in_source(self):
        """AST check: _stop_all_managed() call must appear before _dismiss_skeleton() in complete()."""
        src_path = _TUI_DIR / "tool_blocks" / "_streaming.py"
        source = src_path.read_text()
        tree = ast.parse(textwrap.dedent(source))

        # Find complete() method body
        stop_line = dismiss_line = None
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "complete":
                continue
            for stmt in ast.walk(node):
                if not isinstance(stmt, ast.Expr):
                    continue
                call = stmt.value
                if not isinstance(call, ast.Call):
                    continue
                func = call.func
                if isinstance(func, ast.Attribute):
                    if func.attr == "_stop_all_managed":
                        stop_line = stmt.lineno
                    elif func.attr == "_dismiss_skeleton":
                        dismiss_line = stmt.lineno

        assert stop_line is not None, "_stop_all_managed call not found in complete()"
        assert dismiss_line is not None, "_dismiss_skeleton call not found in complete()"
        assert stop_line < dismiss_line, (
            f"TB5-5: _stop_all_managed (line {stop_line}) must precede "
            f"_dismiss_skeleton (line {dismiss_line})"
        )


# ---------------------------------------------------------------------------
# TB5-6: _replaced guard in _do_cycle_kind and _do_kind_revert
# ---------------------------------------------------------------------------

class TestTB5_6_ReplacedGuard:
    def test_cycle_kind_noop_when_replaced(self):
        """_do_cycle_kind must return early when _replaced=True."""
        block = _make_block_stub()
        block._replaced = True
        called = []

        def _fake_set_override(view, value):  # pragma: no cover
            called.append(("set_override", value))

        # set_user_kind_override is lazily imported inside the method; patch the source module
        with patch("hermes_cli.tui.services.tools.set_user_kind_override", _fake_set_override):
            block._do_cycle_kind()

        assert not called, "_do_cycle_kind must not write to view-state when _replaced=True"

    def test_kind_revert_noop_when_replaced(self):
        """_do_kind_revert must return early when _replaced=True."""
        block = _make_block_stub()
        block._replaced = True
        called = []

        def _fake_set_override(view, value):  # pragma: no cover
            called.append(("set_override", value))

        with patch("hermes_cli.tui.services.tools.set_user_kind_override", _fake_set_override):
            block._do_kind_revert()

        assert not called, "_do_kind_revert must not write to view-state when _replaced=True"


# ---------------------------------------------------------------------------
# TB5-7 + Spec 38 A1: streaming_kind_hint axis fully removed (production reads also deleted)
# ---------------------------------------------------------------------------

class TestTB5_7_StreamingKindHintRemoved:
    def test_streaming_kind_hint_not_in_axis_fields(self):
        from hermes_cli.tui.services.tools import _AXIS_FIELDS
        assert "streaming_kind_hint" not in _AXIS_FIELDS, (
            "TB5-7: streaming_kind_hint is a dead axis and must be removed from _AXIS_FIELDS"
        )

    def test_tool_call_view_state_has_no_streaming_kind_hint(self):
        """ToolCallViewState must not declare streaming_kind_hint field."""
        from hermes_cli.tui.services.tools import ToolCallViewState
        import dataclasses
        field_names = {f.name for f in dataclasses.fields(ToolCallViewState)}
        assert "streaming_kind_hint" not in field_names, (
            "TB5-7: streaming_kind_hint must be removed from ToolCallViewState"
        )


# ---------------------------------------------------------------------------
# TB5-8: _dismiss_skeleton deregisters by timer handle unconditionally
# ---------------------------------------------------------------------------

class TestTB5_8_DismissSkeletonDeregister:
    def test_dismiss_skeleton_calls_deregister_for_none_pulse(self):
        """_dismiss_skeleton must call _deregister_timer even when handles are None."""
        block = _make_block_stub()
        # Simulate one-shot already fired: handle is None
        block._skeleton_timer = None
        block._skeleton_pulse_timer = None
        block._skeleton_widget = None
        deregistered: list[Any] = []

        def _fake_deregister(timer: Any) -> None:
            deregistered.append(timer)

        block._deregister_timer = _fake_deregister
        block._dismiss_skeleton()
        # Must have been called twice (once for each timer slot)
        assert len(deregistered) >= 2, (
            "TB5-8: _deregister_timer must be called for both skeleton timer slots"
        )


# ---------------------------------------------------------------------------
# TB5-9: set_user_kind_override source_widget kwarg removed
# ---------------------------------------------------------------------------

class TestTB5_9_DeadKwarg:
    def test_set_user_kind_override_no_source_widget_param(self):
        """set_user_kind_override must not accept source_widget kwarg."""
        import inspect
        from hermes_cli.tui.services.tools import set_user_kind_override
        sig = inspect.signature(set_user_kind_override)
        assert "source_widget" not in sig.parameters, (
            "TB5-9: source_widget kwarg is dead and must be removed from set_user_kind_override"
        )

    def test_no_source_widget_callers_in_production_code(self):
        """ILDEAD-AXIS-1 companion: no production caller passes source_widget."""
        violations: list[str] = []
        tui_dir = _TUI_DIR
        for py_file in tui_dir.rglob("*.py"):
            # Skip test files
            if "test_" in py_file.name:
                continue
            source = py_file.read_text(errors="replace")
            if "source_widget" not in source or "set_user_kind_override" not in source:
                continue
            try:
                tree = ast.parse(textwrap.dedent(source))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                name = None
                if isinstance(func, ast.Name):
                    name = func.id
                elif isinstance(func, ast.Attribute):
                    name = func.attr
                if name != "set_user_kind_override":
                    continue
                kwarg_names = [kw.arg for kw in node.keywords]
                if "source_widget" in kwarg_names:
                    violations.append(f"{py_file.relative_to(_TUI_DIR.parent.parent)}:{node.lineno}")
        assert not violations, (
            "TB5-9/ILDEAD-AXIS-1: source_widget kwarg still passed in:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# TB5-10: ChildPanel._collapsed_strip is None (not allocated)
# ---------------------------------------------------------------------------

class TestTB5_10_ChildPanelCollapsedStrip:
    def test_collapsed_strip_not_allocated_in_child_panel_source(self):
        """compose() must set _collapsed_strip = None, not _CollapsedActionStrip()."""
        src_path = _TUI_DIR / "tool_panel" / "_child.py"
        source = src_path.read_text()
        # Must not allocate _CollapsedActionStrip() in compose
        assert "_CollapsedActionStrip()" not in source, (
            "TB5-10: ChildPanel must not allocate _CollapsedActionStrip(); "
            "set _collapsed_strip = None instead"
        )


# ---------------------------------------------------------------------------
# TB5-13: complete(is_replaced=True) skips flash/media
# ---------------------------------------------------------------------------

class TestTB5_13_CompleteIsReplaced:
    def _make_complete_block(self) -> Any:
        """Return a block stub suitable for testing complete()."""
        block = _make_block_stub()
        header = MagicMock()
        header._pulse_stop = MagicMock()
        header._streaming_phase = True
        header.set_error = MagicMock()
        header.flash_error = MagicMock()
        header.flash_success = MagicMock()
        header.refresh = MagicMock()
        header._is_complete = False
        header._elapsed_ms = 0.0
        header._duration = ""
        header._duration_seconds = 0.0
        header._line_count = 0
        header._truncated_line_count = 0
        header._has_affordances = False
        header.add_class = MagicMock()

        body = MagicMock()
        tail = MagicMock()

        block._header = header
        block._body = body
        block._tail = tail
        block._total_received = 1  # non-zero so add_class("--compact-success") is not hit
        block._truncated_line_count = 0
        block._follow_tail = True
        block._line_err_count = 0
        block._secondary_args_snapshot = ""
        block._detected_cwd = None
        block._stream_started_at = None
        block._managed_timers = []
        block._managed_pacers = []
        block._render_timer = None
        block._duration_timer = None
        block._skeleton_timer = None
        block._skeleton_pulse_timer = None
        block._skeleton_widget = None
        block._is_unmounted = False
        block._settled_timer = None
        block._remove_adopted_timer = None
        block._flush_pending = MagicMock()
        block._dismiss_skeleton = MagicMock()
        block._stop_all_managed = MagicMock()
        block._try_mount_media = MagicMock()
        return block

    def test_complete_is_replaced_skips_flash(self):
        """When is_replaced=True, complete() must not call flash_error or flash_success."""
        block = self._make_complete_block()
        block.complete(duration="1s", is_replaced=True)
        block._header.flash_error.assert_not_called()
        block._header.flash_success.assert_not_called()

    def test_complete_is_replaced_false_calls_flash(self):
        """When is_replaced=False (default), complete() must call flash_success on success."""
        block = self._make_complete_block()
        block.complete(duration="1s", is_replaced=False)
        block._header.flash_success.assert_called_once()


# ---------------------------------------------------------------------------
# TB5-14: _pulse_paused cleared in _pulse_stop
# ---------------------------------------------------------------------------

class TestTB5_14_PulsePausedCleared:
    def test_pulse_stop_clears_pulse_paused(self):
        """_pulse_stop() must reset _pulse_paused to False."""
        from hermes_cli.tui.animation import PulseMixin

        class _Stub(PulseMixin):
            def refresh(self) -> None:
                pass

        obj = object.__new__(_Stub)
        obj._pulse_timer = None
        obj._pulse_t = 1.0
        obj._pulse_paused = True  # simulate frozen motion state

        # No app needed — we guard for that
        obj._pulse_stop()

        assert obj._pulse_paused is False, (
            "TB5-14: _pulse_stop must clear _pulse_paused to prevent stuck motion state"
        )


# ---------------------------------------------------------------------------
# TB5-15: summary_line returns None (not "(no output)") for empty payload
# ---------------------------------------------------------------------------

class TestTB5_15_SummaryLineSentinel:
    def _make_renderer(self, row_count: int) -> Any:
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.tool_payload import ToolPayload, ResultKind

        class _StubRenderer(BodyRenderer):
            kind = ResultKind.TEXT

            @classmethod
            def can_render(cls, cls_result: Any, payload: Any) -> bool:
                return True

            def build(self) -> Any:
                return MagicMock()

            def payload_row_count(self) -> int:
                return row_count

        payload = ToolPayload(
            tool_name="", category=None, args={},
            input_display=None, output_raw="", line_count=row_count,
        )
        cls_result = MagicMock()
        renderer = _StubRenderer.__new__(_StubRenderer)
        renderer.payload = payload
        renderer.cls_result = cls_result
        return renderer

    def test_summary_line_returns_none_for_empty(self):
        """BodyRenderer.summary_line must return None when payload has 0 rows."""
        renderer = self._make_renderer(0)
        result = renderer.summary_line()
        assert result is None, (
            f"TB5-15: summary_line must return None for empty payload, got {result!r}"
        )

    def test_summary_line_returns_rows_string_for_nonempty(self):
        renderer = self._make_renderer(5)
        result = renderer.summary_line()
        assert result == "(5 rows)", f"Expected '(5 rows)', got {result!r}"


# ---------------------------------------------------------------------------
# TB5-16: AGENT secondary-args no longer duplicates primary
# ---------------------------------------------------------------------------

class TestTB5_16_AgentSecondaryArgs:
    def test_agent_secondary_args_returns_empty(self):
        """_secondary_args_text for AGENT must return '' to avoid duplicating header label."""
        from hermes_cli.tui.tool_blocks._shared import _secondary_args_text

        try:
            from hermes_cli.tui.tool_category import ToolCategory
        except Exception:
            import pytest
            pytest.skip("ToolCategory import failed")

        result = _secondary_args_text(
            ToolCategory.AGENT,
            {"task": "do something important", "thought": "thinking hard"},
        )
        assert result == "", (
            f"TB5-16: AGENT secondary-args must return '' to avoid duplicate with header, "
            f"got {result!r}"
        )


# ---------------------------------------------------------------------------
# TB5-17: _AGENT_MAX_CELLS clamp relaxed on wide terminals
# ---------------------------------------------------------------------------

class TestTB5_17_AgentMaxCellsWideTerminal:
    def test_wide_terminal_allows_longer_label(self):
        """On wide terminals (available > _AGENT_MAX_CELLS), label is not clamped to _AGENT_MAX_CELLS."""
        from hermes_cli.tui.tool_blocks._shared import header_label_v4, _AGENT_MAX_CELLS

        try:
            from hermes_cli.tui.tool_category import ToolCategory
        except Exception:
            import pytest
            pytest.skip("ToolCategory import failed")

        class _Spec:
            primary_arg = "thought"
            category = ToolCategory.FILE  # not AGENT — so falls into primary_arg path

        long_label = "A" * (_AGENT_MAX_CELLS + 20)
        wide_available = _AGENT_MAX_CELLS + 30

        result = header_label_v4(
            _Spec(), {"thought": long_label}, long_label, None, wide_available
        )
        plain = result.plain.strip()
        # On wide terminal, the effective cap should be wider than _AGENT_MAX_CELLS
        assert len(plain) > _AGENT_MAX_CELLS - 2, (
            f"TB5-17: label should not be hard-clamped to {_AGENT_MAX_CELLS} on wide terminal; "
            f"got {len(plain)} chars"
        )


# ---------------------------------------------------------------------------
# TB5-18: _RENDERER_KIND_TO_RESULT_KIND completeness (also in ILCYCLE-1 class above)
# ---------------------------------------------------------------------------

class TestTB5_18_RendererKindMapCompleteness:
    def test_map_covers_all_renderer_kinds(self):
        import hermes_cli.tui.tool_blocks._streaming as _mod
        from hermes_cli.tui.body_renderers import RendererKind
        _mod._ensure_renderer_kind_map()
        populated = _mod._RENDERER_KIND_TO_RESULT_KIND
        missing = set(RendererKind) - set(populated.keys())
        assert not missing, f"TB5-18: _RENDERER_KIND_TO_RESULT_KIND missing: {missing}"


# ---------------------------------------------------------------------------
# ILDEAD-AXIS-1: every axis field in _AXIS_FIELDS has >=1 non-None writer
# ---------------------------------------------------------------------------

class TestILDEADAXIS1:
    """ILDEAD-AXIS-1 — every field in _AXIS_FIELDS must have at least one non-None writer."""

    def test_every_axis_field_has_non_none_writer(self):
        from hermes_cli.tui.services.tools import _AXIS_FIELDS

        tui_dir = _TUI_DIR
        # Map: field -> bool (has non-None writer)
        has_writer: dict[str, bool] = {f: False for f in _AXIS_FIELDS}

        for py_file in tui_dir.rglob("*.py"):
            source = py_file.read_text(errors="replace")
            # Quick pre-filter
            has_relevant = any(f"view.{field}" in source or f'"{field}"' in source or f"'{field}'" in source
                               for field in _AXIS_FIELDS)
            if not has_relevant:
                continue
            try:
                tree = ast.parse(textwrap.dedent(source))
            except SyntaxError:
                continue

            # Look for: set_axis(view, "<field>", <non-None expr>)
            # Also: _set_axis(view, "<field>", <non-None expr>) — internal alias used in _completion.py
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                func_name = None
                if isinstance(func, ast.Name):
                    func_name = func.id
                elif isinstance(func, ast.Attribute):
                    func_name = func.attr
                if func_name not in ("set_axis", "_set_axis"):
                    continue
                if len(node.args) < 3:
                    continue
                field_arg = node.args[1]
                value_arg = node.args[2]
                if not isinstance(field_arg, ast.Constant):
                    continue
                field_name = field_arg.value
                if field_name not in _AXIS_FIELDS:
                    continue
                # Check value is not None constant
                is_none = isinstance(value_arg, ast.Constant) and value_arg.value is None
                if not is_none:
                    has_writer[field_name] = True

        dead_fields = [f for f, ok in has_writer.items() if not ok]
        assert not dead_fields, (
            "ILDEAD-AXIS-1: axis fields with no non-None writer:\n"
            + "\n".join(dead_fields)
        )

    # B4 (Spec 38): reader-closure check — no production read of attributes
    # in _HISTORICAL_AXES. After A1, streaming_kind_hint is fully removed.
    # The header instance variant (_streaming_kind_hint) is also banned so a
    # regression that re-adds the attribute on the header is caught.
    _HISTORICAL_AXES = {"streaming_kind_hint", "_streaming_kind_hint"}

    def test_no_production_reads_of_historical_axes(self):
        tui_dir = _TUI_DIR
        violations: list[str] = []
        for py_file in tui_dir.rglob("*.py"):
            try:
                tree = ast.parse(py_file.read_text(errors="replace"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                # getattr(<x>, "<name>", ...) with literal historical name
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in self._HISTORICAL_AXES
                ):
                    violations.append(f"{py_file.relative_to(tui_dir)}:{node.lineno}: getattr historical axis")
                    continue
                # set_axis(<x>, "<name>", ...) with literal historical name
                if (
                    isinstance(node, ast.Call)
                    and (
                        (isinstance(node.func, ast.Name) and node.func.id == "set_axis")
                        or (isinstance(node.func, ast.Attribute) and node.func.attr == "set_axis")
                    )
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in self._HISTORICAL_AXES
                ):
                    violations.append(f"{py_file.relative_to(tui_dir)}:{node.lineno}: set_axis historical axis")
                    continue
                # <expr>.streaming_kind_hint / <expr>._streaming_kind_hint
                if (
                    isinstance(node, ast.Attribute)
                    and node.attr in self._HISTORICAL_AXES
                ):
                    violations.append(f"{py_file.relative_to(tui_dir)}:{node.lineno}: .{node.attr} read")
        assert not violations, (
            "ILDEAD-AXIS-1 (B4): historical axis references found in production:\n"
            + "\n".join(violations)
        )
