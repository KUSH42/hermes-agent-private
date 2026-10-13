"""WR-M1 preserves returned evidence while formatting completed web bodies."""
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import markdown_it
import pytest
from rich.console import Console
from rich.default_styles import DEFAULT_STYLES
from rich.style import Style
from rich.text import Text
from textual.containers import VerticalScroll

from hermes_cli.tui.body_renderers import pick_renderer
from hermes_cli.tui.body_renderers._grammar import SkinColors
from hermes_cli.tui.body_renderers.web_markdown import render_markdown_rows, _markdown_theme
from hermes_cli.tui.content_classifier import classify_content
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.web_result_model import interpret_web_result, literal_web_text, web_link_target
from tests.tui.test_web_integration import WebApp, NAMES, CLASSES, STREAMS, payload, log_text


COLORS = SkinColors._fallback()
REPORTS = Path(__file__).resolve().parents[2] / 'docs/reports/2026-10-13-web-markdown'
STRUCTURE = """# Returned heading

A **strong** and *emphasized* paragraph with [Guide](https://example.com/inline).

- First item
- Second item

> Quoted evidence

---

```python
    code_example()
```

| Key | Value |
| --- | --- |
| alpha | short evidence |

<!-- literal HTML -->

![image alt](https://example.com/image.png)

[red]literal[/red] :smile:

FINAL_SENTINEL
"""


def raw_result(name, source, count=1):
    import json
    entries = [dict(title=f"Source {index}", url=f"https://example.com/{index}",
                    snippet=source, description=source, content=source) for index in range(count)]
    return json.dumps({"data": {"web": entries}} if name == 'web_search' else {"results": entries})


def rows(raw, width=40):
    return render_markdown_rows(raw, width, COLORS)


def text(lines):
    return '\n'.join(line.plain for line in lines)


def links(lines):
    console = Console()
    return {style.link for line in lines for offset in range(len(line))
            if (style := line.get_style_at_offset(console, offset)).link}


def renderer(name, raw):
    data = payload(name, raw_result(name, raw, count=1))
    return CLASSES[name](data, classify_content(data))


def test_snippet_keeps_markdown_structure_for_readable_results():
    """Normalization must retain paragraphs, hard breaks, code, and visible controls."""
    import json
    for name in NAMES:
        for source, escaped in [('  \r\n a  \r\n\r', ' a  '), ('\t code  \n\n next\x0b', '\t code  \n\n next\\u000b'),
                                ('\x0b', '\\u000b'), ('\u00a0', ''), (' \n\t', '')]:
            entry = interpret_web_result(name, raw_result(name, source, 1)).groups[0].entries[0]
            value = entry.snippet if name == 'web_search' else entry.content
            unescaped = entry.raw_snippet if name == 'web_search' else entry.raw_content
            assert value == (escaped or None if name == 'web_search' else escaped)
            assert (unescaped is None) == (value is None)
            if unescaped is not None:
                assert literal_web_text(unescaped) == value
            assert replace(entry, raw_snippet='other', raw_content='other') == entry
        entry = interpret_web_result(name, raw_result(name, None, 1)).groups[0].entries[0]
        assert entry.raw_snippet is entry.raw_content is None
    raw = json.dumps({'data': {'web': [{'description': '\x0b', 'snippet': 'fallback'},
                                      {'description': 'preferred', 'snippet': 'other'}]}})
    entries = interpret_web_result('web_search', raw).groups[0].entries
    assert [entry.raw_snippet for entry in entries] == ['fallback', 'preferred']


@pytest.mark.parametrize('name', NAMES)
@pytest.mark.parametrize('width', [40, 100])
@pytest.mark.asyncio
async def test_completed_web_markdown_formats_structure_for_reading(name, width):
    """Real completion dispatch must mount formatted content without losing returned evidence."""
    rendered = rows(STRUCTURE, width)
    assert all(line.cell_len <= width for line in rendered)
    body = text(rendered)
    for expected in ('Returned heading', 'strong', 'emphasized', 'First item', 'Second item',
                     'Quoted evidence', 'code_example()', 'alpha', 'short evidence', 'FINAL_SENTINEL'):
        assert expected in body
    assert '# Returned' not in body and '**strong**' not in body
    console = Console()
    assert rendered[0].get_style_at_offset(console, 0).bold
    strong_line = next(line for line in rendered if 'strong' in line.plain)
    assert strong_line.get_style_at_offset(console, strong_line.plain.index('strong')).bold
    async with WebApp(name).run_test(size=(width, 35)) as pilot:
        app = pilot.app
        app.complete(raw_result(name, STRUCTURE, 1))
        await pilot.pause()
        assert isinstance(app.panel._body_pane._renderer, CLASSES[name])
        assert 'FINAL_SENTINEL' in log_text(app)
        if width == 100:
            assert '# Returned heading' not in log_text(app)
        REPORTS.mkdir(parents=True, exist_ok=True)
        (REPORTS / f'{name}-{width}.svg').write_text(app.export_screenshot())


def test_web_code_stays_literal_to_preserve_returned_examples():
    """Code examples must retain literal markup and relative indentation."""
    rendered = rows('```python\n    [red]code[/red]\n\tcontinued **literal**\n```\n\n    indented()')
    body = text(rendered)
    assert '    [red]code[/red]' in body and '        continued **literal**' in body
    assert 'indented()' in body and 'python' not in body
    assert not links(rendered)


def test_web_markdown_wraps_code_and_tables_without_losing_evidence():
    """Width limits must wrap evidence instead of clipping code or dropping table columns."""
    wide = '|a|b|c|d|e|f|\n|-|-|-|-|-|-|\n|' + '|'.join(f'longcellvalue{i}' for i in range(6)) + '|'
    rendered = rows(wide)
    for index, header in enumerate('abcdef'):
        assert f'{header}: longcellvalue{index}' in text(rendered)
    assert len(rendered) == 6
    fitting = '|key|value|\n|---|---|\n|one two three four|five six seven eight nine ten|'
    body = text(rows(fitting))
    assert 'key:' not in body
    for word in 'one two three four five six seven eight nine ten'.split():
        assert word in body
    nested = '- parent\n\n  |aaaaaaa|bbbbbbbb|\n  |---|---|\n  |ccccccc|dddddddd|'
    # This table fits at 20 cells, but not inside the list's child width.
    assert 'aaaaaaa: ccccccc' in text(rows(nested, 20))
    empty = '| | b |\n|---|---|\n| | |\n| value | |'
    stacked = text(rows(empty, 4))
    assert ':\n' in stacked and 'b:' in stacked and 'valu' in stacked
    for width in (4, 40):
        header_only = text(rows('| aaaa | bbbb |\n|---|---|', width))
        assert 'aaaa' in header_only and 'bbbb' in header_only
    code = rows('```\n\t' + 'longword' * 30 + '\n```')
    assert ''.join(line.plain.strip() for line in code) == 'longword' * 30
    console = Console(width=40)
    assert [row.plain for line in code for row in line.wrap(console, 40)] == [line.plain for line in code]
    for line in code + rendered + rows(fitting):
        assert line.cell_len <= 40 and line.plain == line.plain.rstrip()
        assert all(line.get_style_at_offset(console, i).bgcolor is None for i in range(len(line)))


@pytest.mark.parametrize(('source', 'visible', 'target'), [
    ('[Guide](https://example.com/a?x=1)', 'Guide', 'https://example.com/a?x=1'),
    ('[a](<https://example.com/a b>)', 'a', 'https://example.com/a%20b'),
    ('[a](https://example.com/é)', 'a', 'https://example.com/%C3%A9'),
    ('[a](https://example.com/?a=1&amp;b=2)', 'a', 'https://example.com/?a=1&b=2'),
    ('[a](/relative)', 'a (/relative)', None), ('[a](#fragment)', 'a (#fragment)', None),
    ('[a](mailto:a@example.com)', 'a (mailto:a@example.com)', None),
    ('[a](https://example.com/%1Bx)', 'a (https://example.com/\\u001bx)', None),
    ('[a](https://example.com/&#27;x)', 'a (https://example.com/&#27;x)', None),
    ('[a](https://example.com/&#X1b;x)', 'a (https://example.com/&#X1b;x)', None),
    ('[a]()', 'a', None), ('[]()', '', None),
    ('[](https://example.com/a)', 'https://example.com/a', None),
    ('[**a** `b`](/relative)', 'a b (/relative)', None),
    ('[a][ref]\n\n[ref]: https://example.com/ref', 'a', 'https://example.com/ref'),
    ('<https://example.com/auto>', 'https://example.com/auto', 'https://example.com/auto'),
    ('<https://example.com/%1Bx>', 'https://example.com/\\u001bx', None),
    ('https://example.com/bare', 'https://example.com/bare', None),
    ('control\x1b [a](https://example.com/a)', 'control\\u001b a (https://example.com/a)', None),
    ('[a](javascript:alert(1))', '[a](javascript:alert(1))', None),
])
def test_web_markdown_links_use_validated_targets_for_safe_navigation(source, visible, target):
    """Only validated destinations may become terminal hyperlinks."""
    rendered = rows(source, 100)
    assert text(rendered) == (visible if source != '[]()' else source)
    assert links(rendered) == ({web_link_target(target)} if target else set())


@pytest.mark.parametrize(('source', 'visible'), [
    ('![alt *x*](https://example.com/i.png)', 'alt *x* (https://example.com/i.png)'),
    ('![](https://example.com/i.png)', '(https://example.com/i.png)'),
    ('![alt]()', 'alt'), ('![]()', '![]()'),
    ('[![a](https://example.com/i.png)](/rel)', 'a (https://example.com/i.png) (/rel)'),
    ('before <b>literal</b> after', 'before <b>literal</b> after'),
    ('<!-- comment\n    indented\n-->\n', '<!-- comment\n    indented\n-->'),
])
def test_web_images_and_html_cannot_fetch_or_execute_content(source, visible):
    """HTML and images must remain readable source without actions or downloads."""
    rendered = rows(source, 100)
    assert text(rendered) == visible
    assert not links(rendered) and '🌆' not in text(rendered)


def test_web_rich_tags_and_controls_cannot_change_terminal_state():
    """Returned controls and Rich tags must never alter terminal state."""
    source = '[red]literal[/red] :smile: \x1b[31m \x00 &#27;\n\n`\x07 &#27;`\n\n```\n\x1b]8;;evil\x07\n```'
    rendered = rows(source, 100)
    body = text(rendered)
    assert '[red]literal[/red] :smile:' in body
    assert '\\u001b[31m' in body and '\\u0007 &#27;' in body and '\ufffd' in body
    assert '\\u001b]8;;evil\\u0007' in body
    assert not any(unicontrol in body for unicontrol in ('\x1b', '\x00', '\x07'))
    assert not links(rendered)


def test_markdown_it_version_pin_keeps_href_facts_valid():
    """Parser upgrades must trigger verification of normalized href facts."""
    assert markdown_it.__version__ == '4.0.0'


def test_incomplete_markdown_keeps_content_discoverable():
    """Parser recovery and impossible nesting must preserve the complete evidence field."""
    assert 'unclosed **text' in text(rows('unclosed **text'))
    assert 'code' in text(rows('```python\ncode'))
    definition = '[ref]: https://example.com/a'
    assert text(rows(definition)) == definition
    for nested in ('> ' * 25 + 'DEEP', '  ' * 40 + '- DEEP', '\n'.join('  ' * i + '- nested' for i in range(20))):
        source = 'PROSE\n\n' + nested
        width = 20 if '\n' in nested else 40
        rendered = rows(source, width)
        if nested.startswith('>') or '\n' in nested:
            expected = Text(literal_web_text(source)).wrap(Console(width=width), width, overflow='fold')
            assert [line.plain for line in rendered] == [line.plain for line in expected]
            assert all(not line.spans for line in rendered)
        assert 'DEEP' in text(rendered) or 'nested' in text(rendered)
        assert all(line.cell_len <= 40 for line in rendered)


@pytest.mark.parametrize('name', NAMES)
@pytest.mark.asyncio
async def test_markdown_density_counts_visible_rows_to_preserve_identity(name):
    """Density and resize must restore evidence while keeping page identity and omissions."""
    source = '\n\n'.join(f'# Section {i}\n\nParagraph {i}' for i in range(20))
    semantic = renderer(name, source)
    full = semantic.display_body(40, DensityTier.HERO)
    limited = semantic.display_body(40, DensityTier.DEFAULT, 8)
    assert len(limited.plain.splitlines()) <= 8 and 'omitted' in limited.plain
    assert '1. Source 0' in limited.plain
    assert 'Section 19' in full.plain and 'Section 0' in full.plain
    async with WebApp(name).run_test(size=(100, 35)) as pilot:
        app = pilot.app
        app.complete(raw_result(name, source, 1))
        await pilot.pause()
        focus = app.focused
        with patch.object(CLASSES[name], 'display_body', autospec=True,
                          side_effect=CLASSES[name].display_body) as display:
            for tier in (DensityTier.DEFAULT, DensityTier.HERO):
                app.panel._user_override_tier = tier
                app.panel._body_pane.apply_density(tier)
                await pilot.pause()
            assert display.call_args_list
            assert any(call.args[2] == DensityTier.DEFAULT and call.args[3] is not None
                       for call in display.call_args_list)
        for size in ((40, 20), (32, 20), (100, 35)):
            await pilot.resize_terminal(*size)
            await pilot.pause()
            if size[0] == 32:
                assert app.panel.size.width < 40
                # Existing panel floor gap: record the measured state without changing its owner.
                (REPORTS / f'{name}-narrow-layout.txt').write_text(
                    f'viewport=32x20 block_width={app.panel.size.width} '
                    f'body_display={app.panel._body_pane.styles.display}\n')
            assert app.focused is focus
        assert 'Section 19' in log_text(app)
        scroll = app.query_one(VerticalScroll)
        scroll.scroll_end(animate=False)
        await pilot.pause()
        assert scroll.scroll_y > 0


@pytest.mark.parametrize('name', NAMES)
@pytest.mark.asyncio
async def test_web_body_copy_keeps_source_for_faithful_reuse(name):
    """Panel actions must copy complete source independently of formatted rows and density."""
    source = '# Header\n\n**bold**\n\n    code\x0b'
    raw = raw_result(name, source, 1)
    expected = '1. Source 0\nhttps://example.com/0\n' + literal_web_text(source)
    assert renderer(name, source).copy_text() == expected
    async with WebApp(name).run_test(size=(100, 35)) as pilot:
        app = pilot.app
        app.complete(raw)
        await pilot.pause()
        for width, tier in ((100, DensityTier.HERO), (40, DensityTier.DEFAULT), (100, DensityTier.HERO)):
            await pilot.resize_terminal(width, 35)
            app.panel._body_pane.apply_density(tier)
            await pilot.pause()
            app.panel.action_copy_body()
            app.theming.copy_text_with_hint.assert_called_with(expected)
            assert app.panel.copy_content() == expected
            assert app.block._renderer_output_raw == raw


@pytest.mark.parametrize('name', NAMES)
def test_streaming_and_overrides_keep_their_selected_presentation(name):
    """Markdown completion must not change partial JSON or explicit renderer choices."""
    partial = '{"results": [{"content": "# source'
    data = payload(name, partial)
    assert STREAMS[name](data, classify_content(data)).build().plain == partial
    data = payload(name, raw_result(name, STRUCTURE, 1))
    for kind in (ResultKind.JSON, ResultKind.TEXT):
        assert not isinstance(pick_renderer(classify_content(data), data, user_kind_override=kind, phase='done', density=DensityTier.HERO), CLASSES[name])


def test_web_markdown_theme_follows_skin_without_fixed_colors():
    """Every Markdown style must follow the active skin without syntax colors or backgrounds."""
    theme = _markdown_theme(COLORS)
    assert {key for key in DEFAULT_STYLES if key.startswith('markdown.')} <= theme.styles.keys()
    allowed = {Style(color=color).color for color in (COLORS.accent, COLORS.muted, COLORS.info)}
    console = Console(theme=theme)
    rendered = rows(STRUCTURE)
    for line in rendered:
        for offset in range(len(line)):
            style = line.get_style_at_offset(console, offset)
            assert style.bgcolor is None and style.color in allowed | {None}
    code = next(line for line in rendered if 'code_example' in line.plain)
    assert code.get_style_at_offset(console, code.plain.index('code_example')).color == Style(color=COLORS.muted).color
    assert 'python' not in text(rendered)


@pytest.mark.parametrize('name', NAMES)
@pytest.mark.asyncio
async def test_inline_links_do_not_change_source_counts_or_footer_actions(name):
    """Inline links must not add footer artifacts or alter producer entry counts."""
    source = '[inline](https://example.com/inline) [unsafe](/rel)'
    raw = raw_result(name, source, 1)
    async with WebApp(name).run_test(size=(100, 35)) as pilot:
        app = pilot.app
        app.complete(raw)
        await pilot.pause()
        semantic = app.panel._body_pane._renderer
        assert semantic._model().url_targets == ('https://example.com/0',)
        assert semantic._model().result_count == 1
        body_links = links(rows(source))
        assert body_links == {'https://example.com/inline'}
        buttons = list(app.panel.query('.--artifact-chip'))
        assert len(buttons) == 1
        assert semantic._model().groups[0].entries[0].url_target == 'https://example.com/0'
        with patch('hermes_cli.tui.tool_panel._footer.safe_open_url') as opener:
            await pilot.click(buttons[0])
            await pilot.pause()
            assert opener.call_args.args[1] == 'https://example.com/0'
        assert 'unsafe (/rel)' in log_text(app)
        from hermes_cli.tui.widgets import CopyableRichLog
        log = app.panel.query_one(CopyableRichLog)
        assert any(segment.style and segment.style.link == 'https://example.com/inline'
                   for strip in log.lines for segment in strip)
