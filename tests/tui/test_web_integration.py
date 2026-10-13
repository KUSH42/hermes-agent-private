"""WR-L keeps complete web results separate from transient display and actions."""
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console
from rich.text import Text
from textual.app import App
from textual.containers import VerticalScroll
from textual.actions import SkipAction

from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer, WebRenderer
from hermes_cli.tui.body_renderers.web_search import WebSearchRenderer
from hermes_cli.tui.body_renderers.web_extract import WebExtractRenderer
from hermes_cli.tui.content_classifier import classify_content, _CLASSIFY_MAX_BYTES
from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallState, ToolCallViewState
from hermes_cli.tui.tool_blocks import StreamingToolBlock
from hermes_cli.tui.tool_category import classify_tool, ToolCategory
from hermes_cli.tui.tool_panel import ToolPanel
from hermes_cli.tui.tool_panel._actions import _build_panel_payload
from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.tool_result_parse import parse, ParseContext, ToolStart, ToolComplete
from hermes_cli.tui.tool_category import spec_for
from hermes_cli.tui.web_result_model import interpret_web_result, literal_web_text
from hermes_cli.tui.widgets import CopyableRichLog


NAMES = ("web_search", "web_extract")
CLASSES = {"web_search": WebSearchRenderer, "web_extract": WebExtractRenderer}
STREAMS = {"web_search": StreamingSearchRenderer, "web_extract": WebRenderer}


def raw_result(name, text="COMPLETE_SENTINEL", count=2):
    entries = [dict(title=f"Source {i}", url=f"https://example.com/{i}",
                    description=text, content=text) for i in range(count)]
    return json.dumps({"data": {"web": entries, "news": [None]}} if name == "web_search"
                      else {"results": entries}, ensure_ascii=False)


def payload(name, raw):
    return ToolPayload(name, classify_tool(name), {}, None, raw, line_count=len(raw.splitlines()))


def context(name, raw, **kw):
    return ParseContext(ToolComplete(name, raw, **kw), ToolStart(name, {}), spec_for(name))


def plain(renderable):
    console = Console(width=100, color_system=None)
    return "".join(segment.text for segment in console.render(renderable))


def log_text(app):
    return "\n".join(strip.text for log in app.panel.query(CopyableRichLog) for strip in log.lines)


class WebApp(App):
    CSS = "ToolPanel { height: auto; } VerticalScroll { height: 1fr; }"

    def __init__(self, name, history=None):
        super().__init__()
        self.tool_name = name
        self.block = StreamingToolBlock(name, tool_name=name)
        self.panel = ToolPanel(self.block, tool_name=name)
        self.panel.set_tool_args({})
        self.panel._user_override_tier = DensityTier.HERO
        self.view = ToolCallViewState("synthetic-call", None, name, name, {},
                                     ToolCallState.STREAMING, self.block, self.panel,
                                     None, classify_tool(name).value, 0, 0)
        self.panel._view_state = self.view
        self.block._tool_panel = self.panel
        self.block._tool_call_id = "synthetic-call"
        self._active_streaming_blocks = {"synthetic-call": self.block}
        self._streaming_tool_count = 1
        self._svc_transcript = history
        self._svc_commands = MagicMock()
        self.feedback = MagicMock()
        self._svc_tools = ToolRenderingService(self)
        self._svc_tools._tool_views_by_id = {"synthetic-call": self.view}
        self._svc_tools._plan_broker = None
        self._svc_tools._get_output_panel = lambda: None
        self._svc_tools.current_message_panel = lambda: None
        self._svc_tools._capture_history = MagicMock()
        self.agent_running = False
        self._dismiss_turn_warning_banner = MagicMock()
        self._flash_hint = MagicMock()
        self.theming = SimpleNamespace(copy_text_with_hint=MagicMock())

    def compose(self):
        with VerticalScroll():
            yield self.panel

    def complete(self, raw, lines=None, error=False):
        self._svc_tools.complete_tool_call("synthetic-call", self.tool_name, {}, raw,
            is_error=error, summary=parse(context(self.tool_name, raw, is_error=error)), result_lines=lines)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.asyncio
async def test_web_partial_json_never_declares_empty_success(name):
    """Partial producer data must remain inert until the authoritative completion arrives."""
    raw = '\x1b]8;;https://evil.example\x07link\x1b]8;;\x07\x1b[31m{"results":'
    stream = STREAMS[name](payload(name, raw), ClassificationResult(ResultKind.TEXT, 0))
    for rendered in (stream.build(), stream.preview([raw], 1), stream.render_stream_line(raw, raw)):
        assert plain(rendered).strip() == literal_web_text(raw)
        assert not rendered.spans
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        app._svc_tools.append_streaming_line("synthetic-call", raw)
        rich, retained = app.block._pending[-1]
        assert rich.plain == literal_web_text(raw) and not rich.spans
        assert "No results" not in rich.plain and "No pages returned" not in rich.plain
        assert "\\u001b" not in retained
        with patch("hermes_cli.tui.osc8._osc8_supported", return_value=True), patch("hermes_cli.tui.osc8.inject_osc8") as inject:
            app.block._flush_pending()
            inject.assert_not_called()
        await pilot.pause()
        assert "\\u001b" in log_text(app)
        for log in app.panel.query(CopyableRichLog):
            assert not any(log._line_links)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("lines", [None, ["DISPLAY_ONLY"]])
@pytest.mark.asyncio
async def test_web_completion_does_not_duplicate_transient_output(name, lines):
    """The single completion swap must replace capped input and reject late chunks."""
    async with WebApp(name).run_test(size=(100, 35)) as pilot:
        app = pilot.app
        raw = raw_result(name, "漢字 " * 1500 + "FINAL_SENTINEL")
        app._svc_tools.append_streaming_line("synthetic-call", raw)
        focus = app.focused
        app.complete(raw, lines)
        await pilot.pause()
        renderer = app.panel._body_pane._renderer
        assert isinstance(renderer, CLASSES[name])
        assert renderer.payload.output_raw == raw == app.block._renderer_output_raw
        assert app.block._renderer_swapped
        assert "FINAL_SENTINEL" in renderer.copy_text()
        assert "DISPLAY_ONLY" not in renderer.copy_text()
        before = app.block.copy_content()
        app.block.append_line("LATE_CHUNK")
        assert app.block.copy_content() == before
        assert app.focused is focus
        assert len(app.panel.query(CopyableRichLog)) == 1
        assert app.panel.query_one(CopyableRichLog).size.height > 0
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        app._svc_tools.append_streaming_line("synthetic-call", raw_result(name, count=0))
        app.complete("", ["DISPLAY_ONLY"])
        await pilot.pause()
        assert app.block._renderer_output_raw == ""
        assert isinstance(app.panel._body_pane._renderer, FallbackRenderer)
        assert _build_panel_payload(app.panel).output_raw == ""


@pytest.mark.parametrize("name", NAMES)
def test_web_finalize_and_completion_share_field_rules(name):
    """Only explicitly complete input can produce semantic finalization."""
    raw = raw_result(name, "  literal\n\n    code\x1b[31m" * 300)
    data = payload(name, raw)
    stream = STREAMS[name](data, classify_content(data))
    final = stream.finalize(["CAPPED"], completed_output_raw=raw)
    assert plain(final) == plain(CLASSES[name](data, classify_content(data)).build())
    assert stream.finalize(["CAPPED"]).plain == "CAPPED"
    assert stream.finalize([raw], input_complete=True).plain == final.plain
    assert stream.finalize([raw], completed_output_raw="").plain == ""
    sidecar = SimpleNamespace(result_paths=[])
    if name == "web_search":
        stream.extract_sidecar(sidecar, ["https://example.com/page"])
        assert not sidecar.result_paths


@pytest.mark.parametrize("name", NAMES)
def test_large_web_result_bypasses_classifier_prefix_loss(name):
    """Equal classifier prefixes must not share counts derived from different suffixes."""
    first = raw_result(name, "x" * (_CLASSIFY_MAX_BYTES + 50), count=1)
    second = raw_result(name, "x" * (_CLASSIFY_MAX_BYTES + 50), count=3)
    assert first[:_CLASSIFY_MAX_BYTES] == second[:_CLASSIFY_MAX_BYTES]
    key = "hit_count" if name == "web_search" else "page_count"
    assert classify_content(payload(name, first)).metadata[key] == (2 if name == "web_search" else 1)
    assert classify_content(payload(name, second)).metadata[key] == (4 if name == "web_search" else 3)
    assert classify_content(payload(name, '{"results": []}')).kind == ResultKind.TEXT


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.asyncio
async def test_web_kind_override_and_revert_preserve_user_choice(name):
    """Reverting an override must rebuild from producer JSON after body copy becomes semantic text."""
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        raw = raw_result(name, "\x1b[31m[red]literal[/red]")
        app.complete(raw)
        await pilot.pause()
        for kind in (ResultKind.JSON, ResultKind.TEXT):
            app.panel.force_renderer(kind)
            await pilot.pause()
            renderer = app.panel._body_pane._renderer
            assert not isinstance(renderer, CLASSES[name])
            assert _build_panel_payload(app.panel).output_raw == raw
            assert "\x1b" not in plain(renderer.build())
        app.panel.action_kind_revert()
        await pilot.pause()
        assert isinstance(app.panel._body_pane._renderer, CLASSES[name])
        app.block._do_cycle_kind()
        await pilot.pause()
        assert _build_panel_payload(app.panel).output_raw == raw
        app.block._do_kind_revert()
        await pilot.pause()
        assert isinstance(app.panel._body_pane._renderer, CLASSES[name])
        assert "\\u001b" in app.panel.copy_content()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.asyncio
async def test_web_error_and_cancel_keep_received_data_inspectable(name):
    """Interrupted calls must retain received data without inventing empty success."""
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        raw = '{"results":\x1b[31m[red]incomplete'
        app._svc_tools.append_streaming_line("synthetic-call", raw)
        app._svc_tools.cancel_tool_call("synthetic-call")
        await pilot.pause()
        assert app.view.state == ToolCallState.CANCELLED
        assert "incomplete" in app.block.copy_content()
        assert "No pages returned" not in log_text(app)
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        raw = "[red]failure\x1b[31m"
        app.complete(raw, error=True)
        await pilot.pause()
        assert app.view.state == ToolCallState.ERROR
        assert app.block._renderer_output_raw == raw
        from hermes_cli.tui.tool_panel._core import pick_err_body_widget
        assert "\\u001b" in plain(pick_err_body_widget(app.view).render()) if app.view.payload else True


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.asyncio
async def test_web_build_failure_uses_logged_existing_fallback(name, caplog):
    """A failed semantic widget must preserve literal producer data through the shared fallback."""
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        raw = raw_result(name, "\x85\x1b[31m")
        with patch.object(CLASSES[name], "build_widget", side_effect=RuntimeError("synthetic failure")):
            app.complete(raw)
            await pilot.pause()
        assert isinstance(app.panel._body_pane._renderer, FallbackRenderer)
        assert app.block._renderer_output_raw == raw
        assert app.panel._body_pane._renderer.build().plain == literal_web_text(raw)
        assert "build_widget failed" in caplog.text
        assert CLASSES[name] in app.view.failed_renderer_classes


def test_web_summary_counts_complete_payload_before_clamping():
    """Summary counts include both search groups and every original extraction slot."""
    assert "3 results" in parse(context("web_search", raw_result("web_search"))).primary
    raw = json.dumps({"results": [None, {"error": "failed"}, {"error": "failed", "blocked_by_policy":
        dict(host="example.com", rule="blocked", source="synthetic")}, {"error": " "}]})
    result = parse(context("web_extract", raw))
    assert "4 pages · 2 page errors" in result.primary


def test_web_summary_actions_use_only_validated_targets():
    """Tool data and invocation URLs must not create unsafe open targets or hint-derived retries."""
    from hermes_cli.tui.services.error_taxonomy import ErrorCategory
    hint = "[Hint: Results truncated. Use offset=3 to see more]"
    safe = "https://example.com/" + hint
    raw = json.dumps({"results": [{"url": safe, "content": hint}, {"url": "javascript:alert(1)"},
                                 {"url": "https://example.com/\x1b"}]})
    result = parse(context("web_extract", raw))
    assert [a.path_or_url for a in result.artifacts] == [safe]
    assert not any(a.kind == "retry" for a in result.actions)
    assert interpret_web_result("web_extract", raw).groups[0].entries[0].content == hint
    for kind in (ErrorCategory.TIMEOUT, ErrorCategory.EACCES):
        ctx = context("web_extract", "failure", is_error=True, error_kind=kind)
        ctx = replace(ctx, start=ToolStart("web_extract", {"url": "javascript:alert(1)"}))
        assert parse(ctx).is_error and not parse(ctx).artifacts
    for name in NAMES:
        assert not parse(context(name, '{"url": "javascript:alert(1)"}')).artifacts


def test_web_page_errors_do_not_promote_whole_call_failure():
    """Returned page failures must not change the runtime's successful whole-call outcome."""
    raw = '{"results": [{"content": "ok"}, {"error": "failed"}]}'
    assert not parse(context("web_extract", raw)).is_error
    assert parse(context("web_extract", raw, is_error=True)).is_error


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.asyncio
async def test_web_raw_copy_and_inspection_survive_density_changes(name):
    """Density and overrides must not erase raw input or change the existing clipboard action sources."""
    async with WebApp(name).run_test() as pilot:
        app = pilot.app
        raw = raw_result(name, "Paragraph\n\n    code\n" * 40)
        app.complete(raw)
        await pilot.pause()
        expected = app.panel._body_pane._renderer.copy_text()
        for tier in (DensityTier.DEFAULT, DensityTier.HERO):
            app.panel._body_pane.apply_density(tier)
            await pilot.pause()
            app.panel.action_copy_body()
            app.theming.copy_text_with_hint.assert_called_with(expected)
            clipboard = SimpleNamespace(copy=MagicMock())
            with patch.dict("sys.modules", {"pyperclip": clipboard}):
                app.panel.action_copy_output()
                clipboard.copy.assert_called_with(expected)
            with pytest.raises(SkipAction):
                app.panel.action_copy_json()
            assert app.block._renderer_output_raw == raw
            assert _build_panel_payload(app.panel).output_raw == raw
        app.panel.force_renderer(ResultKind.JSON)
        app.panel.action_kind_revert()
        await pilot.pause()
        assert app.panel.copy_content() == expected
        assert app.block._renderer_output_raw == raw


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("reject", [False, True])
@pytest.mark.asyncio
async def test_web_archive_capacity_preserves_completion_and_inspection(name, reject, tmp_path):
    """Semantic bodies must honor archive capacity while raw copies retain the complete producer input."""
    from hermes_cli.tui.transcript.live import reserve_shell, RENDERER_SLOTS
    from hermes_cli.tui.transcript.policy import POLICY
    from hermes_cli.tui.transcript.resources import ResidentLedger
    from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text
    from tests.tui.test_transcript_store import make_store, batch
    from tests.tui.test_transcript_copy import environment
    history = SimpleNamespace(enabled=True, policy=POLICY, ledger=ResidentLedger(POLICY), _entries={})
    raw = raw_result(name, "literal\x85\x1b[31m")
    db, store = make_store(tmp_path)
    try:
        records = batch(raw)
        records[0]["kind"] = "tool"
        records[1]["source_type"] = "tool-result"
        records[-1]["metadata"]["tool_name"] = name
        store.append_batch("synthetic-capture", 1, records)
        async with WebApp(name, history).run_test() as pilot:
            app = pilot.app
            lease = reserve_shell(history, "tool")
            app.panel._history_live_lease = lease
            occupied = history.ledger.reserve("synthetic-pressure", history.ledger.available_bytes) if reject else None
            app.complete(raw)
            await pilot.pause()
            assert RENDERER_SLOTS[CLASSES[name].__name__] == ("log",)
            assert app.block._history_paged_output == reject
            if not reject:
                assert isinstance(app.panel._body_pane._renderer, CLASSES[name])
                assert len(app.panel.query(CopyableRichLog)) == 1
            else:
                assert app.block._renderer_output_raw == ""
            copy_app, service, clipboard, _ = environment(store)
            snapshot = CopySnapshot.freeze(service, ("entry",), source_copy=True, raw=True)
            assert "".join([text async for text in snapshot_text(service, snapshot)]) == raw
            from hermes_cli.tui.transcript.copy import copy_archive
            await copy_archive(copy_app, service, 0, ("entry",), snapshot=snapshot)
            assert clipboard == [raw]
            # Inspect the real archive detail page, including C1 controls.
            from hermes_cli.tui.transcript.detail import HistoryDetailDialog
            from hermes_cli.tui.transcript.navigation import ArchiveLocator
            from textual.widgets import Static
            service.begin_history_operation = MagicMock()
            service.end_history_operation = MagicMock()
            dialog = HistoryDetailDialog(service, ArchiveLocator(store.session_id, "entry"))
            await app.push_screen(dialog)
            await pilot.pause()
            await dialog._read_task
            assert plain(dialog.query_one("#history-detail-body", Static).render()) == literal_web_text(raw) + "\n"
            dialog.action_close()
            await pilot.pause()
            if occupied:
                occupied.release()
            lease.release()
    finally:
        db.close()


def test_web_registry_preserves_unrelated_tool_renderers():
    """Exact-name semantic dispatch must leave unrelated category and results-shaped tools unchanged."""
    for name in ("grep", "glob", "browser_navigate", "fetch", "http", "other_results"):
        data = payload(name, raw_result("web_extract"))
        result = classify_content(data)
        chosen = pick_renderer(result, data, phase=ToolCallState.DONE, density=DensityTier.HERO)
        assert chosen not in CLASSES.values()
        streaming = pick_renderer(result, data, phase=ToolCallState.STREAMING, density=DensityTier.HERO)
        assert streaming not in CLASSES.values()
    for name in NAMES:
        data = payload(name, raw_result(name, count=0))
        assert pick_renderer(classify_content(data), data, phase=ToolCallState.DONE,
                             density=DensityTier.HERO) is CLASSES[name]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("skin", ("hermes", "tokyo-night"))
@pytest.mark.asyncio
async def test_web_artifact_hover_uses_skin_accent_to_keep_links_readable(name, skin):
    """Artifact hover must replace muted text with the skin's readable accent."""
    from scripts.capture_web_renderers import CaptureApp, ROOT
    from textual.color import Color

    app = CaptureApp(name, ROOT / f"hermes_cli/skins/{skin}/DESIGN.md")
    async with app.run_test(size=(100, 35)) as pilot:
        await pilot.pause()
        button = app.query(".--artifact-chip").first()
        button.scroll_visible(animate=False)
        await pilot.pause()
        before = button.styles.color
        await pilot.hover(button)
        await pilot.pause()
        assert button.mouse_hover
        assert button.styles.color == Color.parse(app.get_css_variables()["accent"])
        assert button.styles.color != before
        assert button.content_region.height == 1
        assert "https://example.com/guide?x=" in button.render_line(0).text


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.asyncio
async def test_web_terminal_harness_sends_complete_body_to_clipboard_channel(name):
    """Physical copy acceptance requires the harness to reach a real clipboard channel."""
    from scripts.capture_web_renderers import CaptureApp, ROOT

    app = CaptureApp(name, ROOT / "hermes_cli/skins/hermes/DESIGN.md")
    async with app.run_test(size=(100, 35)) as pilot:
        await pilot.pause()
        expected = app.panel._body_pane._renderer.copy_text()
        assert "https://example.com/guide?x=[bold]" in expected
        with patch.object(app, "copy_to_clipboard") as clipboard:
            app.panel.action_copy_body()
            clipboard.assert_called_once_with(expected)
