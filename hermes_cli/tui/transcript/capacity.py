"""The fixed capacity control exposes explicit producer cancellation."""
from textual.containers import Horizontal
from textual.widgets import Button, Static

from .resources import CAPACITY_TEXT


class CapacityStatus(Horizontal):
    DEFAULT_CSS = "CapacityStatus { height: auto; }"

    def compose(self):
        yield Static(CAPACITY_TEXT, markup=False)
        yield Button("Stop", id="history-capacity-stop")

    def on_button_pressed(self, event):
        event.stop()
        service = self.app._svc_transcript
        # Only this explicit user action cancels producers for display capacity.
        agent = getattr(self.app.cli, "agent", None)
        if agent is not None:
            agent.interrupt()
        self.app._svc_bash.kill()
        service.clear_capacity()
