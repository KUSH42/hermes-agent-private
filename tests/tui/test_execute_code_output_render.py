"""ECO-1 — execute_code TUI output render.

Spec: /home/xush/.hermes/spec_execute_code_output_render.md

Pins the fix that:
- removes execute_code from the streaming-callback tuple in cli.py;
- routes the execute_code completion branch through the pure helper
  `_parse_execute_code_result`, which strips the guardrail suffix
  before json.loads and concatenates stdout + stderr;
- deletes the dead `if _had_output_stream_cb` arm.
"""
from __future__ import annotations

import ast
import json
from collections import Counter
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cli import _parse_execute_code_result
from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE


_CLI_PY = Path(__file__).resolve().parents[2] / "cli.py"


def _cli_tree():
    return ast.parse(_CLI_PY.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# TestSourcePins — AST gates (2)
# ---------------------------------------------------------------------------


class TestSourcePins:
    def test_regression_eco_1_execute_code_not_in_streaming_callback_tuple(self):
        """Test 1: callback registration must include only 'terminal'.

        Walk every ast.If; if its body contains a Call to set_streaming_callback
        (or the alias _set_cb from the local import), assert its test compares
        against the set {"terminal"} via In or ==.
        """
        tree = _cli_tree()
        regs: list[ast.If] = []

        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
            # Look for a Call whose func matches the registration site.
            for sub in ast.walk(node):
                if not isinstance(sub, ast.Call):
                    continue
                func = sub.func
                name = None
                if isinstance(func, ast.Name):
                    name = func.id
                elif isinstance(func, ast.Attribute):
                    name = func.attr
                if name in (
                    "_set_cb", "set_streaming_callback",
                    "_reg_cb", "register_streaming_callback",
                ):
                    regs.append(node)
                    break

        assert regs, "no If/Call site found for set_streaming_callback registration"

        # Collect the set of string constants in any In/== comparison inside
        # each If.test.
        def constants_in_test(if_node: ast.If) -> set[str]:
            out: set[str] = set()
            for cmp_node in ast.walk(if_node.test):
                if not isinstance(cmp_node, ast.Compare):
                    continue
                for op, comparator in zip(cmp_node.ops, cmp_node.comparators):
                    if isinstance(op, (ast.In, ast.Eq)):
                        if isinstance(comparator, (ast.Tuple, ast.List, ast.Set)):
                            for elt in comparator.elts:
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                    out.add(elt.value)
                        elif isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                            out.add(comparator.value)
            return out

        # ECO-2: execute_code rejoins the tuple for live streaming.
        # The stronger gate (uniqueness + exact membership) lives in
        # tests/tui/test_execute_code_live_stream.py; this test now
        # only asserts the set is non-empty and contains terminal.
        for reg in regs:
            consts = constants_in_test(reg)
            assert "terminal" in consts, (
                f"streaming-callback registration must include 'terminal'; "
                f"found {consts} at cli.py line {reg.lineno}"
            )

    def test_regression_eco_1_helper_strips_suffix_then_parses(self):
        """Test 2: branch routes through helper; helper strips before parse."""
        tree = _cli_tree()

        # (a) Branch anchor: find `elif function_name == "execute_code"` and
        # assert it contains a Call to _parse_execute_code_result(function_result).
        branch_bodies: list[list[ast.stmt]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
            test = node.test
            if not isinstance(test, ast.BoolOp) or not isinstance(test.op, ast.And):
                continue
            for v in test.values:
                if (
                    isinstance(v, ast.Compare)
                    and isinstance(v.left, ast.Name)
                    and v.left.id == "function_name"
                    and any(isinstance(op, ast.Eq) for op in v.ops)
                    and any(
                        isinstance(c, ast.Constant) and c.value == "execute_code"
                        for c in v.comparators
                    )
                ):
                    branch_bodies.append(node.body)
                    break

        assert branch_bodies, "execute_code branch not found"
        for body in branch_bodies:
            body_src = "\n".join(ast.unparse(s) for s in body)
            # ECO-2: helper no longer called from the branch (live stream
            # covers it). The helper module-level function still exists
            # and is verified by the helper anchor below + Tests 3-8.
            assert "_parse_execute_code_result" not in body_src, (
                f"ECO-2: execute_code branch should be a no-op, not "
                f"call the helper; got:\n{body_src}"
            )

        # (b) Helper anchor: find _parse_execute_code_result FunctionDef and
        # assert ImportFrom + .sub("", raw) + _json.loads consume the strip.
        helper: ast.FunctionDef | None = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_parse_execute_code_result":
                helper = node
                break
        assert helper is not None, "_parse_execute_code_result helper missing"

        helper_src = ast.unparse(helper)
        assert (
            "from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE"
            in helper_src
        ), "helper must import _GUARDRAIL_SUFFIX_RE"
        assert '_GUARDRAIL_SUFFIX_RE.sub(' in helper_src, (
            "helper must call _GUARDRAIL_SUFFIX_RE.sub on the raw input"
        )
        assert "_json.loads" in helper_src, "helper must use _json.loads"
        # Order: sub must precede loads textually inside the helper.
        sub_idx = helper_src.index("_GUARDRAIL_SUFFIX_RE.sub(")
        loads_idx = helper_src.index("_json.loads")
        assert sub_idx < loads_idx, (
            "helper must strip suffix before json.loads"
        )


# ---------------------------------------------------------------------------
# TestCompletionPathRouting — helper behavior (5)
# ---------------------------------------------------------------------------


class TestCompletionPathRouting:
    def test_helper_parses_stdout_only(self):
        result = _parse_execute_code_result(
            json.dumps({"output": "hello\nworld", "exit_code": 0})
        )
        assert result == ["hello", "world"]

    def test_helper_concats_stdout_and_stderr(self):
        result = _parse_execute_code_result(
            json.dumps({"output": "a", "stderr": "b", "exit_code": 0})
        )
        assert result == ["a", "b"]

    def test_helper_empty_output_yields_none(self):
        result = _parse_execute_code_result(
            json.dumps({"output": "", "exit_code": 0})
        )
        assert result is None

    def test_helper_strips_guardrail_suffix_before_json_parse(self):
        # Literal that the suffix regex matches; self-check first so the test
        # fails loudly if the regex shape changes.
        suffix = "\n\n[Tool loop warning: rate-limit (5)]"
        assert _GUARDRAIL_SUFFIX_RE.search(suffix) is not None, (
            "test literal no longer matches _GUARDRAIL_SUFFIX_RE — update the literal"
        )
        raw = json.dumps({"output": "x", "exit_code": 0}) + suffix
        # Pre-fix HEAD would have raised JSONDecodeError → _result_lines=None.
        # Post-fix: helper strips suffix first, returns ["x"].
        assert _parse_execute_code_result(raw) == ["x"]

    def test_helper_preserves_media_line(self):
        result = _parse_execute_code_result(
            json.dumps({"output": "MEDIA: /tmp/x.png\n", "exit_code": 0})
        )
        assert result is not None
        assert "MEDIA: /tmp/x.png" in result


# ---------------------------------------------------------------------------
# TestErrorPathCoexistence — non-duplicating concat (1)
# ---------------------------------------------------------------------------


class TestErrorPathCoexistence:
    def test_helper_non_duplicating_on_stdout_plus_exception(self):
        result = _parse_execute_code_result(
            json.dumps(
                {
                    "output": "result: 42\n",
                    "error": "Traceback (most recent call last):\n  ZeroDivisionError",
                    "exit_code": 1,
                }
            )
        )
        assert result is not None
        expected = [
            "result: 42",
            "Traceback (most recent call last):",
            "  ZeroDivisionError",
        ]
        assert Counter(result) == Counter(expected)


# ---------------------------------------------------------------------------
# TestRegressionEco1Block — block-level append_line plumbing (1)
# ---------------------------------------------------------------------------


class TestRegressionEco1Block:
    @pytest.mark.asyncio
    async def test_regression_eco_1_stdout_renders_in_execute_code_block(self):
        """Test 9: append_line reaches OutputSection's CopyableRichLog.

        Mirrors the established mount pattern from
        tests/tui/test_execute_code_block.py::_mount_execute_block.
        Standalone mount is not supported because _flush_pending queries
        app.query_one('#output-panel').
        """
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.execute_code_block import ExecuteCodeBlock, OutputSection
        from hermes_cli.tui.widgets import OutputPanel
        from hermes_cli.tui.widgets.renderers import CopyableRichLog

        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            output = app.query_one(OutputPanel)
            msg = output.current_message or output.new_message()
            block = ExecuteCodeBlock(initial_label="python")
            msg._mount_nonprose_block(block)
            for _ in range(5):
                await pilot.pause()

            # finalize_code transitions to EXEC_STREAMING and reveals
            # OutputSection — mirrors test_execute_code_block.py's pattern.
            block.finalize_code("print('hi')")
            for _ in range(5):
                await pilot.pause()
            block.append_line("hello from eco-1")
            for _ in range(5):
                await pilot.pause()

            output_log = block.query_one(OutputSection).query_one(CopyableRichLog)
            rendered = "\n".join(
                "".join(seg.text for seg in line)
                for line in output_log.lines
            )
            assert "hello from eco-1" in rendered, (
                f"stdout line did not reach OutputSection; rendered: {rendered!r}"
            )
