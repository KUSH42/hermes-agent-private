"""Stage 3 diagnostics with synthetic values and no runtime dispatch."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import queue
import tempfile
import time
from unittest.mock import MagicMock

from hermes_cli.tui.tool_category import spec_for
from hermes_cli.tui.tool_result_parse import (
    ParseContext, ToolStart, ToolComplete, web_result_v4,
)
from hermes_cli.tui.services.motion import MotionService
from hermes_cli.tui.skin_loader import load_skin_full
from hermes_cli.tui.theme_manager import ThemeManager


def main() -> None:
    out = {}
    cases = [
        ("browser_scroll", "loaded https://example.invalid"),
        ("web_extract", "loaded https://example.invalid"),
        ("browser_scroll", '{"url":"https://example.invalid"}'),
    ]
    for name, raw in cases:
        ctx = ParseContext(
            complete=ToolComplete(name=name, raw_result=raw),
            start=ToolStart(name=name, args={}), spec=spec_for(name),
        )
        summary = web_result_v4(ctx)
        out.setdefault("url_cases", []).append({
            "tool": name, "raw": raw,
            "actions": [a.kind for a in summary.actions],
            "artifacts": [a.path_or_url for a in summary.artifacts],
        })
    app = MagicMock()
    motion = MotionService(app)
    motion.set_reduced_motion(True)
    message = app.post_message.call_args.args[0]
    out["motion_setter"] = {
        "app_flag": app._reduced_motion,
        "class_added": app.add_class.call_args.args[0],
        "message": type(message).__name__, "enabled": message.enabled,
    }
    with tempfile.TemporaryDirectory(prefix="tool-render-stage3-") as temp:
        path = Path(temp) / "skin.json"
        missing = Path(temp) / "missing.json"
        requests = queue.Queue()
        app = MagicMock(spec=["refresh_css", "workers"])
        # Record worker requests; execute callbacks on the main thread.
        app.call_from_thread = lambda fn, *args: requests.put((fn, args))
        manager = ThemeManager(app)
        original = {
            "primary": "#ffffff",
            "component_vars": {"cursor-color": "#aabbcc"},
        }
        before = copy.deepcopy(original)
        manager.load_dict(original)
        out["theme_dict"] = {
            "unchanged": original == before,
            "primary": manager.css_variables["primary"],
            "cursor": manager.css_variables["cursor-color"],
        }
        path.write_text(json.dumps({"accent": "#aaaaaa"}))
        out["semantic_loader"] = load_skin_full(path)[0]
        out["theme_fallback"] = {
            "first": manager.load([path, missing]),
            "second": manager.load([missing, path]),
            "primary": manager.css_variables["primary"],
        }
        app.refresh_css.reset_mock()
        previous = path.stat().st_mtime_ns
        path.write_text(json.dumps({"accent": "#bbbbbb"}))
        os.utime(path, ns=(previous + 1000000000, previous + 1000000000))
        out["theme_poll"] = {
            "changed": manager.check_for_changes(),
            "refresh": app.refresh_css.called,
            "primary": manager.css_variables["primary"],
        }
        app.refresh_css.reset_mock()
        manager.start_hot_reload(0.1)
        try:
            previous = path.stat().st_mtime_ns
            path.write_text(json.dumps({"accent": "#cccccc"}))
            os.utime(path, ns=(previous + 1000000000, previous + 1000000000))
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and not app.refresh_css.called:
                try:
                    callback, args = requests.get(timeout=0.05)
                except queue.Empty:
                    # No worker callback is pending during this polling interval.
                    continue
                callback(*args)
            out["theme_watcher"] = {
                "refresh": app.refresh_css.called,
                "primary": manager.css_variables["primary"],
            }
        finally:
            manager.stop_hot_reload()
    destination = Path(__file__).with_name("probe-results.json")
    destination.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="tool-render-home-") as home:
        os.environ["HERMES_HOME"] = home
        main()
