"""SEA: archive presentation paces and styles assistant text without delaying capture.

Durable capture, parser revisions, and copy text must stay exact while the
window controller reveals text. A revision must not mount before reveal
covers its source, and a promotion must show plain text at once.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock, patch

import pytest
import pytest_asyncio

from hermes_cli.tui.services.motion import Channel
from hermes_cli.tui.transcript.presentation import view_ranges
from hermes_cli.tui.transcript.resources import CapacityError
from tests.tui.test_transcript_panel_integration import assert_order, produce, settle, tail_text, texts
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store

SPEED_PATCH = "hermes_cli.tui.widgets.utils._typewriter_delay_s"
EFFECT_PATCH = "hermes_cli.tui.widgets._stream_effect._stream_effect_cfg"


@pytest_asyncio.fixture
async def archive(tmp_path, monkeypatch, request):
    """Mount a real archive app after a user turn; pacing is slow so tests reveal by hand."""
    typewriter, effect = getattr(request, "param", (True, {"stream_effect": "flash"}))
    monkeypatch.setenv("HERMES_TYPEWRITER", "1" if typewriter else "0")
    monkeypatch.delenv("HERMES_REDUCED_MOTION", raising=False)
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    with patch(SPEED_PATCH, return_value=1.0), patch(EFFECT_PATCH, return_value=dict(effect)):
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            ctx = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                                  window=app._output_panel.history_window, db=db)
            await produce(ctx, app.echo_user_message, "Synthetic question")
            app.agent_running = True
            await settle(ctx)
            ctx.shell = app._output_panel.current_message
            ctx.turn = ctx.service.turn_id
            yield ctx
    db.close()


def presentation(ctx):
    return ctx.window.presentation


def source(ctx):
    return next(iter(presentation(ctx).sources.values()))


def durable(ctx, source_id):
    page = ctx.service.store.read_source(source_id, 0, 1 << 20)
    return "".join(record["text"] for record in page.records)


async def write(ctx, *parts):
    for part in parts:
        await produce(ctx, ctx.app.write_output, part)
    await settle(ctx)


async def reveal(ctx, count=None):
    """Release *count* paced tokens (all when None) through the pacer's own reveal callback."""
    pacer = source(ctx).pacer
    tokens = [pacer._buf.popleft() for _ in range(len(pacer._buf) if count is None else min(count, len(pacer._buf)))]
    if tokens:
        pacer._on_reveal("".join(tokens))
    await settle(ctx)


def assert_no_unrevealed_view(ctx):
    """Every mounted revision of the live capture exposes only revealed source bytes."""
    sources = presentation(ctx).sources
    for view in ctx.window.views.values():
        if view.descriptor.get("capture_id") != ctx.service.capture_id:
            continue
        for value in view_ranges(view.segments):
            current = sources.get(value["source_id"])
            if current is not None and not current.promoted:
                assert value["end_byte"] <= current.revealed, (view.descriptor["kind"], value, current.revealed)


def shown_lines(ctx):
    return [line for text in texts(ctx) for line in text.splitlines() if line.strip()]


def preview_lines(ctx):
    return [line.rstrip("▌") for line in tail_text(ctx).splitlines() if line.rstrip("▌").strip()]


@pytest.mark.asyncio
@pytest.mark.parametrize("archive", [
    (False, {"stream_effect": "none"}),
    (True, {"stream_effect": "none"}),
    (True, {"stream_effect": "flash"}),
    (False, {"stream_effect": "gradient_tail", "stream_effect_length": 7}),
], indirect=True, ids=["off-none", "paced-none", "paced-flash", "immediate-gradient"])
async def test_sea_archive_settings_style_and_pace_before_handoff(archive):
    """The configured typewriter and effect must reach the archive path, the supported output path.

    Capture stays immediate: the durable source holds every accepted byte
    before reveal, and no entry shows text the reader has not seen yet.
    """
    ctx = archive
    await write(ctx, "fir", "st\n\nsec", "ond")
    source_id = ctx.service._display_sources[0]
    assert durable(ctx, source_id) == "first\n\nsecond"
    current = presentation(ctx)
    if current is None or not current.enabled:
        # Typewriter off and effect none keep the current immediate rendering.
        assert shown_lines(ctx) == ["first"] and preview_lines(ctx) == ["second"]
        return
    state = source(ctx)
    if current.paced:
        assert shown_lines(ctx) == [] and preview_lines(ctx) == ["f"]
        assert ctx.window.tail.content.plain.endswith("▌")
        assert_no_unrevealed_view(ctx)
        await reveal(ctx)
    assert shown_lines(ctx) == ["first"] and preview_lines(ctx) == ["secon"]
    assert_no_unrevealed_view(ctx)
    content = ctx.window.tail.content
    kind = current.config["stream_effect"]
    if kind == "flash":
        assert any("bold" in str(span.style) for span in content.spans)
    if kind == "gradient_tail":
        # SEC scope: the archive controller builds its effect from its own config read.
        assert state.effect._length == 7
        assert len({str(span.style) for span in content.spans}) > 1
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    assert shown_lines(ctx) == ["first", "second"] and tail_text(ctx) == ""
    assert durable(ctx, source_id) == "first\n\nsecond"


@pytest.mark.asyncio
async def test_sea_newline_entries_wait_for_reveal_without_delaying_capture(archive):
    """Complete lines, closed sources, delayed receipts, and growing code/table revisions wait for reveal.

    The parser commits before presentation. A mounted code or table revision
    must keep its last revealed form while a newer revision waits.
    """
    ctx = archive
    window = ctx.window
    # Lines parsed before the first controller delivery wait, then reach reveal through a store read.
    with patch.object(type(ctx.service), "_apply_tail", lambda self: None):
        await write(ctx, "Intro line\n\nSecond line\n\n")
        assert shown_lines(ctx) == []
    ctx.service._apply_tail()
    await settle(ctx)
    assert source(ctx).loaded == len("Intro line\n\nSecond line\n\n")
    state = source(ctx)
    # Every accepted byte is loaded once; reveal trails it.
    assert state.loaded == len("Intro line\n\nSecond line\n\n") and state.revealed < state.loaded
    await reveal(ctx)
    assert shown_lines(ctx) == ["Intro line", "Second line"]

    def kind_lines(kind):
        return [line for view in window.views.values() if view.descriptor["kind"] == kind
                for segment in view.segments for line in segment["text"].splitlines() if line.strip()]

    body = (("```python\nalpha = 1\n", "code", ["alpha = 1"]),
            ("beta = 2\n", "code", ["alpha = 1", "beta = 2"]),
            ("gamma = 3\n```\n\n", "code", ["alpha = 1", "beta = 2", "gamma = 3"]),
            ("| h |\n|---|\n| 1 |\n| 2 |\n", None, None),
            ("| 3 |\n\nEnd", None, None))
    for part, kind, expected in body:
        before = kind_lines(kind) if kind else None
        await write(ctx, part)
        # Capture is immediate; the mounted revision keeps its older revealed form.
        assert_no_unrevealed_view(ctx)
        if kind and before:
            assert kind_lines(kind) == before
        while state.pacer._buf:
            await reveal(ctx, 3)
            assert_no_unrevealed_view(ctx)
            # A revealed range shows either in an entry or in the preview, never both.
            assert not set(shown_lines(ctx)) & set(preview_lines(ctx)), (shown_lines(ctx), preview_lines(ctx))
        if kind:
            assert kind_lines(kind) == expected
    # The archive grammar commits a table once, as one prose revision, at the table end.
    tables = [view for view in window.views.values()
              if any("│ 3 │" in segment["text"] for segment in view.segments)]
    assert len(tables) == 1
    source_id = ctx.service._display_sources[0]
    full = "Intro line\n\nSecond line\n\n" + "".join(part for part, _kind, _expected in body)
    assert durable(ctx, source_id) == full
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    assert durable(ctx, source_id) == full
    joined = "\n".join(texts(ctx))
    for line in ("Intro line", "Second line", "alpha = 1", "beta = 2", "gamma = 3", "End"):
        assert joined.count(line) == 1, line
    assert tail_text(ctx) == ""


@pytest.mark.asyncio
async def test_sea_handoff_preserves_source_ranges_and_tool_order(archive):
    """Handoff must not replay, duplicate, or reorder text around a tool block."""
    ctx = archive
    app = ctx.app
    await write(ctx, "Before tool one\n\nBefore tool two\n\n")
    await reveal(ctx, 4)
    assert not set(shown_lines(ctx)) & set(preview_lines(ctx))
    effect = source(ctx).effect
    replayed = []
    original = effect.register_token_tui
    effect.register_token_tui = lambda token: (replayed.append(token.plain), original(token))[1]
    await reveal(ctx)
    assert "".join(replayed).count("Before tool one") == 0 and "".join(replayed).count("two") == 1
    await produce(ctx, app.flush_output)
    await produce(ctx, app.start_tool_call, "synthetic-call", "terminal",
                  {"command": "printf synthetic"}, attempt="synthetic-attempt")
    await settle(ctx)
    view = app._svc_tools._tool_views_by_id["synthetic-call"]
    await produce(ctx, app.complete_tool_call, "synthetic-call", "terminal", {},
                  "Synthetic tool output", is_error=False, summary=None, attempt=view.attempt)
    await write(ctx, "After tool\n\n")
    await reveal(ctx)
    await produce(ctx, app.flush_output)
    await settle(ctx)
    assert shown_lines(ctx) == ["Before tool one", "Before tool two", "Synthetic tool output", "After tool"]
    assert tail_text(ctx) == ""
    assert_order(ctx, ctx.shell)


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["flush", "abort", "reduced-motion", "budget-denial"])
async def test_sea_flush_abort_and_motion_policy_preserve_accepted_source(archive, trigger):
    """Completion and policy changes show accepted text at once and release motion work."""
    ctx = archive
    app = ctx.app
    focused = app.focused
    await write(ctx, "Kept paragraph\n\nPartial answer")
    state = source(ctx)
    await reveal(ctx, 2)
    assert Channel.CURSOR in app.motion._active
    if trigger == "flush":
        await produce(ctx, app.flush_output)
    elif trigger == "abort":
        ctx.service.defer(ctx.service.close_turn)
    elif trigger == "reduced-motion":
        app._svc_motion.set_reduced_motion(True)
        app._reduced_motion = True
        presentation(ctx).tick()
    else:
        presentation(ctx)._release_group()
        app.motion.set_budget(1)
        app.motion.register(Channel.PULSE)
        presentation(ctx).tick()
    await settle(ctx)
    assert state.promoted and state.charge.released and state.input._reservation.released
    assert Channel.CURSOR not in app.motion._active
    assert presentation(ctx) is None or presentation(ctx).subscription is None
    visible = shown_lines(ctx) + preview_lines(ctx)
    assert visible == ["Kept paragraph", "Partial answer"], visible
    assert "▌" not in tail_text(ctx)
    assert app.focused is focused


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["scroll", "replacement", "unmount"])
async def test_sea_replacement_scroll_and_unmount_retire_presentation(archive, trigger):
    """Scroll-away, a new identity, or removal retires paced work; old text never paints later."""
    ctx = archive
    app = ctx.app
    window = ctx.window
    await write(ctx, "Old turn words")
    old = presentation(ctx)
    state = source(ctx)
    await reveal(ctx, 1)
    if trigger == "scroll":
        with patch.object(type(app._output_panel), "_user_scrolled_up", new_callable=PropertyMock, return_value=True):
            old.tick()
        assert state.promoted and preview_lines(ctx) == ["Old turn words"]
    elif trigger == "replacement":
        ctx.service.generation += 1
        old.tick()
        assert old.closed and not old.sources
        # A stale pacer callback must not paint after replacement.
        before = tail_text(ctx)
        state.pacer._on_reveal("Old")
        assert tail_text(ctx) == before
        ctx.service.generation -= 1
    else:
        window.close()
        assert old.closed and window.presentation is None
    assert state.charge.released and state.input._reservation.released
    assert Channel.CURSOR not in app.motion._active and old.subscription is None


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["burst", "ledger"])
async def test_sea_capacity_and_burst_fallback_preserve_output(archive, trigger):
    """Backlog past the burst threshold or a ledger refusal promotes plain text without loss."""
    ctx = archive
    text = "Burst paragraph one\n\nBurst paragraph two\n\nBurst tail"
    if trigger == "burst":
        with patch("hermes_cli.tui.widgets.utils._typewriter_burst_threshold", return_value=4):
            await write(ctx, text)
    else:
        await write(ctx, "Burst ")
        state = source(ctx)
        # Refuse only the optional presentation charge; required capture keeps its capacity.
        state.charge.resize = MagicMock(side_effect=CapacityError("synthetic"))
        await write(ctx, text[len("Burst "):])
    state = source(ctx)
    assert state.promoted and state.charge.released
    assert shown_lines(ctx) + preview_lines(ctx) == ["Burst paragraph one", "Burst paragraph two", "Burst tail"]
    assert durable(ctx, ctx.service._display_sources[0]) == text
    assert Channel.CURSOR not in ctx.app.motion._active
    assert len([tail for tail in ctx.shell.query("LiveTail")]) <= 1


# ---------------------------------------------------------------------------
# SEA-2: legacy LiveLine effect state follows the remaining live suffix
# ---------------------------------------------------------------------------

def _live_line(effect):
    """Return a detached LiveLine with a real effect and a recording engine."""
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    widget = object.__new__(LiveLineWidget)
    object.__setattr__(widget, "_id", None)
    object.__setattr__(widget, "_is_mounted", False)
    widget.refresh = MagicMock()
    object.__setattr__(widget, "_buf", "")
    object.__setattr__(widget, "_animating", False)
    widget._last_committed_blank = False
    widget._pre_engine_lines = []
    widget._pre_engine_warned = widget._pre_engine_cap_warned = False
    widget._tw_enabled = False
    widget._tw_pacer = None
    widget._blink_timer = None
    widget._blink_enabled = False
    widget._se_lock = threading.Lock()
    widget._se_effect = effect
    widget._managed_timers, widget._managed_pacers = [], []
    engine = MagicMock()
    message = MagicMock(_response_engine=engine)
    message.current_prose_log.return_value = MagicMock(_deferred_renders=False)
    app = MagicMock(_reduced_motion=False)
    app.query_one.return_value = MagicMock(current_message=message)
    return widget, engine, app


def _committed(engine):
    return [call.args[0] for call in engine.process_line.call_args_list]


def _effects():
    from hermes_cli.stream_effects import make_stream_effect
    return [make_stream_effect({"stream_effect": "glitch_morph"}), make_stream_effect({"stream_effect": "none"})]


@pytest.mark.parametrize("effect", _effects(), ids=["glitch_morph", "none"])
def test_sea_legacy_multiline_append_keeps_effect_on_suffix(effect):
    """A multiline chunk must not leave committed lines in the settled effect text."""
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    widget, engine, app = _live_line(effect)
    with patch.object(LiveLineWidget, "app", new_callable=PropertyMock, return_value=app):
        widget.append("par")
        widget.append("tial first\nsecond\nthird")
        effect.settle_tui()
    assert _committed(engine) == ["partial first", "second"]
    # The provisional grapheme waits in the assembler, outside the buffer and effect.
    assert widget._buf == "thir" and effect._source.plain == "thir"
    assert effect.render_tui(effect._source.plain, "#00d7ff", "#ffffff").plain == "thir"


@pytest.mark.parametrize("effect", _effects(), ids=["glitch_morph", "none"])
def test_sea_legacy_paced_flush_commits_each_line_once(effect):
    """Paced reveal and flush must deliver each completed line to the engine exactly once."""
    from hermes_cli.tui.character_pacer import CharacterPacer
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    widget, engine, app = _live_line(effect)
    widget._tw_enabled = True
    widget._tw_pacer = CharacterPacer(1, widget._reveal_chars, app=None)
    with patch.object(LiveLineWidget, "app", new_callable=PropertyMock, return_value=app):
        widget.feed("one\ntwo\nthr")
        widget.feed("ee\n")
        widget.flush()
    assert _committed(engine) == ["one", "two", "three"]
    assert widget._buf == "" and effect._source.plain == ""


@pytest.mark.parametrize("effect", _effects(), ids=["glitch_morph", "none"])
def test_sea_legacy_partial_and_ansi_boundaries_keep_effect_offsets(effect):
    """A split ANSI sequence must stay intact in the engine line and absent from effect text."""
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    widget, engine, app = _live_line(effect)
    with patch.object(LiveLineWidget, "app", new_callable=PropertyMock, return_value=app):
        widget.append("red \x1b[3")
        widget.append("1mword\x1b[0m\nnext ")
        widget.append("li")
        effect.settle_tui()
    assert _committed(engine) == ["red \x1b[31mword\x1b[0m"]
    assert widget._buf.startswith("next ") and effect._source.plain == widget._buf[:len(effect._source.plain)]
    assert effect._source.plain in ("next l", "next ")
