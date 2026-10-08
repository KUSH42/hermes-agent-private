"""Tests for tool_result_parse.py — v4 parsers."""

from __future__ import annotations


# ---------------------------------------------------------------------------
# search_result_v4 — web_search JSON count fix
# ---------------------------------------------------------------------------


def _make_search_ctx(raw, query="test"):
    """Build a ParseContext for web_search."""
    from hermes_cli.tui.tool_result_parse import search_result_v4, ParseContext, ToolStart, ToolComplete
    from hermes_cli.tui.tool_category import spec_for
    spec = spec_for("web_search")
    return ParseContext(
        complete=ToolComplete(name="web_search", raw_result=raw),
        start=ToolStart(name="web_search", args={"query": query}),
        spec=spec,
    )


def test_search_result_v4_json_count():
    """search_result_v4 counts data.web entries, not raw lines."""
    import json
    from hermes_cli.tui.tool_result_parse import search_result_v4

    payload = json.dumps({
        "success": True,
        "data": {
            "web": [
                {"url": "https://a.com", "title": "A", "description": "desc a"},
                {"url": "https://b.com", "title": "B", "description": "desc b"},
                {"url": "https://c.com", "title": "C", "description": "desc c"},
            ]
        }
    })
    result = search_result_v4(_make_search_ctx(payload))
    assert "3" in result.primary


def test_search_result_v4_json_count_fallback():
    """Non-JSON raw falls back to line count."""
    from hermes_cli.tui.tool_result_parse import search_result_v4

    raw = "match1\nmatch2\nmatch3\n"
    result = search_result_v4(_make_search_ctx(raw))
    assert "3" in result.primary


def test_search_result_v4_json_empty_web_array():
    """JSON with empty data.web falls back gracefully."""
    import json
    from hermes_cli.tui.tool_result_parse import search_result_v4

    payload = json.dumps({"success": True, "data": {"web": []}})
    result = search_result_v4(_make_search_ctx(payload))
    assert result is not None


# ---------------------------------------------------------------------------
# AFF-1.A — web_result_v4 open_url gating
# ---------------------------------------------------------------------------


def _make_web_ctx(raw, name="browser_scroll"):
    from hermes_cli.tui.tool_result_parse import ParseContext, ToolStart, ToolComplete
    from hermes_cli.tui.tool_category import spec_for
    return ParseContext(
        complete=ToolComplete(name=name, raw_result=raw),
        start=ToolStart(name=name, args={}),
        spec=spec_for(name),
    )


def test_web_result_open_url_hidden_when_no_url_in_body():
    """open_url action must not appear when body has no http(s):// token."""
    from hermes_cli.tui.tool_result_parse import web_result_v4
    ctx = _make_web_ctx('{"success":true}', name="web_extract")
    summary = web_result_v4(ctx)
    assert "open_url" not in {a.kind for a in summary.actions}
    assert "copy_body" in {a.kind for a in summary.actions}


def test_web_result_open_url_shown_when_url_present():
    """open_url action must appear when body contains a URL."""
    from hermes_cli.tui.tool_result_parse import web_result_v4
    ctx = _make_web_ctx('loaded https://example.invalid/page', name="web_extract")
    summary = web_result_v4(ctx)
    assert "open_url" in {a.kind for a in summary.actions}


def test_web_result_copy_body_always_present():
    """copy_body action must always be present regardless of body content."""
    from hermes_cli.tui.tool_result_parse import web_result_v4
    ctx = _make_web_ctx('')
    summary = web_result_v4(ctx)
    assert "copy_body" in {a.kind for a in summary.actions}


def test_structured_browser_url_remains_openable():
    """Users must be able to open a page a browser tool reports, via the structured url branch."""
    from hermes_cli.tui.tool_result_parse import web_result_v4
    ctx = _make_web_ctx('{"url": "https://example.invalid/page"}')
    summary = web_result_v4(ctx)
    assert [(a.path_or_url, a.kind) for a in summary.artifacts] == [
        ("https://example.invalid/page", "url")
    ]
    assert "open_first" in {a.kind for a in summary.actions}


def test_browser_raw_text_keeps_current_action_contract():
    """Raw browser text must not gain URL actions until the deferred policy is approved."""
    from hermes_cli.tui.tool_result_parse import web_result_v4
    ctx = _make_web_ctx("loaded https://example.invalid/page")
    summary = web_result_v4(ctx)
    kinds = {a.kind for a in summary.actions}
    assert kinds == {"copy_body"}
    assert summary.artifacts == ()


# ---------------------------------------------------------------------------
# N2 — search pagination metadata survives public parse() dispatch
# ---------------------------------------------------------------------------

_HINT = "[Hint: Results truncated. Use offset=50 to see more]"


def _search_envelope_55() -> str:
    import json

    matches = [{"path": f"src/f{i}.py", "line": i, "content": "hit"} for i in range(55)]
    return json.dumps({"total_count": 55, "matches": matches})


def _dispatch_ctx(tool_name, raw, args):
    from hermes_cli.tui.tool_result_parse import ParseContext, ToolComplete, ToolStart
    from hermes_cli.tui.tool_category import spec_for

    return ParseContext(
        complete=ToolComplete(name=tool_name, raw_result=raw),
        start=ToolStart(name=tool_name, args=args),
        spec=spec_for(tool_name),
    )


import pytest


@pytest.mark.parametrize("with_hint", [True, False], ids=["hint", "no-hint"])
def test_search_dispatch_keeps_next_page_available(with_hint):
    """The user can load the next page only if parse() hands the hint to the search parser."""
    from hermes_cli.tui.tool_result_parse import parse

    raw = _search_envelope_55() + (f"\n{_HINT}" if with_hint else "")
    result = parse(_dispatch_ctx("search_files", raw, {"pattern": "hit"}))

    chips = {c.text: c for c in result.chips}
    retry = [a for a in result.actions if a.kind == "retry"]
    assert "55 matches" in chips
    if with_hint:
        assert chips["truncated"].kind == "status"
        assert chips["truncated"].tone == "warning"
        assert [a.payload for a in retry] == ["50"]
    else:
        assert "truncated" not in chips
        assert retry == []


def test_non_search_dispatch_keeps_trailer_out_of_summary():
    """Only SEARCH owns the trailer; other categories must still show a clean summary."""
    from hermes_cli.tui.tool_result_parse import parse

    raw = f"first line\nsecond line\n{_HINT}"
    result = parse(_dispatch_ctx("terminal", raw, {"command": "ls"}))

    assert "Hint" not in result.primary
    assert "truncated" not in [c.text for c in result.chips]
    assert not [a for a in result.actions if a.kind == "retry" and a.payload == "50"]
