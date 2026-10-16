"""Render successful read envelopes as literal source text."""
from __future__ import annotations

from dataclasses import replace
from typing import ClassVar

from rich.text import Text

from agent.tool_result_classification import classify_tool_failure
from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.body_renderers.empty import EmptyStateRenderer
from hermes_cli.tui.file_result_model import read_file_content
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload


class ReadFileRenderer(BodyRenderer):
    kind: ClassVar = ResultKind.TEXT
    _kind_axis_keyed: ClassVar[bool] = False
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar = "head"

    @classmethod
    def can_render(cls, cls_result: ClassificationResult, payload: ToolPayload) -> bool:
        # il-mcp-1-exempt: RFB-1 requires the exact built-in name; MCP envelopes have no read_file contract.
        if payload.tool_name != "read_file" or getattr(cls_result, "_user_forced", False):
            return False
        failed, _ = classify_tool_failure(payload.tool_name, payload.output_raw)
        return not failed and read_file_content(payload.output_raw) is not None

    def __init__(self, payload, cls_result, *, app=None, decision=None, view_state=None):
        content = read_file_content(payload.output_raw)
        local_payload = replace(payload, output_raw=content, line_count=len(content.splitlines()))
        super().__init__(local_payload, cls_result, app=app, decision=decision, view_state=view_state)

    def build(self):
        if self.payload.output_raw == "":
            return EmptyStateRenderer(
                self.payload, self.cls_result, app=self._app,
                decision=self._decision, view_state=self._view_state,
            ).build()
        return Text(self.payload.output_raw)

    def build_widget(self, density=None, clamp_rows=None):
        if self.payload.output_raw == "":
            clamp_rows = None
        return super().build_widget(density=density, clamp_rows=clamp_rows)

    def copy_text(self) -> str:
        return self.payload.output_raw
