"""RFB-1 keeps read bodies literal while preserving producer and archive data."""
from dataclasses import replace
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_panel._actions import _build_panel_payload
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.transcript.live import reserve_shell, RENDERER_SLOTS
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.resources import ResidentLedger
from hermes_cli.tui.widgets import CopyableRichLog
from tests.tui.test_web_integration import WebApp, log_text


HAR = '150|    "response": {\n151|      "status": 200,\n152|      "headers": ['


def envelope(content, **fields):
    return json.dumps(dict(content=content, **fields), ensure_ascii=False)


class ReadApp(WebApp):
    def __init__(self, archive=False, verbose=False, policy=POLICY, name="read_file"):
        history = SimpleNamespace(enabled=True, policy=policy, ledger=ResidentLedger(policy),
                                  _entries={}) if archive else None
        super().__init__(name, history)
        self.verbose = verbose
        self.panel._user_collapse_override = True
        self.view.user_collapse_override = True
        if archive:
            self.panel._history_live_lease = reserve_shell(history, "tool")

    def on_mount(self):
        # Adopt the generated mounted panel through the real start callback.
        generated = self.view
        generated.tool_call_id = None
        generated.state = ToolCallState.GENERATED
        self.panel._view_state = None
        self._svc_tools._tool_views_by_id.clear()
        self._active_streaming_blocks.clear()
        with patch.object(self._svc_tools, "_pop_pending_gen_for", return_value=generated):
            self._svc_tools.start_tool_call("synthetic-call", self.tool_name, {"path": "/tmp/synthetic.har"})
        self.view = self._svc_tools._tool_views_by_id["synthetic-call"]

    def complete_read(self, raw, error=False):
        if error:
            self.complete(raw, error=True)
            return
        import cli
        instance = cli.HermesCLI.__new__(cli.HermesCLI)
        instance._pending_edit_snapshots = {}
        instance._stream_start_times = {"synthetic-call": time.monotonic()}
        instance._active_stream_tool_ids = {"synthetic-call"}
        instance._stream_callback_tokens = {}
        instance.tool_progress_mode = "verbose" if self.verbose else "all"
        instance._code_highlight_enabled = self.verbose
        tui = SimpleNamespace(
            call_from_thread=lambda fn, *a, **kw: fn(*a, **kw),
            complete_tool_call=self._svc_tools.complete_tool_call,
        )
        with patch.object(cli, "_hermes_app", tui):
            instance._on_tool_complete("synthetic-call", self.tool_name,
                                      {"path": "/tmp/synthetic.har"}, raw)


def assert_read(app, content):
    renderer = app.panel._body_pane._renderer
    assert type(renderer).__name__ == "ReadFileRenderer"
    assert renderer.copy_text() == content
    assert renderer.payload.output_raw == content
    assert renderer.payload.line_count == len(content.splitlines())
    assert len(app.panel.query(CopyableRichLog)) == 1
    return renderer


@pytest.mark.parametrize("archive", [False, True])
@pytest.mark.parametrize("verbose", [False, True])
@pytest.mark.asyncio
async def test_completed_read_preserves_partial_har_lines_without_transport_escapes(archive, verbose):
    async with ReadApp(archive, verbose).run_test(size=(100, 40)) as pilot:
        app = pilot.app
        app.complete_read(envelope(HAR))
        await pilot.pause()
        assert_read(app, HAR)
        body = log_text(app)
        for line in HAR.splitlines():
            assert body.count(line) == 1
        assert '"content"' not in body and r'\n' not in body
        assert app.view.kind.kind == ResultKind.JSON


@pytest.mark.parametrize("archive", [False, True])
@pytest.mark.asyncio
async def test_read_preserves_literal_source_text_without_second_decode(archive):
    content = '  \n150|漢字 [red]literal[/red] \\n \\path  \n' + envelope("inner text") + '\n'
    async with ReadApp(archive).run_test(size=(120, 40)) as pilot:
        pilot.app.complete_read(envelope(content))
        await pilot.pause()
        renderer = assert_read(pilot.app, content)
        assert renderer.build().plain == content
        assert not renderer.build().spans
        assert '[red]literal[/red]' in log_text(pilot.app)


@pytest.mark.parametrize("tier", [DensityTier.DEFAULT, DensityTier.HERO])
@pytest.mark.asyncio
async def test_empty_read_never_reveals_transport_json(tier):
    async with ReadApp().run_test() as pilot:
        pilot.app.complete_read(envelope(""))
        await pilot.pause()
        assert_read(pilot.app, "")
        pilot.app.panel._body_pane.apply_density(tier)
        await pilot.pause()
        assert "Empty file" in log_text(pilot.app)
        assert "content" not in log_text(pilot.app)


@pytest.mark.parametrize("raw,accepted,error", [
    ("{broken", False, False), ("{}", False, False),
    (envelope(7), False, False), (envelope("text", error="denied"), False, True),
    (envelope("text", success=False), False, True),
    (envelope("text", failed=True), False, True),
    ('{"status":"already_read"}', False, False),
    (envelope("text"), True, False), (envelope("text", error=False), True, False),
    (envelope("text", error=""), True, False), (envelope("text", error=None), True, False),
])
@pytest.mark.asyncio
async def test_unrecognized_read_results_keep_error_and_status_behavior(raw, accepted, error):
    async with ReadApp().run_test() as pilot:
        app = pilot.app
        app.complete_read(raw, error=error)
        await pilot.pause()
        assert (type(app.panel._body_pane._renderer).__name__ == "ReadFileRenderer") == accepted
        # The renderer also declines failures independently of the panel's error lock.
        from hermes_cli.tui.body_renderers.read_file import ReadFileRenderer
        from hermes_cli.tui.content_classifier import classify_content
        payload = _build_panel_payload(app.panel)
        payload = replace(payload, output_raw=raw)
        assert ReadFileRenderer.can_render(classify_content(payload), payload) == accepted
        assert app.view.state == (ToolCallState.ERROR if error else ToolCallState.DONE)


@pytest.mark.parametrize("name", ["write_file", "search_files", "misc_json", "mcp_server_read_file"])
@pytest.mark.asyncio
async def test_read_renderer_does_not_capture_other_tools(name):
    async with ReadApp(name=name).run_test() as pilot:
        pilot.app.complete(envelope("other"))
        await pilot.pause()
        assert type(pilot.app.panel._body_pane._renderer).__name__ != "ReadFileRenderer"


@pytest.mark.parametrize("archive", [False, True])
@pytest.mark.asyncio
async def test_read_body_survives_density_changes_without_duplicate_lines(archive):
    clamp = THRESHOLDS["DEFAULT_BODY_CLAMP"]
    content = "\n".join(f"{150+i}|source row {i}" for i in range(clamp + 8))
    async with ReadApp(archive).run_test(size=(100, 50)) as pilot:
        app = pilot.app
        app.complete_read(envelope(content))
        await pilot.pause()
        renderer = assert_read(app, content)
        for tier in DensityTier:
            app.panel._body_pane.apply_density(tier)
            await pilot.pause()
            assert renderer.copy_text() == content
        app.panel._body_pane.apply_density(DensityTier.DEFAULT)
        await pilot.pause()
        body = log_text(app)
        assert "150|source row 0" in body
        assert f"…+{len(content.splitlines()) - (clamp - 1)} more" in body
        assert "content" not in body
        app.panel._body_pane.apply_density(DensityTier.HERO)
        await pilot.pause()
        for line in content.splitlines():
            assert log_text(app).splitlines().count(line) == 1


@pytest.mark.asyncio
async def test_read_completion_drops_late_raw_stream_lines():
    async with ReadApp().run_test() as pilot:
        app = pilot.app
        app._svc_tools.append_streaming_line("synthetic-call", "EARLY_TRANSPORT")
        app.complete_read(envelope(HAR))
        await pilot.pause()
        app.block.append_line("LATE_TRANSPORT")
        await pilot.pause()
        assert_read(app, HAR)
        assert "TRANSPORT" not in log_text(app)


@pytest.mark.asyncio
async def test_read_override_and_revert_preserve_user_control():
    async with ReadApp().run_test() as pilot:
        app = pilot.app
        raw = envelope(HAR)
        app.complete_read(raw)
        await pilot.pause()
        # Static previews have no producer envelope and keep their existing payload.
        with patch.object(app.block, "_renderer_output_raw", None):
            assert _build_panel_payload(app.panel).output_raw == app.panel.copy_content()
        for kind in (ResultKind.JSON, ResultKind.TEXT):
            app.panel.force_renderer(kind)
            await pilot.pause()
            assert type(app.panel._body_pane._renderer).__name__ != "ReadFileRenderer"
            assert _build_panel_payload(app.panel).output_raw == raw
        app.panel.action_kind_revert()
        await pilot.pause()
        assert_read(app, HAR)


@pytest.mark.parametrize("archive", [False, True])
@pytest.mark.asyncio
async def test_read_presentation_preserves_archive_source_and_copy_contracts(archive, tmp_path):
    from tests.tui.test_transcript_store import make_store, batch
    from tests.tui.test_transcript_copy import environment
    from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text
    from hermes_cli.tui.transcript.copy import copy_archive
    raw = envelope(HAR)
    async with ReadApp(archive).run_test() as pilot:
        app = pilot.app
        app.complete_read(raw)
        await pilot.pause()
        assert_read(app, HAR)
        assert _build_panel_payload(app.panel).output_raw == raw
        assert app.block._renderer_output_raw == raw
        if not archive:
            app.panel.action_copy_body()
            app.theming.copy_text_with_hint.assert_called_with(HAR)
        else:
            db, store = make_store(tmp_path)
            try:
                records = batch(raw)
                records[0]["kind"] = "tool"
                records[1]["source_type"] = "tool-result"
                records[-1]["metadata"]["tool_name"] = "read_file"
                store.append_batch("synthetic-capture", 1, records)
                copy_app, service, clipboard, _ = environment(store)
                snapshot = CopySnapshot.freeze(service, ("entry",), source_copy=True, raw=True)
                assert "".join([text async for text in snapshot_text(service, snapshot)]) == raw
                await copy_archive(copy_app, service, 0, ("entry",), snapshot=snapshot)
                assert clipboard == [raw]
                from hermes_cli.tui.transcript.export import ExportTarget, export_snapshot
                target = ExportTarget.validate("synthetic-export.txt", tmp_path)
                await export_snapshot(service, snapshot, target)
                assert target.path.read_text() == raw
            finally:
                db.close()


@pytest.mark.parametrize("mode", ["accepted", "refused", "paged"])
@pytest.mark.asyncio
async def test_read_renderer_respects_history_capacity_and_paging(mode):
    policy = replace(POLICY, specialized_payload_bytes=1) if mode == "paged" else POLICY
    async with ReadApp(True, policy=policy).run_test() as pilot:
        app = pilot.app
        history = app._svc_transcript
        occupied = history.ledger.reserve("synthetic-pressure", history.ledger.available_bytes) if mode == "refused" else None
        app.complete_read(envelope(HAR))
        await pilot.pause()
        assert RENDERER_SLOTS["ReadFileRenderer"] == ("log",)
        if mode == "accepted":
            assert_read(app, HAR)
            assert not app.block._history_paged_output
        else:
            assert app.block._history_paged_output
            assert app.block._renderer_output_raw == ""
            assert type(app.panel._body_pane._renderer).__name__ != "ReadFileRenderer"
        if occupied:
            occupied.release()
