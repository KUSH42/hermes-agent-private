"""Tests for unified MCP name parser helpers (Spec 02)."""
import pytest
from unittest.mock import patch, MagicMock


class TestMcpNameParser:
    def test_b1_parse_standard(self):
        from hermes_cli.tui.tool_category import parse_mcp_name
        assert parse_mcp_name("mcp__github__create_issue") == ("github", "create_issue")

    def test_b2_parse_dashes(self):
        from hermes_cli.tui.tool_category import parse_mcp_name
        assert parse_mcp_name("mcp__server-with-dashes__tool_name") == ("server-with-dashes", "tool_name")

    def test_b3_parse_non_mcp(self):
        from hermes_cli.tui.tool_category import parse_mcp_name
        assert parse_mcp_name("not_mcp") is None

    def test_b4_parse_single_separator(self):
        from hermes_cli.tui.tool_category import parse_mcp_name
        assert parse_mcp_name("mcp__only") is None

    def test_b5_strip_mcp_prefix(self):
        from hermes_cli.tui.tool_category import strip_mcp_prefix
        assert strip_mcp_prefix("mcp__github__create_issue") == "create_issue"

    def test_b6_strip_plain_tool_unchanged(self):
        from hermes_cli.tui.tool_category import strip_mcp_prefix
        assert strip_mcp_prefix("plain_tool") == "plain_tool"

    def test_b7_strip_partial_double_underscore_unchanged(self):
        from hermes_cli.tui.tool_category import strip_mcp_prefix
        assert strip_mcp_prefix("bash__v2") == "bash__v2"

    def test_b8_preserves_casing(self):
        from hermes_cli.tui.tool_category import parse_mcp_name
        assert parse_mcp_name("mcp__GitHub__CreateIssue") == ("GitHub", "CreateIssue")

    def test_b9_is_mcp_name_true(self):
        from hermes_cli.tui.tool_category import is_mcp_name
        assert is_mcp_name("mcp__github__create_issue") is True

    def test_b10_is_mcp_name_false(self):
        from hermes_cli.tui.tool_category import is_mcp_name
        assert is_mcp_name("bash") is False

    def test_b11_finalize_opt_out_returns_none(self):
        """disable_finalize_json=True causes finalize() to return None."""
        from hermes_cli.tui.tool_category import ToolSpec
        from hermes_cli.tui.body_renderers.streaming import MCPBodyRenderer
        fake_spec = ToolSpec(name="test_tool", disable_finalize_json=True)
        renderer = MCPBodyRenderer.__new__(MCPBodyRenderer)
        renderer.payload = MagicMock()
        renderer.payload.tool_name = "test_tool"
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=fake_spec):
            result = renderer.finalize(["some json content"])
        assert result is None

    def test_b12_str17_regression_old_substring_check_gone(self):
        """il-tbf2-exempt in payload content must NOT trigger opt-out (STR-17)."""
        from hermes_cli.tui.tool_category import ToolSpec
        from hermes_cli.tui.body_renderers.streaming import MCPBodyRenderer
        fake_spec = ToolSpec(name="test_tool", disable_finalize_json=False)
        renderer = MCPBodyRenderer.__new__(MCPBodyRenderer)
        renderer.payload = MagicMock()
        renderer.payload.tool_name = "test_tool"
        # Stub colors so the renderer doesn't need full init
        renderer._colors = MagicMock()
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=fake_spec):
            with patch("hermes_cli.tui.body_renderers.fallback.select_body_renderable") as mock_sbr:
                mock_sbr.return_value = None
                # "il-tbf2-exempt somedata" is not valid JSON → falls through to fallback
                renderer.finalize(["il-tbf2-exempt somedata"])
        # select_body_renderable called means we didn't short-circuit on the old substring check
        mock_sbr.assert_called_once()

    def test_b13_finalize_spec_for_none_does_not_raise(self):
        """finalize() with spec_for returning None (unknown tool) must not raise."""
        from hermes_cli.tui.body_renderers.streaming import MCPBodyRenderer
        renderer = MCPBodyRenderer.__new__(MCPBodyRenderer)
        renderer.payload = MagicMock()
        renderer.payload.tool_name = "unknown_tool"
        # Stub colors so the renderer doesn't need full init
        renderer._colors = MagicMock()
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=None):
            try:
                renderer.finalize(["not json"])
            except Exception as e:
                pytest.fail(f"finalize raised unexpectedly: {e}")


class TestILMCP1:
    """Invariant gate: MCP parser unification rules."""

    def test_no_mcp_regex_outside_tool_category(self):
        """No re.compile with 'mcp__' outside tool_category.py."""
        import ast, re
        from pathlib import Path
        tui_root = Path("hermes_cli/tui")
        for py in tui_root.rglob("*.py"):
            if py.name == "tool_category.py":
                continue
            src = py.read_text()
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr == "compile":
                        for arg in node.args:
                            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                                assert "mcp__" not in arg.value, (
                                    f"{py}: re.compile with 'mcp__' found outside tool_category.py"
                                )

    def test_no_raw_split_double_underscore(self):
        """No name.split('__')[N] (N >= 0) for server extraction outside tool_category.py.

        Negative-index access (e.g. [-1]) is permitted — it gets the last token,
        not the server component.  Only non-negative integer subscripts are flagged
        because those would be extracting specific positional components (e.g. [1]
        for the server name) without going through the canonical parser.
        """
        import ast
        from pathlib import Path
        tui_root = Path("hermes_cli/tui")
        for py in tui_root.rglob("*.py"):
            if py.name == "tool_category.py":
                continue
            src = py.read_text()
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Subscript):
                    val = node.value
                    if isinstance(val, ast.Call):
                        func = val.func
                        if isinstance(func, ast.Attribute) and func.attr == "split":
                            for arg in val.args:
                                if isinstance(arg, ast.Constant) and arg.value == "__":
                                    # Only flag non-negative integer subscripts
                                    # (negative indices like [-1] are fine — last-token access)
                                    sl = node.slice
                                    if isinstance(sl, ast.Constant) and isinstance(sl.value, int) and sl.value >= 0:
                                        assert False, (
                                            f"{py}:{node.lineno}: split('__')[{sl.value}] positional extraction"
                                        )

    def test_no_payload_prose_il_tbf2_exempt(self):
        """No 'il-tbf2-exempt' in-expression in body_renderers/."""
        import ast
        from pathlib import Path
        br_root = Path("hermes_cli/tui/body_renderers")
        for py in br_root.rglob("*.py"):
            src = py.read_text()
            assert "il-tbf2-exempt" not in src, (
                f"{py}: 'il-tbf2-exempt' substring check still present"
            )
