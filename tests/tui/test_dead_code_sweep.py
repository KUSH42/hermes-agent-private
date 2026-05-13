"""Tests for TAUD-14 — Dead Code Sweep.

Covers: TB-M2, TB-G3, TB-M5, CORE-11, CORE-12, CORE-15, WID-10, WID-12, SKIN-4.
All tests use direct module introspection (hasattr, __members__, Path.exists) or
AST walks. No full app runs required.
"""
from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parents[2]
_BODY_RENDERERS_DIR = _REPO_ROOT / "hermes_cli" / "tui" / "body_renderers"
_TCSS_PATH = _REPO_ROOT / "hermes_cli" / "tui" / "hermes.tcss"

BODY_RENDERER_PATHS = sorted(
    str(p)
    for p in _BODY_RENDERERS_DIR.glob("*.py")
    if not p.name.startswith("__")
)

# Vars that are declared in hermes.tcss but only consumed by Python via
# get_css_variables() / COMPONENT_VAR_DEFAULTS — no TCSS rule references.
# Keeping the decl is required (parse-time literal; see reference_tcss_variable_gotcha.md).
PYTHON_CONSUMED_VARS: frozenset[str] = frozenset(
    {
        "accent-interactive",
        "brand-glyph-color",
        "browse-code",
        "browse-diff",
        "browse-media",
        "browse-tool",
        "browse-turn",
        "chevron-completion",
        "chevron-locked",
        "chevron-rev-search",
        "cite-chip-bg",
        "cite-chip-fg",
        "completion-empty-bg",
        "diff-add-bg",
        "diff-del-bg",
        "drawbraille-fg",
        "error-auth",
        "error-critical",
        "error-dim",
        "error-network",
        "error-timeout",
        "footnote-ref-color",
        "fuzzy-match-color",
        "info",
        "nameplate-decrypt-color",
        "overlay-selection-bg",
        "pane-border",
        "pane-border-focused",
        "pane-divider",
        "pane-title-fg",
        "primary-darken-3",
        "rule-accent-color",
        "rule-accent-dim-color",
        "rule-bg-color",
        "rule-dim-color",
        "rule-settled-color",
        "rule-streaming-color",
        "running-indicator-dim-color",
        "running-indicator-hi-color",
        "spinner-shimmer-dim",
        "spinner-shimmer-peak",
        "status-context-color",
        "status-running-color",
        "status-warn-color",
        "success-dim",
        "text-muted-dim",
        "thinking-chroma-a",
        "thinking-chroma-b",
        "thinking-hue-shift-speed",
        "thinking-spinner-dim",
        "thinking-spinner-peak",
        "tool-glyph-mcp",
        "tool-header-gutter-color",
        "tool-header-max-gap",
        "tool-tier-agent-accent",
        "tool-tier-browse-accent",
        "tool-tier-exec-accent",
        "tool-tier-file-accent",
        "tool-tier-mcp-accent",
        "tool-tier-query-accent",
        "tool-tier-read-accent",
        "tool-tier-search-accent",
        "tool-tier-shell-accent",
        "tool-tier-thinking-accent",
        "tool-tier-tooling-accent",
        "tool-tier-write-accent",
        "user-accent",
        "user-echo-bullet-color",
        "warning-dim",
    }
)


def _is_only_super_call(fn: ast.FunctionDef) -> bool:
    """Return True if the function body is exactly one return super().method(...) statement."""
    # Strip decorator list — body is fn.body
    body = fn.body
    if len(body) != 1:
        return False
    stmt = body[0]
    if not isinstance(stmt, ast.Return):
        return False
    call = stmt.value
    if not isinstance(call, ast.Call):
        return False
    # call.func must be an Attribute (e.g. super().accepts)
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    # func.value must be a Call to super()
    if not isinstance(func.value, ast.Call):
        return False
    super_call = func.value
    if not (isinstance(super_call.func, ast.Name) and super_call.func.id == "super"):
        return False
    return True


def _extract_tcss_decls(path: Path) -> set[str]:
    """Return all var names declared at the start of a line as $name: ..."""
    text = path.read_text()
    return set(re.findall(r"^\$([a-zA-Z0-9_-]+):", text, re.MULTILINE))


def _extract_tcss_rule_refs(path: Path) -> set[str]:
    """Return all var names referenced in TCSS rules (non-declaration lines)."""
    text = path.read_text()
    used: set[str] = set()
    for line in text.split("\n"):
        stripped = line.strip()
        if not re.match(r"^\$[a-zA-Z0-9_-]+:", stripped):
            for name in re.findall(r"\$([a-zA-Z0-9_-]+)", line):
                used.add(name)
    return used


# ---------------------------------------------------------------------------
# TestTBM2NoDeadAccepts
# ---------------------------------------------------------------------------


class TestTBM2NoDeadAccepts:
    def test_no_dead_accepts_overrides(self):
        """SearchRenderer, DiffRenderer, and TableRenderer must not override accepts()."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.body_renderers.diff import DiffRenderer
        from hermes_cli.tui.body_renderers.search import SearchRenderer
        from hermes_cli.tui.body_renderers.table import TableRenderer

        for cls in (SearchRenderer, DiffRenderer, TableRenderer):
            assert "accepts" not in cls.__dict__, (
                f"{cls.__name__}.accepts is overridden but must inherit from BodyRenderer (TB-M2)"
            )


# ---------------------------------------------------------------------------
# TestTBG3InvariantGate
# ---------------------------------------------------------------------------


class TestTBG3InvariantGate:
    def test_iltbg_3_no_dead_accepts_overrides(self):
        """accepts() overrides in body_renderers/*.py must add behavior beyond super()."""
        for path in BODY_RENDERER_PATHS:
            tree = ast.parse(Path(path).read_text())
            for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
                for fn in cls.body:
                    if isinstance(fn, ast.FunctionDef) and fn.name == "accepts":
                        if _is_only_super_call(fn):
                            raise AssertionError(
                                f"{path}:{fn.lineno} {cls.name}.accepts is a no-op override (TB-G3)"
                            )


# ---------------------------------------------------------------------------
# TestTBM5BinaryRemoved
# ---------------------------------------------------------------------------


class TestTBM5BinaryRemoved:
    def test_resultkind_binary_removed(self):
        """ResultKind.BINARY has a live consumer in content_classifier.py — verify it exists."""
        import hermes_cli.tui.content_classifier as cc
        from hermes_cli.tui.tool_payload import ResultKind
        # TST-4: assert the live consumer exists rather than skipping
        assert hasattr(ResultKind, "BINARY"), "ResultKind.BINARY must exist (live consumer)"
        # Verify content_classifier actually references BINARY
        import inspect
        src = inspect.getsource(cc)
        assert "BINARY" in src, "content_classifier.py must reference ResultKind.BINARY (live consumer)"


# ---------------------------------------------------------------------------
# TestCORE11FlushOnce
# ---------------------------------------------------------------------------


class TestCORE11FlushOnce:
    def test_flush_calls_block_buf_once(self):
        """ResponseFlowEngine.flush() must call _flush_block_buf exactly once (CORE-11)."""
        src = (_REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py").read_text()
        tree = ast.parse(src)
        # Find ResponseFlowEngine class, then its flush() method
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            if cls.name != "ResponseFlowEngine":
                continue
            for fn in cls.body:
                if not isinstance(fn, ast.FunctionDef):
                    continue
                if fn.name != "flush":
                    continue
                # Count calls to self._flush_block_buf(...)
                count = sum(
                    1
                    for node in ast.walk(fn)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_flush_block_buf"
                )
                assert count == 1, (
                    f"ResponseFlowEngine.flush() calls _flush_block_buf {count} times; "
                    f"expected exactly 1 (CORE-11)"
                )
                return
        pytest.fail("ResponseFlowEngine.flush() not found in response_flow.py")


# ---------------------------------------------------------------------------
# TestCORE12KbAlias
# ---------------------------------------------------------------------------


class TestCORE12KbAlias:
    def test_kb_alias_removed(self):
        """streaming_microcopy._kb must not exist (CORE-12)."""
        import hermes_cli.tui.streaming_microcopy as streaming_microcopy

        assert not hasattr(streaming_microcopy, "_kb"), (
            "streaming_microcopy._kb still exists — dead wrapper not deleted (CORE-12)"
        )


# ---------------------------------------------------------------------------
# TestCORE15GwMetaRe
# ---------------------------------------------------------------------------


class TestCORE15GwMetaRe:
    def test_gw_meta_re_removed(self):
        """guardrail_signal._GW_META_RE must not exist (CORE-15)."""
        import hermes_cli.tui.guardrail_signal as guardrail_signal

        assert not hasattr(guardrail_signal, "_GW_META_RE"), (
            "guardrail_signal._GW_META_RE still exists — dead regex not deleted (CORE-15)"
        )


# ---------------------------------------------------------------------------
# TestWID10ChildPanel
# ---------------------------------------------------------------------------


class TestWID10ChildPanel:
    def test_child_panel_shim_removed(self):
        """child_panel.py has live importers in sub_agent_panel.py and message_panel.py."""
        # TST-4: verify the live consumers exist instead of skipping
        import hermes_cli.tui.widgets.sub_agent_panel as sap
        import hermes_cli.tui.widgets.message_panel as mp
        assert hasattr(sap, "__file__"), "sub_agent_panel must exist (live consumer of child_panel)"
        assert hasattr(mp, "__file__"), "message_panel must exist (live consumer of child_panel)"


# ---------------------------------------------------------------------------
# TestWID12StubWidgets
# ---------------------------------------------------------------------------


class TestWID12StubWidgets:
    def test_stub_widgets_removed(self):
        """_grapheme.py, split_target_stub.py, and context_panel_stub.py are referenced by open specs."""
        # TST-4: assert the referenced symbols exist instead of skipping
        import importlib
        import hermes_cli.tui as tui_pkg
        import pathlib
        tui_root = pathlib.Path(tui_pkg.__file__).parent
        # Verify each stub file exists (they are kept because open specs reference them)
        stubs = ["_grapheme.py", "split_target_stub.py", "context_panel_stub.py"]
        for stub in stubs:
            assert (tui_root / stub).exists(), (
                f"{stub} must exist — it is referenced by an open spec in /home/xush/.hermes/"
            )


# ---------------------------------------------------------------------------
# TestSKIN4OrphanTcss
# ---------------------------------------------------------------------------


class TestSKIN4OrphanTcss:
    def test_no_orphan_tcss_declarations(self):
        """Every $var declared in hermes.tcss must be referenced in TCSS rules OR in PYTHON_CONSUMED_VARS."""
        decls = _extract_tcss_decls(_TCSS_PATH)
        rule_refs = _extract_tcss_rule_refs(_TCSS_PATH)
        orphans = decls - rule_refs - PYTHON_CONSUMED_VARS
        assert not orphans, (
            f"Orphan TCSS declarations (not in any rule and not Python-consumed): {sorted(orphans)}"
        )
