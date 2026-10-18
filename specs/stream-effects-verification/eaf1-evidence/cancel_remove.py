import asyncio, sys
from textual.app import App
from textual.containers import Vertical
from textual.widgets import Static

class Slow(Static):
    async def on_unmount(self):
        await asyncio.sleep(0.2)  # keep the prune in flight

class Demo(App):
    def compose(self):
        with Vertical(id="view"):
            for i in range(5):
                yield Slow(f"row {i}")
        yield Static("keep", id="keep")

async def main(mode):
    app = Demo()
    async with app.run_test() as pilot:
        view = app.query_one("#view")
        async def run():
            if mode == "shield":
                await asyncio.shield(view.remove()())
            else:
                await view.remove()
        task = asyncio.create_task(run())
        await asyncio.sleep(0.05)
        if mode in ("cancel", "shield"):
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass  # scratch probe: the caller swallows it as _replace_request does
        await asyncio.sleep(1.0)
        print(mode, "view attached:", view.is_attached, "app running:", app._running, "return_code:", app.return_code,
              "app task done:", app._task.done() if app._task else None)

asyncio.run(main(sys.argv[1]))
