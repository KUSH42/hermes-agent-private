"""WR-E proves returned pages retain identity, content, and page errors."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rich.cells import cell_len
from textual.app import App
from textual.containers import VerticalScroll

from hermes_cli.tui.body_renderers.base import tail_indices
from hermes_cli.tui.body_renderers.web_extract import WebExtractRenderer
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_category import ToolCategory
from hermes_cli.tui.tool_panel._footer import BodyPane
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
from hermes_cli.tui.widgets import CopyableRichLog


POLICY = dict(host="example.com", rule="blocked", source="fixture")


def page(title="Guide", url="https://example.com/guide", content="Returned page.", **kw):
    return dict(title=title, url=url, content=content, **kw)


def renderer(pages):
    payload = ToolPayload("web_extract", ToolCategory.SEARCH, {}, None, json.dumps({"results": pages}))
    return WebExtractRenderer(payload, ClassificationResult(ResultKind.TEXT, 1),
                              view_state=SimpleNamespace(state=ToolCallState.DONE, error=None, denied=False))


def body_text(widget):
    return "\n".join(strip.text for strip in widget.lines)


class ExtractionApp(App):
    def __init__(self, extraction, density=DensityTier.HERO, clamp=None):
        super().__init__()
        self.extraction = extraction
        self.density = density
        self.clamp = clamp

    def compose(self):
        with VerticalScroll():
            yield self.extraction.build_widget(self.density, self.clamp)


@pytest.mark.asyncio
async def test_extraction_body_preserves_paragraphs_and_indentation():
    """Returned paragraphs and code must remain readable through HERO scrolling."""
    content = "# Heading\n\nParagraph.\n\n    code()\n\tTabbed\n" + "漢字 line\n" * 80 + "FINAL_SENTINEL\n"
    extraction = renderer([page(content=content)])
    assert extraction.copy_text() == "1. Guide\nhttps://example.com/guide\n" + content.removesuffix("\n")
    async with ExtractionApp(extraction).run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        widget = pilot.app.query_one(CopyableRichLog)
        text = body_text(widget)
        assert "Heading\n\nParagraph.\n\ncode()" in text
        assert "FINAL_SENTINEL" in text
        scroll = pilot.app.query_one(VerticalScroll)
        scroll.scroll_end(animate=False)
        await pilot.pause()
        assert scroll.scroll_y > 0
        assert scroll.scroll_y + scroll.size.height >= widget.virtual_size.height


def test_extraction_body_separates_multiple_pages():
    """Duplicate titles and URLs cannot merge returned page sections."""
    extraction = renderer([page(content="FIRST"), page(content="SECOND")])
    assert extraction.build().plain == (
        "1. Guide\nhttps://example.com/guide\nFIRST\n──\n"
        "2. Guide\nhttps://example.com/guide\nSECOND"
    )
    assert extraction.copy_text().count("https://example.com/guide") == 2
    assert "FIRST\n\n2. Guide" in extraction.copy_text()
    assert extraction.summary_line() == "2 pages · 0 page errors"
    assert WebExtractRenderer.can_render(extraction.cls_result, extraction.payload)
    for name, raw in [("web_search", '{"results": []}'), ("mcp_web_extract", '{"results": []}'),
                      ("web_extract", '{}'), ("web_extract", '{"results":')]:
        payload = ToolPayload(name, ToolCategory.SEARCH, {}, None, raw)
        assert not WebExtractRenderer.can_render(extraction.cls_result, payload)


@pytest.mark.asyncio
async def test_page_error_remains_visible_among_successful_pages():
    """A page failure must remain visible without replacing the runtime's call state."""
    extraction = renderer([page(content="SUCCESS"), page(content=None, error="PAGE_FAILED")])
    state = vars(extraction._view_state).copy()
    async with ExtractionApp(extraction).run_test(size=(100, 12)) as pilot:
        await pilot.pause()
        text = body_text(pilot.app.query_one(CopyableRichLog))
        assert "SUCCESS" in text and "Error: PAGE_FAILED" in text
        assert text.index("SUCCESS") < text.index("2. Guide") < text.index("Error: PAGE_FAILED")
    assert vars(extraction._view_state) == state
    assert extraction.summary_line() == "2 pages · 1 page errors"


def test_extraction_displays_content_and_error_together():
    """Partial content remains useful even when the same page reports a failure."""
    extraction = renderer([page(content="PARTIAL\n    code", error="FAILED", blocked_by_policy=POLICY)])
    text = extraction.copy_text()
    assert text.endswith("PARTIAL\n    code\nError: FAILED\nBlocked by policy")
    assert extraction.summary_line() == "1 pages · 1 page errors"
    assert "No content returned" not in text


def test_policy_only_page_is_not_empty_success():
    """Valid policy metadata must remain a page error without inventing an error string."""
    extraction = renderer([page(content=None, blocked_by_policy=POLICY)])
    assert extraction.copy_text().endswith("Blocked by policy")
    assert "No content returned" not in extraction.copy_text()
    assert "Error:" not in extraction.copy_text()
    assert extraction.summary_line() == "1 pages · 1 page errors"


@pytest.mark.parametrize("pages,expected", [
    ([], "No pages returned"),
    ([{}], "1. Untitled page\nNo content returned"),
    ([dict(title=" ", url="https://example.com")], "1. https://example.com\nhttps://example.com\nNo content returned"),
    ([7], "1. Unrecognized result\nUnrecognized result\nNo content returned"),
    ([dict(content=" \n\t", error=" ")], "1. Untitled page\nNo content returned"),
    ([dict(content=9, error=[])], "1. Untitled page\nUnrecognized field: content\nUnrecognized field: error\nNo content returned"),
    ([dict(blocked_by_policy=True)], "1. Untitled page\nUnrecognized field: blocked_by_policy\nNo content returned"),
])
def test_extraction_empty_and_malformed_states_remain_distinct(pages, expected):
    """Empty pages and malformed values must disclose their distinct meanings."""
    extraction = renderer(pages)
    assert extraction.copy_text() == expected
    assert extraction.summary_line() == f"{len(pages)} pages · 0 page errors"


@pytest.mark.asyncio
async def test_extraction_links_and_content_remain_literal():
    """Tool text must remain inert while safe URL targets retain their exact values."""
    safe = "https://example.com/a?x=[bold]"
    extraction = renderer([page("[red]Title[/red]", safe, "[bold]Body[/bold]\n\x1b[31m text"),
                           page(url="javascript:alert(1)", error="\x00failure"),
                           page(url="https://example.com/\x1bunsafe")])
    async with ExtractionApp(extraction).run_test(size=(100, 12)) as pilot:
        await pilot.pause()
        widget = pilot.app.query_one(CopyableRichLog)
        text = body_text(widget)
        assert "[red]Title[/red]" in text and "[bold]Body[/bold]" in text
        assert "\\u001b[31m" in text and "\\u0000failure" in text
        links = {segment.style.link for strip in widget.lines for segment in strip
                 if segment.style and segment.style.link}
        assert links == {safe}
    assert safe in extraction.copy_text()
    assert "\x1b" not in extraction.copy_text()
    extraction._view_state.denied = True
    async with ExtractionApp(extraction).run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        text = body_text(pilot.app.query_one(CopyableRichLog))
        assert text == "⊘ Denied by user"
        await pilot.resize_terminal(100, 12)
        await pilot.pause()
        assert body_text(pilot.app.query_one(CopyableRichLog)) == text


@pytest.mark.parametrize("width", [40, 100])
def test_extraction_tail_keeps_page_identity(width):
    """The newest content must never lose its title or URL under the shared tail policy."""
    extraction = renderer([page(content="\n".join(f"content {n}" for n in range(60)))])
    with patch('hermes_cli.tui.body_renderers.web_extract.tail_indices', wraps=tail_indices) as select:
        text = extraction.display_body(width, DensityTier.DEFAULT, 8).plain
    assert select.call_count > 1
    assert "1. Guide" in text and "https://example.com/guide" in text and "content 59" in text
    assert "content 0\n" not in text and "rows omitted" in text
    assert len(text.splitlines()) <= 8
    assert tail_indices(5, 2) == [3, 4]
    assert tail_indices(5, 0) == [] and tail_indices(5, 9) == list(range(5))
    assert extraction._apply_clamp(["a", "b", "c", "d"], 3) == ["[muted]…2 earlier[/muted]", "c", "d"]
    assert extraction._tail_clamp(["a", "b"], 1) == ["[muted]…2 earlier[/muted]"]


@pytest.mark.parametrize("final", [page(content="LAST"), page(content=None, error="LAST_ERROR"),
                                    page(content=None, blocked_by_policy=POLICY),
                                    dict(title="Last", content=5, error=7), dict(title="Last")])
def test_extraction_clamp_separates_page_segments(final):
    """The final page's evidence must survive before earlier content, including empty pages."""
    extraction = renderer([page("Earlier", content="\n".join(f"earlier {n}" for n in range(30))), final])
    full = extraction.display_body(100, DensityTier.HERO)
    assert extraction.display_body(100, DensityTier.DEFAULT, len(full.plain.splitlines())).plain == full.plain
    clamped = extraction.display_body(100, DensityTier.DEFAULT, 12).plain
    assert "2. " in clamped
    if "earlier " in clamped:
        assert "1. Earlier" in clamped and "──\n2. " in clamped
    for status in ("Error: LAST_ERROR", "Blocked by policy", "Unrecognized field: content", "No content returned"):
        if status in full.plain:
            assert status in clamped
    assert len(clamped.splitlines()) <= 12


@pytest.mark.parametrize("width", [40, 100])
def test_extraction_omitted_errors_remain_discoverable(width):
    """Omitted page failures need counts; displayed pages must retain complete status or a marker."""
    extraction = renderer([page("Failed", content=None, error="EARLY_ERROR", blocked_by_policy=POLICY),
                           page("Tail", content="\n".join(f"tail {n}" for n in range(40)))])
    text = extraction.display_body(width, DensityTier.DEFAULT, 8).plain
    assert "1 pages omitted" in text and "1 page errors" in text
    assert "EARLY_ERROR" not in text and "2. Tail" in text and "tail 39" in text
    assert "EARLY_ERROR" in extraction.display_body(width, DensityTier.HERO).plain
    long_error = "FAILURE " * 40
    extraction = renderer([page("Long " * 40, "https://example.com/" + "x" * 180,
                                "CONTENT", error=long_error)])
    body = extraction.display_body(width, DensityTier.DEFAULT, 8)
    assert "Error:" in body.plain and "error rows" in body.plain and "…" in body.plain
    assert "content rows omitted" in body.plain
    assert any(getattr(span.style, "link", None) == extraction._model().url_targets[0] for span in body.spans)
    assert long_error in extraction.copy_text()


@pytest.mark.parametrize("budget", [0, 1, 2, 3, _clamp_for_tier(DensityTier.DEFAULT)])
@pytest.mark.parametrize("width", [40, 100])
@pytest.mark.asyncio
async def test_extraction_small_budgets_disclose_omissions(budget, width):
    """Mounted tiny budgets must disclose errors and malformed pages without unidentified content."""
    extraction = renderer([page("First", content="LONG\n" * 30, error="FIRST_ERROR"),
                           page("Second", content="MID\n" * 30),
                           page("Third", content="TAIL\n" * 30)])
    pane = BodyPane()
    pane._renderer = extraction

    class PaneApp(App):
        def compose(self):
            with VerticalScroll():
                yield pane

    async with PaneApp().run_test(size=(width, 15)) as pilot:
        with patch('hermes_cli.tui.tool_panel.layout_resolver._clamp_for_tier', return_value=budget):
            pane.apply_density(DensityTier.DEFAULT)
        await pilot.pause()
        widgets = pane.query(CopyableRichLog)
        text = body_text(widgets.first()) if widgets else ""
        assert len(text.splitlines()) <= budget
        assert all(cell_len(line) <= width for line in text.splitlines())
        if budget in (1, 2):
            assert "3 pages omitted" in text and "1 page errors" in text
            assert "TAIL" not in text
        if "TAIL" in text:
            assert "3. Third" in text and "https://example.com/guide" in text
        pane.apply_density(DensityTier.HERO)
        await pilot.pause()
        assert "FIRST_ERROR" in body_text(pane.query_one(CopyableRichLog))
    malformed = renderer([7])
    text = malformed.display_body(width, DensityTier.DEFAULT, 1).plain
    assert "1 pages omitted" in text and "1 field omitted" in text


@pytest.mark.asyncio
async def test_extraction_density_and_resize_preserve_raw_content():
    """Density and width rebuilding must restore all returned text and unchanged raw inspection."""
    extraction = renderer([page("First", content="FIRST\n\n    code\n" + "漢字 " * 160 + "FINAL"),
                           page("Failed", content=None, error="PAGE_ERROR")])
    raw = extraction.payload.output_raw
    original = extraction.copy_text()
    state = vars(extraction._view_state).copy()
    pane = BodyPane()
    pane._renderer = extraction

    class PaneApp(App):
        def compose(self):
            with VerticalScroll():
                yield pane

    async with PaneApp().run_test(size=(100, 15)) as pilot:
        pane.apply_density(DensityTier.DEFAULT)
        await pilot.pause()
        for width in (40, 100):
            await pilot.resize_terminal(width, 15)
            await pilot.pause()
            widget = pane.query_one(CopyableRichLog)
            assert len(widget.lines) <= _clamp_for_tier(DensityTier.DEFAULT)
            assert "PAGE_ERROR" in body_text(widget)
        for width in (100, 40):
            await pilot.resize_terminal(width, 15)
            pane.apply_density(DensityTier.DEFAULT)
            await pilot.pause()
            widget = pane.query_one(CopyableRichLog)
            assert len(widget.lines) <= _clamp_for_tier(DensityTier.DEFAULT)
            assert "omitted" in body_text(widget) and "PAGE_ERROR" in body_text(widget)
            pane.apply_density(DensityTier.HERO)
            await pilot.pause()
            text = body_text(pane.query_one(CopyableRichLog))
            assert "FIRST\n\ncode" in text and "FINAL" in text and "PAGE_ERROR" in text
            pane.apply_density(DensityTier.COMPACT)
            await pilot.pause()
            assert "2 pages · 1 page errors" in str(pane.query_one('.compact-summary').render())
            pane.apply_density(DensityTier.TRACE)
            await pilot.pause()
            assert not pane.query(CopyableRichLog)
        pane.apply_density(DensityTier.HERO)
        await pilot.resize_terminal(100, 15)
        await pilot.pause()
        assert "FINAL" in body_text(pane.query_one(CopyableRichLog))
    assert extraction.payload.output_raw == raw
    assert extraction.copy_text() == original
    assert vars(extraction._view_state) == state
