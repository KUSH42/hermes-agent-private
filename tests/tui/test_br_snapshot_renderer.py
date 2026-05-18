"""Tests for BrowserSnapshotRenderer (BR-SNAP-1/2/3, BRF-1)."""
from __future__ import annotations

import json
import logging
import types

import pytest

from hermes_cli.tui.body_renderers.browser_snapshot import (
    BrowserSnapshotRenderer,
    _count_nodes,
    _render_text_snapshot,
    _walk_tree,
    _MAX_TREE_LINES,
)
from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_payload(tool_name: str, data: dict | None = None) -> types.SimpleNamespace:
    raw = json.dumps(data) if data is not None else ""
    return types.SimpleNamespace(tool_name=tool_name, output_raw=raw, category=None)


def _cls_json() -> ClassificationResult:
    return ClassificationResult(kind=ResultKind.JSON, confidence=1.0)


def _renderer(tool_name: str, data: dict | None = None) -> BrowserSnapshotRenderer:
    payload = _make_payload(tool_name, data)
    return BrowserSnapshotRenderer(payload=payload, cls_result=_cls_json())


# ---------------------------------------------------------------------------
# TestCategoryRegistration (BR-SNAP-1)
# ---------------------------------------------------------------------------

class TestCategoryRegistration:
    def test_snapshot_categorises_as_web(self):
        from hermes_cli.tui.tool_category import spec_for, ToolCategory
        spec = spec_for("browser_snapshot")
        assert spec.category == ToolCategory.WEB

    def test_get_images_categorises_as_web(self):
        from hermes_cli.tui.tool_category import spec_for, ToolCategory
        spec = spec_for("browser_get_images")
        assert spec.category == ToolCategory.WEB


# ---------------------------------------------------------------------------
# TestBrowserSnapshotRenderer (BR-SNAP-2)
# ---------------------------------------------------------------------------

class TestBrowserSnapshotRenderer:
    def test_success_renders_header_and_tree(self):
        from rich.console import Group
        data = {
            "success": True,
            "url": "https://example.com",
            "title": "Example Domain",
            "snapshot": {"role": "document", "children": [
                {"role": "heading", "name": "Welcome"},
            ]},
        }
        r = _renderer("browser_snapshot", data)
        result = r.build()
        # Group is returned with header content
        assert isinstance(result, Group)
        renderables = list(result.renderables)
        assert len(renderables) >= 3  # header text, rule, at least one tree line

    def test_failure_shows_error(self):
        from rich.console import Group
        from rich.text import Text
        data = {"success": False, "url": "https://fail.com", "error": "timeout"}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        assert isinstance(result, Group)
        renderables = list(result.renderables)
        # Last element should be the error text
        last = renderables[-1]
        assert isinstance(last, Text)
        assert "timeout" in str(last)

    def test_empty_snapshot_shows_placeholder(self):
        from rich.console import Group
        from rich.text import Text
        data = {"success": True}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        assert isinstance(result, Group)
        renderables = list(result.renderables)
        assert any("empty snapshot" in str(item) for item in renderables)

    def test_landmark_roles_are_bold_cyan(self):
        lines: list = []
        node = {"role": "heading", "name": "Main Title", "children": []}
        _walk_tree(node, lines, depth=0)
        assert len(lines) == 1
        text = lines[0]
        # Check that the role span uses bold cyan style
        spans_str = " ".join(str(s.style) for s in text._spans)
        assert "cyan" in spans_str

    def test_leaf_text_node_dim(self):
        lines: list = []
        node = {"role": "StaticText", "name": "Hello world", "children": []}
        _walk_tree(node, lines, depth=0)
        assert len(lines) == 1
        text = lines[0]
        spans_str = " ".join(str(s.style) for s in text._spans)
        assert "dim" in spans_str

    def test_leaf_without_name_skipped(self):
        lines: list = []
        node = {"role": "text", "children": []}
        _walk_tree(node, lines, depth=0)
        assert lines == []

    def test_href_appended_to_link(self):
        lines: list = []
        node = {"role": "link", "name": "Click me", "href": "https://target.com", "children": []}
        _walk_tree(node, lines, depth=0)
        assert len(lines) == 1
        plain = lines[0].plain
        assert "→ https://target.com" in plain

    def test_tree_truncated_at_max(self):
        from rich.console import Group
        from rich.text import Text
        # Build a flat tree with > _MAX_TREE_LINES children
        children = [{"role": "listitem", "name": f"item{i}"} for i in range(_MAX_TREE_LINES + 10)]
        data = {"success": True, "snapshot": {"role": "list", "children": children}}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        assert isinstance(result, Group)
        renderables = list(result.renderables)
        # AUD8-SNP: truncation hint removed; OmissionBar handles overflow at block level.
        # _walk_tree produces root + all children; group.extend(lines[:_MAX_TREE_LINES])
        # caps at exactly _MAX_TREE_LINES items with no trailing hint.
        assert len(renderables) == _MAX_TREE_LINES
        # No truncation hint appended
        assert not any("tree nodes" in str(item) for item in renderables)

    def test_can_render_only_for_snapshot(self):
        cls_json = _cls_json()
        snap_payload = _make_payload("browser_snapshot", {})
        other_payload = _make_payload("browser_navigate", {})
        assert BrowserSnapshotRenderer.can_render(cls_json, snap_payload) is True
        assert BrowserSnapshotRenderer.can_render(cls_json, other_payload) is False

    def test_malformed_json_passthrough(self):
        from rich.text import Text
        payload = types.SimpleNamespace(
            tool_name="browser_snapshot",
            output_raw="not json at all {{{",
            category=None,
        )
        r = BrowserSnapshotRenderer(payload=payload, cls_result=_cls_json())
        result = r.build()
        assert isinstance(result, Text)
        assert "not json" in result.plain

    def test_no_url_no_title_skips_header(self):
        from rich.console import Group
        data = {"success": True, "snapshot": {"role": "document", "children": []}}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        # Group should exist but have no Rule (no header)
        from rich.rule import Rule
        renderables = list(result.renderables)
        assert not any(isinstance(item, Rule) for item in renderables)


# ---------------------------------------------------------------------------
# TestSummaryLine (BR-SNAP-3)
# ---------------------------------------------------------------------------

class TestSummaryLine:
    def test_summary_with_title_and_nodes(self):
        data = {
            "title": "Example Domain",
            "snapshot": {"role": "document", "children": [
                {"role": "heading", "name": "h1"},
                {"role": "paragraph"},
                {"role": "link", "name": "More info"},
                {"role": "link", "name": "More info 2"},
                {"role": "link", "name": "More info 3"},
                {"role": "link", "name": "More info 4"},
            ]},
        }
        r = _renderer("browser_snapshot", data)
        line = r.summary_line()
        assert "Example Domain" in line
        assert "nodes" in line

    def test_summary_no_title_uses_url(self):
        data = {"url": "https://example.com/page"}
        r = _renderer("browser_snapshot", data)
        line = r.summary_line()
        assert "example.com" in line

    def test_summary_url_elided(self):
        long_url = "https://example.com/" + "a" * 60
        data = {"url": long_url}
        r = _renderer("browser_snapshot", data)
        line = r.summary_line()
        # No node count → label[:60] path; label is url[:50] since no title/snapshot
        assert len(line) <= 60

    def test_summary_no_snapshot_key(self):
        data = {"title": "No tree here"}
        r = _renderer("browser_snapshot", data)
        line = r.summary_line()
        # node_count == 0, so no "(N nodes)" suffix
        assert "nodes" not in line
        assert "No tree here" in line

    def test_summary_empty_data(self):
        data: dict = {}
        r = _renderer("browser_snapshot", data)
        line = r.summary_line()
        assert line == "snapshot"

    def test_summary_malformed_json(self):
        payload = types.SimpleNamespace(
            tool_name="browser_snapshot",
            output_raw="[[broken",
            category=None,
        )
        r = BrowserSnapshotRenderer(payload=payload, cls_result=_cls_json())
        line = r.summary_line()
        assert line == "(snapshot)"


# ---------------------------------------------------------------------------
# BRF-1.A — tool-name suffix matching
# ---------------------------------------------------------------------------

class TestCanRenderBRF1A:
    def test_can_render_matches_bare_name(self):
        cls_json = _cls_json()
        payload = _make_payload("browser_snapshot", {})
        assert BrowserSnapshotRenderer.can_render(cls_json, payload) is True

    def test_can_render_matches_mcp_namespaced_name(self):
        cls_json = _cls_json()
        lower_payload = _make_payload("mcp__playwright__browser_snapshot", {})
        assert BrowserSnapshotRenderer.can_render(cls_json, lower_payload) is True
        # uppercase — normalised to lowercase before comparison
        upper_payload = _make_payload("MCP__PLAYWRIGHT__BROWSER_SNAPSHOT", {})
        assert BrowserSnapshotRenderer.can_render(cls_json, upper_payload) is True

    def test_can_render_rejects_unrelated_tool(self):
        cls_json = _cls_json()
        for name in ("bash", "read", "browser_click", "browser_navigate", ""):
            payload = _make_payload(name, {})
            assert BrowserSnapshotRenderer.can_render(cls_json, payload) is False, name


# ---------------------------------------------------------------------------
# BRF-1.B — string-shaped snapshot in build()
# ---------------------------------------------------------------------------

class TestBuildStringSnapshotBRF1B:
    def test_render_string_snapshot_emits_one_text_per_line(self):
        from rich.text import Text
        data = {
            "success": True,
            "url": "https://x",
            "snapshot": "line1\nline2\nline3\nline4\nline5",
        }
        r = _renderer("browser_snapshot", data)
        result = r.build()
        renderables = list(result.renderables)
        body = [item for item in renderables if isinstance(item, Text) and item.plain.startswith("line")]
        assert len(body) == 5
        assert [t.plain for t in body] == ["line1", "line2", "line3", "line4", "line5"]

    def test_render_string_snapshot_styles_refs_and_urls_dim(self):
        from rich.text import Text
        snapshot_str = '- link "Enable" [ref=e1]:\n  - /url: "https://x"'
        data = {"success": True, "snapshot": snapshot_str}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        renderables = list(result.renderables)
        # First line contains [ref=e1]
        ref_line = next(
            item for item in renderables
            if isinstance(item, Text) and "[ref=e1]" in item.plain
        )
        ref_start = ref_line.plain.index("[ref=e1]")
        ref_end = ref_start + len("[ref=e1]")
        assert any(
            str(s.style) == "dim" and s.start <= ref_start and s.end >= ref_end
            for s in ref_line._spans
        ), "expected dim span covering [ref=e1]"
        # Second line contains /url:
        url_line = next(
            item for item in renderables
            if isinstance(item, Text) and '/url: "https://x"' in item.plain
        )
        url_start = url_line.plain.index('/url: "https://x"')
        url_end = url_start + len('/url: "https://x"')
        assert any(
            str(s.style) == "dim" and s.start <= url_start and s.end >= url_end
            for s in url_line._spans
        ), "expected dim span covering /url: annotation"

    def test_render_string_snapshot_truncates_at_max_lines(self):
        from rich.text import Text
        extra = 50
        lines_str = "\n".join(f"node{i}" for i in range(_MAX_TREE_LINES + extra))
        data = {"success": True, "snapshot": lines_str}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        renderables = list(result.renderables)
        content = [item for item in renderables if isinstance(item, Text) and item.plain.startswith("node")]
        assert len(content) == _MAX_TREE_LINES
        # AUD8-SNP: truncation hint removed; OmissionBar handles overflow at block level.
        # No trailing truncation hint appended after the capped rows.
        assert not any("truncated" in str(item) for item in renderables)

    def test_render_list_snapshot_shows_unsupported_placeholder(self):
        data = {"success": True, "snapshot": ["a", "b"]}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        renderables = list(result.renderables)
        assert any("unsupported snapshot type" in str(item) for item in renderables)

    def test_extraction_falls_back_to_tree_when_snapshot_empty(self):
        data = {
            "success": True,
            "snapshot": "",
            "tree": {"role": "document", "children": [{"role": "heading", "name": "h"}]},
        }
        r = _renderer("browser_snapshot", data)
        result = r.build()
        renderables = list(result.renderables)
        assert any("heading" in str(item) for item in renderables), "expected tree rendering"
        assert not any("empty snapshot" in str(item) for item in renderables)
        summary = r.summary_line()
        assert "(2 nodes)" in summary


# ---------------------------------------------------------------------------
# BRF-1.C — summary_line / _count_nodes for string snapshots
# ---------------------------------------------------------------------------

class TestSummaryLineStringBRF1C:
    def test_summary_with_string_snapshot_counts_lines(self):
        # 5 lines total (1 blank excluded) → 4 non-blank
        data = {"title": "T", "snapshot": "a\nb\nc\n\nd"}
        r = _renderer("browser_snapshot", data)
        line = r.summary_line()
        assert "T" in line
        assert "(4 nodes)" in line

    def test_count_nodes_returns_zero_on_non_dict(self):
        assert _count_nodes("string") == 0
        assert _count_nodes(["a"]) == 0
        assert _count_nodes(None) == 0


# ---------------------------------------------------------------------------
# BRF-1.D — defensive logging in build()
# ---------------------------------------------------------------------------

class TestBuildLoggingBRF1D:
    def test_build_logs_and_reraises_on_internal_error(self, monkeypatch, caplog):
        import hermes_cli.tui.body_renderers.browser_snapshot as mod

        def _boom(*a, **kw):
            raise RuntimeError("boom")

        monkeypatch.setattr(mod, "_walk_tree", _boom)

        data = {"success": True, "snapshot": {"role": "document", "children": []}}
        r = _renderer("browser_snapshot", data)

        caplog.set_level(logging.ERROR, logger="hermes_cli.tui.body_renderers.browser_snapshot")
        with pytest.raises(RuntimeError, match="boom"):
            r.build()

        module_records = [
            rec for rec in caplog.records
            if rec.name == "hermes_cli.tui.body_renderers.browser_snapshot"
        ]
        assert len(module_records) == 1
        assert "BrowserSnapshotRenderer.build failed" in module_records[0].getMessage()


# ---------------------------------------------------------------------------
# URLR-1 — regression: /url: span style isolation
# ---------------------------------------------------------------------------

class TestUrlHighlightScope:
    """Guard that /url: tokens stay dim and never pick up link/underline/bold."""

    def _spans_for(self, raw_line: str):
        """Return (spans, plain) for the first Text produced by _render_text_snapshot."""
        texts = _render_text_snapshot(raw_line)
        assert texts, "expected at least one Text"
        return texts[0]._spans, texts[0].plain

    def test_url_span_is_dim(self):
        raw = '   - /url: "https://x.test/"'
        spans, plain = self._spans_for(raw)
        url_start = plain.index('/url:')
        url_end = plain.index('"', plain.index('"') + 1) + 1  # past closing "
        # at least one dim span fully covers the /url: match
        assert any(
            str(s.style) == "dim" and s.start <= url_start and s.end >= url_end
            for s in spans
        ), f"no dim span covering /url: in {spans}"

    def test_url_span_has_no_link_style(self):
        raw = '   - /url: "#"'
        spans, _ = self._spans_for(raw)
        for s in spans:
            style_str = str(s.style)
            assert "link" not in style_str, f"unexpected link style: {style_str}"
            assert "underline" not in style_str, f"unexpected underline style: {style_str}"
            assert "bold" not in style_str, f"unexpected bold style: {style_str}"

    def test_multiple_url_matches_styled_identically(self):
        raw = '/url: "a" text /url: "b"'
        spans, plain = self._spans_for(raw)
        import re as _re
        matches = list(_re.compile(r'/url:\s*"[^"]*"').finditer(plain))
        assert len(matches) == 2, "expected two /url: matches"
        for m in matches:
            assert any(
                str(s.style) == "dim" and s.start <= m.start() and s.end >= m.end()
                for s in spans
            ), f"no dim span for match at {m.start()}:{m.end()}"
            for s in spans:
                if s.start <= m.start() and s.end >= m.end():
                    style_str = str(s.style)
                    assert "link" not in style_str
                    assert "underline" not in style_str

    def test_unrelated_slash_token_not_styled(self):
        raw = '   - /foo: bar'
        spans, plain = self._spans_for(raw)
        foo_start = plain.index('/foo:')
        foo_end = foo_start + len('/foo:')
        # no span should overlap the /foo: token
        overlapping = [
            s for s in spans
            if s.start < foo_end and s.end > foo_start
        ]
        assert not overlapping, f"unexpected span over /foo: token: {overlapping}"

    def test_ref_span_stays_dim(self):
        raw = '- link "x" [ref=e1]:'
        spans, plain = self._spans_for(raw)
        ref_start = plain.index('[ref=e1]')
        ref_end = ref_start + len('[ref=e1]')
        assert any(
            str(s.style) == "dim" and s.start <= ref_start and s.end >= ref_end
            for s in spans
        ), f"no dim span covering [ref=e1] in {spans}"

    def test_mixed_url_and_text_line(self):
        raw = '   - link "home" [ref=e2]: /url: "/x"'
        spans, plain = self._spans_for(raw)
        # [ref=e2] must be dim
        ref_start = plain.index('[ref=e2]')
        ref_end = ref_start + len('[ref=e2]')
        assert any(
            str(s.style) == "dim" and s.start <= ref_start and s.end >= ref_end
            for s in spans
        ), "[ref=e2] not covered by dim"
        # /url: "/x" must be dim
        url_start = plain.index('/url: "/x"')
        url_end = url_start + len('/url: "/x"')
        assert any(
            str(s.style) == "dim" and s.start <= url_start and s.end >= url_end
            for s in spans
        ), "/url: not covered by dim"
        # "home" label must not have a dim span
        home_start = plain.index('"home"')
        home_end = home_start + len('"home"')
        dim_over_home = [
            s for s in spans
            if str(s.style) == "dim" and s.start < home_end and s.end > home_start
        ]
        assert not dim_over_home, f"unexpected dim over 'home': {dim_over_home}"
