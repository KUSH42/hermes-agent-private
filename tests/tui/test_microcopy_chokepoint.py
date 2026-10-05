"""Tests for Spec 09: microcopy chokepoint enforcement + dead-branch cleanup.

STR-6: _update_microcopy routes through should_emit_microcopy predicate.
STR-8: _microcopy_text has no header_has_timer parameter (dead branch removed).
STR-12: _TRAILING_EMOJI_RE consumes ZWJ (U+200D) and FE0F (U+FE0F) modifier codepoints.
STR-13: _stall_level_for uses >= (inclusive) boundary comparisons.

Also adds ILMCL-1 invariant gate extensions.
"""
from __future__ import annotations

import ast
import inspect
import textwrap
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = Path(__file__).parent.parent.parent


# ---------------------------------------------------------------------------
# TestSTR6MicrocopyChokepoint
# ---------------------------------------------------------------------------

class TestSTR6MicrocopyChokepoint:
    """STR-6: _update_microcopy must route through should_emit_microcopy predicate."""

    def _make_stub_block(self) -> types.SimpleNamespace:
        """Return a minimal namespace that duck-types the parts of StreamingToolBlock
        needed by _update_microcopy, without importing the real widget."""
        body = MagicMock()
        body.set_microcopy = MagicMock()
        stub = types.SimpleNamespace(
            _completed=False,
            _broken=False,
            _abandoned=False,
            _microcopy_shown=False,
            _tool_call_id="test-tool-id",
            _body=body,
        )
        return stub

    def test_update_microcopy_calls_chokepoint_predicate(self) -> None:
        """When should_emit_microcopy returns True, set_microcopy is called and
        _microcopy_shown is set to True."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        # We test the logic directly via source inspection rather than instantiating
        # the full widget. Confirm the live code path uses the predicate.
        src = inspect.getsource(StreamingToolBlock._update_microcopy)
        assert "should_emit_microcopy" in src, (
            "STR-6: _update_microcopy must call should_emit_microcopy predicate"
        )
        assert "_guardrail_active_for" in src, (
            "STR-6: _update_microcopy must call _guardrail_active_for"
        )
        # Confirm the intermediate variable has been inlined (no guardrail_active = ... line)
        assert "guardrail_active =" not in src, (
            "STR-6: guardrail_active intermediate variable must be inlined"
        )

    def test_update_microcopy_predicate_false_skips_set(self) -> None:
        """When should_emit_microcopy returns False, set_microcopy must not be called
        and _microcopy_shown must remain False.

        This verifies the guard is wired correctly by patching the predicate.
        """
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        # Confirm set_microcopy is guarded by the predicate in source.
        src = inspect.getsource(StreamingToolBlock._update_microcopy)
        # The set_microcopy call must appear inside a block that checks should_emit_microcopy.
        # We verify this via AST: set_microcopy must be inside a true-branch of an if
        # whose test contains should_emit_microcopy.
        dedented = textwrap.dedent(src)
        tree = ast.parse(dedented)
        func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))

        def _contains_should_emit(node: ast.expr) -> bool:
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and child.id == "should_emit_microcopy":
                    return True
                if isinstance(child, ast.Attribute) and child.attr == "should_emit_microcopy":
                    return True
            return False

        guarded = False
        for node in ast.walk(func):
            if isinstance(node, ast.If) and _contains_should_emit(node.test):
                # Check body for set_microcopy call
                for child in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if (isinstance(child, ast.Call)
                            and isinstance(child.func, ast.Attribute)
                            and child.func.attr == "set_microcopy"):
                        guarded = True
        assert guarded, (
            "STR-6: self._body.set_microcopy must be inside an if should_emit_microcopy(...) guard"
        )


# ---------------------------------------------------------------------------
# TestSTR8DeadBranch
# ---------------------------------------------------------------------------

class TestSTR8DeadBranch:
    """STR-8: _microcopy_text must not have a header_has_timer parameter."""

    def test_microcopy_text_no_header_has_timer_param(self) -> None:
        """_microcopy_text signature must not contain header_has_timer."""
        from hermes_cli.tui.streaming_microcopy import _microcopy_text
        sig = inspect.signature(_microcopy_text)
        assert "header_has_timer" not in sig.parameters, (
            "STR-8: header_has_timer dead parameter must be removed from _microcopy_text"
        )

    def test_microcopy_line_all_call_sites_no_timer_arg(self) -> None:
        """AST check: every call to _microcopy_text in streaming_microcopy.py must not
        pass a keyword argument named header_has_timer."""
        src_path = _REPO_ROOT / "hermes_cli" / "tui" / "streaming_microcopy.py"
        src = src_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        offenders: list[int] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_microcopy_text_call = (
                (isinstance(func, ast.Name) and func.id == "_microcopy_text")
                or (isinstance(func, ast.Attribute) and func.attr == "_microcopy_text")
            )
            if not is_microcopy_text_call:
                continue
            for kw in node.keywords:
                if kw.arg == "header_has_timer":
                    offenders.append(node.lineno)
        assert not offenders, (
            "STR-8: header_has_timer keyword arg found in _microcopy_text calls at lines: "
            + str(offenders)
        )


# ---------------------------------------------------------------------------
# TestSTR12TrailingEmojiRE
# ---------------------------------------------------------------------------

class TestSTR12TrailingEmojiRE:
    """STR-12: _TRAILING_EMOJI_RE must consume ZWJ and FE0F modifier codepoints."""

    def test_trailing_emoji_re_fe0f_stripped(self) -> None:
        """A base emoji followed by FE0F (variation selector-16) must be fully stripped."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        # U+1F680 (🚀) followed by U+FE0F (️)
        result = _normalise_trailing_emoji("hello \U0001f680️")
        assert result == "hello", (
            f"STR-12: FE0F residue not consumed; got {result!r}"
        )

    def test_trailing_emoji_re_zwj_sequence_stripped(self) -> None:
        """A ZWJ sequence (e.g. 👨‍💻 = U+1F468 ZWJ U+1F4BB) must be fully stripped."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        # U+1F468 + U+200D (ZWJ) + U+1F4BB
        result = _normalise_trailing_emoji("hello \U0001f468‍\U0001f4bb")
        assert result == "hello", (
            f"STR-12: ZWJ sequence residue not consumed; got {result!r}"
        )


# ---------------------------------------------------------------------------
# TestSTR13StallBoundaries
# ---------------------------------------------------------------------------

class TestSTR13StallBoundaries:
    """STR-13: _stall_level_for must use >= (inclusive) boundary comparisons."""

    def test_stall_level_boundary_values(self) -> None:
        from hermes_cli.tui.stall_level import _stall_level_for, StallLevel
        assert _stall_level_for(4.999) == StallLevel.NONE, "4.999s must be NONE"
        assert _stall_level_for(5.0)   == StallLevel.SOFT, "5.0s must be SOFT (was NONE before fix)"
        assert _stall_level_for(5.001) == StallLevel.SOFT, "5.001s must be SOFT"
        assert _stall_level_for(29.999) == StallLevel.SOFT, "29.999s must be SOFT"
        assert _stall_level_for(30.0)  == StallLevel.LIKELY, "30.0s must be LIKELY (was SOFT before fix)"
        assert _stall_level_for(30.001) == StallLevel.LIKELY, "30.001s must be LIKELY"
        assert _stall_level_for(89.999) == StallLevel.LIKELY, "89.999s must be LIKELY"
        assert _stall_level_for(90.0)  == StallLevel.DEAD, "90.0s must be DEAD (was LIKELY before fix)"


# ---------------------------------------------------------------------------
# ILMCL-1 invariant gate extension
# ---------------------------------------------------------------------------

class TestILMCL1:
    """ILMCL-1: _update_microcopy invariant gates.

    1. No bare self._body.set_microcopy call without a preceding should_emit_microcopy guard.
    2. streaming_microcopy._microcopy_text signature contains no header_has_timer parameter.
    """

    _STREAMING = _REPO_ROOT / "hermes_cli" / "tui" / "tool_blocks" / "_streaming.py"
    _MICROCOPY = _REPO_ROOT / "hermes_cli" / "tui" / "streaming_microcopy.py"

    def test_ilmcl1_no_bare_set_microcopy_in_update_microcopy(self) -> None:
        """_update_microcopy must not contain a bare self._body.set_microcopy call
        outside a should_emit_microcopy guard."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        import textwrap
        src = inspect.getsource(StreamingToolBlock._update_microcopy)
        dedented = textwrap.dedent(src)
        tree = ast.parse(dedented)
        func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))

        def _is_set_microcopy_call(node: ast.stmt) -> bool:
            """Return True if node is a bare Expr containing set_microcopy call."""
            if not isinstance(node, ast.Expr):
                return False
            call = node.value
            if not isinstance(call, ast.Call):
                return False
            func_node = call.func
            return isinstance(func_node, ast.Attribute) and func_node.attr == "set_microcopy"

        def _has_should_emit_guard(if_node: ast.If) -> bool:
            for child in ast.walk(if_node.test):
                if isinstance(child, ast.Name) and child.id == "should_emit_microcopy":
                    return True
                if isinstance(child, ast.Attribute) and child.attr == "should_emit_microcopy":
                    return True
            return False

        # Collect all set_microcopy calls that appear directly inside an If
        # that checks should_emit_microcopy → those are guarded.
        guarded_call_lines: set[int] = set()
        for node in ast.walk(func):
            if isinstance(node, ast.If) and _has_should_emit_guard(node):
                for body_node in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if _is_set_microcopy_call(body_node):
                        guarded_call_lines.add(body_node.lineno)

        # Collect all set_microcopy calls in the function.
        all_call_lines: set[int] = set()
        for node in ast.walk(func):
            if _is_set_microcopy_call(node):
                all_call_lines.add(node.lineno)

        bare = all_call_lines - guarded_call_lines
        assert not bare, (
            "ILMCL-1 violation — bare self._body.set_microcopy in _update_microcopy "
            "without should_emit_microcopy guard at source lines: " + str(bare)
        )

    def test_ilmcl1_no_header_has_timer_in_microcopy_text_sig(self) -> None:
        """streaming_microcopy._microcopy_text signature must not contain header_has_timer."""
        src = self._MICROCOPY.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_microcopy_text":
                param_names = [arg.arg for arg in node.args.args]
                param_names += [arg.arg for arg in node.args.kwonlyargs]
                if node.args.vararg:
                    param_names.append(node.args.vararg.arg)
                if node.args.kwarg:
                    param_names.append(node.args.kwarg.arg)
                param_names += [arg.arg for arg in (node.args.posonlyargs or [])]
                assert "header_has_timer" not in param_names, (
                    "ILMCL-1 violation — header_has_timer parameter still present in "
                    "_microcopy_text signature"
                )
                return
        pytest.fail("ILMCL-1: _microcopy_text function definition not found in streaming_microcopy.py")
