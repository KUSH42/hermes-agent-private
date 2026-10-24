"""Shared presentation must preserve atomic source units and host ownership."""
import math
from unittest.mock import patch
import weakref

import pytest
from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import Static

from hermes_cli.tui.animation import AnimationClock
from hermes_cli.tui.ansi import StreamPresentationInput
from hermes_cli.tui.stream_presentation import StreamPresentation


def units_for(*pieces):
    assembler = StreamPresentationInput()
    try:
        units = []
        for piece in pieces:
            units.extend(assembler.feed(piece))
        units.extend(assembler.finish())
        # Exercise a control-only range after the decoded suffix is finalized.
        units.extend(assembler.feed("\x1b[0m"))
        units.extend(assembler.finish())
        return units
    finally:
        assembler.close()


class Host:
    def __init__(self, *, cps=60, paced=True, cursor=False, kind="none", **callbacks):
        self.now = 0.0
        self._anim_clock = AnimationClock(clock=lambda: self.now)
        self.released = []
        self.batches = []
        self.allowed = True
        self.failures = []
        self.promoted = False
        self.presentation = StreamPresentation(
            {"enabled": kind}, paced=paced, cps=cps, cursor=cursor,
            app=self, owner=None, clock=lambda: self.now,
            before_reveal=callbacks.get("before_reveal", self.before),
            on_reveal=callbacks.get("on_reveal", self.reveal),
            on_failure=callbacks.get("on_failure", self.fail))

    def reveal(self, units):
        self.released.extend(units)
        self.batches.append(units)

    def before(self):
        if not self.allowed:
            self.promoted = True
        return self.allowed

    def fail(self, error):
        self.failures.append(error)
        self.promoted = True

    def frame(self, instant):
        self.now = instant
        self._anim_clock.frame()


@pytest.mark.parametrize("cps", [30, 60, 120])
@pytest.mark.parametrize("schedule", [(1 / 30,), (.02, .04, .04), (1 / 30, 1.0, 1 / 30)])
def test_spl_pacing_preserves_atomic_units_under_jitter(cps, schedule):
    """Pacing must follow SEP-1 deadlines without splitting graphemes or controls."""
    host = Host(cps=cps)
    units = units_for("plain " * 30, "e", "\u0301", "👩", "\u200d", "💻", "\x1b[3", "1mR",
                      "\x1b]8;;https://example.invalid\x1b\\link\x1b]8;;\x1b\\")
    host.presentation.feed(units)
    deadline = 0.0
    expected = 0
    total = sum(bool(unit.text.plain) for unit in units)
    horizon = max(2 / host._anim_clock.policy.hz, 2 / cps)
    for index in range(2000):
        instant = host.now + schedule[index % len(schedule)]
        if instant >= deadline and expected < total:
            deadline = max(deadline, instant - horizon)
            due = min(total - expected, 1 + math.floor((instant - deadline) * cps + 1e-9))
            expected += due
            deadline += due / cps
        host.frame(instant)
        assert sum(bool(unit.text.plain) for unit in host.released) == expected
        if expected == total:
            break
    assert len(host.released) == len(units)
    assert all(actual is original for actual, original in zip(host.released, units))
    assert any(unit.text.plain == "e\u0301" for unit in units)
    assert any(unit.text.plain == "👩\u200d💻" for unit in units)
    assert any(span.style.link for unit in units for span in unit.text.spans)
    assert all(sum(bool(unit.text.plain) for unit in batch) <= 1 + math.floor(cps * horizon + 1e-9)
               for batch in host.batches)
    assert host.presentation.pending_count == 0
    assert not host._anim_clock._subscribers
    host.presentation.close()


def test_spl_pacing_off_reveals_units_without_delay():
    """Immediate mode must add neither a cursor nor an idle subscription."""
    host = Host(paced=False, cursor=True)
    units = units_for("\x1b[31mraw ", "e", "\u0301")
    host.presentation.feed(units)
    assert host.released == units and len(host.batches) == 1
    assert not host.presentation.needs_frame
    assert not host._anim_clock._subscribers
    content = host.presentation.render("".join(unit.text.plain for unit in units), "#abcdef", "#123456")
    assert host.presentation.append_cursor(content).plain == content.plain
    host.presentation.close()


@pytest.mark.parametrize("kind", ["none", "flash", "gradient_tail", "generator", "shimmer", "breathe"])
def test_spl_paint_observes_registered_effect_state(kind, monkeypatch):
    """Synchronous host paint must see the newly registered source and future work."""
    import hermes_cli.tui.stream_presentation as module

    painted = []
    registered = []
    factory = module.make_stream_effect

    def make_effect(*args, **kwargs):
        effect = factory(*args, **kwargs)
        register = effect.register_token_tui

        def register_source(text):
            registered.append(text.plain)
            register(text)

        effect.register_token_tui = register_source
        return effect

    monkeypatch.setattr(module, "make_stream_effect", make_effect)

    def paint(units):
        host.reveal(units)
        plain = "".join(unit.text.plain for unit in host.released)
        assert "".join(registered) == plain
        content = host.presentation.render(plain, "#abcdef", "#123456")
        painted.append(content)
        assert len(content) == len(plain)
        if kind == "shimmer":
            # The approved sweep starts outside the text at its left margin.
            assert not content.spans
        elif kind != "none":
            assert content.spans

    host = Host(paced=False, kind=kind, on_reveal=paint)
    host.presentation.feed(units_for("hello world"))
    assert painted
    before = host.presentation.render(painted[-1].plain, "#abcdef", "#123456")
    after = host.presentation.render(painted[-1].plain, "#abcdef", "#123456")
    assert (before.plain, before.spans) == (after.plain, after.spans)
    assert host.presentation.continuous == (kind in {"shimmer", "breathe"})
    if kind in {"generator", "shimmer", "breathe"}:
        host.presentation.advance(0)
        assert not host.presentation.advance(0)
        assert host.presentation.needs_frame
    if kind == "shimmer":
        host.now = 1.0
        assert host.presentation.advance(host.now)
        assert host.presentation.render(painted[-1].plain, "#abcdef", "#123456").spans
    if kind == "gradient_tail":
        host.presentation.begin_finish(0)
        assert host.presentation.needs_frame
        host.presentation.advance(.5)
        assert host.presentation.needs_frame
        host.presentation.advance(2)
        assert not host.presentation.needs_frame
    host.presentation.close()


@pytest.mark.parametrize("cursor", [False, True])
def test_spl_cursor_never_changes_source_offsets(cursor):
    """The cursor must remain a presentation suffix outside canonical source ranges."""
    host = Host(cursor=cursor)
    units = units_for("e\u0301")
    offsets = [(unit.start_byte, unit.end_byte) for unit in units]
    host.presentation.feed(units)
    host.frame(1)
    plain = "".join(unit.text.plain for unit in host.released)
    content = host.presentation.render(plain, "#abcdef", "#123456")
    assert host.presentation.append_cursor(content).plain == plain + ("▌" if cursor else "")
    assert content.plain == plain
    host.presentation.set_open(False)
    assert host.presentation.append_cursor(content).plain == plain
    host.presentation.set_open(True)
    assert host.presentation.append_cursor(content).plain == plain + ("▌" if cursor else "")
    assert [(unit.start_byte, unit.end_byte) for unit in units] == offsets
    host.presentation.close()
    assert host.presentation.append_cursor(content).plain == plain


@pytest.mark.asyncio
@pytest.mark.parametrize("retirement", ["close", "replace", "unmount"])
async def test_spl_retirement_rejects_stale_delivery(retirement):
    """Retirement must release units and reject callbacks already queued by the shared clock."""
    class Owner(Static):
        def on_unmount(self):
            self.presentation.close()

    class Mounted(App):
        def compose(self) -> ComposeResult:
            yield Owner()

    app = Mounted()
    app._anim_clock = AnimationClock(clock=lambda: 0)
    async with app.run_test() as pilot:
        owner = app.query_one(Owner)
        released = []
        coordinator = StreamPresentation({"enabled": "flash"}, paced=True, cps=30,
            cursor=True, app=app, owner=owner, clock=lambda: 0,
            before_reveal=lambda: True, on_reveal=released.extend, on_failure=lambda error: None)
        owner.presentation = coordinator
        units = units_for("queued text")
        references = [weakref.ref(unit) for unit in units]
        with patch.object(app, "set_interval", side_effect=AssertionError("fallback timer")):
            coordinator.feed(units)
        del units
        queued = next(iter(app._anim_clock._subscribers.values()))[1]
        if retirement == "unmount":
            await owner.remove()
            await pilot.pause()
        else:
            coordinator.close()
            if retirement == "replace":
                owner.presentation = StreamPresentation({"enabled": "none"}, paced=False,
                    cps=0, cursor=False, app=app, owner=owner, clock=lambda: 0,
                    before_reveal=lambda: True, on_reveal=released.extend, on_failure=lambda error: None)
        queued()
        coordinator.close()
        assert released == [] and coordinator.pending_count == 0
        assert not coordinator.needs_frame and not app._anim_clock._subscribers
        assert all(reference() is None for reference in references)
        owner.presentation.close()
    host = Host(paced=False, on_reveal=lambda units: host.presentation.close())
    host.presentation.feed(units_for("close in reveal"))
    assert not host.presentation.needs_frame and host.presentation.pending_count == 0


def test_spl_policy_denial_precedes_paced_release():
    """Policy changes between admission and a paced callback must promote before paint."""
    host = Host(kind="flash")
    host.presentation.feed(units_for("accepted source"))
    host.allowed = False
    host.frame(.1)
    assert host.promoted and host.released == []
    assert host.presentation.pending_count == 0 and not host.presentation.needs_frame
    assert not host._anim_clock._subscribers


@pytest.mark.parametrize("failure", ["before", "reveal", "failure_callback"])
def test_spl_first_callback_failure_promotes_canonical_text(failure, caplog):
    """The first host failure must retain accepted content and release optional work."""
    canonical = "accepted text"

    def fail(*args):
        raise RuntimeError("synthetic callback failure")

    callbacks = {"before_reveal" if failure == "before" else "on_reveal": fail}
    if failure == "failure_callback":
        callbacks["on_failure"] = fail
    host = Host(paced=False, kind="flash", **callbacks)
    if failure == "failure_callback":
        with pytest.raises(RuntimeError, match="synthetic callback failure"):
            host.presentation.feed(units_for(canonical))
    else:
        host.presentation.feed(units_for(canonical))
        assert len(host.failures) == 1 and host.promoted
    assert caplog.records and all(record.exc_info for record in caplog.records)
    assert host.presentation.pending_count == 0 and not host.presentation.needs_frame
    assert not host._anim_clock._subscribers
    host.presentation.feed(units_for("late"))
    assert host.released == []
