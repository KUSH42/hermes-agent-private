"""Time one full screen reflow with a tall versus a short range spacer above 15 entries."""
import asyncio, statistics, sys, time
from textual.app import App
from textual.containers import VerticalScroll
from textual.widgets import Static

async def run(height):
    class A(App):
        def compose(self):
            with VerticalScroll(id="p"):
                yield Static("", id="top")
                for i in range(15):
                    with VerticalScroll(classes="entry"):
                        for j in range(3):
                            yield Static("x\n" * 8)
                yield Static("", id="bot")
                yield Static("Live")
    app, out = A(), []
    async with app.run_test(size=(160, 48)) as pilot:
        top, bot = app.query_one("#top"), app.query_one("#bot")
        top.styles.height, bot.styles.height = height, height
        await pilot.pause()
        for i in range(200):
            for w in app.query("*"):
                w._clear_arrangement_cache()
            start = time.perf_counter()
            app.screen._refresh_layout()
            out.append((time.perf_counter() - start) * 1000)
            await pilot.pause()
    print(f"spacer {height:>6} rows: full reflow p50 {statistics.median(out):.2f} ms, max {max(out):.2f} ms")

for h in (1, 300, 3000, 30600):
    asyncio.run(run(h))
