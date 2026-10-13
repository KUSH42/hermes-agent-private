"""WR-I: preserve returned web data and prevent unsafe display actions."""

from dataclasses import FrozenInstanceError
import json

import pytest

from hermes_cli.tui.web_result_model import (
    interpret_web_result,
    literal_web_text,
    web_link_target,
)


def _search(data):
    return interpret_web_result("web_search", json.dumps({"data": data}))


def _pages(entries):
    return interpret_web_result("web_extract", json.dumps({"results": entries}))


def test_search_preserves_provider_order_for_source_choice():
    result = _search({"web": [
        {"title": "First", "position": 9},
        {"title": "Second", "position": 1},
    ]})
    assert [(entry.ordinal, entry.title, entry.group) for entry in result.groups[0].entries] == [
        (1, "First", "web"), (2, "Second", "web"),
    ]
    with pytest.raises(FrozenInstanceError):
        result.groups[0].entries[0].title = "Changed"
    assert isinstance(result.groups, tuple)
    assert isinstance(result.groups[0].entries, tuple)
    assert isinstance(result.groups[0].entries[0].disclosures, tuple)


@pytest.mark.parametrize("web,news", [([], []), ([], [{}]), ([{}], []), ([{}], [{}])])
def test_search_keeps_web_and_news_sources_visible(web, news):
    result = _search({"news": news, "web": web})
    assert [group.identity for group in result.groups] == ["web", "news"]
    assert [group.label for group in result.groups] == ["Web results", "News results"]
    assert [len(group.entries) for group in result.groups] == [len(web), len(news)]


@pytest.mark.parametrize("valid,other", [("web", "news"), ("news", "web")])
@pytest.mark.parametrize("sibling", [None, {}, "wrong", 3, False])
def test_search_mixed_group_types_preserve_valid_sources(valid, other, sibling):
    result = _search({valid: [{}], other: sibling})
    assert result.result_count == 1
    assert [group.identity for group in result.groups] == [valid]
    assert result.disclosures == (() if sibling is None else (f"Unrecognized field: data.{other}",))
    assert _search({valid: []}).disclosures == ()


@pytest.mark.parametrize("tool,raw", [
    ("web_search", "{"), ("web_search", "[]"), ("web_search", "null"),
    ("web_search", "3"), ("web_search", "{}"),
    ("web_search", '{"data": []}'), ("web_search", '{"data": {"web": {}, "news": null}}'),
    ("web_extract", '{"results": {}}'), ("web_extract", '{"results": null}'),
    ("web_extract", '{"data": {"web": []}}'), ("web_search", '{"results": []}'),
    ("web_crawl", '{"results": []}'), ("web_search", None),
])
def test_wrong_envelopes_do_not_invent_zero_counts(tool, raw):
    assert interpret_web_result(tool, raw) is None


@pytest.mark.parametrize("value", [None, "", " \t\n", 3, False, [], {}])
@pytest.mark.parametrize("tool", ["web_search", "web_extract"])
def test_missing_fields_do_not_invent_source_data(value, tool):
    entry = {"title": value, "url": "https://example.com/a", "description": value,
             "snippet": " Full\n\t snippet "}
    result = interpret_web_result(tool, json.dumps(
        {"data": {"web": [entry]}} if tool == "web_search" else {"results": [entry]}
    ))
    item = result.groups[0].entries[0]
    assert item.title == "https://example.com/a"
    assert item.snippet == (literal_web_text(" Full\n\t snippet ") if tool == "web_search" else None)
    malformed = value is not None and not isinstance(value, str)
    assert ("Unrecognized field: title" in item.disclosures) == malformed
    if tool == "web_search":
        assert ("Unrecognized field: description" in item.disclosures) == malformed
    empty = interpret_web_result(tool, json.dumps(
        {"data": {"web": [{}]}} if tool == "web_search" else {"results": [{}]}
    )).groups[0].entries[0]
    assert empty.title == ("Untitled result" if tool == "web_search" else "Untitled page")
    assert empty.disclosures == ()
    assert empty.url is None
    assert empty.snippet is None
    if tool == "web_search":
        assert _search({"web": [{"description": "Preferred", "snippet": "Other"}]}).groups[0].entries[0].snippet == "Preferred"


def test_malformed_results_remain_inspectable():
    result = _search({"web": [None, 4, [], {"title": [], "url": False, "snippet": {}}]})
    entries = result.groups[0].entries
    assert [entry.ordinal for entry in entries] == [1, 2, 3, 4]
    assert [entry.title for entry in entries[:3]] == ["Unrecognized result"] * 3
    assert all(entry.disclosures == ("Unrecognized result",) for entry in entries[:3])
    assert entries[3].disclosures == (
        "Unrecognized field: title", "Unrecognized field: url", "Unrecognized field: snippet",
    )
    assert entries[3].url is None
    assert entries[3].snippet is None
    page = _pages([{"content": 9, "error": []}]).groups[0].entries[0]
    assert page.content is None
    assert page.error is None
    assert page.disclosures == ("Unrecognized field: content", "Unrecognized field: error")


def test_extraction_preserves_readable_page_content():
    content = "# Guide\n\nFirst paragraph.\n\n    code()\n\tindented\n\nSecond paragraph.\n"
    raw = json.dumps({"results": [{"content": content}]})
    result = interpret_web_result("web_extract", raw)
    assert result.groups[0].entries[0].content == content.removesuffix("\n")
    assert raw == json.dumps({"results": [{"content": content}]})
    assert not hasattr(result, "output_raw")


def test_blocked_page_is_not_reported_as_empty_success():
    result = _pages([{"blocked_by_policy": {"host": "example.com", "rule": "deny", "source": "config"}}])
    entry = result.groups[0].entries[0]
    assert entry.blocked_by_policy
    assert entry.error is None
    assert result.page_error_count == 1


@pytest.mark.parametrize("policy,blocked,disclosed", [
    (None, False, False), (False, False, True), ([], False, True), ("deny", False, True),
    ({}, False, True), ({"host": "example.com", "rule": "deny"}, False, True),
    ({"host": 9, "rule": "deny", "source": "config"}, False, True),
    ({"host": " ", "rule": "deny", "source": "config"}, False, True),
    ({"host": "example.com", "rule": "", "source": "config"}, False, True),
    ({"host": "example.com", "rule": "deny", "source": None}, False, True),
    ({"host": "example.com", "rule": "deny", "source": "config", "extra": []}, True, False),
])
def test_malformed_policy_does_not_invent_a_block(policy, blocked, disclosed):
    result = _pages([{"blocked_by_policy": policy}])
    entry = result.groups[0].entries[0]
    assert entry.blocked_by_policy == blocked
    assert entry.disclosures == (("Unrecognized field: blocked_by_policy",) if disclosed else ())
    assert result.page_error_count == int(blocked)


def test_web_compact_counts_describe_returned_data():
    assert _search({"web": [None, {}], "news": [False, {}]}).result_count == 4
    policy = {"host": "example.com", "rule": "deny", "source": "config"}
    result = _pages([None, {}, {"error": " "}, {"error": 5}, {"error": "Failed"},
                     {"blocked_by_policy": policy}, {"error": "Failed", "blocked_by_policy": policy}])
    assert result.result_count == 7
    assert result.page_error_count == 3
    assert _pages([]).result_count == 0
    assert _pages([]).page_error_count == 0
    assert _search({"web": []}).result_count == 0
    urls = _pages([{"url": "https://example.com/a"}, {"url": "https://example.com/a"},
                   {"url": "file:///tmp/page"}])
    assert urls.url_targets == ("https://example.com/a", "https://example.com/a")


@pytest.mark.parametrize("url", [
    "https://example.com/a path", "HTTP://EXAMPLE.COM/a?x=1#part", "https://[::1]/",
    "https://example.com/[Hint: Results truncated. Use offset=3 to see more]",
])
def test_http_targets_preserve_exact_source_urls(url):
    assert web_link_target(url) == url
    entry = _search({"web": [{"url": url}]}).groups[0].entries[0]
    assert entry.url == url
    assert entry.url_text == url
    assert entry.url_target == url


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///tmp/page", "ftp://example.com", "example.com", "//example.com", None, 3])
def test_non_http_targets_cannot_trigger_source_actions(url):
    assert web_link_target(url) is None


@pytest.mark.parametrize("url", ["http:", "https:///path", "http://", "http://?query", "http://:80/a"])
def test_missing_hosts_cannot_trigger_source_actions(url):
    assert web_link_target(url) is None


@pytest.mark.parametrize("url", ["https://[bad/path", "http://[::1", "http://example.com：80/"])
def test_url_parse_failures_remain_literal(url):
    assert web_link_target(url) is None
    entry = _pages([{"url": url}]).groups[0].entries[0]
    assert entry.url_text == url
    assert entry.url_target is None


@pytest.mark.parametrize("codepoint", [*range(32), *range(127, 160)])
def test_control_character_urls_cannot_trigger_source_actions(codepoint):
    control = chr(codepoint)
    for url in (control + "https://example.com", "https://example.com/a" + control):
        assert web_link_target(url) is None
        entry = _search({"web": [{"url": url}]}).groups[0].entries[0]
        assert entry.url == url
        assert entry.url_target is None


def test_web_text_cannot_inject_markup_or_terminal_commands():
    text = "[bold]title[/bold]\x1b[31m\x1b]8;;https://example.com\x07link\x1b]8;;\x07\x7f\x85"
    expected = r"[bold]title[/bold]\u001b[31m\u001b]8;;https://example.com\u0007link\u001b]8;;\u0007\u007f\u0085"
    assert literal_web_text(text) == expected
    entry = _pages([{"title": text, "content": text, "error": text}]).groups[0].entries[0]
    assert entry.title == expected
    assert entry.content == expected
    assert entry.error == expected
    assert text.startswith("[bold]title[/bold]\x1b")


def test_web_content_keeps_paragraphs_and_tabs():
    text = "# Title\n\n\tcode()\n    nested()\r\n"
    assert literal_web_text(text) == "# Title\n\n\tcode()\n    nested()\\u000d\n"
