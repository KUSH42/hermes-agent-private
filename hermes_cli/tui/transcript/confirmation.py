"""Explicit consent for output that has an unavailable capture prefix."""

from textual.screen import ModalScreen
from textual.binding import Binding
from textual.containers import Vertical, Horizontal
from textual.widgets import Static, Button


class IncompleteHistoryDialog(ModalScreen):
    BINDINGS = [Binding("escape", "cancel", "Cancel", priority=True)]
    DEFAULT_CSS = """
    IncompleteHistoryDialog { align: center middle; }
    IncompleteHistoryDialog > Vertical { width: 60; height: auto; padding: 1; border: solid $warning; background: $surface; }
    IncompleteHistoryDialog Horizontal { height: auto; }
    """

    def __init__(self, service):
        self.charge = service.ledger.reserve(
            "incomplete-history-dialog", 128, widgets=6, metadata=1
        )
        try:
            super().__init__()
        except BaseException:
            self.charge.release()
            raise

    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    def on_unmount(self):
        self.charge.release()

    def compose(self):
        with Vertical():
            yield Static("History is incomplete. Emit retained output?")
            with Horizontal():
                yield Button("Use retained output", id="history-gap-confirm")
                yield Button("Cancel", id="history-gap-cancel")

    def on_button_pressed(self, event):
        event.stop()
        self.dismiss(event.button.id == "history-gap-confirm")

    def action_cancel(self):
        self.dismiss(False)
