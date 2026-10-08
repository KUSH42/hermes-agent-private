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
