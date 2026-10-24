"""Display interpretation for web tools; contracts live in web-renderers-concept.md.

The caller retains the original payload for copy and inspection actions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import unicodedata
from urllib.parse import urlparse


_log = logging.getLogger(__name__)


WEB_TOOL_NAMES = frozenset(("web_search", "web_extract"))


UNTITLED_RESULT = "Untitled result"
UNTITLED_PAGE = "Untitled page"
UNRECOGNIZED_RESULT = "Unrecognized result"
NO_RESULTS = "No results"
NO_PAGES = "No pages returned"
NO_CONTENT = "No content returned"
BLOCKED_BY_POLICY = "Blocked by policy"


def web_link_target(value: object) -> str | None:
    """Apply W-5 before parsing can strip controls; retain the exact target."""
    if not isinstance(value, str):
        return None
    if any(unicodedata.category(char) == "Cc" for char in value):
        return None
    try:
        parsed = urlparse(value)
        if parsed.scheme.lower() in ("http", "https") and parsed.hostname:
            return value
    except ValueError:
        # il-ex-1-swallow: malformed URLs remain literal source text without an actionable target.
        return None
    return None


def literal_web_text(value: str) -> str:
    """Escape terminal controls under W-4 while preserving paragraphs and tabs."""
    return "".join(
        f"\\u{ord(char):04x}"
        if char not in "\n\t" and unicodedata.category(char) == "Cc" else char
        for char in value
    )


def _body_text(value: str | None) -> tuple[str | None, str | None]:
    """Normalize body newlines and blank edges without removing code indentation."""
    if value is None:
        return None, None
    lines = value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[0].strip(" \t"):
        lines.pop(0)
    while lines and not lines[-1].strip(" \t"):
        lines.pop()
    raw = "\n".join(lines)
    escaped = literal_web_text(raw)
    return (escaped, raw) if escaped.strip() else ("", "")


def _field_disclosure(field: str) -> str:
    return f"Unrecognized field: {field}"


@dataclass(frozen=True)
class WebResultEntry:
    """One original list slot with literal display values and an exact URL."""

    ordinal: int
    group: str
    title: str
    url: str | None = None
    snippet: str | None = None
    content: str | None = None
    error: str | None = None
    blocked_by_policy: bool = False
    disclosures: tuple[str, ...] = ()

    raw_snippet: str | None = field(default=None, repr=False, compare=False)
    raw_content: str | None = field(default=None, repr=False, compare=False)

    @property
    def url_text(self) -> str | None:
        return literal_web_text(self.url) if self.url is not None else None

    @property
    def url_target(self) -> str | None:
        return web_link_target(self.url)


@dataclass(frozen=True)
class WebResultGroup:
    """A source group retains its identity even when the list is empty."""

    identity: str
    label: str
    entries: tuple[WebResultEntry, ...]


@dataclass(frozen=True)
class WebResult:
    """Complete recognized output; counts are independent of display density."""

    tool_name: str
    groups: tuple[WebResultGroup, ...]
    disclosures: tuple[str, ...] = ()

    @property
    def result_count(self) -> int:
        return sum(len(group.entries) for group in self.groups)

    @property
    def page_error_count(self) -> int:
        return sum(
            bool(entry.error or entry.blocked_by_policy)
            for group in self.groups for entry in group.entries
        )

    @property
    def url_targets(self) -> tuple[str, ...]:
        return tuple(
            target for group in self.groups for entry in group.entries
            if (target := entry.url_target) is not None
        )


def _entry(value: object, ordinal: int, group: str) -> WebResultEntry:
    if not isinstance(value, dict):
        return WebResultEntry(
            ordinal, group, UNRECOGNIZED_RESULT,
            disclosures=(UNRECOGNIZED_RESULT,),
        )

    disclosures: list[str] = []

    def optional_string(field: str) -> str | None:
        raw = value.get(field)
        if raw is None or isinstance(raw, str):
            return raw
        disclosures.append(_field_disclosure(field))
        return None

    title = optional_string("title")
    url = optional_string("url")
    fallback = UNTITLED_PAGE if group == "results" else UNTITLED_RESULT
    title = title if title and title.strip() else url if url and url.strip() else fallback
    snippet = content = error = None
    raw_snippet = raw_content = None
    blocked = False
    if group == "results":
        content = optional_string("content")
        error = optional_string("error")
        error = literal_web_text(error) if error and error.strip() else None
        content, raw_content = _body_text(content)
        policy = value.get("blocked_by_policy")
        if policy is not None:
            blocked = isinstance(policy, dict) and all(
                isinstance(policy.get(field), str) and bool(policy[field].strip())
                for field in ("host", "rule", "source")
            )
            if not blocked:
                disclosures.append(_field_disclosure("blocked_by_policy"))
    else:
        description = optional_string("description")
        snippet = optional_string("snippet")
        snippet = description if description and description.strip() else snippet
        snippet, raw_snippet = _body_text(snippet)
        if not snippet:
            snippet = raw_snippet = None

    return WebResultEntry(
        ordinal, group, literal_web_text(title), url, snippet, content, error,
        blocked, tuple(disclosures), raw_snippet, raw_content,
    )


def interpret_web_result(tool_name: str, output_raw: str) -> WebResult | None:
    """Interpret complete JSON under W-2/W-3/W-6, S-3/S-4, and E-2/E-4/E-5."""
    if tool_name not in ("web_search", "web_extract") or not isinstance(output_raw, str):
        return None
    try:
        output = json.loads(output_raw)
    except ValueError:
        # il-ex-1-swallow: fallback preserves invalid or incomplete JSON for caller-owned raw inspection.
        return None
    if not isinstance(output, dict):
        return None
    if tool_name == "web_extract":
        pages = output.get("results")
        if not isinstance(pages, list):
            return None
        return WebResult(tool_name, (WebResultGroup(
            "results", "Pages",
            tuple(_entry(value, ordinal, "results") for ordinal, value in enumerate(pages, 1)),
        ),))

    data = output.get("data")
    if not isinstance(data, dict):
        return None
    groups: list[WebResultGroup] = []
    disclosures: list[str] = []
    for identity, label in (("web", "Web results"), ("news", "News results")):
        entries = data.get(identity)
        if isinstance(entries, list):
            groups.append(WebResultGroup(
                identity, label,
                tuple(_entry(value, ordinal, identity) for ordinal, value in enumerate(entries, 1)),
            ))
        elif entries is not None:
            disclosures.append(_field_disclosure(f"data.{identity}"))
    return WebResult(tool_name, tuple(groups), tuple(disclosures)) if groups else None
