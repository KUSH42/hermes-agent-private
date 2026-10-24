"""Tests for TitledRule — spec_chrome_dedup CHR-2 (right padding)."""
import re
import sys
import os

import pytest

# Import helper from test_nameplate_and_polish (same test dir)
sys.path.insert(0, os.path.dirname(__file__))
from test_nameplate_and_polish import _make_titled_rule

from hermes_cli.tui.widgets.renderers import TitledRule


class TestRightPadding:
    def test_titled_rule_has_right_padding(self):
        css = TitledRule.DEFAULT_CSS
        assert re.search(r"padding(?:-right)?\s*:\s*(?:0 2 0 0|2\b)", css), (
            f"TitledRule.DEFAULT_CSS must contain padding-right >= 2; got: {css!r}"
        )

    def test_titled_rule_metrics_not_at_terminal_right_edge(self):
        rule = _make_titled_rule()
        # Simulate content width = 78 (terminal=80 minus 2 padding cells).
        # Instance assignment shadows the subclass _rule_width override.
        rule._rule_width = lambda: 78  # type: ignore[method-assign]
        result = rule._render_normal()
        assert 0 < result.cell_len <= 78, (
            f"Rendered text must fit within 78-cell content area; got cell_len={result.cell_len}"
        )
