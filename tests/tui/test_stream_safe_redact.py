"""TERM-STREAM-SAFE tests: per-line ANSI strip + redaction wrapper.

8 tests across 3 classes:
- TestMakeSafeOnLine (4) — wrapper semantics
- TestDrainWithSafeCallback (2) — integration with code_execution_tool drains
- TestSourcePins (2) — AST gates pinning both wire sites
"""
from __future__ import annotations

import ast
import io
from pathlib import Path


class TestMakeSafeOnLine:
    def test_make_safe_on_line_returns_none_when_cb_is_none(self):
        from tools.redact_stream import make_safe_on_line
        assert make_safe_on_line(None) is None

    def test_make_safe_on_line_strips_ansi(self):
        from tools.redact_stream import make_safe_on_line
        recorder: list[str] = []
        wrapped = make_safe_on_line(recorder.append)
        assert wrapped is not None
        wrapped("\x1b[31mERROR\x1b[0m")
        assert recorder == ["ERROR"]

    def test_make_safe_on_line_redacts_secret_patterns(self, monkeypatch):
        # Ensure redaction is enabled regardless of env state.
        import agent.redact as _redact
        monkeypatch.setattr(_redact, "_REDACT_ENABLED", True)
        from tools.redact_stream import make_safe_on_line
        recorder: list[str] = []
        wrapped = make_safe_on_line(recorder.append)
        assert wrapped is not None
        wrapped("OPENAI_API_KEY=sk-abcdefghijklmnopqrstu")
        assert len(recorder) == 1
        out = recorder[0]
        # Real key body must not be present; some redacted form must be.
        assert "sk-abcdefghijklmnopqrstu" not in out
        # Heuristic: redactor leaves a marker — "REDACTED", "...", or "***".
        assert ("REDACTED" in out) or ("..." in out) or ("***" in out)

    def test_make_safe_on_line_strips_then_redacts(self, monkeypatch):
        # Pin order: strip ANSI before redact so secrets straddling escapes
        # are still recognised.
        import agent.redact as _redact
        monkeypatch.setattr(_redact, "_REDACT_ENABLED", True)
        from tools.redact_stream import make_safe_on_line
        recorder: list[str] = []
        wrapped = make_safe_on_line(recorder.append)
        assert wrapped is not None
        wrapped("\x1b[32mkey=sk-abcdefghijklmnopqrstu\x1b[0m")
        assert len(recorder) == 1
        out = recorder[0]
        assert "\x1b" not in out
        assert "sk-abcdefghijklmnopqrstu" not in out


class TestDrainWithSafeCallback:
    def test_drain_head_tail_streams_safe_after_wrap(self):
        from tools.code_execution_tool import _drain_head_tail
        from tools.redact_stream import make_safe_on_line
        recorder: list[str] = []
        wrapped = make_safe_on_line(recorder.append)
        pipe = io.BytesIO(b"\x1b[31merror\x1b[0m\n")
        head: list = []
        tail: list = []
        _drain_head_tail(
            pipe, head, tail,
            head_bytes=100, tail_bytes=100, total_ref=[0],
            on_line=wrapped,
        )
        assert recorder == ["error"]
        # Raw bytes preserved in head/tail (drains feed the LLM-bound JSON
        # which runs its own strip/redact post-decode).
        assert b"".join(head) == b"\x1b[31merror\x1b[0m\n"

    def test_drain_stderr_streams_safe_after_wrap(self):
        from tools.code_execution_tool import _drain
        from tools.redact_stream import make_safe_on_line
        recorder: list[str] = []
        wrapped = make_safe_on_line(recorder.append)
        pipe = io.BytesIO(b"\x1b[31merror\x1b[0m\n")
        chunks: list = []
        _drain(pipe, chunks, max_bytes=100, on_line=wrapped)
        assert recorder == ["error"]


def _find_assign_targeting_name(tree: ast.AST, name: str) -> list[ast.Assign]:
    out: list[ast.Assign] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == name:
                    out.append(node)
    # Also handle AnnAssign
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == name and node.value is not None:
                out.append(node)  # type: ignore[arg-type]
    return out


def _rhs_calls_make_safe(node) -> bool:
    """Return True if assignment RHS contains a Call to make_safe_on_line."""
    value = getattr(node, "value", None)
    if value is None:
        return False
    for sub in ast.walk(value):
        if isinstance(sub, ast.Call):
            func = sub.func
            if isinstance(func, ast.Name) and func.id == "make_safe_on_line":
                return True
            if isinstance(func, ast.Attribute) and func.attr == "make_safe_on_line":
                return True
    return False


class TestSourcePins:
    def test_terminal_tool_wraps_callback_before_passing_to_execute_streaming(self):
        path = Path(__file__).resolve().parents[2] / "tools" / "terminal_tool.py"
        tree = ast.parse(path.read_text())
        assigns = _find_assign_targeting_name(tree, "_on_line")
        assert assigns, "expected an assignment to _on_line in tools/terminal_tool.py"
        assert any(_rhs_calls_make_safe(a) for a in assigns), (
            "tools/terminal_tool.py must wrap the captured streaming callback "
            "via make_safe_on_line before passing it to execute_streaming"
        )

    def test_code_execution_tool_wraps_callback(self):
        path = Path(__file__).resolve().parents[2] / "tools" / "code_execution_tool.py"
        tree = ast.parse(path.read_text())
        assigns = _find_assign_targeting_name(tree, "_on_line")
        assert assigns, "expected an assignment to _on_line in tools/code_execution_tool.py"
        assert any(_rhs_calls_make_safe(a) for a in assigns), (
            "tools/code_execution_tool.py must wrap get_streaming_callback() "
            "via make_safe_on_line before spawning the reader threads"
        )
