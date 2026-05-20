"""ECO-2-LOCAL — execute_code live per-line streaming.

Spec: /home/xush/.hermes/spec_execute_code_live_stream.md

Pins:
- `_drain_head_tail` invokes `on_line` per complete line while preserving
  head/tail byte buffering (Tests 1-4).
- `_drain` (stderr) mirrors the same line-callback behavior (Tests 5-6).
- `_stream_truncation_marker` and `_stream_status_marker` emit the right
  markers to the live callback (Tests 7, 7a, 7b, 7c).
- cli.py re-adds execute_code to the streaming-callback tuple (Test 8)
  and the completion branch is a no-op (Test 9).
- Private symbol `_streaming_line_callback` is not imported outside
  terminal_tool.py (Test 10).
"""
from __future__ import annotations

import ast
import io
from collections import deque
from pathlib import Path

from tools.code_execution_tool import (
    _drain,
    _drain_head_tail,
    _stream_status_marker,
    _stream_truncation_marker,
)


class _QueuedPipe:
    """Stub pipe whose `.read(n)` pops one queued chunk per call."""

    def __init__(self, chunks):
        self._q = deque(chunks)

    def read(self, n):
        if not self._q:
            return b""
        return self._q.popleft()


_REPO_ROOT = Path(__file__).resolve().parents[2]
_CLI_PY = _REPO_ROOT / "cli.py"


def _cli_tree():
    return ast.parse(_CLI_PY.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# TestDrainStdoutLineCallback (Tests 1-4)
# ---------------------------------------------------------------------------


class TestDrainStdoutLineCallback:
    def test_drain_head_tail_invokes_on_line_per_complete_line(self):
        pipe = io.BytesIO(b"a\nb\nc\n")
        recorder: list = []
        head, tail, total = [], [], [0]
        _drain_head_tail(pipe, head, tail, head_bytes=100, tail_bytes=100,
                         total_ref=total, on_line=recorder.append)
        assert recorder == ["a", "b", "c"]
        assert b"".join(head) + b"".join(tail) == b"a\nb\nc\n"

    def test_drain_head_tail_buffers_partial_line_across_chunks(self):
        pipe = _QueuedPipe([b"hel", b"lo\nworld\n"])
        recorder: list = []
        head, tail, total = [], [], [0]
        _drain_head_tail(pipe, head, tail, head_bytes=100, tail_bytes=100,
                         total_ref=total, on_line=recorder.append)
        assert recorder == ["hello", "world"]

    def test_drain_head_tail_flushes_trailing_partial_line_on_eof(self):
        pipe = _QueuedPipe([b"complete\nincomplete"])
        recorder: list = []
        head, tail, total = [], [], [0]
        _drain_head_tail(pipe, head, tail, head_bytes=100, tail_bytes=100,
                         total_ref=total, on_line=recorder.append)
        assert recorder == ["complete", "incomplete"]

    def test_drain_head_tail_on_line_none_bytes_identical_to_callback_path(self):
        data = b"a\nb\nc\n"

        head_no, tail_no, total_no = [], [], [0]
        _drain_head_tail(io.BytesIO(data), head_no, tail_no, head_bytes=100,
                         tail_bytes=100, total_ref=total_no, on_line=None)

        head_cb, tail_cb, total_cb = [], [], [0]
        rec: list = []
        _drain_head_tail(io.BytesIO(data), head_cb, tail_cb, head_bytes=100,
                         tail_bytes=100, total_ref=total_cb,
                         on_line=rec.append)
        assert head_no == head_cb
        assert tail_no == tail_cb
        assert total_no == total_cb

        # Sub-case: mid-chunk head-fill + tail-spill (head_bytes=3,
        # 6-byte payload forces the `data = data[keep:]` branch).
        head_no2, tail_no2, total_no2 = [], [], [0]
        _drain_head_tail(io.BytesIO(data), head_no2, tail_no2, head_bytes=3,
                         tail_bytes=10, total_ref=total_no2, on_line=None)

        head_cb2, tail_cb2, total_cb2 = [], [], [0]
        rec2: list = []
        _drain_head_tail(io.BytesIO(data), head_cb2, tail_cb2, head_bytes=3,
                         tail_bytes=10, total_ref=total_cb2,
                         on_line=rec2.append)
        assert head_no2 == head_cb2
        assert tail_no2 == tail_cb2
        assert b"".join(head_cb2) + b"".join(tail_cb2) == data
        assert rec2 == ["a", "b", "c"]


# ---------------------------------------------------------------------------
# TestDrainStderrLineCallback (Tests 5-6)
# ---------------------------------------------------------------------------


class TestDrainStderrLineCallback:
    def test_drain_invokes_on_line_per_complete_line_for_stderr(self):
        pipe = io.BytesIO(b"err1\nerr2\n")
        chunks: list = []
        recorder: list = []
        _drain(pipe, chunks, max_bytes=100, on_line=recorder.append)
        assert recorder == ["err1", "err2"]
        assert b"".join(chunks) == b"err1\nerr2\n"

    def test_drain_on_line_none_bytes_identical_to_callback_path(self):
        data = b"err1\nerr2\nerr3\n"
        chunks_no: list = []
        _drain(io.BytesIO(data), chunks_no, max_bytes=100, on_line=None)
        chunks_cb: list = []
        rec: list = []
        _drain(io.BytesIO(data), chunks_cb, max_bytes=100,
               on_line=rec.append)
        assert chunks_no == chunks_cb
        assert rec == ["err1", "err2", "err3"]


# ---------------------------------------------------------------------------
# TestStatusMarkerStreaming (Tests 7, 7a, 7b, 7c)
# ---------------------------------------------------------------------------


class TestStatusMarkerStreaming:
    def test_stream_status_marker_emits_timeout_marker(self):
        recorder: list = []
        _stream_status_marker(
            recorder.append, "timeout",
            "Script timed out after 1s and was killed.",
        )
        assert recorder == ["⏰ Script timed out after 1s and was killed."]

    def test_stream_status_marker_emits_interrupted_marker(self):
        recorder: list = []
        _stream_status_marker(recorder.append, "interrupted", "")
        assert recorder == [
            "[execution interrupted — user sent a new message]"
        ]

    def test_stream_truncation_marker_emits_notice_when_provided(self):
        recorder: list = []
        notice = (
            "\n\n... [OUTPUT TRUNCATED - 100 chars omitted "
            "out of 60,100 total] ...\n\n"
        )
        _stream_truncation_marker(recorder.append, notice)
        assert recorder == [
            "... [OUTPUT TRUNCATED - 100 chars omitted "
            "out of 60,100 total] ..."
        ]
        recorder2: list = []
        _stream_truncation_marker(recorder2.append, "")
        assert recorder2 == []

    def test_stream_status_marker_emits_exit_code_marker(self):
        recorder: list = []
        _stream_status_marker(recorder.append, "error", "", exit_code=2)
        assert recorder == ["[exited with code 2]"]
        recorder2: list = []
        _stream_status_marker(recorder2.append, "error", "", exit_code=0)
        assert recorder2 == []


# ---------------------------------------------------------------------------
# TestCliRegistrationAndGate (Tests 8-10)
# ---------------------------------------------------------------------------


class TestCliRegistrationAndGate:
    def test_regression_eco_2_execute_code_in_streaming_callback_tuple(self):
        tree = _cli_tree()
        regs: list = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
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

        # ECO-2: uniqueness assertion guards future divergence.
        assert len(regs) == 1, (
            f"expected exactly one set_streaming_callback If site; "
            f"found {len(regs)}"
        )

        def constants_in_test(if_node):
            out: set = set()
            for cmp_node in ast.walk(if_node.test):
                if not isinstance(cmp_node, ast.Compare):
                    continue
                for op, comparator in zip(cmp_node.ops, cmp_node.comparators):
                    if isinstance(op, (ast.In, ast.Eq)):
                        if isinstance(comparator, (ast.Tuple, ast.List,
                                                   ast.Set)):
                            for elt in comparator.elts:
                                if (
                                    isinstance(elt, ast.Constant)
                                    and isinstance(elt.value, str)
                                ):
                                    out.add(elt.value)
                        elif (
                            isinstance(comparator, ast.Constant)
                            and isinstance(comparator.value, str)
                        ):
                            out.add(comparator.value)
            return out

        consts = constants_in_test(regs[0])
        assert consts == {"terminal", "execute_code"}, (
            f"streaming-callback tuple must equal "
            f"{{'terminal', 'execute_code'}}; got {consts}"
        )

    def test_regression_eco_2_completion_branch_is_no_op(self):
        tree = _cli_tree()
        branch_bodies: list = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
            test = node.test
            if not isinstance(test, ast.BoolOp) or not isinstance(test.op,
                                                                  ast.And):
                continue
            for v in test.values:
                if (
                    isinstance(v, ast.Compare)
                    and isinstance(v.left, ast.Name)
                    and v.left.id == "function_name"
                    and any(isinstance(op, ast.Eq) for op in v.ops)
                    and any(
                        isinstance(c, ast.Constant)
                        and c.value == "execute_code"
                        for c in v.comparators
                    )
                ):
                    branch_bodies.append(node.body)
                    break
        assert branch_bodies, "execute_code branch not found"
        for body in branch_bodies:
            body_src = "\n".join(ast.unparse(s) for s in body)
            assert "_parse_execute_code_result" not in body_src, (
                f"ECO-2: helper must not be called from branch; got:\n"
                f"{body_src}"
            )
            # No assignment to _result_lines either.
            assert "_result_lines" not in body_src, (
                f"ECO-2: branch must not assign _result_lines; got:\n"
                f"{body_src}"
            )

    def test_no_direct_import_of_streaming_line_callback_outside_terminal_tool(self):
        """Private _streaming_line_callback may only be touched by
        terminal_tool.py itself. All other callers go through the
        public get_streaming_callback() accessor.

        Covers both `from tools.terminal_tool import _streaming_line_callback`
        and `tools.terminal_tool._streaming_line_callback` attribute chains.
        """
        excluded_dirs = {".claude", "tests", "venv", ".venv", ".git",
                         "node_modules"}
        target_file = _REPO_ROOT / "tools" / "terminal_tool.py"

        violations: list = []
        for py in _REPO_ROOT.rglob("*.py"):
            if py.resolve() == target_file.resolve():
                continue
            # Skip excluded top-level dirs.
            try:
                rel = py.relative_to(_REPO_ROOT)
            except ValueError:
                continue
            if rel.parts and rel.parts[0] in excluded_dirs:
                continue
            try:
                src = py.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    if mod.endswith("terminal_tool"):
                        for alias in node.names:
                            if alias.name == "_streaming_line_callback":
                                violations.append(
                                    f"{rel}:{node.lineno} ImportFrom"
                                )
                if isinstance(node, ast.Attribute):
                    # Walk dotted chain; if it ends in terminal_tool.
                    # _streaming_line_callback, flag it.
                    if node.attr != "_streaming_line_callback":
                        continue
                    parent = node.value
                    parent_attr = None
                    if isinstance(parent, ast.Attribute):
                        parent_attr = parent.attr
                    elif isinstance(parent, ast.Name):
                        parent_attr = parent.id
                    if parent_attr == "terminal_tool":
                        violations.append(
                            f"{rel}:{node.lineno} Attribute"
                        )
        assert violations == [], (
            f"Private _streaming_line_callback imported/accessed outside "
            f"terminal_tool.py: {violations}"
        )
