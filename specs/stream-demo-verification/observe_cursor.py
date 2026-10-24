"""Hold a real paced cursor still so xterm blink phases can be observed."""
from pathlib import Path
import json
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
EVIDENCE = Path(__file__).resolve().parent

with tempfile.TemporaryDirectory(prefix="hermes-stream-cursor-") as profile:
    os.environ["HERMES_HOME"] = profile
    Path(profile, "config.yaml").write_text(
        "terminal:\n  typewriter:\n    enabled: true\n    speed: 1\n"
        "    burst_threshold: 4096\n    cursor: true\n", encoding="utf-8")
    from scripts.demo_stream_effects import StreamEffectsDemo
    from textual.widgets import Checkbox

    class CursorObservation(StreamEffectsDemo):
        def on_mount(self):
            super().on_mount()
            self.query_one("#loop", Checkbox).value = False
            self._timers_owned.append(self.set_timer(.7, self.hold))

        def hold(self):
            self.action_pause()
            pane = self.panes[0]
            (EVIDENCE / "cursor-ready.json").write_text(json.dumps({
                "text": pane.body.content.plain, "spans": str(pane.body.content.spans),
                "pending": pane.pending_count, "paused": self.paused}))

    CursorObservation(["none"], "CURSOR BLINK CHECK", 240).run()
