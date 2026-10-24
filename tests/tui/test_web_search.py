"""WR-S proves source choice survives density, malformed data, and resizing."""
import json
from unittest.mock import patch

import pytest
from rich.cells import cell_len
from textual.app import App, ComposeResult
from textual.containers import VerticalScroll

from hermes_cli.tui.body_renderers.base import priority_indices
from hermes_cli.tui.body_renderers.web_search import WebSearchRenderer
from hermes_cli.tui.tool_category import ToolCategory
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
from hermes_cli.tui.tool_panel._footer import BodyPane
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
from hermes_cli.tui.widgets import CopyableRichLog


def renderer(web, news=None):
    data = {"web": web}
    if news is not None:
        data["news"] = news
    payload = ToolPayload("web_search", ToolCategory.SEARCH, {}, None, json.dumps({"data": data}))
    return WebSearchRenderer(payload, ClassificationResult(ResultKind.SEARCH, 1))


def source(title="Guide", url="https://example.com/guide", snippet="Choose this source.", **kw):
    return dict(title=title, url=url, snippet=snippet, **kw)


class SearchApp(App):
    def __init__(self, search, density=DensityTier.HERO, clamp=None):
        super().__init__()
        self.search = search
        self.density = density
        self.clamp = clamp

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield self.search.build_widget(self.density, self.clamp)


def body_text(widget):
    return "\n".join(strip.text for strip in widget.lines)


@pytest.mark.asyncio
async def test_search_body_preserves_source_choice_order():
    """Provider positions cannot reorder sources or remove duplicate URLs."""
    search = renderer([source("First", position=99), source("Second", position=1)])
    async with SearchApp(search).run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        widget = pilot.app.query_one(CopyableRichLog)
        text = body_text(widget)
        assert text.index("1. First") < text.index("2. Second")
        assert text.count("https://example.com/guide") == 2
        assert "│" not in text
    assert search.copy_text().count("https://example.com/guide") == 2
    assert search.summary_line() == "2 results"


@pytest.mark.asyncio
async def test_search_body_displays_both_groups_and_empty_states():
    """An empty group remains visible beside another group's returned sources."""
    search = renderer([], [source("News")])
    async with SearchApp(search).run_test(size=(100, 12)) as pilot:
        await pilot.pause()
        text = body_text(pilot.app.query_one(CopyableRichLog))
        assert text.index("Web results") < text.index("No results") < text.index("News results") < text.index("1. News")
    assert "Web results" not in renderer([]).copy_text()
    assert renderer([]).copy_text() == "No results"
    assert not WebSearchRenderer.can_render(None, ToolPayload("web_extract", None, {}, None, '{"results":[]}'))
    assert not WebSearchRenderer.can_render(None, ToolPayload("web_search", None, {}, None, '{}'))


@pytest.mark.asyncio
async def test_search_body_discloses_malformed_source_fields():
    """Malformed slots and fields retain original identity without raising."""
    search = renderer([7, source(title=9, url=[], snippet={})], 7)
    async with SearchApp(search).run_test(size=(100, 15)) as pilot:
        await pilot.pause()
        text = body_text(pilot.app.query_one(CopyableRichLog))
        for value in ("1. Unrecognized result", "2. Untitled result", "Unrecognized field: title",
                      "Unrecognized field: url", "Unrecognized field: snippet", "Unrecognized field: data.news"):
            assert value in text
    assert search.summary_line() == "2 results"


@pytest.mark.asyncio
async def test_search_hero_retains_complete_snippets():
    """Scrolling must reach Unicode content beyond historical clipping thresholds."""
    snippet = "漢字 source " * 120 + "FINAL_SENTINEL"
    search = renderer([source(snippet=snippet)])
    async with SearchApp(search).run_test(size=(40, 10)) as pilot:
        await pilot.pause()
        widget = pilot.app.query_one(CopyableRichLog)
        assert "FINAL_SENTINEL" in body_text(widget)
        scroll = pilot.app.query_one(VerticalScroll)
        scroll.scroll_end(animate=False)
        await pilot.pause()
        assert scroll.scroll_y > 0
        assert scroll.scroll_y + scroll.size.height >= widget.virtual_size.height
        pilot.app.save_screenshot('/tmp/web-search-hero-40.svg')
    assert snippet in search.copy_text()


@pytest.mark.asyncio
async def test_search_body_links_only_model_approved_targets():
    """Only exact safe targets become links; markup and controls remain literal."""
    safe = 'https://example.com/a?x=[bold]'
    search = renderer([source("[red]Title[/red]", safe, "\x1b[31m text"), source(url="javascript:alert(1)")])
    async with SearchApp(search).run_test(size=(100, 12)) as pilot:
        await pilot.pause()
        widget = pilot.app.query_one(CopyableRichLog)
        text = body_text(widget)
        assert "[red]Title[/red]" in text and "\\u001b[31m" in text
        links = {segment.style.link for strip in widget.lines for segment in strip if segment.style and segment.style.link}
        assert links == {safe}
    assert safe in search.copy_text()
    assert "\\u001b[31m" in search.copy_text()


def test_search_priority_selection_preserves_source_order():
    """Scoring selects sources without reordering display or accepting invalid vectors."""
    assert priority_indices(4, 2, [1, 9, 8, 2]) == [1, 2]
    assert priority_indices(4, 2, [5, 5, 5, 5]) == [0, 1]
    for scores in ([1], [1, 2, 3, float('nan')], [1, 2, 3, float('inf')], [1, 2, 3, '4']):
        with pytest.raises(ValueError):
            priority_indices(4, 2, scores)
    search = renderer([source(str(index), snippet="") for index in range(4)])
    text = search.display_body(100, DensityTier.DEFAULT, 6).plain
    assert "1. 0" in text and "2. 1" in text and "3. 2" not in text
    assert "2 results omitted" in text
    # Existing row clamp must retain the same scored selection and marker.
    search._hit_scores = [1, 9, 8, 2]
    assert search._priority_clamp(["a", "b", "c", "d"], 3) == ["b", "c", "[muted]…+2 hits[/muted]"]


def test_search_absent_scores_use_shared_earlier_fallback():
    """The web clamp must call the shared owner instead of a second ranking rule."""
    search = renderer([source(str(index)) for index in range(4)])
    with patch('hermes_cli.tui.body_renderers.web_search.priority_indices', wraps=priority_indices) as select:
        text = search.display_body(100, DensityTier.DEFAULT, 6).plain
    assert select.call_count > 1
    assert all(len(call.args) == 2 for call in select.call_args_list)
    assert "1. 0" in text and "4. 3" not in text


def test_search_default_reduces_snippets_before_source_identity():
    """Later snippet tails disappear before any source title or URL is omitted."""
    search = renderer([source(str(index), snippet="a " * 55) for index in range(3)])
    full = search.display_body(40, DensityTier.HERO).plain.splitlines()
    body = search.display_body(40, DensityTier.DEFAULT, len(full) - 2).plain
    assert all(f"{index + 1}. {index}" in body for index in range(3))
    assert body.count("https://example.com/guide") == 3
    assert "snippet rows omitted" in body
    assert "results omitted" not in body
    assert len(body.splitlines()) <= len(full) - 2
    assert body.index("snippet rows omitted") > body.index("3. 2")
    assert "omitted" not in search.copy_text()


@pytest.mark.parametrize("budget", [0, 1, 2, 3, 4, 8])
@pytest.mark.parametrize("width", [40, 100])
def test_search_small_budgets_never_leave_orphan_snippets(budget, width):
    """Tiny budgets preserve counted omissions and hidden malformed-group disclosures."""
    search = renderer([source("Long " * 60, "https://example.com/" + "x" * 180, "orphan " * 70), 7], 7)
    rendered = search.display_body(width, DensityTier.DEFAULT, budget)
    body = rendered.plain
    if budget == 8:
        assert any(span.style.link == "https://example.com/" + "x" * 180
                   for span in rendered.spans if hasattr(span.style, "link"))
        assert "…" in body
    assert len(body.splitlines()) <= budget
    assert all(cell_len(line) <= width for line in body.splitlines())
    if budget in (1, 2):
        assert "2" in body and "1" in body and "omitted" in body
        assert "orphan" not in body
    empty = renderer([], 7)
    body = empty.display_body(width, DensityTier.DEFAULT, budget).plain
    if budget == 1:
        assert body == "No results · 1 field omitted"
    if budget == 2:
        assert body == "No results\nUnrecognized field: data.news"
    assert "Unrecognized field: data.news" in empty.display_body(width, DensityTier.HERO).plain


@pytest.mark.asyncio
async def test_search_density_and_resize_restore_complete_sources():
    """BodyPane density cycles and resize must restore the same content and targets."""
    search = renderer([source("[bold]Guide", snippet="漢字 " * 120 + "END"), source("Second")])
    raw = search.payload.output_raw
    pane = BodyPane()
    pane._renderer = search

    class PaneApp(App):
        def compose(self):
            with VerticalScroll():
                yield pane

    async with PaneApp().run_test(size=(100, 15)) as pilot:
        pane.apply_density(DensityTier.DEFAULT)
        await pilot.pause()
        assert "omitted" in body_text(pane.query_one(CopyableRichLog))
        await pilot.resize_terminal(40, 15)
        await pilot.pause()
        widget = pane.query_one(CopyableRichLog)
        assert len(widget.lines) <= _clamp_for_tier(DensityTier.DEFAULT)
        pane.apply_density(DensityTier.HERO)
        await pilot.pause()
        assert "END" in body_text(pane.query_one(CopyableRichLog))
        pane.apply_density(DensityTier.COMPACT)
        await pilot.pause()
        assert "2 results" in str(pane.query_one('.compact-summary').render())
        pane.apply_density(DensityTier.TRACE)
        await pilot.pause()
        assert not pane.query(CopyableRichLog)
        pane.apply_density(DensityTier.HERO)
        await pilot.pause()
        assert "END" in body_text(pane.query_one(CopyableRichLog))
        await pilot.resize_terminal(100, 15)
        await pilot.pause()
        assert "END" in body_text(pane.query_one(CopyableRichLog))
        pilot.app.save_screenshot('/tmp/web-search-hero-100.svg')
    assert search.payload.output_raw == raw
    assert "END" in search.copy_text()
