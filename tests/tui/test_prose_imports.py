"""Prose widgets must import without depending on prior test collection."""

from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("first", ["prose", "renderers"])
def test_prose_import_order_preserves_compatibility_exports(first):
    """Fresh imports must work in either order and retain class identity."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import hermes_cli.tui.widgets.{first}\n"
            "from hermes_cli.tui.widgets import prose, renderers\n"
            "from hermes_cli.tui.widgets.renderers import InlineProseLog, MathBlockWidget\n"
            "assert InlineProseLog is prose.InlineProseLog\n"
            "assert MathBlockWidget is prose.MathBlockWidget\n"
            "assert issubclass(InlineProseLog, renderers.CopyableRichLog)\n"
            "assert not hasattr(renderers, 'missing_prose_widget')\n",
        ],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
