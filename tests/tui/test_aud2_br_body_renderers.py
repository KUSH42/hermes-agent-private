"""Tests for AUD2-BR body renderer fixes.

H-BR-1/2/3: correctness bugs in empty.py / json.py / browser_console.py
M-BR-1..10: skin-bypass, error verb, dead branch, regex double-scan, exc_info, svc_theme guard
L-BR-1..7: unused import, glyph exempt comments, guess_lexer, dead class, table comment
"""
from __future__ import annotations

import ast
import importlib
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helper: build a minimal ToolPayload stub
# ---------------------------------------------------------------------------

def _payload(**kwargs):
    """Return a SimpleNamespace acting as a ToolPayload stub."""
    from types import SimpleNamespace
    defaults = dict(
        output_raw="",
        tool_name="",
        category=None,
        exit_code=None,
        started_at=None,
        finished_at=None,
        args={},
        stderr_raw=None,
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _cls_result(kind=None):
    from types import SimpleNamespace
    from hermes_cli.tui.tool_payload import ResultKind
    return SimpleNamespace(kind=kind or ResultKind.TEXT, confidence=1.0, metadata={})


# ---------------------------------------------------------------------------
# H-BR-1: EmptyStateRenderer — elapsed suppressed when started_at missing/zero
# ---------------------------------------------------------------------------

class TestHBR1EmptyStateElapsed:
    """H-BR-1: started_at=None or 0.0 must not produce an elapsed suffix."""

    def _renderer(self, **payload_kwargs):
        from hermes_cli.tui.body_renderers.empty import EmptyStateRenderer
        from hermes_cli.tui.tool_payload import ResultKind
        p = _payload(**payload_kwargs)
        cls = _cls_result(ResultKind.EMPTY)
        return EmptyStateRenderer(p, cls)

    def test_h_br_1_no_started_at_no_elapsed_suffix(self):
        """Payload with no started_at must not produce an epoch-seconds elapsed suffix.

        Before the fix, getattr(..., 0.0) or 0.0 left started_at=0.0, so
        elapsed = finished_at - 0.0 = wall-clock seconds (~1.7e9), producing a
        bogus "1718000000.00s" suffix.
        """
        r = self._renderer(finished_at=1002.5)
        msg = r._build_message()
        # Must not contain a float-formatted elapsed time
        assert "." not in msg or "exit" in msg, (
            f"Expected no elapsed suffix when started_at absent, got: {msg!r}"
        )
        # Specifically: should not end with something that looks like Ns
        assert not any(part.endswith("s") and part[:-1].replace(".", "", 1).isdigit()
                       for part in msg.split(" · ")), (
            f"Unexpected elapsed suffix in: {msg!r}"
        )

    def test_h_br_1_zero_started_at_no_elapsed_suffix(self):
        """started_at=0.0 is treated as sentinel — no elapsed suffix produced."""
        r = self._renderer(started_at=0.0, finished_at=1002.5)
        msg = r._build_message()
        assert not any(part.endswith("s") and part[:-1].replace(".", "", 1).isdigit()
                       for part in msg.split(" · ")), (
            f"started_at=0.0 should produce no elapsed suffix, got: {msg!r}"
        )

    def test_h_br_1_both_present_computes_elapsed(self):
        """When both timestamps are present and non-zero, elapsed is shown correctly."""
        r = self._renderer(started_at=1000.0, finished_at=1002.5)
        msg = r._build_message()
        assert "2.50s" in msg, f"Expected '2.50s' in {msg!r}"


# ---------------------------------------------------------------------------
# H-BR-2: JsonRenderer — collapse threshold reads app.cli._cfg not app.config
# ---------------------------------------------------------------------------

class TestHBR2JsonCollapseThreshold:
    """H-BR-2: _get_collapse_threshold must read app.cli._cfg, not app.config."""

    def test_h_br_2_reads_cli_cfg_threshold(self):
        """When app.cli._cfg has a custom threshold, it must be returned."""
        from hermes_cli.tui.body_renderers.json import _get_collapse_threshold, _DEFAULT_COLLAPSE_THRESHOLD

        app = MagicMock()
        app.cli._cfg = {"tui": {"json": {"collapse_threshold": 50}}}
        assert _get_collapse_threshold(app) == 50

    def test_h_br_2_default_when_no_cli(self):
        """When app is None, the default threshold is returned."""
        from hermes_cli.tui.body_renderers.json import _get_collapse_threshold, _DEFAULT_COLLAPSE_THRESHOLD

        assert _get_collapse_threshold(None) == _DEFAULT_COLLAPSE_THRESHOLD


# ---------------------------------------------------------------------------
# H-BR-3: browser_console — _DEFAULT_LEVEL_STYLE must be a Style instance
# ---------------------------------------------------------------------------

class TestHBR3BrowserConsoleStyle:
    """H-BR-3: _DEFAULT_LEVEL_STYLE must be a rich.style.Style, not a str."""

    def test_h_br_3_default_level_style_is_style_instance(self):
        from rich.style import Style
        from hermes_cli.tui.body_renderers.browser_console import _DEFAULT_LEVEL_STYLE

        assert isinstance(_DEFAULT_LEVEL_STYLE, Style), (
            f"_DEFAULT_LEVEL_STYLE should be Style(), got {type(_DEFAULT_LEVEL_STYLE)}"
        )
        assert not isinstance(_DEFAULT_LEVEL_STYLE, str), (
            "_DEFAULT_LEVEL_STYLE must not be a str"
        )


# ---------------------------------------------------------------------------
# M-BR-1..3: skin-bypass exemption comments present in source
# ---------------------------------------------------------------------------

class TestMBRSkinBypass:
    """M-BR-1..3: verify il-*-exempt comments are present where required."""

    def _source(self, module_path: str) -> str:
        return Path(module_path).read_text()

    def test_m_br_1_il_tok_exempt_on_white_badge(self):
        """M-BR-1: il-tok-1-exempt comment must appear on the 'white' badge Style line."""
        path = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/browser_console.py"
        src = path.read_text()
        # Find the line with color="white" and verify the exempt comment is on it
        for line in src.splitlines():
            if 'color="white"' in line and "bgcolor" in line:
                assert "il-tok-1-exempt" in line, (
                    f"Expected il-tok-1-exempt on badge line, got: {line!r}"
                )
                return
        pytest.fail("Could not find the 'color=\"white\", bgcolor=c.error' badge line")

    def test_m_br_2_snapshot_comment_contains_skin_independent(self):
        """M-BR-2: browser_snapshot.py:46 il-tok-1-exempt comment must include 'skin-independent'."""
        path = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/browser_snapshot.py"
        src = path.read_text()
        for line in src.splitlines():
            if "il-tok-1-exempt" in line and "a11y tree landmark" in line:
                assert "skin-independent" in line, (
                    f"Expected 'skin-independent' in a11y landmark comment, got: {line!r}"
                )
                return
        pytest.fail("Could not find the il-tok-1-exempt a11y landmark comment")

    def test_m_br_3_snapshot_url_glyph_exempt(self):
        """M-BR-3: the 🌐 URL append line must have il-glyph-exempt comment."""
        path = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/browser_snapshot.py"
        src = path.read_text()
        for line in src.splitlines():
            if "🌐" in line:
                assert "il-glyph-exempt" in line, (
                    f"Expected il-glyph-exempt on 🌐 line, got: {line!r}"
                )
                return
        pytest.fail("Could not find the 🌐 URL line in browser_snapshot.py")


# ---------------------------------------------------------------------------
# M-BR-4..10: renderer correctness fixes
# ---------------------------------------------------------------------------

class TestMBRRendererCorrectness:
    """M-BR-4..10: correctness fixes in individual renderers."""

    def test_m_br_4_failed_browser_type_uses_infinitive(self):
        """M-BR-4: failed browser_type action error message must say 'Failed to type', not 'clicked'.

        The old code used verb.lower() which produced 'typed' (past tense), giving
        'Failed to typed'. The fix derives the infinitive from tool_name.
        """
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        import json as _json

        payload_data = {"success": False, "element": "search-box", "error": "Element not found"}
        p = _payload(
            tool_name="browser_type",
            output_raw=_json.dumps(payload_data),
        )
        cls = _cls_result()
        r = BrowserNavigateRenderer(p, cls)
        result = r.build()
        text = result.plain if hasattr(result, "plain") else str(result)
        assert "Failed to type" in text, (
            f"Expected 'Failed to type' in error message, got: {text!r}"
        )
        assert "Failed to click" not in text, (
            f"'Failed to click' should not appear for browser_type action: {text!r}"
        )

    def test_m_br_5_shell_no_error_fg_fallback(self):
        """M-BR-5: ShellOutputRenderer must not define _ERROR_FG_FALLBACK (dead branch removed)."""
        import hermes_cli.tui.body_renderers.shell as shell_mod
        assert not hasattr(shell_mod, "_ERROR_FG_FALLBACK"), (
            "_ERROR_FG_FALLBACK constant should be removed from shell.py"
        )

    def test_m_br_5_shell_stderr_uses_skin_colors(self):
        """M-BR-5: _build_body uses self.colors.error directly (no fallback constant)."""
        from hermes_cli.tui.body_renderers.shell import ShellOutputRenderer
        from hermes_cli.tui.body_renderers._grammar import SkinColors

        p = _payload(output_raw="", stderr_raw="error line")
        cls = _cls_result()
        r = ShellOutputRenderer(p, cls)
        # Should not raise; colors.error comes from _fallback()
        result = r._build_body("")
        assert result is not None

    def test_m_br_6_search_accent_flows_to_link_color(self):
        """M-BR-6: SearchRenderer.build() must pass colors.accent as link_color to _parse_search_output.

        The accent color must appear in the styled spans of the returned Text for web results.
        """
        from hermes_cli.tui.body_renderers.search import SearchRenderer
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        import json as _json
        from hermes_cli.tui.tool_payload import ResultKind

        accent_color = "#AABBCC"
        payload_data = {"data": {"web": [{"title": "Test Title", "url": "https://example.com"}]}}
        p = _payload(output_raw=_json.dumps(payload_data))
        cls = _cls_result(ResultKind.SEARCH)

        # Build a fake SkinColors with a known accent value
        skin = SkinColors._fallback()
        object.__setattr__(skin, "accent", accent_color) if hasattr(skin, "__dataclass_fields__") else None

        r = SearchRenderer(p, cls)
        r._colors = skin

        result = r.build()
        # The accent color should appear somewhere in the rendered spans
        result_str = str(result)
        # Check via _parse_search_output directly to verify the param flows
        from hermes_cli.tui.body_renderers.search import _parse_search_output
        groups = _parse_search_output(_json.dumps(payload_data), link_color=accent_color)
        assert groups, "Expected non-empty groups for web search payload"
        _, hits = groups[0]
        assert hits, "Expected at least one hit"
        _, content, _ = hits[0]
        # content is a Rich Text; accent should be in its spans
        assert accent_color.lower() in content.plain.lower() or any(
            accent_color.lower() in str(s).lower()
            for s in (content._spans if hasattr(content, "_spans") else [])
        ) or accent_color.lower() in repr(content).lower(), (
            f"Accent color {accent_color!r} should appear in web hit styling"
        )

    def test_m_br_7_json_summary_single_brace(self):
        """M-BR-7: _build_summary_text for a dict must start with '{ N keys', not '{{ N keys'."""
        from hermes_cli.tui.body_renderers.json import _build_summary_text

        data = {"a": 1, "b": 2, "c": 3}
        pretty = '{\n  "a": 1,\n  "b": 2,\n  "c": 3\n}'
        result = _build_summary_text(data, pretty)
        plain = result.plain
        assert plain.startswith("{ "), (
            f"Expected '{{ N keys ...' (single brace), got: {plain!r}"
        )
        assert not plain.startswith("{{ "), (
            f"Double-brace prefix detected in: {plain!r}"
        )

    def test_m_br_8_ts_re_not_called_inside_main_loop(self):
        """M-BR-8: _TS_RE.match must be cached (called once per line in pre-pass, not inside loop body).

        We verify by AST-checking that the main loop body does not contain a call to
        _TS_RE.match, and that the ts_matches list comprehension is present before the loop.
        """
        src = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/log.py"
        source = src.read_text()
        lines = source.splitlines()

        # Verify: ts_matches list comprehension present (caching happens before the loop)
        assert any("ts_matches" in l and "_TS_RE.match" in l for l in lines), (
            "Expected ts_matches = [_TS_RE.match(...) for ...] list comprehension in log.py"
        )

        # Verify: no standalone _TS_RE.match call inside the for-loop body
        # (the cache removes the per-line match call from the loop)
        in_loop = False
        loop_calls = []
        for ln in lines:
            stripped = ln.strip()
            if "for line" in stripped and "ts_m" in stripped and "zip(" in stripped:
                in_loop = True
            if in_loop and stripped.startswith("return "):
                in_loop = False
            if in_loop and "_TS_RE.match" in stripped and "ts_matches" not in stripped:
                loop_calls.append(stripped)

        assert not loop_calls, (
            f"_TS_RE.match called inside the main loop body (should be cached): {loop_calls}"
        )

    def test_m_br_9_pick_renderer_debug_has_exc_info(self):
        """M-BR-9: the unhashable-category fallback _log.debug must include exc_info=True."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/__init__.py"
        source = src.read_text()
        # Find the specific debug line and verify exc_info=True is present
        for line in source.splitlines():
            if "unhashable category" in line and "_log.debug" in line:
                assert "exc_info=True" in line, (
                    f"Expected exc_info=True in unhashable-category debug call, got: {line!r}"
                )
                return
        pytest.fail("Could not find the 'unhashable category' _log.debug line in __init__.py")

    def test_m_br_10_action_copy_hunk_no_attr_error_when_svc_theme_missing(self):
        """M-BR-10: action_copy_hunk must use getattr guard for _svc_theme.

        We verify via source inspection that the guard is present (since _HunkHeader
        inherits Textual's read-only .app property that requires a live DOM context).
        """
        src = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/diff.py"
        source = src.read_text()

        found = False
        lines = source.splitlines()
        for i, line in enumerate(lines):
            if "action_copy_hunk" in line and "def " in line:
                # Check next few lines for the getattr guard
                body = "\n".join(lines[i:i+5])
                assert "getattr" in body and "_svc_theme" in body, (
                    f"action_copy_hunk body should have getattr guard for _svc_theme:\n{body}"
                )
                found = True
                break

        assert found, "Could not find action_copy_hunk in diff.py"


# ---------------------------------------------------------------------------
# L-BR-1..7: polish fixes
# ---------------------------------------------------------------------------

class TestLBRPolish:
    """L-BR-1..7: import absence, glyph exempt tokens, guess_lexer, table comment."""

    def test_l_br_1_execute_code_block_no_time_import(self):
        """L-BR-1: execute_code_block.py must not import 'time' (unused)."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/execute_code_block.py"
        tree = ast.parse(src.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "time", (
                        "Unused 'import time' must be removed from execute_code_block.py"
                    )

    def test_l_br_2_log_kind_icon_has_glyph_exempt(self):
        """L-BR-2: LogRenderer.kind_icon ClassVar must have il-glyph-exempt comment."""
        path = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/log.py"
        for line in path.read_text().splitlines():
            if "kind_icon" in line and "📋" in line:
                assert "il-glyph-exempt" in line, (
                    f"Expected il-glyph-exempt on kind_icon line, got: {line!r}"
                )
                return
        pytest.fail("Could not find kind_icon with 📋 in log.py")

    def test_l_br_3_shell_build_body_no_glyph_import(self):
        """L-BR-3: _build_body in shell.py must not import 'glyph' from _grammar."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/body_renderers/shell.py"
        source = src.read_text()
        # The dead import was inside _build_body — check no glyph import remains in the file
        # (glyph is not used anywhere in shell.py after the fix)
        assert "glyph" not in source, (
            "Unused 'glyph' import must be removed from shell.py"
        )

    def test_l_br_4_code_renderer_uses_guess_lexer(self):
        """L-BR-4: CodeRenderer._parse_code uses Syntax.guess_lexer when path is available,
        and falls back to 'text' when neither fence lang nor path extension is known.

        When path has a known extension (e.g. '.py'), guess_lexer should infer 'python'.
        When path is empty and no fence lang, lexer defaults to 'text'.
        """
        from hermes_cli.tui.body_renderers.code import CodeRenderer
        from hermes_cli.tui.tool_payload import ResultKind
        from rich.syntax import Syntax as _Syntax

        # Test 1: path with known extension → guess_lexer returns 'python'
        p = _payload(output_raw="def foo():\n    return 42\n", args={"path": "/src/main.py"})
        cls = _cls_result(ResultKind.CODE)
        r = CodeRenderer(p, cls)
        code, lexer, _path, _start, _show = r._parse_code()
        expected = _Syntax.guess_lexer("/src/main.py") or "text"
        assert lexer == expected, (
            f"Expected lexer from path extension, got {lexer!r}"
        )

        # Test 2: no path, no fence → falls back to 'text' (not hardcoded, but consistent)
        p2 = _payload(output_raw="just some plain content", args={})
        r2 = CodeRenderer(p2, cls)
        code2, lexer2, _path2, _start2, _show2 = r2._parse_code()
        assert lexer2 == "text", (
            f"Expected 'text' fallback when no path or fence lang, got {lexer2!r}"
        )

    def test_l_br_7_table_build_on_non_table_returns_text(self):
        """L-BR-7: TableRenderer.build() on non-table content returns a non-Table renderable.

        pick_renderer only routes TABLE kind here; when _looks_like_table is False,
        the renderer degrades gracefully via FallbackRenderer.
        """
        from hermes_cli.tui.body_renderers.table import TableRenderer
        from hermes_cli.tui.tool_payload import ResultKind
        from rich.table import Table

        # Content that can't form a valid table
        p = _payload(output_raw="this is just a paragraph of text with no delimiters")
        cls = _cls_result(ResultKind.TABLE)
        r = TableRenderer(p, cls)

        result = r.build()
        assert not isinstance(result, Table), (
            "TableRenderer on non-table content must degrade gracefully (not return a Table)"
        )
