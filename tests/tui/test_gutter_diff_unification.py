"""Tests for H-GUT-2: diff gutter unification in body_renderers/streaming.py.

Spec: /home/xush/.hermes/spec_gut_c_diff_gutter_unification.md
"""
from __future__ import annotations

import ast
import pathlib

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = pathlib.Path(__file__).parents[2]


def _fallback_colors():
    from hermes_cli.tui.body_renderers import SkinColors
    return SkinColors._fallback()


def _render(plain: str, colors=None):
    """Call _render_streaming_diff_line with fallback colors."""
    from hermes_cli.tui.body_renderers.streaming import _render_streaming_diff_line
    if colors is None:
        colors = _fallback_colors()
    return _render_streaming_diff_line(plain, colors)


def _first_span_meta(text):
    """Return the meta dict of the first span in a Rich Text object."""
    # Rich Text._spans is a list of Span(start, end, style).
    # The meta dict is accessible via span.style.meta.
    if not text._spans:
        return {}
    span = text._spans[0]
    style = span.style
    if hasattr(style, "meta"):
        return dict(style.meta)
    return {}


# ---------------------------------------------------------------------------
# TestStreamingDiffGutter — 7 tests
# ---------------------------------------------------------------------------

class TestStreamingDiffGutter:
    def test_streaming_diff_add_gutter_non_copyable(self):
        """render '+foo' — first span must carry meta={'copyable': False}."""
        t = _render("+foo")
        meta = _first_span_meta(t)
        assert meta.get("copyable") is False, (
            f"Expected meta={{'copyable': False}} on first span of '+foo' result, got {meta!r}"
        )

    def test_streaming_diff_del_gutter_non_copyable(self):
        """render '-bar' — first span must carry meta={'copyable': False}."""
        t = _render("-bar")
        meta = _first_span_meta(t)
        assert meta.get("copyable") is False, (
            f"Expected meta={{'copyable': False}} on first span of '-bar' result, got {meta!r}"
        )

    def test_streaming_diff_context_gutter_non_copyable(self):
        """render ' baz' — first span must carry meta={'copyable': False}."""
        t = _render(" baz")
        meta = _first_span_meta(t)
        assert meta.get("copyable") is False, (
            f"Expected meta={{'copyable': False}} on first span of ' baz' result, got {meta!r}"
        )

    def test_streaming_diff_matches_canonical_for_add(self):
        """_render_streaming_diff_line('+x').plain starts with '+ '."""
        from hermes_cli.tui.body_renderers._grammar import diff_gutter
        colors = _fallback_colors()
        t = _render("+x", colors)
        canonical_prefix = diff_gutter("+", colors=colors).plain
        assert t.plain.startswith(canonical_prefix), (
            f"Expected plain to start with {canonical_prefix!r}, got {t.plain!r}"
        )

    def test_streaming_diff_matches_canonical_for_del(self):
        """_render_streaming_diff_line('-x').plain starts with '- '."""
        from hermes_cli.tui.body_renderers._grammar import diff_gutter
        colors = _fallback_colors()
        t = _render("-x", colors)
        canonical_prefix = diff_gutter("-", colors=colors).plain
        assert t.plain.startswith(canonical_prefix), (
            f"Expected plain to start with {canonical_prefix!r}, got {t.plain!r}"
        )

    def test_streaming_diff_hunk_header_passthrough(self):
        """'@@ -1,1 +1,1 @@' is returned dim, no diff_gutter prefix."""
        from hermes_cli.tui.body_renderers.streaming import FileRenderer
        result = FileRenderer.render_diff_line_static("@@ -1,1 +1,1 @@")
        from rich.text import Text
        assert isinstance(result, Text)
        # The plain text should be the hunk header unchanged
        assert result.plain == "@@ -1,1 +1,1 @@"
        # First span is dim, not carrying copyable=False from diff_gutter
        meta = _first_span_meta(result)
        assert meta.get("copyable") is not False, (
            f"Hunk header must not use diff_gutter; got meta {meta!r} on first span"
        )

    def test_streaming_diff_file_header_passthrough(self):
        """'--- a/foo.py' is styled with bold-underline filename, no diff_gutter prefix."""
        from hermes_cli.tui.body_renderers.streaming import FileRenderer
        result = FileRenderer.render_diff_line_static("--- a/foo.py")
        from rich.text import Text
        assert isinstance(result, Text)
        # The plain must start with '---' prefix, not '- ' gutter
        assert result.plain.startswith("---"), (
            f"File header should start with '---', got {result.plain!r}"
        )
        # Must NOT carry copyable=False on first span — it's not a gutter line
        meta = _first_span_meta(result)
        assert meta.get("copyable") is not False, (
            f"File header must not use diff_gutter; got meta {meta!r} on first span"
        )


# ---------------------------------------------------------------------------
# TestStreamingDiffInvariant — 1 test (mirrors test_invariants.py gate)
# ---------------------------------------------------------------------------

class TestStreamingDiffInvariant:
    def test_invariants_no_open_coded_diff_gutter(self):
        """AST scan confirms zero open-coded gutter literals in body_renderers/."""
        br_dir = _REPO_ROOT / "hermes_cli" / "tui" / "body_renderers"
        offenders: list[str] = []

        for py_file in sorted(br_dir.glob("*.py")):
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(py_file))

            exempt_lines: set[int] = set()
            if py_file.name == "_grammar.py":
                for node in ast.walk(tree):
                    if (isinstance(node, ast.FunctionDef)
                            and node.name == "diff_gutter"):
                        exempt_lines = set(
                            range(node.lineno, (node.end_lineno or node.lineno) + 1)
                        )
                        break

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if not (isinstance(func, ast.Attribute) and func.attr == "append"):
                    continue
                if not node.args:
                    continue
                first_arg = node.args[0]
                if not isinstance(first_arg, ast.Constant):
                    continue
                if first_arg.value not in ("+ ", "- "):
                    continue
                if node.lineno in exempt_lines:
                    continue
                offenders.append(
                    f"{py_file.relative_to(_REPO_ROOT)}:{node.lineno}: "
                    f"open-coded gutter literal {first_arg.value!r}"
                )

        assert offenders == [], (
            "H-GUT-2: open-coded diff gutter literals found in body_renderers/:\n"
            + "\n".join(offenders)
        )
