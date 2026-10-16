"""Drive a synthetic read through the supported Textual app in a real terminal."""
import argparse
import json
import logging
from pathlib import Path
import tempfile
import time

import cli
from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_state import SessionDB
from tests.tui.test_read_file_body import HAR, envelope


parser = argparse.ArgumentParser()
parser.add_argument("--archive", action="store_true")
parser.add_argument("--verbose", action="store_true")
parser.add_argument("--expanded", action="store_true")
parser.add_argument("--result", type=Path, required=True)
args = parser.parse_args()
logging.basicConfig(filename=str(args.result.with_suffix(".log")), level=logging.WARNING)

with tempfile.TemporaryDirectory(prefix="rfb-terminal-") as temporary:
    instance = cli.HermesCLI.__new__(cli.HermesCLI)
    instance.config = {}
    instance._cfg = {}
    instance.agent = None
    instance.model = "synthetic"
    instance.session_id = "synthetic-read-file"
    instance._session_db = SessionDB(Path(temporary) / "state.db")
    instance._pending_edit_snapshots = {}
    instance._stream_start_times = {}
    instance._active_stream_tool_ids = set()
    instance._stream_callback_tokens = {}
    instance.tool_progress_mode = "verbose" if args.verbose else "all"
    instance._code_highlight_enabled = args.verbose

    raw = envelope(HAR)

    def configure():
        panel = app._svc_tools.history_by_id("synthetic-read")[-1].panel
        panel._user_collapse_override = True
        panel._user_override_tier = DensityTier.HERO if args.expanded else DensityTier.DEFAULT
        panel._apply_complete_auto_collapse()

        def record():
            renderer = panel._body_pane._renderer
            assert type(renderer).__name__ == "ReadFileRenderer"
            assert renderer.copy_text() == HAR
            assert panel._block._renderer_output_raw == raw
            if args.archive:
                history = app._svc_transcript
                entry = panel._view_state.archive_entry_id
                assert entry is not None, (history.ready, history.enabled, history.capture_started, list(history._tool_entries), app._stream_ingress.failure)
                source = history._entries[entry]["metadata"]["result_source_id"]
                stored = history.store.read_source(source, 0, 4096)
                assert "".join(row["text"] for row in stored.records) == raw
            args.result.write_text(json.dumps(dict(
                renderer=type(renderer).__name__, decoded=renderer.copy_text(),
                expected=HAR, archive=args.archive, verbose=args.verbose,
                expanded=args.expanded, size=[app.size.width, app.size.height],
                transport=panel._block._renderer_output_raw,
                skin_source=str(app._theme_manager._source_path),
            ), ensure_ascii=False, indent=2) + "\n")
        app.set_timer(0.8, record)

    def startup():
        app.call_from_thread(app.echo_user_message, "Synthetic read-file acceptance")
        app._svc_transcript.wait_ui()
        app.call_from_thread(lambda: setattr(app, "agent_running", True))
        app.call_from_thread(app.start_tool_call, "synthetic-read", "read_file",
                             {"path": "/tmp/synthetic.har"})
        deadline = time.monotonic() + 5
        assert app._stream_ingress.drain(deadline)
        assert app._stream_ingress.wait_projection(deadline)
        while not app.call_from_thread(lambda: app._svc_tools._tool_views_by_id["synthetic-read"].panel.is_mounted):
            assert time.monotonic() < deadline
            time.sleep(0.01)
        instance._active_stream_tool_ids.add("synthetic-read")
        instance._stream_start_times["synthetic-read"] = time.monotonic()
        instance._on_tool_complete("synthetic-read", "read_file",
                                   {"path": "/tmp/synthetic.har"}, raw)
        deadline = time.monotonic() + 5
        assert app._stream_ingress.drain(deadline)
        assert app._stream_ingress.wait_projection(deadline)
        app.call_from_thread(lambda: app.set_timer(0.5, configure))

    app = HermesApp(instance, startup_fn=startup)
    app._svc_transcript.enabled = args.archive
    cli._hermes_app = app
    try:
        app.run()
    finally:
        cli._hermes_app = None
        instance._session_db.close()
