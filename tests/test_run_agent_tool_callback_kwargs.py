"""Spec A SAEV-2 tests — tool_call_id + error_kind kwargs at run_agent.py callbacks.

The four `tool_progress_callback` sites in run_agent.py (parsed/concurrent + sequential,
each ×2 for started/completed) must thread `tool_call_id` and (on completion only)
`error_kind`. Without these the TUI cannot correlate child tool start/complete or
render error glyphs.

Tests use AST inspection rather than driving a full AIAgent — driving a real agent
through a tool call requires a transport stub plus the whole streaming pipeline,
which is orders of magnitude more code than the contract under test. The AST checks
verify the kwargs appear at the right callsites; a paired test exercises the helper.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import run_agent
from run_agent import _classify_error_kind


# ─────────────────────────────────────────────────────────────────────────────
# Helper coverage — _classify_error_kind
# ─────────────────────────────────────────────────────────────────────────────


class TestClassifyErrorKind:
    """SAEV-2 helper that maps tool error text → error_kind taxonomy."""

    def test_enoent(self):
        assert _classify_error_kind("No such file or directory: /tmp/x") == "ENOENT"
        assert _classify_error_kind("file not found") == "ENOENT"

    def test_eacces(self):
        assert _classify_error_kind("Permission denied") == "EACCES"

    def test_timeout(self):
        assert _classify_error_kind("Operation timed out") == "TIMEOUT"
        assert _classify_error_kind("deadline exceeded") == "TIMEOUT"

    def test_none_on_no_match(self):
        assert _classify_error_kind("everything is fine") is None

    def test_none_on_empty(self):
        assert _classify_error_kind("") is None
        assert _classify_error_kind(None) is None


# ─────────────────────────────────────────────────────────────────────────────
# AST checks — verify the four callsites carry the new kwargs
# ─────────────────────────────────────────────────────────────────────────────


def _find_tool_progress_callsites() -> list[ast.Call]:
    """Walk run_agent.py AST and return every Call node that invokes
    `self.tool_progress_callback(...)` with a string-literal first arg of
    "tool.started" or "tool.completed"."""
    src = Path(run_agent.__file__).read_text()
    tree = ast.parse(src)
    sites: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        # Match `self.tool_progress_callback(...)` or `<x>.tool_progress_callback(...)`
        if not (isinstance(func, ast.Attribute)
                and func.attr == "tool_progress_callback"):
            continue
        if not node.args:
            continue
        first = node.args[0]
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue
        if first.value not in ("tool.started", "tool.completed"):
            continue
        sites.append(node)
    return sites


def _kwarg_keys(call: ast.Call) -> set[str]:
    return {kw.arg for kw in call.keywords if kw.arg is not None}


class TestSAEV2CallerKwargs:
    """SAEV-2 — every tool_progress_callback("tool.started"|"tool.completed")
    site in run_agent.py threads `tool_call_id`. Completion sites also
    thread `error_kind`."""

    def test_callsites_found(self):
        sites = _find_tool_progress_callsites()
        # SAEV-2 spec cites exactly 4 sites (lines 11139, 11363, 11548, 11813).
        assert len(sites) == 4, (
            f"Expected 4 tool_progress_callback sites for tool.started/completed, "
            f"got {len(sites)}"
        )

    def test_all_started_sites_carry_tool_call_id(self):
        sites = _find_tool_progress_callsites()
        started = [s for s in sites if s.args[0].value == "tool.started"]
        assert len(started) == 2, f"expected 2 tool.started sites, got {len(started)}"
        for s in started:
            keys = _kwarg_keys(s)
            assert "tool_call_id" in keys, (
                f"tool.started at line {s.lineno} missing tool_call_id kwarg"
            )

    def test_all_completed_sites_carry_tool_call_id(self):
        sites = _find_tool_progress_callsites()
        completed = [s for s in sites if s.args[0].value == "tool.completed"]
        assert len(completed) == 2, (
            f"expected 2 tool.completed sites, got {len(completed)}"
        )
        for s in completed:
            keys = _kwarg_keys(s)
            assert "tool_call_id" in keys, (
                f"tool.completed at line {s.lineno} missing tool_call_id kwarg"
            )

    def test_all_completed_sites_carry_error_kind(self):
        sites = _find_tool_progress_callsites()
        completed = [s for s in sites if s.args[0].value == "tool.completed"]
        for s in completed:
            keys = _kwarg_keys(s)
            assert "error_kind" in keys, (
                f"tool.completed at line {s.lineno} missing error_kind kwarg"
            )
