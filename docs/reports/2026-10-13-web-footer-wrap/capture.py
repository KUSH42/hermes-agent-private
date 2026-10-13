"""Capture mounted footer fixtures; physical-terminal acceptance is separate."""
import asyncio
import json
from pathlib import Path
import runpy

from textual.widgets import Button

from hermes_cli.tui.tool_panel import FooterPane

ROOT = Path(__file__).resolve().parents[3]
fixtures = runpy.run_path(str(ROOT / 'tests/tui/test_web_footer_wrap.py'))


async def main():
    records = []
    for mixed in (False, True):
        for theme in ('textual-dark', 'textual-light'):
            for width, size in ((60, (70, 20)), (100, (110, 35))):
                app = fixtures['FooterApp'](width=width, summary=fixtures['web_fixture'](mixed))
                app.theme = theme
                async with app.run_test(size=size) as pilot:
                    for _ in range(3):
                        await pilot.pause()
                    footer = app.query_one(FooterPane)
                    row = footer._artifact_row
                    fixtures['assert_geometry'](app)
                    name = f"{'mixed' if mixed else 'web'}-{theme}-{width}"
                    app.save_screenshot(name + '.svg', path=str(Path(__file__).parent))
                    records.append(dict(capture=name, terminal_size=size,
                                        footer_width=footer.size.width,
                                        content_width=row.content_size.width,
                                        height=row.size.height, theme=theme))
                    if width == 100:
                        app.query_one('#host').styles.width = 50
                        for _ in range(3):
                            await pilot.pause()
                        assert not row.display
                        app.save_screenshot(name + '-compact.svg', path=str(Path(__file__).parent))
    Path(__file__).with_name('captures.json').write_text(json.dumps(records, indent=2) + '\n')


if __name__ == '__main__':
    asyncio.run(main())
