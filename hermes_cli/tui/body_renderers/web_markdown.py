"""Safe completed web Markdown rows; owns the W-5a presentation policy."""
from __future__ import annotations

import logging
import unicodedata
from urllib.parse import unquote

from markdown_it.token import Token
from rich import box
from rich.console import Console
from rich.default_styles import DEFAULT_STYLES
from rich.markdown import CodeBlock, Heading, Markdown, TableElement
from rich.segment import Segment
from rich.style import Style
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from hermes_cli.tui.body_renderers._grammar import SkinColors
from hermes_cli.tui.web_result_model import literal_web_text, web_link_target


_log = logging.getLogger(__name__)


class _ChildWidthError(ValueError):
    """A stock quote or list has no cells left for its child."""


class _WebConsole(Console):
    def render_lines(self, renderable, options=None, *args, **kwargs):
        # Stock quote/list elements calculate their child options before this call.
        if options is not None and options.max_width < 1:
            raise _ChildWidthError("Markdown child width is less than one cell")
        return super().render_lines(renderable, options, *args, **kwargs)


def _markdown_theme(colors: SkinColors) -> Theme:
    """Override every Rich Markdown style; preserve only skin colors and attributes."""
    styles = {key: Style() for key in DEFAULT_STYLES if key.startswith("markdown.")}
    for level in range(1, 7):
        styles[f"markdown.h{level}"] = Style(color=colors.accent, bold=True)
    for name in ("link", "link_url"):
        styles[f"markdown.{name}"] = Style(color=colors.info)
    for name in ("code", "code_block", "block_quote", "item.bullet", "item.number", "hr", "table.border"):
        styles[f"markdown.{name}"] = Style(color=colors.muted)
    for name in ("emph", "em"):
        styles[f"markdown.{name}"] = Style(italic=True)
    styles["markdown.strong"] = Style(bold=True)
    styles["markdown.s"] = Style(strike=True)
    styles["markdown.table.header"] = Style(bold=True)
    return Theme(styles)


def _text_token(content: str) -> Token:
    token = Token("text", "", 0)
    token.content = literal_web_text(content)
    return token


def _destination(value: str) -> str:
    return literal_web_text(value).replace("\n", "\\u000a").replace("\t", "\\u0009")


def _image_text(token: Token) -> str:
    alt = token.content
    destination = _destination(unquote(str(token.attrs.get("src", ""))))
    return f"{alt} ({destination})" if alt and destination else f"({destination})" if destination else alt


def _label_text(tokens: list[Token]) -> str:
    return "".join(
        " " if token.type == "softbreak" else "\n" if token.type == "hardbreak"
        else _image_text(token) if token.type == "image" else token.content
        for token in tokens
    )


def _rewrite(tokens: list[Token], allow_links: bool) -> list[Token]:
    result = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if token.type == "link_open":
            start = index
            depth = 1
            while index < len(tokens):
                depth += (tokens[index].type == "link_open") - (tokens[index].type == "link_close")
                if not depth:
                    break
                index += 1
            children = tokens[start:index]
            href = str(token.attrs.get("href", ""))
            check = unquote(href)
            label = _label_text(children)
            target = web_link_target(href)
            safe = allow_links and "&#" not in href and not any(
                unicodedata.category(char) == "Cc" for char in check
            ) and target is not None and bool(label)
            if safe:
                token.attrs["href"] = target
                result.extend([token, *_rewrite(children, allow_links), Token("link_close", "a", -1)])
            else:
                text = label
                if check and label != check:
                    text = f"{label} ({_destination(check)})" if label else _destination(check)
                result.append(_text_token(text))
            index += 1
        elif token.type == "html_block":
            inline = Token("inline", "", 0)
            inline.children = [_text_token(token.content.removesuffix("\n"))]
            result.extend([Token("paragraph_open", "p", 1), inline, Token("paragraph_close", "p", -1)])
        elif token.type in ("html_inline", "image"):
            result.append(_text_token(_image_text(token) if token.type == "image" else token.content))
        else:
            if token.children is not None:
                token.children = _rewrite(token.children, allow_links)
            if token.type in ("text", "code_inline", "fence", "code_block"):
                token.content = literal_web_text(token.content)
            result.append(token)
    return result


class _WebHeading(Heading):
    LEVEL_ALIGN = {f"h{level}": "left" for level in range(1, 7)}


class _WebCode(CodeBlock):
    def __rich_console__(self, console, options):
        lines = self.text.plain.split("\n")
        while lines and not lines[-1].strip():
            lines.pop()
        for line in lines:
            text = Text(line, style="markdown.code_block")
            text.expand_tabs(8)
            for row in text.wrap(console, options.max_width, overflow="fold"):
                yield row


class _WebTable(TableElement):
    def __rich_console__(self, console, options):
        table = Table(box=box.SIMPLE, pad_edge=False, style="markdown.table.border",
                      show_edge=True, collapse_padding=True)
        headers = [] if self.header is None or self.header.row is None else [
            cell.content for cell in self.header.row.cells
        ]
        for header in headers:
            heading = header.copy()
            heading.stylize("markdown.table.header")
            table.add_column(heading, overflow="fold")
        rows = [] if self.body is None else [[cell.content for cell in row.cells] for row in self.body.rows]
        for row in rows:
            table.add_row(*row)
        if table.__rich_measure__(console, options).minimum <= options.max_width:
            yield table
            return
        if not rows:
            heading = Text(" | ").join(headers)
            heading.stylize("markdown.table.header")
            for line in heading.wrap(console, options.max_width, overflow="fold"):
                yield line
            return
        for index, row in enumerate(rows):
            if index:
                yield Segment.line()
            for column, header in enumerate(headers):
                label = header.copy()
                label.append(":")
                label.stylize("markdown.table.header")
                value = row[column] if column < len(row) else Text()
                if value.plain:
                    label.append(" ")
                    label.append_text(value)
                for line in label.wrap(console, options.max_width, overflow="fold"):
                    yield line


class _WebMarkdown(Markdown):
    elements = {**Markdown.elements, "heading_open": _WebHeading,
                "fence": _WebCode, "code_block": _WebCode, "table_open": _WebTable}

    def __init__(self, raw: str):
        super().__init__(raw, hyperlinks=True)
        allow_links = not any(char not in "\n\t" and unicodedata.category(char) == "Cc" for char in raw)
        self.parsed = _rewrite(self.parsed, allow_links)


def render_markdown_rows(raw: str, width: int, colors: SkinColors) -> list[Text]:
    """Render safe physical rows at body width without changing the copy source."""
    width = max(1, width)
    console = _WebConsole(width=width, theme=_markdown_theme(colors))

    def plain_rows():
        text = Text(literal_web_text(raw))
        text.expand_tabs(8)
        return list(text.wrap(console, width, overflow="fold"))

    try:
        segments = list(console.render(_WebMarkdown(raw)))
    except _ChildWidthError:
        # il-ex-1-swallow: expected layout limit; complete plain source preserves every nested child.
        return plain_rows()
    rows = []
    for segments_in_row in Segment.split_lines(segments):
        row = Text()
        for segment in segments_in_row:
            if not segment.control:
                style = segment.style
                if style is not None and style.bgcolor is not None:
                    style = Style(color=style.color, link=style.link, meta=style.meta,
                                  **{name: getattr(style, name)
                                     for name in set(Style.STYLE_ATTRIBUTES.values())})
                row.append(segment.text, style)
        row.expand_tabs(8)
        row.rstrip()
        rows.append(row)
    while rows and not rows[0].plain.strip():
        rows.pop(0)
    while rows and not rows[-1].plain.strip():
        rows.pop()
    return rows if rows or not raw else plain_rows()
