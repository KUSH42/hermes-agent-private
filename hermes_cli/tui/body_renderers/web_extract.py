"""Returned page sections under web-renderers-concept.md E-1 through E-5."""
from __future__ import annotations

from typing import ClassVar

from rich.console import Console
from rich.style import Style
from rich.text import Text
from textual import events

from hermes_cli.tui.body_renderers._grammar import GLYPH_ELLIPSIS, build_rule
from hermes_cli.tui.body_renderers.web_markdown import render_markdown_rows
from hermes_cli.tui.body_renderers.base import BodyRenderer, tail_indices, web_omission_marker
from hermes_cli.tui.body_renderers.streaming import WebRenderer
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.web_result_model import BLOCKED_BY_POLICY, NO_CONTENT, NO_PAGES, interpret_web_result
from hermes_cli.tui.widgets import CopyableRichLog


class _WebExtractLog(CopyableRichLog):
    """Restore page identity when the available body width changes."""

    def __init__(self, renderer, density, clamp_rows):
        super().__init__(highlight=False, markup=False, wrap=True, min_width=1)
        self.styles.height = "auto"
        self._web_width = 0
        self._renderer = renderer
        self._density = density
        self._clamp_rows = clamp_rows

    def on_resize(self, event: events.Resize) -> None:
        width_changed = event.size.width != self._web_width
        self._web_width = event.size.width
        super().on_resize(event)
        if width_changed and event.size.width > 0:
            self.clear()
            if getattr(self._renderer._view_state, "denied", False):
                body = self._renderer._render_denied_marker()
            else:
                body = self._renderer.display_body(event.size.width, self._density, self._clamp_rows)
            if body.plain:
                self.write(body, width=event.size.width)


class WebExtractRenderer(BodyRenderer):
    kind: ClassVar = ResultKind.TEXT
    _kind_axis_keyed: ClassVar[bool] = False
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar = "tail"
    kind_icon: ClassVar[str] = WebRenderer.kind_icon

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        # il-mcp-1-exempt: WR-E owns only the exact built-in web_extract envelope; MCP tools retain their existing renderers.
        if getattr(cls_result, "_user_forced", False):  # il-gal-exempt: pick_renderer stamps this marker with object.__setattr__.
            return False
        return payload.tool_name == "web_extract" and interpret_web_result(
            payload.tool_name, payload.output_raw
        ) is not None

    def _model(self):
        model = interpret_web_result(self.payload.tool_name, self.payload.output_raw)
        if model is None:
            raise ValueError("WebExtractRenderer requires a recognized extraction payload")
        return model

    def _page_lines(self, entry, *, width: int | None = None):
        identity = [Text(f"{entry.ordinal}. {entry.title}", style=self.colors.accent)]
        if entry.url_text and entry.url_text.strip():
            identity.append(Text(entry.url_text, style=Style(color=self.colors.info, link=entry.url_target)))
        content = [Text(entry.content)] if entry.content and entry.content.strip() else []
        if width is not None and content:
            content = render_markdown_rows(entry.raw_content, width, self.colors)
        error = [Text(f"Error: {entry.error}", style=self.colors.error)] if entry.error else []
        status = [Text(BLOCKED_BY_POLICY, style=self.colors.warning)] if entry.blocked_by_policy else []
        status.extend(Text(value, style=self.colors.warning) for value in entry.disclosures)
        if not content and not error and not entry.blocked_by_policy:
            status.append(Text(NO_CONTENT, style=self.colors.muted))
        return identity, content, error, status

    def _logical_lines(self, *, copy=False, width: int | None = None):
        model = self._model()
        lines = []
        for entry in model.groups[0].entries:
            if lines:
                lines.append(Text() if copy else build_rule(colors=self.colors))
            parts = self._page_lines(entry, width=width)
            lines.extend(line for part in parts for line in part)
        if not lines:
            lines.append(Text(NO_PAGES, style=self.colors.muted))
        return lines

    def build(self):
        return Text("\n").join(self._logical_lines())

    def copy_text(self) -> str:
        return Text("\n").join(self._logical_lines(copy=True)).plain

    def summary_line(self, *, density=None, cls_result=None):
        model = self._model()
        return f"{model.result_count} pages · {model.page_error_count} page errors"

    def display_body(self, width: int, density, clamp_rows=None) -> Text:
        """Select evidence suffixes, restoring identity and status before measuring."""
        width = max(1, width)
        if density == DensityTier.TRACE or clamp_rows == 0 and density != DensityTier.HERO:
            return Text()
        if density == DensityTier.COMPACT:
            return Text(self.summary_line(), style=self.colors.muted)
        console = Console(width=width)

        def wrap(lines):
            return [row for line in lines for row in line.wrap(console, width)]

        full = wrap(self._logical_lines(width=width))
        if density == DensityTier.HERO or clamp_rows is None or len(full) <= clamp_rows:
            return Text("\n").join(full)
        entries = self._model().groups[0].entries
        parts = [tuple(wrap(lines) for lines in self._page_lines(entry, width=width)) for entry in entries]
        candidates = [(page, part, row) for page, sections in enumerate(parts)
                      for part in range(1, 4) for row in range(len(sections[part]))]

        def marker(**counts):
            return wrap([Text(web_omission_marker(0, width=width, pages=True, **counts),
                              style=self.colors.muted)])

        def shortened(label):
            single = label.plain.replace("\n", " ").replace("\t", " ")
            if single != label.plain:
                single += GLYPH_ELLIPSIS
            result = Text(single, style=label.style)
            result.truncate(width, overflow="ellipsis")
            return result

        for keep_count in range(len(candidates), 0, -1):
            selected = {candidates[index] for index in tail_indices(len(candidates), keep_count)}
            represented = {page for page, _, _ in selected}
            omitted = [entry for page, entry in enumerate(entries) if page not in represented]
            rows = []
            if omitted:
                rows.extend(wrap([Text(web_omission_marker(
                    len(omitted), fields=sum(len(entry.disclosures) for entry in omitted),
                    width=width, pages=True,
                    page_errors=sum(bool(entry.error or entry.blocked_by_policy) for entry in omitted),
                ), style=self.colors.muted)]))
            for page, entry in enumerate(entries):
                if page not in represented:
                    continue
                if any(previous in represented for previous in range(page)):
                    rows.extend(wrap([build_rule(colors=self.colors)]))
                identity, content, error, status = parts[page]
                if keep_count == 1:
                    identity = [shortened(label) for label in self._page_lines(entry)[0]]
                rows.extend(identity)
                omitted_content = sum((page, 1, row) not in selected for row in range(len(content)))
                if omitted_content:
                    rows.extend(marker(content_rows=omitted_content))
                rows.extend(row for index, row in enumerate(content) if (page, 1, index) in selected)
                if keep_count == 1 and len(error) > 1:
                    rows.append(shortened(self._page_lines(entry)[2][0]))
                    rows.extend(marker(error_rows=len(error) - 1))
                else:
                    rows.extend(error)
                rows.extend(status)
            if len(rows) <= clamp_rows:
                return Text("\n").join(rows)
        summary = web_omission_marker(
            len(entries), fields=sum(len(entry.disclosures) for entry in entries),
            width=width, pages=True, page_errors=self._model().page_error_count,
        )
        rows = wrap([Text(summary, style=self.colors.muted)])
        return Text("\n").join(rows) if len(rows) <= clamp_rows else Text()

    def build_widget(self, density=None, clamp_rows=None):
        if density is None:
            density = self._decision.tier if self._decision is not None else DensityTier.HERO
        if clamp_rows is None and density == DensityTier.DEFAULT and self._decision is not None:
            clamp_rows = self._decision.clamp_rows
        widget = _WebExtractLog(self, density, clamp_rows)
        # on_resize renders after layout determines the available body width.
        return widget
