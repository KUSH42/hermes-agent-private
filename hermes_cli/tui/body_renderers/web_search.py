"""Complete web search bodies under web-renderers-concept.md S-1 through S-5."""
from __future__ import annotations

from typing import ClassVar

from rich.console import Console
from rich.style import Style
from rich.text import Text
from textual import events

from hermes_cli.tui.body_renderers._grammar import GLYPH_ELLIPSIS
from hermes_cli.tui.body_renderers.web_markdown import render_markdown_rows
from hermes_cli.tui.body_renderers.base import BodyRenderer, priority_indices, web_omission_marker
from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.web_result_model import NO_RESULTS, interpret_web_result
from hermes_cli.tui.widgets import CopyableRichLog


class _WebSearchLog(CopyableRichLog):
    """Recompute semantic omissions at the actual body width on resize."""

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


class WebSearchRenderer(BodyRenderer):
    kind: ClassVar = ResultKind.SEARCH
    _kind_axis_keyed: ClassVar[bool] = False
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar = "priority"
    kind_icon: ClassVar[str] = StreamingSearchRenderer.kind_icon

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        # il-mcp-1-exempt: WR-S owns only the exact built-in web_search envelope; MCP tools retain their existing renderers.
        if getattr(cls_result, "_user_forced", False):  # il-gal-exempt: pick_renderer stamps this marker with object.__setattr__.
            return False
        return payload.tool_name == "web_search" and interpret_web_result(
            payload.tool_name, payload.output_raw
        ) is not None

    def _model(self):
        model = interpret_web_result(self.payload.tool_name, self.payload.output_raw)
        if model is None:
            raise ValueError("WebSearchRenderer requires a recognized web search payload")
        return model

    def _entry_lines(self, entry, *, width: int | None = None) -> tuple[list[Text], list[Text], list[Text]]:
        identity = [Text(f"{entry.ordinal}. {entry.title}", style=self.colors.accent)]
        if entry.url_text and entry.url_text.strip():
            style = Style(color=self.colors.info, link=entry.url_target)
            identity.append(Text(entry.url_text, style=style))
        snippet = [Text(entry.snippet)] if entry.snippet else []
        if width is not None and entry.snippet:
            snippet = render_markdown_rows(entry.raw_snippet, width, self.colors)
        disclosures = [Text(value, style=self.colors.warning) for value in entry.disclosures]
        return identity, snippet, disclosures

    def _logical_lines(self, *, width: int | None = None) -> list[Text]:
        model = self._model()
        lines = []
        for group in model.groups:
            if lines:
                lines.append(Text())
            if len(model.groups) > 1:
                lines.append(Text(group.label, style=self.colors.accent))
            if not group.entries:
                lines.append(Text(NO_RESULTS, style=self.colors.muted))
            for index, entry in enumerate(group.entries):
                if index:
                    lines.append(Text())
                identity, snippet, disclosures = self._entry_lines(entry, width=width)
                lines.extend(identity + snippet + disclosures)
        lines.extend(Text(value, style=self.colors.warning) for value in model.disclosures)
        return lines

    def build(self):
        return Text("\n").join(self._logical_lines())

    def copy_text(self) -> str:
        return self.build().plain

    def summary_line(self, *, density=None, cls_result=None):
        return f"{self._model().result_count} results"

    def display_body(self, width: int, density, clamp_rows=None) -> Text:
        """Reduce snippet tails before selecting entries through the shared owner."""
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
        model = self._model()
        entries = [entry for group in model.groups for entry in group.entries]
        parts = [tuple(wrap(lines) for lines in self._entry_lines(entry, width=width)) for entry in entries]
        snippet_lengths = [len(part[1]) for part in parts]
        selected = priority_indices(len(entries), len(entries))

        def assemble(short_identity=False):
            rows = []
            offset = 0
            for group in model.groups:
                group_indices = [index for index in selected if offset <= index < offset + len(group.entries)]
                offset += len(group.entries)
                if not group_indices and group.entries:
                    continue
                if rows:
                    rows.append(Text())
                if len(model.groups) > 1:
                    rows.extend(wrap([Text(group.label, style=self.colors.accent)]))
                if not group.entries:
                    rows.extend(wrap([Text(NO_RESULTS, style=self.colors.muted)]))
                for position, index in enumerate(group_indices):
                    if position:
                        rows.append(Text())
                    identity, snippet, disclosures = parts[index]
                    if short_identity:
                        # Shorten each logical label without changing its exact link target.
                        identity = []
                        for label in self._entry_lines(entries[index])[0]:
                            single_line = label.plain.replace("\n", " ").replace("\t", " ")
                            if single_line != label.plain:
                                single_line += GLYPH_ELLIPSIS
                            label = Text(single_line, style=label.style)
                            label.truncate(width, overflow="ellipsis")
                            identity.append(label)
                    rows.extend(identity)
                    rows.extend(snippet[:snippet_lengths[index]])
                    omitted = len(snippet) - snippet_lengths[index]
                    if omitted:
                        rows.extend(wrap([Text(web_omission_marker(
                            0, width=width, snippet_rows=omitted
                        ), style=self.colors.muted)]))
                    rows.extend(disclosures)
            rows.extend(wrap([Text(value, style=self.colors.warning) for value in model.disclosures]))
            omitted_indices = set(range(len(entries))) - set(selected)
            if omitted_indices:
                rows.extend(wrap([Text(web_omission_marker(
                    len(omitted_indices), sum(bool(entries[index].disclosures) for index in omitted_indices),
                    width=width,
                ), style=self.colors.muted)]))
            return rows

        rows = assemble()
        while len(rows) > clamp_rows:
            candidate = next((index for index in reversed(selected) if snippet_lengths[index]), None)
            if candidate is None:
                break
            snippet_lengths[candidate] -= 1
            rows = assemble()
        while len(rows) > clamp_rows and len(selected) > 1:
            selected = priority_indices(len(entries), len(selected) - 1)
            rows = assemble()
        if len(rows) > clamp_rows and selected:
            rows = assemble(short_identity=True)
        if len(rows) > clamp_rows:
            marker = web_omission_marker(
                len(entries), sum(bool(entry.disclosures) for entry in entries),
                len(model.disclosures), width=width,
            )
            rows = wrap([Text(marker, style=self.colors.muted)])
            if len(rows) > clamp_rows:
                return Text()
        return Text("\n").join(rows)

    def build_widget(self, density=None, clamp_rows=None):
        if density is None:
            density = self._decision.tier if self._decision is not None else DensityTier.HERO
        if clamp_rows is None and density == DensityTier.DEFAULT and self._decision is not None:
            clamp_rows = self._decision.clamp_rows
        widget = _WebSearchLog(self, density, clamp_rows)
        if getattr(self._view_state, "denied", False):
            widget.write(self._render_denied_marker())
            return widget
        # on_resize renders after layout determines the available body width.
        return widget
