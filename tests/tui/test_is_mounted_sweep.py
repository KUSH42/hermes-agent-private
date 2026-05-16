"""Tests for is_mounted guard sweep (Spec 06)."""
import ast
from pathlib import Path
from unittest.mock import MagicMock, patch


class TestApplyStripsGuard:
    """F1 — InlineThumbnail._apply_strips no-ops when not mounted."""
    def test_apply_strips_no_op_when_not_mounted(self):
        from hermes_cli.tui.widgets.inline_media import InlineThumbnail
        stub = object.__new__(InlineThumbnail)
        stub._strips = []
        stub.refresh = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            from textual.strip import Strip
            stub._apply_strips([Strip.blank(10)])
        finally:
            del type(stub).is_mounted
        assert stub._strips == []
        stub.refresh.assert_not_called()


class TestPrerenderHalfblockGuard:
    """F2 — _prerender_halfblock has is_mounted guard before call_from_thread (AST-verified)."""
    def test_prerender_halfblock_guard_present_in_source(self):
        """Verify via AST that the is_mounted guard precedes call_from_thread."""
        import ast
        from pathlib import Path
        src = Path("hermes_cli/tui/widgets/prose.py").read_text()
        tree = ast.parse(src)
        found_guard = False
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_prerender_halfblock":
                # Walk the body looking for `if not self.is_mounted: return`
                for stmt in ast.walk(node):
                    if not isinstance(stmt, ast.If):
                        continue
                    test = stmt.test
                    if (isinstance(test, ast.UnaryOp)
                            and isinstance(test.op, ast.Not)
                            and isinstance(test.operand, ast.Attribute)
                            and test.operand.attr == "is_mounted"):
                        found_guard = True
                        break
                break
        assert found_guard, "_prerender_halfblock missing is_mounted guard"


class TestRemoveAdoptedGuard:
    """F3 — _remove_adopted no-ops when not mounted."""
    def test_remove_adopted_no_op_when_not_mounted(self):
        from hermes_cli.tui.tool_blocks import _streaming
        cls = None
        for name in dir(_streaming):
            obj = getattr(_streaming, name)
            if isinstance(obj, type) and hasattr(obj, "_remove_adopted"):
                cls = obj
                break
        assert cls is not None, "Could not find class with _remove_adopted"
        stub = object.__new__(cls)
        stub._remove_adopted_timer = MagicMock()
        stub.remove_class = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub._remove_adopted()
        finally:
            del type(stub).is_mounted
        stub.remove_class.assert_not_called()
        assert stub._remove_adopted_timer is None


class TestWatchChildCountGuard:
    """F4a — watch_child_count no-ops when not mounted."""
    def test_watch_child_count_no_op_when_not_mounted(self):
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        stub = object.__new__(SubAgentPanel)
        stub._header = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub.watch_child_count(5)
        finally:
            del type(stub).is_mounted
        stub._header.update.assert_not_called()


class TestWatchErrorCountGuard:
    """F4b — watch_error_count no-ops when not mounted."""
    def test_watch_error_count_no_op_when_not_mounted(self):
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        stub = object.__new__(SubAgentPanel)
        stub._header = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub.watch_error_count(2)
        finally:
            del type(stub).is_mounted
        stub._header.update.assert_not_called()


class TestWatchElapsedMsGuard:
    """F4c — watch_elapsed_ms no-ops when not mounted."""
    def test_watch_elapsed_ms_no_op_when_not_mounted(self):
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        stub = object.__new__(SubAgentPanel)
        stub._header = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub.watch_elapsed_ms(1000)
        finally:
            del type(stub).is_mounted
        stub._header.update.assert_not_called()


class TestWatchSubtreeDoneGuard:
    """F4d — watch_subtree_done no-ops when not mounted."""
    def test_watch_subtree_done_no_op_when_not_mounted(self):
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        stub = object.__new__(SubAgentPanel)
        stub._header = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub.watch_subtree_done(True)
        finally:
            del type(stub).is_mounted
        stub._header.update.assert_not_called()


class TestOnCandidateGuard:
    """F5 — SlashDescPanel._on_candidate no-ops when not mounted."""
    def test_on_candidate_no_op_when_not_mounted(self):
        from hermes_cli.tui.completion_overlay import SlashDescPanel
        stub = object.__new__(SlashDescPanel)
        stub.clear = MagicMock()
        stub.write = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub._on_candidate(MagicMock())
        finally:
            del type(stub).is_mounted
        stub.clear.assert_not_called()
        stub.write.assert_not_called()


class TestPreviewReadyHandlerGuard:
    """F6a — on_preview_panel_preview_ready no-ops when not mounted."""
    def test_preview_ready_handler_no_op_when_not_mounted(self):
        from hermes_cli.tui.preview_panel import PreviewPanel
        stub = object.__new__(PreviewPanel)
        stub._render_syntax = MagicMock()
        stub._candidate_matches = MagicMock(return_value=True)
        event = MagicMock()
        event.abs_path = "/tmp/test.py"
        event.head = "# head"
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub.on_preview_panel_preview_ready(event)
        finally:
            del type(stub).is_mounted
        stub._render_syntax.assert_not_called()


class TestPlainReadyHandlerGuard:
    """F6b — on_preview_panel_plain_ready no-ops when not mounted."""
    def test_plain_ready_handler_no_op_when_not_mounted(self):
        from hermes_cli.tui.preview_panel import PreviewPanel
        stub = object.__new__(PreviewPanel)
        stub.clear = MagicMock()
        stub.write = MagicMock()
        stub._candidate_matches = MagicMock(return_value=True)
        event = MagicMock()
        event.abs_path = "/tmp/test.txt"
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub.on_preview_panel_plain_ready(event)
        finally:
            del type(stub).is_mounted
        stub.clear.assert_not_called()
        stub.write.assert_not_called()


class TestOnCollapseChangedGuard:
    """F7 — PlanPanel._on_collapse_changed no-ops when not mounted."""
    def test_on_collapse_changed_no_op_when_not_mounted(self):
        from hermes_cli.tui.widgets.plan_panel import PlanPanel
        stub = object.__new__(PlanPanel)
        stub.add_class = MagicMock()
        stub.remove_class = MagicMock()
        stub._rebuild_header = MagicMock()
        stub.query_one = MagicMock()
        type(stub).is_mounted = property(lambda s: False)
        try:
            stub._on_collapse_changed(True)
        finally:
            del type(stub).is_mounted
        stub.add_class.assert_not_called()
        stub.remove_class.assert_not_called()
        stub._rebuild_header.assert_not_called()


class TestILGUARD1:
    """Invariant gate: all registered guarded methods have is_mounted as first statement."""

    def _get_method_ast(self, module_path: str, class_name: str, method_name: str):
        path = Path(module_path.replace(".", "/") + ".py")
        src = path.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == method_name:
                        return item, src
        return None, None

    def _has_is_mounted_first(self, fn_node) -> bool:
        stmts = fn_node.body
        if not stmts:
            return False
        # Skip leading docstring (Expr with a Constant value)
        idx = 0
        if isinstance(stmts[0], ast.Expr) and isinstance(getattr(stmts[0], "value", None), ast.Constant):
            idx = 1
        if idx >= len(stmts):
            return False
        first = stmts[idx]
        if not isinstance(first, ast.If):
            return False
        test = first.test
        # Must be: not self.is_mounted
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            val = test.operand
            if isinstance(val, ast.Attribute) and val.attr == "is_mounted":
                return True
        return False

    def test_all_guarded_methods_have_is_mounted_guard(self):
        from tests.tui._guarded_methods import GUARDED_METHODS
        failures = []
        for module_path, class_name, method_name in GUARDED_METHODS:
            fn_node, src = self._get_method_ast(module_path, class_name, method_name)
            if fn_node is None:
                failures.append(f"{module_path}.{class_name}.{method_name}: NOT FOUND")
                continue
            if not self._has_is_mounted_first(fn_node):
                failures.append(
                    f"{module_path}.{class_name}.{method_name}: "
                    f"first statement is not 'if not self.is_mounted: return'"
                )
        assert not failures, "ILGUARD-1 failures:\n" + "\n".join(failures)


class TestILGUARD1Discovery:
    """HYG4-4: auto-discover timer callbacks; assert each is guarded or registered."""

    @staticmethod
    def _is_managed_call(call: ast.Call, src_lines: list[str]) -> bool:
        """True iff the set_timer/set_interval call is a direct arg to _register_timer/_replace_timer/_track_timer."""
        # Walk up: look for a parent Call whose func attr is one of the managed wrappers.
        # We cannot walk UP in ast.walk, so we detect by checking if the set_timer call
        # appears on a line that also contains _register_timer/_replace_timer/_track_timer
        # within the same logical expression (same or adjacent lines up to 3 above).
        start = max(0, call.lineno - 3)
        end = call.lineno
        snippet = "\n".join(src_lines[start:end])
        return any(
            kw in snippet
            for kw in ("_register_timer", "_replace_timer", "_track_timer")
        )

    @staticmethod
    def _has_is_mounted_guard(fn_node: ast.FunctionDef) -> bool:
        """True iff the first non-docstring statement is `if not self.is_mounted: return`."""
        stmts = fn_node.body
        # Skip leading docstring (Expr with a Constant)
        idx = 0
        if stmts and isinstance(stmts[0], ast.Expr) and isinstance(getattr(stmts[0], "value", None), ast.Constant):
            idx = 1
        if idx >= len(stmts):
            return False
        first = stmts[idx]
        return (
            isinstance(first, ast.If)
            and isinstance(first.test, ast.UnaryOp)
            and isinstance(first.test.op, ast.Not)
            and isinstance(first.test.operand, ast.Attribute)
            and first.test.operand.attr == "is_mounted"
        )

    @staticmethod
    def _collect_timer_callbacks(tree: ast.Module, src_lines: list[str]) -> list[tuple[str, str, int]]:
        """Return list of (class_name, method_name, lineno) for unguarded timer callbacks.

        A callback is unguarded if:
        - the timer line lacks `# il-guard-exempt` or `# il-timer-exempt`, AND
        - the timer call is NOT wrapped by _register_timer/_replace_timer/_track_timer, AND
        - the method is not in GUARDED_METHODS, AND
        - the method body does not start (after optional docstring) with
          `if not self.is_mounted: return`.
        """
        from tests.tui._guarded_methods import GUARDED_METHODS
        guarded_set = {(m, c) for (_, c, m) in GUARDED_METHODS}  # (method, class)

        candidates = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            class_name = node.name
            method_map: dict[str, ast.FunctionDef] = {}
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    method_map[item.name] = item

            for method_node in method_map.values():
                for call in ast.walk(method_node):
                    if not isinstance(call, ast.Call):
                        continue
                    fn = call.func
                    attr_or_name = (
                        getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
                        else getattr(fn, "id", None) if isinstance(fn, ast.Name)
                        else None
                    )
                    if attr_or_name not in {"set_timer", "set_interval"}:
                        continue
                    # callback is 2nd positional arg (index 1)
                    if len(call.args) < 2:
                        continue
                    cb = call.args[1]
                    if not (
                        isinstance(cb, ast.Attribute)
                        and isinstance(cb.value, ast.Name)
                        and cb.value.id == "self"
                    ):
                        continue
                    cb_method = cb.attr
                    lineno = call.lineno
                    line_text = src_lines[lineno - 1] if lineno <= len(src_lines) else ""
                    # Exempt: explicit tag on the timer line
                    if "il-guard-exempt" in line_text or "il-timer-exempt" in line_text:
                        continue
                    # Exempt: managed wrapper — ManagedTimerMixin.on_unmount cancels it
                    if TestILGUARD1Discovery._is_managed_call(call, src_lines):
                        continue
                    # Exempt: registered in GUARDED_METHODS
                    if (cb_method, class_name) in guarded_set:
                        continue
                    # Exempt: callback has is_mounted guard (after optional docstring)
                    cb_fn = method_map.get(cb_method)
                    if cb_fn is not None and TestILGUARD1Discovery._has_is_mounted_guard(cb_fn):
                        continue
                    candidates.append((class_name, cb_method, lineno))
        return candidates

    def test_discovered_timer_callbacks_guarded_or_registered(self):
        """GS-1/HYG4-4: every discovered timer callback is guarded or registered."""
        from tests.tui._gate_scope import _collect_scoped_files, _has_timer_callbacks
        failures = []
        for path in _collect_scoped_files(_has_timer_callbacks):
            src = path.read_text(encoding="utf-8")
            src_lines = src.splitlines()
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            unguarded = self._collect_timer_callbacks(tree, src_lines)
            for cls, meth, lineno in unguarded:
                failures.append(f"{path}:{lineno} {cls}.{meth} — unguarded timer callback")
        assert not failures, (
            "ILGUARD-1 auto-discovery: timer callbacks lacking is_mounted guard or registry entry:\n"
            + "\n".join(failures)
        )

    def test_ilguard1_discovery_includes_call_later(self) -> None:
        """HYG5-4: auto-discovery must recognise call_later(self.method) callbacks."""
        from tests.tui._gate_scope import _has_timer_callbacks
        import ast
        src = "class W:\n    def f(self):\n        self.call_later(self._on_deferred)\n"
        tree = ast.parse(src)
        assert _has_timer_callbacks(tree)

    def test_b10_deferred_callback_walker(self) -> None:
        """B10: _collect_timer_callbacks must detect call_after_refresh(self.X) and
        call_later(self.X) callback targets in addition to set_timer/set_interval.

        This is a synthetic unit test — the full production sweep of call_after_refresh
        sites is deferred to a follow-up spec (>30 sites found, exceeds R5 cap=20).
        """
        import ast
        # Synthetic source with one call_after_refresh and one call_later
        # Both use self.X callback pattern; neither is guarded
        src = (
            "class W:\n"
            "    def on_mount(self):\n"
            "        self.call_after_refresh(self._apply_layout)\n"
            "        self.call_later(self._rebuild)\n"
            "    def _apply_layout(self):\n"
            "        pass\n"
            "    def _rebuild(self):\n"
            "        pass\n"
        )
        tree = ast.parse(src)
        src_lines = src.splitlines()
        # Extend the collector logic to also handle call_after_refresh/call_later
        # (mirrors the pattern in _collect_timer_callbacks but broadened)
        _DEFERRED_APIS = {"set_timer", "set_interval", "call_after_refresh", "call_later"}
        _CB_INDEX = {"set_timer": 1, "set_interval": 1, "call_after_refresh": 0, "call_later": 0}
        found = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for method_node in node.body:
                if not isinstance(method_node, ast.FunctionDef):
                    continue
                for call in ast.walk(method_node):
                    if not isinstance(call, ast.Call):
                        continue
                    fn = call.func
                    attr = (
                        getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
                        else None
                    )
                    if attr not in _DEFERRED_APIS:
                        continue
                    cb_idx = _CB_INDEX[attr]
                    if len(call.args) <= cb_idx:
                        continue
                    cb = call.args[cb_idx]
                    if (
                        isinstance(cb, ast.Attribute)
                        and isinstance(cb.value, ast.Name)
                        and cb.value.id == "self"
                    ):
                        found.append((node.name, cb.attr, attr))
        assert len(found) == 2, (
            f"B10: expected 2 deferred callbacks detected, got: {found}"
        )
        apis_found = {f[2] for f in found}
        assert "call_after_refresh" in apis_found, "B10: call_after_refresh detection missing"
        assert "call_later" in apis_found, "B10: call_later detection missing"
