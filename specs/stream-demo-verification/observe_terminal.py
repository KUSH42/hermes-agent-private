"""Exercise the real demo in a PTY; retain state and terminal observations."""
from pathlib import Path
import json
import os
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
EVIDENCE = Path(__file__).resolve().parent


def main():
    with tempfile.TemporaryDirectory(prefix="hermes-stream-demo-") as profile:
        os.environ["HERMES_HOME"] = profile
        os.environ.pop("HERMES_TYPEWRITER", None)
        Path(profile, "config.yaml").write_text(
            "terminal:\n  typewriter:\n    enabled: true\n    speed: 12\n"
            "    burst_threshold: 4096\n    cursor: true\n", encoding="utf-8")
        from scripts.demo_stream_effects import StreamEffectsDemo
        from textual.widgets import Checkbox, Select

        class Observation(StreamEffectsDemo):
            def on_mount(self):
                super().on_mount()
                self.cell = -1
                self.cell_at = 0.0
                self.snapshots = []
                self.samples = set()
                self.cell_events = set()
                self.matrix = [(effect, paced) for effect in
                    ("none", "flash", "gradient_tail", "decrypt", "shimmer", "breathe")
                    for paced in (False, True)]
                self.observer = self.set_interval(.05, self.observe)
                self.call_after_refresh(self.next_cell)

            def next_cell(self):
                self.cell += 1
                if self.cell == len(self.matrix):
                    self.observer.stop()
                    self.exit()
                    return
                effect, paced = self.matrix[self.cell]
                self.set_enabled([effect])
                self.query_one("#typewriter-enabled", Checkbox).value = paced
                self.query_one("#typewriter-cursor", Checkbox).value = paced
                self.query_one("#mode", Select).value = "line" if effect == "flash" else "char"
                self.query_one("#loop", Checkbox).value = False
                self.cell_at = time.monotonic()
                self.cell_events.clear()

            def observe(self):
                if self.cell < 0:
                    return
                elapsed = time.monotonic() - self.cell_at
                if elapsed > .45 and "pause" not in self.cell_events:
                    self.action_pause()
                    self.cell_events.add("pause")
                if elapsed > .95 and "resume" not in self.cell_events:
                    self.action_pause()
                    self.cell_events.add("resume")
                if elapsed > 1.2 and "burst" not in self.cell_events:
                    self.action_burst()
                    self.cell_events.add("burst")
                if elapsed > 3.6 and "loop" not in self.cell_events:
                    self.query_one("#loop", Checkbox).value = True
                    self.cell_events.add("loop")
                sample = int(elapsed * 10)
                key = (self.cell, sample)
                if key not in self.samples:
                    self.samples.add(key)
                    self.snapshots.append({"cell": self.cell, "effect": self.matrix[self.cell][0],
                        "paced": self.matrix[self.cell][1], "elapsed": elapsed,
                        "clock": self.now, "generation": self.generation,
                        "size": list(self.size), "paused": self.paused,
                        "panes": [{"state": p.state, "text": p.body.content.plain,
                            "spans": str(p.body.content.spans), "pending": p.pending_count,
                            "revealed": p.revealed_clusters} for p in self.panes]})
                if elapsed > 7:
                    self.next_cell()

        app = Observation(["none"], "naïve e\u0301 東京 👩\u200d💻 complete.\n", 100)
        app.run()
        (EVIDENCE / "terminal-observations.json").write_text(json.dumps(app.snapshots, indent=2))
        (EVIDENCE / "terminal-cleanup.json").write_text(json.dumps({
            "active_channels": list(app.motion._active),
            "subscribers": len(app._anim_clock._subscribers),
            "required_bytes": app.required_ledger.payload_bytes,
            "optional_bytes": [p.ledger.payload_bytes for p in app.panes]}, indent=2))


if __name__ == "__main__":
    main()
