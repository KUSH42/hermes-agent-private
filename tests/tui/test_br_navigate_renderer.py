"""Tests for BrowserNavigateRenderer (spec BR-NAV-1/2/3)."""
from __future__ import annotations

import json
import types

import pytest

from hermes_cli.tui.tool_category import spec_for, ToolCategory
from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer


def _payload(tool_name: str, output_raw: str) -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=output_raw)


def _make_renderer(tool_name: str, output_raw: str) -> BrowserNavigateRenderer:
    return BrowserNavigateRenderer(payload=_payload(tool_name, output_raw))


class TestCategoryRegistration:
    def test_action_tools_categorise_as_web(self):
        for name in ("browser_click", "browser_type", "browser_scroll", "browser_press", "browser_back"):
            assert spec_for(name).category == ToolCategory.WEB, f"{name} should be WEB"

    def test_navigate_category_unchanged(self):
        assert spec_for("browser_navigate").category == ToolCategory.WEB


class TestBrowserNavigateRenderer:
    def test_nav_success_shows_status_url_title(self):
        data = {"status_code": 200, "url": "https://example.com", "title": "Example", "success": True}
        r = _make_renderer("browser_navigate", json.dumps(data))
        result = r.build()
        text = str(result)
        assert "200" in text
        assert "example.com" in text
        assert "Example" in text

    def test_nav_404_shows_red_status_and_error(self):
        data = {"status_code": 404, "url": "https://example.com/missing", "success": False, "error": "Not found"}
        r = _make_renderer("browser_navigate", json.dumps(data))
        result = r.build()
        text = str(result)
        assert "404" in text
        assert "Not found" in text

    def test_nav_redirect_uses_final_url(self):
        data = {"url": "https://old.com", "final_url": "https://new.com", "status_code": 200, "success": True}
        r = _make_renderer("browser_navigate", json.dumps(data))
        result = r.build()
        text = str(result)
        # final_url takes priority over url in _build_nav
        assert "new.com" in text

    def test_nav_no_title_skips_title_line(self):
        data = {"url": "https://example.com", "status_code": 200, "success": True}
        r = _make_renderer("browser_navigate", json.dumps(data))
        result = r.build()
        text = str(result)
        assert "200" in text
        assert "example.com" in text

    def test_action_click_success(self):
        data = {"element": "@e5 More information", "success": True}
        r = _make_renderer("browser_click", json.dumps(data))
        result = r.build()
        text = str(result)
        assert "Clicked" in text
        assert "@e5" in text

    def test_action_type_failure(self):
        data = {"text": "search query", "success": False, "error": "Element not found"}
        r = _make_renderer("browser_type", json.dumps(data))
        result = r.build()
        text = str(result)
        assert "Typed" in text
        assert "Element not found" in text

    def test_action_scroll_no_target(self):
        data = {"success": True}
        r = _make_renderer("browser_scroll", json.dumps(data))
        # should not crash even with no target
        result = r.build()
        text = str(result)
        assert "Scrolled" in text

    def test_malformed_json_passthrough(self):
        r = _make_renderer("browser_navigate", "not valid json {{{")
        result = r.build()
        text = str(result)
        assert "not valid json" in text


class TestSummaryLine:
    def test_summary_nav_shows_title(self):
        data = {"title": "My Page", "url": "https://example.com", "success": True}
        r = _make_renderer("browser_navigate", json.dumps(data))
        assert r.summary_line() == "My Page"

    def test_summary_nav_no_title_shows_url(self):
        data = {"url": "https://example.com/path", "success": True}
        r = _make_renderer("browser_navigate", json.dumps(data))
        assert r.summary_line() == "https://example.com/path"

    def test_summary_action_success_compact(self):
        data = {"element": "@e5", "success": True}
        r = _make_renderer("browser_click", json.dumps(data))
        result = r.summary_line()
        assert result == "✓ click @e5"

    def test_summary_action_failure_compact(self):
        data = {"text": "search query", "success": False}
        r = _make_renderer("browser_type", json.dumps(data))
        result = r.summary_line()
        assert result == "✗ type search query"


def _cls_json():
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    return ClassificationResult(kind=ResultKind.JSON, confidence=1.0)


class TestMNAV1McpSuffixMatch:
    def test_native_navigate_matches(self):
        p = _payload("browser_navigate", "{}")
        assert BrowserNavigateRenderer.can_render(_cls_json(), p)

    def test_mcp_wrapped_navigate_matches(self):
        data = {"status_code": 200, "url": "https://example.com", "title": "Ex", "success": True}
        p = _payload("mcp__playwright__browser_navigate", json.dumps(data))
        assert BrowserNavigateRenderer.can_render(_cls_json(), p)
        r = BrowserNavigateRenderer(payload=p)
        text = str(r.build())
        assert "200" in text
        assert "example.com" in text
        assert "Ex" in text

    def test_mcp_wrapped_action_matches(self):
        data = {"element": "@btn", "success": True}
        p = _payload("mcp__playwright__browser_click", json.dumps(data))
        assert BrowserNavigateRenderer.can_render(_cls_json(), p)
        r = BrowserNavigateRenderer(payload=p)
        text = str(r.build())
        assert "Clicked" in text

    def test_unrelated_tool_does_not_match(self):
        cls_r = _cls_json()
        for name in ("bash", "Read", "some__unrelated__tool", ""):
            p = _payload(name, "{}")
            assert not BrowserNavigateRenderer.can_render(cls_r, p), f"should not match {name!r}"

    def test_snapshot_suffix_not_claimed(self):
        p = _payload("mcp__playwright__browser_snapshot", "{}")
        assert not BrowserNavigateRenderer.can_render(_cls_json(), p)

    def test_registry_priority_over_json(self):
        from hermes_cli.tui.body_renderers import REGISTRY
        p = _payload("mcp__playwright__browser_navigate",
                     json.dumps({"url": "https://x.com", "success": True}))
        cls_r = _cls_json()
        selected = next(
            (rc for rc in REGISTRY if rc.can_render(cls_r, p)),
            None,
        )
        assert selected is BrowserNavigateRenderer, (
            f"Expected BrowserNavigateRenderer, got {selected}"
        )


class TestNavigateSuppression:
    def test_navigate_body_omits_stealth_warning(self):
        data = {
            "url": "https://example.com",
            "title": "Example Page",
            "status_code": 200,
            "success": True,
            "stealth_warning": "Running WITHOUT residential proxies — traffic may be blocked",
        }
        r = _make_renderer("browser_navigate", json.dumps(data))
        result = r.build()
        text = str(result)
        assert "stealth_warning" not in text
        assert "Running WITHOUT" not in text
        assert "example.com" in text
        assert "Example Page" in text
