from __future__ import annotations

import asyncio
from contextlib import contextmanager
import importlib
import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from rich.cells import cell_len
from rich.text import Text


def _load_cli_module():
    import cli as cli_module

    return importlib.reload(cli_module)


def _run_coro(coro) -> None:
    """Drive a coroutine that makes no async I/O without an event loop.

    .send(None) avoids asyncio touching time.monotonic — safe with finite mock side_effects.
    """
    try:
        coro.send(None)
    except StopIteration:
        pass


def _sync_execute(fn, *args, **kwargs):
    """Synchronously execute a call_later / call_from_thread callback for testing."""
    result = fn(*args, **kwargs)
    if inspect.isawaitable(result):
        _run_coro(result)
    return True


def _make_draining_call_from_thread(app_mock):
    """Return a call_from_thread side_effect that drains set_interval ticks to completion.

    When call_from_thread(_install_timer) is called, it:
    1. Runs _install_timer (which calls app.set_interval, capturing _tick)
    2. Drains all _tick calls until the timer's stop() is called
    This replaces playback_done.wait() blocking in unit tests.
    """
    _tick_fn: list = []
    _stop: list[bool] = [False]

    class _MockTimer:
        def stop(self) -> None:
            _stop[0] = True

    def _set_interval_side_effect(interval, fn):
        _tick_fn.append(fn)
        return _MockTimer()

    app_mock.set_interval.side_effect = _set_interval_side_effect

    def _call_from_thread_side_effect(fn, *a, **kw):
        # Run the callable (e.g. _install_timer — installs timer, populates timer_ref)
        r = fn(*a, **kw)
        if inspect.isawaitable(r):
            _run_coro(r)
        while _tick_fn and not _stop[0]:
            tick_r = _tick_fn[0]()
            if inspect.isawaitable(tick_r):
                _run_coro(tick_r)
        return r

    app_mock.call_from_thread.side_effect = _call_from_thread_side_effect


def _tte_cfg(cli_module, **overrides):
    data = {
        "effect_name": "matrix",
        "params": {},
        "max_wall_s": 30.0,
        "max_frames": 3000,
        "fps": 60,
    }
    data.update(overrides)
    return cli_module._StartupTteConfig(**data)


def _bind_cli(cli_module, app: MagicMock):
    cli = MagicMock()
    cli.enabled_toolsets = None
    cli.model = "test-model"
    cli.session_id = "test-session"
    cli.agent = None
    cli._startup_banner_template = None
    cli._startup_banner_static = None
    cli._build_startup_banner_template = MagicMock()
    cli._render_startup_banner_text = MagicMock()
    cli._splice_startup_banner_frame = MagicMock()
    cli._ensure_startup_banner_artefacts = cli_module.HermesCLI._ensure_startup_banner_artefacts.__get__(cli)
    cli._play_tte_in_output_panel = cli_module.HermesCLI._play_tte_in_output_panel.__get__(cli)
    cli._set_tui_startup_banner_static = cli_module.HermesCLI._set_tui_startup_banner_static.__get__(cli)
    cli.show_banner_with_startup_effect = cli_module.HermesCLI.show_banner_with_startup_effect.__get__(cli)
    cli._handle_tte_producer_exc = cli_module.HermesCLI._handle_tte_producer_exc
    app.call_later.side_effect = _sync_execute
    # call_from_thread drives both _install_timer dispatch AND tick drain
    _make_draining_call_from_thread(app)
    return cli


def _template_line(text: str) -> Text:
    line = Text(text)
    line.no_wrap = True
    line.overflow = "ignore"
    return line


def test_fit_hero_line_pads_when_shorter():
    cli_module = _load_cli_module()

    fitted = cli_module._fit_hero_line(Text("abc"), 6)

    assert fitted.plain == "abc   "
    assert cell_len(fitted.plain) == 6


def test_fit_hero_line_crops_wide_chars_to_cell_budget():
    cli_module = _load_cli_module()

    fitted = cli_module._fit_hero_line(Text("中国"), 3)

    assert fitted.plain == "中 "
    assert cell_len(fitted.plain) == 3


def test_placeholder_marker_not_in_bundled_heroes():
    cli_module = _load_cli_module()
    from hermes_cli.banner import HERMES_CADUCEUS
    from hermes_cli.skin_engine import BUNDLED_SKIN_NAMES, load_skin

    assert cli_module._STARTUP_BANNER_PLACEHOLDER_MARKER not in HERMES_CADUCEUS
    for name in BUNDLED_SKIN_NAMES:
        skin = load_skin(name)
        hero = skin.banner_hero or ""
        assert cli_module._STARTUP_BANNER_PLACEHOLDER_MARKER not in hero


def test_template_strips_pua_marker_from_user_hero():
    cli_module = _load_cli_module()
    cli = MagicMock()
    cli._render_startup_banner_text = MagicMock(
        return_value=Text(f"left {cli_module._STARTUP_BANNER_PLACEHOLDER_MARKER * 3} right")
    )
    cli._build_startup_banner_template = cli_module.HermesCLI._build_startup_banner_template.__get__(cli)

    template = cli._build_startup_banner_template(
        f"A{cli_module._STARTUP_BANNER_PLACEHOLDER_MARKER}B"
    )

    assert template is not None
    assert template["hero_width"] == 3
    assert cli_module._sanitize_startup_hero_text(
        f"A{cli_module._STARTUP_BANNER_PLACEHOLDER_MARKER}B"
    ) == "A?B"


def test_sanitize_startup_hero_replaces_braille_blank_with_space():
    cli_module = _load_cli_module()

    assert cli_module._sanitize_startup_hero_text("A\u2800B") == "A B"


def test_output_panel_width_event_lifecycle():
    from hermes_cli.tui.widgets import OUTPUT_PANEL_WIDTH_READY, OutputPanel

    OUTPUT_PANEL_WIDTH_READY.clear()
    panel = MagicMock(spec=OutputPanel)
    panel.size.width = 41
    panel.app = SimpleNamespace(_startup_output_panel_width=0)
    panel._live_anchor.return_value = None

    OutputPanel.on_mount(panel)
    assert OUTPUT_PANEL_WIDTH_READY.is_set() is True
    assert panel.app._startup_output_panel_width == 40

    OutputPanel.on_unmount(panel)
    assert OUTPUT_PANEL_WIDTH_READY.is_set() is False


def test_startup_banner_widget_skip_action_sets_event():
    from hermes_cli.tui.widgets import STARTUP_TTE_SKIP, StartupBannerWidget

    STARTUP_TTE_SKIP.clear()
    widget = MagicMock(spec=StartupBannerWidget)

    StartupBannerWidget.action_skip_tte(widget)

    assert STARTUP_TTE_SKIP.is_set() is True
    widget.refresh.assert_called_once()
    STARTUP_TTE_SKIP.clear()


@pytest.mark.asyncio
async def test_first_printable_key_triggers_skip():
    from textual.widgets import TextArea
    from hermes_cli.tui.input.widget import HermesInput
    from hermes_cli.tui.widgets import STARTUP_TTE_SKIP

    STARTUP_TTE_SKIP.clear()
    widget = HermesInput()
    event = SimpleNamespace(
        is_printable=True,
        key="a",
        prevent_default=lambda: None,
        stop=lambda: None,
    )

    with patch.object(TextArea, "_on_key", new=AsyncMock(return_value=None)):
        await widget._on_key(event)

    assert STARTUP_TTE_SKIP.is_set() is True
    STARTUP_TTE_SKIP.clear()


def test_play_tte_uses_splice_for_preflight_and_post_static():
    """pre-flight via call_later + anim frame + static via set_interval tick drain."""
    cli_module = _load_cli_module()
    widget = SimpleNamespace(frames=[])
    widget.set_frame = widget.frames.append
    app = MagicMock()
    app.is_running = True
    app.query_one.return_value = widget
    cli = _bind_cli(cli_module, app)
    template = {
        "lines": [_template_line("X" * 20)],
        "hero_row": 0,
        "hero_col": 5,
        "hero_width": 4,
        "hero_height": 1,
    }
    cli._build_startup_banner_template.return_value = template
    # splice calls: preflight (call_later), frame-1 (pre-render), static (end of anim_frames)
    cli._splice_startup_banner_frame.side_effect = [
        Text("preflight"),
        Text("frame-1"),
        Text("static"),
    ]
    cli._render_startup_banner_text.side_effect = AssertionError("unexpected render")

    with patch.object(cli_module, "_hermes_app", app), patch(
        "hermes_cli.tui.widgets.STARTUP_BANNER_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.widgets.OUTPUT_PANEL_WIDTH_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.widgets.STARTUP_TTE_SKIP.is_set", return_value=False
    ), patch(
        "hermes_cli.tui.tte_runner.iter_frames", return_value=iter(["frame"])
    ):
        rendered = cli._play_tte_in_output_panel(_tte_cfg(cli_module), "hero")

    assert rendered is True
    # preflight (call_later path) + frame-1 (tick 1) + static (tick 2) + stop (tick 3)
    assert [f.plain for f in widget.frames] == ["preflight", "frame-1", "static"]
    assert cli._build_startup_banner_template.call_count == 1


def test_width_timeout_logs_warning_and_uses_terminal_fallback():
    cli_module = _load_cli_module()
    widget = SimpleNamespace(frames=[])
    widget.set_frame = widget.frames.append
    app = MagicMock()
    app.is_running = True
    app.query_one.return_value = widget
    cli = _bind_cli(cli_module, app)
    cli._build_startup_banner_template.return_value = None
    cli._render_startup_banner_text.return_value = Text("static")

    with patch.object(cli_module, "_hermes_app", app), patch(
        "hermes_cli.tui.widgets.STARTUP_BANNER_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.widgets.OUTPUT_PANEL_WIDTH_READY.wait", return_value=False
    ), patch(
        "hermes_cli.tui.tte_runner.iter_frames", return_value=iter([])
    ), patch.object(cli_module.logger, "warning") as warning_mock:
        rendered = cli._play_tte_in_output_panel(_tte_cfg(cli_module), "hero")

    assert rendered is False
    warning_mock.assert_called_once()
    assert "OutputPanel width" in warning_mock.call_args.args[0]
    # pre-flight fires even when rendered=False; widget has the static frame
    assert any(f.plain == "static" for f in widget.frames)


def test_skip_queues_final_static_frame():
    """Skip during pre-render still plays collected frames + static via tick drain."""
    cli_module = _load_cli_module()
    widget = SimpleNamespace(frames=[])
    widget.set_frame = widget.frames.append
    app = MagicMock()
    app.is_running = True
    app.query_one.return_value = widget
    cli = _bind_cli(cli_module, app)
    template = {
        "lines": [_template_line("X" * 20)],
        "hero_row": 0,
        "hero_col": 5,
        "hero_width": 4,
        "hero_height": 1,
    }
    cli._build_startup_banner_template.return_value = template
    # splice calls: preflight, frame-1 (before skip), static (appended at end)
    cli._splice_startup_banner_frame.side_effect = [
        Text("preflight"),
        Text("frame-1"),
        Text("static"),
    ]

    skip_calls = [0]

    def _is_set():
        skip_calls[0] += 1
        # Return False for pre-flight + first pre-render frame; True after that
        # Call order: pre-flight's NoMatches check is n/a; pre-render loop: call 1=False, call 2=True
        return skip_calls[0] > 1

    def _frames(_name, _text, params=None):
        yield "frame-1"
        yield "frame-2"

    with patch.object(cli_module, "_hermes_app", app), patch(
        "hermes_cli.tui.widgets.STARTUP_BANNER_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.widgets.OUTPUT_PANEL_WIDTH_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.widgets.STARTUP_TTE_SKIP.is_set", side_effect=_is_set
    ), patch(
        "hermes_cli.tui.tte_runner.iter_frames", side_effect=_frames
    ):
        rendered = cli._play_tte_in_output_panel(_tte_cfg(cli_module), "hero")

    assert rendered is True
    # preflight + frame-1 + static; frame-2 skipped
    assert "preflight" in [f.plain for f in widget.frames]
    assert "static" in [f.plain for f in widget.frames]


def test_producer_breaks_when_app_not_running():
    """app.is_running=False: pre-render loop breaks immediately; preflight still fires."""
    cli_module = _load_cli_module()
    widget = SimpleNamespace(frames=[])
    widget.set_frame = widget.frames.append
    app = MagicMock()
    app.is_running = False
    app.query_one.return_value = widget
    cli = _bind_cli(cli_module, app)
    cli._build_startup_banner_template.return_value = None
    cli._render_startup_banner_text.return_value = Text("static")

    frame_counter = {"count": 0}

    def _frames(_name, _text, params=None):
        frame_counter["count"] += 1
        yield "frame-1"

    with patch.object(cli_module, "_hermes_app", app), patch(
        "hermes_cli.tui.widgets.STARTUP_BANNER_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.widgets.OUTPUT_PANEL_WIDTH_READY.wait", return_value=True
    ), patch(
        "hermes_cli.tui.tte_runner.iter_frames", side_effect=_frames
    ):
        rendered = cli._play_tte_in_output_panel(_tte_cfg(cli_module), "hero")

    assert rendered is False
    assert frame_counter["count"] == 1
    # pre-flight fires via call_later even when rendered=False
    assert any(f.plain == "static" for f in widget.frames)


def test_set_tui_startup_banner_static_renders_via_call_from_thread():
    """_set_tui_startup_banner_static always calls _render_startup_banner_text
    (not the splice path) and delivers the result via call_from_thread."""
    cli_module = _load_cli_module()
    widget = SimpleNamespace(frames=[])
    widget.set_frame = widget.frames.append
    app = MagicMock()
    app.query_one.return_value = widget
    cli = _bind_cli(cli_module, app)
    static_text = Text("static-banner")
    cli._render_startup_banner_text.return_value = static_text

    with patch.object(cli_module, "_hermes_app", app):
        cli._set_tui_startup_banner_static()

    assert widget.frames[-1] is static_text
    cli._render_startup_banner_text.assert_called_once_with(print_hero=True)
    cli._splice_startup_banner_frame.assert_not_called()


def test_show_banner_with_startup_effect_clears_banner_cache_before_play():
    cli_module = _load_cli_module()
    cli = MagicMock()
    cli.show_banner_with_startup_effect = cli_module.HermesCLI.show_banner_with_startup_effect.__get__(cli)
    cli._startup_banner_template = {"cached": True}
    cli._startup_banner_static = Text("cached")
    cli._ensure_tui_startup_message = MagicMock()
    cli._set_tui_startup_banner_static = MagicMock()

    def _play(*, tui):
        assert cli._startup_banner_template is None
        assert cli._startup_banner_static is None
        return True

    cli._play_startup_text_effect = MagicMock(side_effect=_play)

    cli.show_banner_with_startup_effect(tui=True)

    cli._set_tui_startup_banner_static.assert_not_called()


@pytest.fixture
def _sbc_ready(monkeypatch):
    """Keep deterministic playback independent of other startup tests' events."""
    import cli as module
    from hermes_cli.tui.widgets import OUTPUT_PANEL_WIDTH_READY, STARTUP_BANNER_READY
    monkeypatch.delenv("HERMES_REDUCED_MOTION", raising=False)
    module._reset_for_tests()
    STARTUP_BANNER_READY.set()
    OUTPUT_PANEL_WIDTH_READY.set()
    yield
    STARTUP_BANNER_READY.clear()
    OUTPUT_PANEL_WIDTH_READY.clear()


def _sbc_template():
    return {"lines": [Text("....YYYY........", style="bold #abcdef"),
                      Text("..XXXX..........", style="on #123456"),
                      Text("..XXXX.........."), Text("tail  "), Text("")],
            "hero_row": 1, "hero_col": 2, "hero_width": 4, "hero_height": 2,
            "logo_row": 0, "logo_col": 4, "logo_width": 4, "logo_height": 1}


def _sbc_reference(template, hero, logo, width):
    from textual.content import Content
    from textual.strip import Strip
    from textual.style import Style
    import cli as module
    text = module.HermesCLI._splice_startup_banner_frame(None, template, hero, logo)
    content = Content.from_rich_text(text)
    return content.plain, [Strip(*line.to_strip(Style())) for line in content._wrap_and_format(
        width, no_wrap=True, overflow="fold")]


def _sbc_cells(strips):
    return [[(ch, str(segment.style or "")) for segment in strip for ch in segment.text]
            for strip in strips]


def _sbc_assert(frame, template, hero, logo, width=20):
    plain, strips = _sbc_reference(template, hero, logo, width)
    assert frame.plain == plain
    assert _sbc_cells(frame.strips) == _sbc_cells(strips)
    assert [s.cell_length for s in frame.strips] == [s.cell_length for s in strips]
    assert frame.get_height(None, width) == len(strips)


@contextmanager
def _sbc_play(raw=("a", "b"), cached=None, configure=None):
    import cli as module
    from tests.tui.test_startup_tte_timing import _instance, _playback
    obj, app = _instance()
    template = _sbc_template()
    obj._ensure_startup_banner_artefacts = lambda _: setattr(obj, "_startup_banner_template", template)
    obj._prelaunch_artefacts_pending = False
    obj._build_startup_banner_template.return_value = template
    obj._splice_startup_banner_frame = module.HermesCLI._splice_startup_banner_frame.__get__(obj)
    obj.show_banner_with_startup_effect = module.HermesCLI.show_banner_with_startup_effect.__get__(obj)
    obj._hero_ansi_with_stops_at.side_effect = lambda *a: "settle"
    app._startup_output_panel_width = 20
    seen = []
    app.query_one.return_value.set_frame.side_effect = seen.append
    with _playback(obj, app, lambda *a, **kw: iter(raw), cached=cached) as (save, iterator):
        if configure:
            configure(obj)
        obj.show_banner_with_startup_effect(tui=True)
        yield obj, app, seen, save, iterator


@pytest.mark.parametrize("width", [8, 20, 40])
def test_prepared_static_rows_match_reference_to_preserve_banner(width):
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    template = _sbc_template()
    template["lines"].append(Text("\tblank  "))
    frame = PreparedStartupBanner(template, width, Style()).compose("ab", None)
    _sbc_assert(frame, template, "ab", None, width)


def test_prepared_dynamic_rows_match_reference_to_preserve_tte():
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    template = _sbc_template()
    prepared = PreparedStartupBanner(template, 20, Style())
    for hero, logo in [("", None), ("界X\ne\u0301", "L"),
                       ("\x1b[1;38;2;10;20;30mA  \x1b[0m", "\x1b[4mL\x1b[0m"),
                       ("\x1b]8;;https://example.invalid/\x1b\\X\x1b]8;;\x1b\\", "L")]:
        _sbc_assert(prepared.compose(hero, logo), template, hero, logo)


def test_static_rows_convert_once_to_bound_startup_work():
    from textual.content import Content
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    with patch.object(Content, "from_rich_text", wraps=Content.from_rich_text) as convert:
        prepared = PreparedStartupBanner(_sbc_template(), 20, Style())
        initial = convert.call_count
        first = prepared.compose("a", "logo")
        second = prepared.compose("b", "logo")
    assert initial == len(prepared.rows)
    assert convert.call_count == initial + 5  # Two hero rows each, one logo conversion.
    assert first.strips[3] is second.strips[3]


def test_settled_logo_reuses_strips_to_avoid_repeated_conversion():
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    prepared = PreparedStartupBanner(_sbc_template(), 20, Style())
    first = prepared.compose("a", "logo")
    with patch.object(prepared, "_dynamic", wraps=prepared._dynamic) as dynamic:
        second = prepared.compose("b", "logo")
    assert dynamic.call_count == 2
    assert _sbc_cells([first.strips[0]]) == _sbc_cells([second.strips[0]])


@pytest.mark.parametrize("prefix", ["中..", "e\u0301..", "e\u0301"])
def test_cell_crops_preserve_wide_and_combining_text(prefix):
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    template = _sbc_template()
    template["hero_col"] = len(prefix) if prefix != "e\u0301" else 1
    template["lines"][1] = template["lines"][2] = Text(prefix + "XXXX....")
    _sbc_assert(PreparedStartupBanner(template, 20, Style()).compose("界X", "L"), template, "界X", "L")


def test_disabled_logo_preserves_static_wordmark():
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    template = _sbc_template()
    template["logo_row"] = None
    frame = PreparedStartupBanner(template, 20, Style()).compose("a", "ignored")
    _sbc_assert(frame, template, "a", "ignored")
    assert "YYYY" in frame.plain


def test_adopted_prelaunch_frames_keep_order_with_prepared_composition(_sbc_ready):
    def configure(obj):
        cfg = obj._get_startup_text_effect_config()
        obj._prelaunch_tte_state = (cfg.effect_name, "hero text", cfg.params,
                                   ["one", "two"], iter(["last"]))
    with _sbc_play(configure=configure) as (_, _, seen, _, _):
        assert [frame.plain.splitlines()[1][2:6] for frame in seen[:3]] == ["one ", "two ", "last"]


def test_cached_raw_frames_use_prepared_composition_without_generation(_sbc_ready):
    with _sbc_play(cached=["one", "two"]) as (_, _, seen, _, iterator):
        iterator.assert_not_called()
        assert [frame.plain.splitlines()[1][2:6] for frame in seen[:2]] == ["one ", "two "]


def test_post_fade_keeps_colors_and_final_height(_sbc_ready):
    with _sbc_play() as (obj, _, seen, _, _):
        assert obj._hero_ansi_with_stops_at.call_count > 0
        assert all(frame.get_height(None, 20) == len(_sbc_template()["lines"]) for frame in seen)
        assert seen[-1].plain.splitlines()[1][2:6] == "sett"


def test_unsupported_geometry_uses_reference_without_visible_corruption():
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    template = _sbc_template()
    template["logo_row"] = 1
    prepared = PreparedStartupBanner(template, 20, Style())
    assert prepared.fallback
    _sbc_assert(prepared.compose("hero", "logo"), template, "hero", "logo")


def test_compositor_failure_logs_traceback_and_preserves_error_recovery(caplog, monkeypatch):
    from textual.style import Style
    import hermes_cli.tui.startup_compositor as module
    template = _sbc_template()
    prepared = module.PreparedStartupBanner(template, 20, Style())
    with patch.object(prepared, "_dynamic", side_effect=RuntimeError("synthetic failure")):
        _sbc_assert(prepared.compose("hero", "logo"), template, "hero", "logo")
        assert any(record.exc_info for record in caplog.records)
        monkeypatch.setattr(module, "_reference_splice", MagicMock(side_effect=ValueError("reference failure")))
        with pytest.raises(ValueError, match="reference failure"):
            prepared.compose("hero", "logo")


def test_playback_submits_prepared_frames_without_conversion(_sbc_ready):
    from textual.content import Content
    from rich.text import Text as RichText
    from hermes_cli.tui.startup_compositor import _PreparedStartupFrame
    original = _PreparedStartupFrame.render_strips
    def render(self, *args):
        with (patch.object(Content, "from_rich_text", side_effect=AssertionError("paint conversion")),
              patch.object(RichText, "from_ansi", side_effect=AssertionError("paint parsing"))):
            return original(self, *args)
    with patch.object(_PreparedStartupFrame, "render_strips", render), _sbc_play() as (_, _, seen, _, _):
        assert seen
        for frame in seen:
            assert frame.render_strips(20, None, None, None) is frame.strips


def test_production_matches_frozen_candidate_to_preserve_selected_output():
    """Keep the measured prototype as evidence and check its production copy."""
    import importlib.util
    from pathlib import Path
    from textual.style import Style
    from hermes_cli.tui.startup_compositor import PreparedStartupBanner
    path = Path(__file__).resolve().parents[2] / "specs/startup-composition-verification/candidate.py"
    spec = importlib.util.spec_from_file_location("startup_measured_candidate", path)
    snapshot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(snapshot)
    template = _sbc_template()
    expected = snapshot.PreparedStartupBanner(template, 20, Style())
    actual = PreparedStartupBanner(template, 20, Style())
    for hero, logo in [("a", "b"), ("界X\ne\u0301", "logo"), ("", None)]:
        selected = expected.compose(hero, logo)
        production = actual.compose(hero, logo)
        assert production.plain == selected.plain
        assert _sbc_cells(production.strips) == _sbc_cells(selected.strips)
