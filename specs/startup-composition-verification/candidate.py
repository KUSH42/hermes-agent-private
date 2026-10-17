"""Scratch static-strip compositor; normal Hermes startup imports no code here."""
import logging
import unicodedata

from rich.cells import cell_len
from rich.text import Text
from textual.content import Content
from textual.strip import Strip
from textual.visual import Visual

from cli import HermesCLI, _fit_hero_line

_log = logging.getLogger(__name__)
_reference_splice = HermesCLI._splice_startup_banner_frame


def reference(template, hero, logo, width, style):
    text = _reference_splice(None, template, hero, logo)
    content = Content.from_rich_text(text, console=None)
    strips = [Strip(*line.to_strip(style)) for line in content._wrap_and_format(
        width, no_wrap=True, overflow="fold")]
    return Frame(strips, width, content.plain)


class Frame(Visual):
    def __init__(self, strips, width, plain):
        self.strips = strips
        self.width = width
        self._plain = plain

    @property
    def plain(self):
        return self._plain() if callable(self._plain) else self._plain

    def render_strips(self, width, height, style, options):
        return self.strips if height is None else self.strips[:height]

    def get_optimal_width(self, rules, container_width):
        return self.width

    def get_height(self, rules, width):
        return len(self.strips)


class PreparedStartupBanner:
    def __init__(self, template, width, style):
        if width <= 0:
            raise ValueError("render width must be positive")
        self.template = template
        self.width = width
        self.style = style
        self.rows = template["lines"]
        self.plain_rows = tuple(line.plain for line in self.rows)
        self.static = []
        self.regions = {}
        self.fallback = False
        self.logo_value = None
        self.logo_rows = {}
        self.fallback_count = 0
        for row, line in enumerate(self.rows):
            if any(ch in line.plain for ch in "\t\r\n") or cell_len(line.plain) > width:
                self.fallback = True
            content = Content.from_rich_text(line)
            formatted = content._wrap_and_format(width, no_wrap=True, overflow="fold")
            if len(formatted) != 1:
                self.fallback = True
                self.static.append(Strip([], 0))
            else:
                formatted[0].y = row
                self.static.append(Strip(*formatted[0].to_strip(style)))
        for owner in ("hero", "logo"):
            start_row = template.get(owner + "_row")
            if start_row is None:
                continue
            col = int(template.get(owner + "_col") or 0)
            size = int(template.get(owner + "_width") or 0)
            height = int(template.get(owner + "_height") or 0)
            if start_row < 0 or col < 0 or size <= 0 or height <= 0 or start_row + height > len(self.rows):
                self.fallback = True
                continue
            for row in range(start_row, start_row + height):
                text = self.plain_rows[row]
                end = col + size
                if row in self.regions or end > len(text) or any(
                        boundary < len(text) and (unicodedata.combining(text[boundary])
                                                  or text[boundary] == "\u200d")
                        or boundary > 0 and text[boundary - 1] == "\u200d"
                        for boundary in (col, end)):
                    self.fallback = True
                    continue
                begin_cell = cell_len(text[:col])
                end_cell = cell_len(text[:end])
                strip = self.static[row]
                self.regions[row] = (owner, row - start_row, col, end, size,
                                     begin_cell, strip.crop(0, begin_cell), strip.crop(end_cell))

    def _dynamic(self, row, ansi):
        owner, _, _, _, size, begin_cell, _, _ = self.regions[row]
        dynamic = _fit_hero_line(Text.from_ansi(ansi), size)
        if any(ch in dynamic.plain for ch in "\t\r\n"):
            raise ValueError("animated control characters require reference formatting")
        styled = Text(style=self.rows[row].style)
        styled.append_text(dynamic)
        content = Content.from_rich_text(styled)
        formatted = content._wrap_and_format(self.width, no_wrap=True, overflow="fold")
        if len(formatted) != 1:
            raise ValueError("animated folding requires reference formatting")
        formatted[0].x = begin_cell
        formatted[0].y = row
        return Strip(*formatted[0].to_strip(self.style)), dynamic.plain

    def compose(self, hero_ansi, logo_ansi=None):
        if self.fallback:
            self.fallback_count += 1
            return reference(self.template, hero_ansi, logo_ansi, self.width, self.style)
        try:
            hero = hero_ansi.splitlines()
            logo = logo_ansi.splitlines() if logo_ansi else []
            if logo_ansi != self.logo_value:
                self.logo_rows = {}
                self.logo_value = logo_ansi
            strips = list(self.static)
            plain_changes = {}
            for row, region in self.regions.items():
                owner, index, col, end, _, _, prefix, suffix = region
                if owner == "logo" and not logo:
                    continue
                lines = hero if owner == "hero" else logo
                ansi = lines[index] if index < len(lines) else ""
                if owner == "logo" and row in self.logo_rows:
                    dynamic, plain = self.logo_rows[row]
                else:
                    dynamic, plain = self._dynamic(row, ansi)
                    if owner == "logo":
                        self.logo_rows[row] = dynamic, plain
                strips[row] = Strip.join((prefix, dynamic, suffix))
                plain_changes[row] = self.plain_rows[row][:col] + plain + self.plain_rows[row][end:]
            rows = self.plain_rows
            return Frame(strips, self.width, lambda: "\n".join(
                plain_changes.get(row, value) for row, value in enumerate(rows)))
        except Exception:
            _log.exception("Scratch compositor failed; use reference composition")
            self.fallback_count += 1
            return reference(self.template, hero_ansi, logo_ansi, self.width, self.style)
