"""TERM-LIVE — terminal completion-blob fallback for non-streaming backends.

Spec: /home/xush/.hermes/spec_term_live_completion_fallback.md

Pins:
- new pure helper `_parse_terminal_result` in cli.py;
- the `elif function_name == "terminal"` branch in `_on_tool_complete`
  routes the blob through the helper when `_stream_fired_live` is False;
- block-level test confirms the parsed lines reach the streaming
  tool-block body when the live stream never fired.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest


_CLI_PY = Path(__file__).resolve().parents[2] / "cli.py"


def _cli_tree():
    return ast.parse(_CLI_PY.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# TestHelperBehavior — 3 tests
# ---------------------------------------------------------------------------


class TestHelperBehavior:
    def test_parse_terminal_result_parses_output(self):
        from cli import _parse_terminal_result
        blob = json.dumps({"output": "hello\nworld", "exit_code": 0})
        assert _parse_terminal_result(blob) == ["hello", "world"]

    def test_parse_terminal_result_concats_output_and_error(self):
        from cli import _parse_terminal_result
        blob = json.dumps({"output": "a", "error": "b", "exit_code": 1})
        assert _parse_terminal_result(blob) == ["a", "b"]

    def test_parse_terminal_result_strips_guardrail_suffix(self):
        from cli import _parse_terminal_result
        from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE

        blob = json.dumps({"output": "hi", "exit_code": 0})
        # Build a payload with the guardrail suffix appended. The
        # exact suffix string is whatever _GUARDRAIL_SUFFIX_RE matches —
        # cribbed from the analogous ECO-1 helper test pattern.
        suffix = (
            "\n\n[Tool loop guidance: gw_test (1)]"
        )
        # Sanity: if the regex doesn't match this format, the helper
        # must still json-decode the leading payload — but the test
        # specifically pins suffix-stripping. Fall back to a payload
        # the regex does match if our guess is off.
        with_suffix = blob + suffix
        if not _GUARDRAIL_SUFFIX_RE.search(with_suffix):
            # Try the variant the guardrail module actually emits.
            with_suffix = blob + "\n\n[Tool loop hard stop: gw_test (1)]"
        # Either way: helper must return the parsed content, not None.
        assert _parse_terminal_result(with_suffix) == ["hi"]

    @pytest.mark.parametrize("payload", [
        {"output": "", "error": None, "exit_code": 0},
        {"output": " \n\t", "error": ""}, {"output": None, "error": None},
        {"exit_code": 0}, {},
    ])
    def test_empty_terminal_payload_is_valid_without_display_lines(self, payload):
        from cli import _parse_terminal_result
        assert _parse_terminal_result(json.dumps(payload)) == []

    def test_empty_terminal_payload_with_guardrail_suffix_is_still_valid(self):
        from cli import _parse_terminal_result
        from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE
        raw = '{}' + "\n\n[Tool loop warning: gw_test; count=1; synthetic guidance]"
        assert _GUARDRAIL_SUFFIX_RE.search(raw)
        assert _parse_terminal_result(raw) == []

    @pytest.mark.parametrize("raw", ["", " \n\t", '{"output":'])
    def test_malformed_terminal_json_cannot_be_rendered(self, raw):
        from cli import _parse_terminal_result
        assert _parse_terminal_result(raw) is None

    @pytest.mark.parametrize("payload", [None, [], "text", 0, False])
    def test_non_object_terminal_json_cannot_break_completion(self, payload):
        from cli import _parse_terminal_result
        assert _parse_terminal_result(json.dumps(payload)) is None

    @pytest.mark.parametrize("field", ["output", "error"])
    @pytest.mark.parametrize("value", [0, False, [], {}])
    def test_invalid_terminal_text_fields_cannot_break_completion(self, field, value):
        from cli import _parse_terminal_result
        assert _parse_terminal_result(json.dumps({field: value})) is None

    def test_terminal_error_only_text_preserves_existing_line_layout(self):
        from cli import _parse_terminal_result
        assert _parse_terminal_result('{"output":"","error":"failure"}') == ["", "failure"]


class TestCompletionWarnings:
    def complete(self, monkeypatch, raw, live_lines=0):
        import cli as cli_module
        tui = MagicMock()
        tui.call_from_thread.side_effect = lambda fn, *args, **kwargs: fn(*args, **kwargs)
        monkeypatch.setattr(cli_module, "_hermes_app", tui)
        inst = cli_module.HermesCLI.__new__(cli_module.HermesCLI)
        inst._pending_edit_snapshots = {}
        inst._active_stream_tool_ids = {"synthetic-tool"}
        inst._pending_patch_paths = {}
        inst._stream_start_times = {}
        inst._stream_lines_emitted = {"synthetic-tool": live_lines}
        inst.tool_progress_mode = "compact"
        inst._on_tool_complete_body(
            "synthetic-tool", "terminal", {"command": "true"}, raw,
            attempt="synthetic-attempt",
        )
        tui.complete_tool_call.assert_called_once()
        args, kwargs = tui.complete_tool_call.call_args
        assert args == ("synthetic-tool", "terminal", {"command": "true"}, raw)
        assert kwargs["attempt"] == "synthetic-attempt"
        assert kwargs["duration"] == ""
        return kwargs

    def test_empty_terminal_completion_does_not_report_parse_failure(self, monkeypatch, caplog):
        kwargs = self.complete(monkeypatch, '{"output":"","error":null,"exit_code":0}')
        assert kwargs["result_lines"] == []
        assert kwargs["is_error"] is False
        assert kwargs["summary"].exit_code == 0
        assert "terminal result parse failed" not in caplog.text

    @pytest.mark.parametrize("raw", ['{"output":', 'null', '[]', '"text"', '0', 'false',
                                      '{"output":0}', '{"error":false}', '{"output":[]}',
                                      '{"error":{}}', '', ' \n\t'])
    def test_malformed_terminal_completion_warns_without_losing_completion(self, monkeypatch, caplog, raw):
        from agent.tool_result_classification import classify_tool_failure
        kwargs = self.complete(monkeypatch, raw)
        assert kwargs["result_lines"] is None
        assert kwargs["is_error"] == classify_tool_failure("terminal", raw)[0]
        warnings = [record for record in caplog.records
                    if record.getMessage().startswith("terminal result parse failed")]
        assert len(warnings) == int(bool(raw.strip()))
        if warnings:
            assert warnings[0].getMessage() == "terminal result parse failed for synthetic-tool"

    def test_live_terminal_completion_does_not_duplicate_output(self, monkeypatch, caplog):
        import cli as cli_module
        parser = MagicMock(side_effect=AssertionError("Live output must bypass parsing"))
        monkeypatch.setattr(cli_module, "_parse_terminal_result", parser)
        kwargs = self.complete(monkeypatch, '{"output":"synthetic live output","exit_code":0}', 1)
        parser.assert_not_called()
        assert kwargs["result_lines"] is None
        assert kwargs["is_error"] is False
        assert "terminal result parse failed" not in caplog.text


# ---------------------------------------------------------------------------
# TestSourcePins — 1 AST gate
# ---------------------------------------------------------------------------


def _find_funcdef(tree: ast.AST, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


class TestSourcePins:
    def test_regression_term_1_terminal_branch_routes_blob_when_stream_did_not_fire(self):
        """Locate elif branch on function_name == 'terminal' inside
        _on_tool_complete; assert body contains an If whose test is
        `not _stream_fired_live` AND a Call to
        `_parse_terminal_result(function_result)` inside that If.
        """
        tree = _cli_tree()
        fn = _find_funcdef(tree, "_on_tool_complete_body")
        assert fn is not None, "_on_tool_complete_body FunctionDef missing"

        # Find the If whose test is `function_name == "terminal" and isinstance(...)`
        # (AND of two clauses; first clause is the equality)
        terminal_bodies: list[list[ast.stmt]] = []
        for node in ast.walk(fn):
            if not isinstance(node, ast.If):
                continue
            test = node.test
            if not isinstance(test, ast.BoolOp) or not isinstance(test.op, ast.And):
                continue
            matched = False
            for v in test.values:
                if (
                    isinstance(v, ast.Compare)
                    and isinstance(v.left, ast.Name)
                    and v.left.id == "function_name"
                    and any(isinstance(op, ast.Eq) for op in v.ops)
                    and any(
                        isinstance(c, ast.Constant) and c.value == "terminal"
                        for c in v.comparators
                    )
                ):
                    matched = True
                    break
            if matched:
                terminal_bodies.append(node.body)

        assert terminal_bodies, (
            "expected an elif/If on function_name == 'terminal' inside "
            "_on_tool_complete"
        )

        # Within the matched branch body: find an If whose test is
        # `not _stream_fired_live`, and inside it a Call to
        # _parse_terminal_result(function_result).
        found_inner_if = False
        found_call = False
        for body in terminal_bodies:
            for stmt in body:
                for sub in ast.walk(stmt):
                    if (
                        isinstance(sub, ast.If)
                        and isinstance(sub.test, ast.UnaryOp)
                        and isinstance(sub.test.op, ast.Not)
                        and isinstance(sub.test.operand, ast.Name)
                        and sub.test.operand.id == "_stream_fired_live"
                    ):
                        found_inner_if = True
                        for inner in ast.walk(sub):
                            if (
                                isinstance(inner, ast.Call)
                                and isinstance(inner.func, ast.Name)
                                and inner.func.id == "_parse_terminal_result"
                                and len(inner.args) == 1
                                and isinstance(inner.args[0], ast.Name)
                                and inner.args[0].id == "function_result"
                            ):
                                found_call = True

        assert found_inner_if, (
            "terminal branch must guard the blob-parse with "
            "`if not _stream_fired_live:`"
        )
        assert found_call, (
            "terminal branch must call _parse_terminal_result(function_result)"
        )


# ---------------------------------------------------------------------------
# TestRegressionTerm1Block — 1 block-level test
# ---------------------------------------------------------------------------


class TestRegressionTerm1Block:
    @pytest.mark.asyncio
    async def test_regression_term_1_blob_renders_in_terminal_block(self):
        """When the live stream never fires for a terminal call (non-local
        backend), the JSON blob's output reaches the StreamingToolBlock
        body. End-to-end contract: helper parses blob → parsed lines
        feed into a mounted StreamingToolBlock via append_line (the same
        path close_streaming_tool_block / result_lines ultimately drives).
        """
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.widgets import OutputPanel
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            output = app.query_one(OutputPanel)
            panel = output.current_message or output.new_message()
            block = StreamingToolBlock(label="echo test")
            await panel.mount(block)
            await pilot.pause()

            blob = json.dumps({
                "output": "alpha\nbeta",
                "exit_code": 0,
                "error": None,
            })
            from cli import _parse_terminal_result
            parsed = _parse_terminal_result(blob)
            assert parsed == ["alpha", "beta"], (
                f"helper failed pre-block-mount: {parsed!r}"
            )

            # Counter at zero (no live stream fire) — caller routes blob
            # through helper and feeds parsed lines to the block.
            for line in parsed:
                block.append_line(line)
            await pilot.pause()
            # Let the 60fps flush land.
            import asyncio as _asyncio
            await _asyncio.sleep(0.12)
            await pilot.pause()

            assert block._total_received == len(parsed), (
                f"expected {len(parsed)} lines appended; got "
                f"{block._total_received}"
            )
