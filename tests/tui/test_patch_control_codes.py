"""Keep terminal decoration out of patch recognition and source rendering."""
from __future__ import annotations

import pytest
from textual.app import App
from textual._context import active_app

from hermes_cli.tui.body_renderers import pick_renderer
from hermes_cli.tui.body_renderers.code import CodeRenderer
from hermes_cli.tui.body_renderers.diff import DiffRenderer
from hermes_cli.tui.content_classifier import classify_content
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_category import ToolCategory
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload


def _payload(raw: str) -> ToolPayload:
    return ToolPayload(
        tool_name="patch", category=ToolCategory.FILE,
        args={"path": "/tmp/example.py"}, input_display=None,
        output_raw=raw, line_count=0,
    )


@pytest.mark.parametrize("prefix", ["\x1b[38;2;232;168;56m", "[38;2;232;168;56m"])
def test_colored_patch_selects_diff_instead_of_python_source(prefix):
    plain = "--- a/example.py\n+++ b/example.py\n@@ -1 +1 @@\n-old\n+new"
    raw = "\n".join(prefix + line + "\x1b[0m" for line in plain.splitlines())
    payload = _payload(raw)
    result = classify_content(payload)
    assert result.kind == ResultKind.DIFF
    assert pick_renderer(result, payload, phase=ToolCallState.DONE,
                         density=DensityTier.DEFAULT) is DiffRenderer

    renderer = DiffRenderer(payload, result)
    expected = DiffRenderer(_payload(plain), result)
    assert renderer.build().plain == expected.build().plain
    assert renderer.diff_lines == plain.splitlines()
    assert renderer.summary_line() == "1 files · +1 −1"

    def body_text(instance):
        widget = instance.build_widget()._body
        token = active_app.set(App())
        try:
            return [child.render().plain for child in widget._pending_children]
        finally:
            active_app.reset(token)

    assert body_text(renderer) == body_text(expected)
    assert payload.output_raw == raw


@pytest.mark.parametrize("prefix", ["\x1b[1;36m", "[1;36m"])
def test_code_override_keeps_control_codes_out_of_source_and_copy(prefix):
    raw = prefix + "value = 1" + "\x1b[0m\n"
    payload = _payload(raw)
    renderer = CodeRenderer(payload, ClassificationResult(ResultKind.CODE, 1.0))
    assert list(renderer.build().renderables)[1].code == "value = 1\n"
    assert renderer.build_widget()._body.code == "value = 1\n"
    assert payload.output_raw == raw
