"""JsonRenderer — pretty-printed JSON using rich.syntax.Syntax."""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import logging

_log = logging.getLogger(__name__)

import json
from typing import TYPE_CHECKING, ClassVar

from hermes_cli.tui.body_renderers.base import BodyRenderer

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload

_DEFAULT_COLLAPSE_THRESHOLD = 200
_JSON_PRETTY_OPTIONS = dict(indent=2, ensure_ascii=False, sort_keys=False)


def _get_collapse_threshold(app) -> int:
    try:
        cli = getattr(app, "cli", None) if app else None
        cfg = (getattr(cli, "_cfg", None) or {}) if cli else {}
        return int((cfg.get("tui") or {}).get("json", {}).get("collapse_threshold", _DEFAULT_COLLAPSE_THRESHOLD))
    except Exception:  # il-ex-1-exempt: config key absent or non-integer — use default threshold
        _log.debug("body_renderers.json: swallowed config read error", exc_info=True)
        return _DEFAULT_COLLAPSE_THRESHOLD


def _build_summary_text(data, pretty: str):
    from rich.text import Text as RichText
    chars_k = len(pretty) // 1000
    if isinstance(data, dict):
        n = len(data)
        t = RichText(f"{{ {n} keys · {chars_k}k chars collapsed · ")
        t.append("[expand]")
        t.append(" }}")
    else:
        n = len(data) if isinstance(data, list) else 1
        t = RichText(f"[ {n} items · {chars_k}k chars collapsed · ")
        t.append("[expand]")
        t.append(" ]")
    return t


from textual.widget import Widget as _Widget


class _JsonCollapseWidget(_Widget):
    """Collapsible JSON view. Child widgets live in __init__ so they exist pre-mount."""

    def __init__(self, summary_text, syntax, full_json: str) -> None:
        from textual.widgets import Static
        super().__init__()
        self._summary = Static(summary_text)
        self._syntax_view = Static(syntax)
        self._syntax_view.display = False
        self._full_json = full_json

    def compose(self):
        yield self._summary
        yield self._syntax_view

    def _toggle_expand(self) -> None:
        self._syntax_view.display = not self._syntax_view.display


class JsonRenderer(BodyRenderer):
    kind: ClassVar  # set at module level below
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar = "head"
    kind_icon: ClassVar[str] = "{}"

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        from hermes_cli.tui.tool_payload import ResultKind
        return cls_result.kind == ResultKind.JSON

    def _render_parse_failure(self, raw: str, exc: Exception):
        from rich.text import Text
        from rich.console import Group

        line = getattr(exc, "lineno", "?")
        col = getattr(exc, "colno", "?")
        msg = getattr(exc, "msg", str(exc))
        hint = Text(f"JSON parse failed at line {line}:{col} · {msg}", style=self.colors.muted)
        body = Text()
        for ln in raw.splitlines():
            body.append(ln)
            body.append("\n")
        return Group(hint, body)

    def _parse_and_pretty(self, raw: str):
        """Returns (data, pretty_str) or raises."""
        data = json.loads(raw)
        pretty = json.dumps(data, **_JSON_PRETTY_OPTIONS)
        if self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            pretty = literal_web_text(pretty)
        return data, pretty

    def history_pretty_bytes(self, maximum):
        """Measure expansion before a full pretty string is allocated."""
        from ..transcript.resources import utf8_size, CapacityError, CAPACITY_TEXT
        data = json.loads(self.payload.output_raw or "")
        size = 0
        for part in json.JSONEncoder(**_JSON_PRETTY_OPTIONS).iterencode(data):
            size += utf8_size(part)
            if size > maximum:
                raise CapacityError(CAPACITY_TEXT)
        return size

    def build(self):
        """Build a Syntax renderable, or a collapse summary Text for large payloads."""
        from rich.syntax import Syntax

        raw = self.payload.output_raw or ""
        if self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            raw = literal_web_text(raw)
        try:
            data, pretty = self._parse_and_pretty(raw)
        except (json.JSONDecodeError, MemoryError, ValueError) as e:  # il-ex-1-exempt: noqa: bare-except
            return self._render_parse_failure(raw, e)

        threshold = _get_collapse_threshold(self._app)
        if pretty.count("\n") + 1 > threshold:
            return _build_summary_text(data, pretty)

        return Syntax(
            pretty, "json",
            theme=self.colors.syntax_theme,
            background_color="default",
            word_wrap=True,
        )

    def _json_top_keys(self) -> str:
        import json as _json_mod
        try:
            obj = _json_mod.loads(self.payload.output_raw or "{}")
            keys = list(obj.keys())[:4] if isinstance(obj, dict) else []
            if self.payload.tool_name in WEB_TOOL_NAMES:
                from hermes_cli.tui.web_result_model import literal_web_text
                keys = [literal_web_text(key) for key in keys]
            return ", ".join(keys) if keys else "…"
        except Exception:  # il-ex-1-exempt: noqa: bare-except
            _log.debug("body_renderers.json:143: swallowed", exc_info=True)
            return "…"

    def summary_line(self, *, density=None, cls_result=None) -> str:
        # kept current shape — no density variant defined
        return f"{{ {self._json_top_keys()} }}"

    def build_widget(self, density=None, clamp_rows=None) -> "object":
        from rich.syntax import Syntax
        from hermes_cli.tui.body_renderers._grammar import build_rule, build_parse_failure
        from hermes_cli.tui.body_renderers._frame import BodyFrame

        raw = self.payload.output_raw or ""
        if self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            raw = literal_web_text(raw)
        try:
            data, pretty = self._parse_and_pretty(raw)
        except (json.JSONDecodeError, MemoryError, ValueError) as e:  # il-ex-1-exempt: noqa: bare-except
            body = build_parse_failure(raw, e, colors=self.colors)
            return BodyFrame(
                header=build_rule("json", colors=self.colors),
                body=body,
                footer=None,
                density=density,
            )

        threshold = _get_collapse_threshold(self._app)
        if pretty.count("\n") + 1 > threshold:
            summary_text = _build_summary_text(data, pretty)
            syntax = Syntax(
                pretty, "json",
                theme=self.colors.syntax_theme,
                background_color="default",
                word_wrap=True,
            )
            body = _JsonCollapseWidget(summary_text, syntax, pretty)
        else:
            body = Syntax(
                pretty, "json",
                theme=self.colors.syntax_theme,
                background_color="default",
                word_wrap=True,
            )

        return BodyFrame(
            header=build_rule("json", colors=self.colors),
            body=body,
            footer=None,
            density=density,
        )


def _set_kind() -> None:
    from hermes_cli.tui.tool_payload import ResultKind
    JsonRenderer.kind = ResultKind.JSON


_set_kind()
