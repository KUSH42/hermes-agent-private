"""Pytest plugin: record spacer heights and mounted widget counts after each timed movement."""
import json
import os

OUT = os.environ["SPACER_HEIGHTS_OUT"]
ROWS = []


def pytest_runtest_call(item):
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    original = TranscriptWindowController.scroll_to_locator

    async def scroll_to_locator(self, locator):
        result = await original(self, locator)
        ROWS.append(dict(top=self.top.size.height, bottom=self.bottom.size.height,
                         panel_children=len(self.panel.children),
                         mounted=sum(1 for _ in self.panel.walk_children()),
                         virtual_height=self.panel.virtual_size.height))
        return result

    TranscriptWindowController.scroll_to_locator = scroll_to_locator
    item._spacer_heights = original


def pytest_runtest_teardown(item):
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    TranscriptWindowController.scroll_to_locator = item._spacer_heights
    rows = ROWS[-200:]
    keys = rows[0].keys() if rows else ()
    summary = {key: dict(min=min(r[key] for r in rows), max=max(r[key] for r in rows)) for key in keys}
    with open(OUT, "w") as handle:
        json.dump(dict(summary=summary, first=rows[:4]), handle, indent=1)
