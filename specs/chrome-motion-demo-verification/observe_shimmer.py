"""Observe the shipped demo in a real terminal with automatic repeat disabled."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.demo_stream_effects import StreamEffectsDemo
from textual.widgets import Checkbox, Select


class Observation(StreamEffectsDemo):
    def on_mount(self):
        super().on_mount()
        self.call_after_refresh(self.configure)

    def configure(self):
        self.query_one('#loop', Checkbox).value = False
        self.query_one('#mode', Select).value = 'char'


Observation(['shimmer'], '0123456789' * 10, 8).run()
