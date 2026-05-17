"""TDB-E + TDB-I: lifecycle & resource-leak fixes.

Covers:
- E-1 TTEWidget.on_unmount calls stop()
- E-2 AnimationClock.subscribe on_evict kwarg + status_bar handler
- E-3 SDFBaker.bake severity = exception
- E-4 REMOVED state skips settled timer; _arm/_on guarded by is_mounted
- E-5 _remove_adopted_timer nulled after stop in on_unmount
- E-6 inline_prose._drop_entry uses sys.__stdout__ fallback
- E-7 ResponseFlowEngine.teardown + evict_old_turns + MessagePanel.on_unmount
- I-1 _schedule_awaitable logs RuntimeError and exception
- I-3 AttachmentBar hasattr guards
- I-4 prose._prerender_halfblock logs on dispatch failure
- I-5/I-6 nameplate watcher + split hook registrations
- I-7 nameplate.unregister_owner logs warning
- I-8 message_panel badge increment uses NoMatches/Exception split
- I-11 StreamingCodeBlock immediate-removal fallback
- I-12 _PlanEntry escape unconditional event.stop
- I-13 CopyableBlock flash_hint on clipboard failure
"""
from __future__ import annotations

import logging
import sys
from unittest.mock import MagicMock, patch

import pytest


# ── E-1 ────────────────────────────────────────────────────────────────────────

def test_tte_widget_on_unmount_calls_stop():
    import inspect

    from hermes_cli.tui.widgets.tte_widget import TTEWidget

    src = inspect.getsource(TTEWidget.on_unmount)
    assert "self.stop()" in src
    assert 'getattr(super(), "on_unmount", None)' in src


# ── E-2 ────────────────────────────────────────────────────────────────────────

def test_anim_clock_eviction_notifies_subscriber():
    from hermes_cli.tui import animation as anim_mod

    # Patch event-loop assertion to allow direct invocation in tests.
    with patch.object(anim_mod, "_is_event_loop_thread", return_value=True):
        clock = anim_mod.AnimationClock()
        evict_cb = MagicMock()
        failing_cb = MagicMock(side_effect=RuntimeError("boom"))
        handle = clock.subscribe(1, failing_cb, on_evict=evict_cb)
        for _ in range(5):
            clock.tick()
        assert handle.evicted is True
        evict_cb.assert_called_once()


def test_status_bar_streaming_anim_evicted_clears_state():
    import inspect

    from hermes_cli.tui.widgets.status_bar import StatusBar

    src = inspect.getsource(StatusBar._on_streaming_anim_evicted)
    assert "_streaming_anim_timer = None" in src
    assert "_stream_tick = 0" in src
    assert "warning" in src.lower()


def test_status_bar_subscribe_passes_on_evict():
    import inspect

    from hermes_cli.tui.widgets.status_bar import StatusBar

    src = inspect.getsource(StatusBar)
    assert "on_evict=self._on_streaming_anim_evicted" in src


# ── E-3 ────────────────────────────────────────────────────────────────────────

def test_sdf_bake_uses_exception_severity():
    import inspect

    from hermes_cli.tui.sdf_morph import SDFBaker

    src = inspect.getsource(SDFBaker)
    # Severity must be `logger.exception`, not warning.
    assert "logger.exception(\"_SDFBaker.bake: glyph baking failed" in src
    assert "logger.warning(\"_SDFBaker.bake: glyph baking failed" not in src


# ── E-4 ────────────────────────────────────────────────────────────────────────

def test_removed_state_skips_settled_timer():
    """REMOVED branch returns early; _was_generated cleared, no _arm_settled_timer call."""
    import inspect

    from hermes_cli.tui.tool_blocks import _streaming as stream_mod

    src = inspect.getsource(stream_mod.StreamingToolBlock.set_block_state)
    # The REMOVED branch must NOT call _arm_settled_timer; must early-return.
    removed_block = src.split("ToolCallState.REMOVED")[1].split("elif")[0]
    assert "_arm_settled_timer" not in removed_block
    assert "return" in removed_block


def test_arm_settled_timer_guarded_by_is_mounted():
    import inspect

    from hermes_cli.tui.tool_blocks import _streaming as stream_mod

    src = inspect.getsource(stream_mod.StreamingToolBlock._arm_settled_timer)
    assert "is_mounted" in src


def test_on_settled_timer_guarded_by_is_mounted():
    import inspect

    from hermes_cli.tui.tool_blocks import _streaming as stream_mod

    src = inspect.getsource(stream_mod.StreamingToolBlock._on_settled_timer)
    assert "is_mounted" in src


# ── E-5 ────────────────────────────────────────────────────────────────────────

def test_remove_adopted_timer_nulled_in_on_unmount():
    import inspect

    from hermes_cli.tui.tool_blocks import _streaming as stream_mod

    src = inspect.getsource(stream_mod.StreamingToolBlock.on_unmount)
    # Sequence: stop, then null
    idx_stop = src.find("_remove_adopted_timer.stop()")
    idx_null = src.find("_remove_adopted_timer = None")
    assert idx_stop != -1 and idx_null != -1
    assert idx_null > idx_stop


# ── E-6 ────────────────────────────────────────────────────────────────────────

def test_inline_prose_drop_entry_uses_real_stdout():
    """_drop_entry writes to sys.__stdout__ when available (E-6)."""
    import inspect

    from hermes_cli.tui.inline_prose import InlineImageCache

    src = inspect.getsource(InlineImageCache._drop_entry)
    assert "sys.__stdout__" in src
    assert "out.write(" in src
    assert "out.flush()" in src


# ── E-7 ────────────────────────────────────────────────────────────────────────

def test_response_flow_engine_teardown_idempotent():
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    engine = object.__new__(ResponseFlowEngine)
    engine._init_fields()
    engine.teardown()
    assert engine._detached is True
    # Second call must not raise.
    engine.teardown()
    assert engine._active_block is None
    assert engine._mount_media_callback is None


def test_evict_old_turns_calls_engine_teardown():
    import inspect

    from hermes_cli.tui.widgets.output_panel import OutputPanel

    src = inspect.getsource(OutputPanel.evict_old_turns)
    assert "engine.teardown()" in src
    assert "_log.debug" in src
    assert "evict_old_turns: engine teardown failed" in src
    assert "evict_old_turns: remove failed" in src


def test_message_panel_on_unmount_calls_engine_teardown():
    import inspect

    from hermes_cli.tui.widgets.message_panel import MessagePanel

    src = inspect.getsource(MessagePanel.on_unmount)
    assert "engine.teardown()" in src
    assert 'getattr(super(), "on_unmount", None)' in src


# ── I-1 ────────────────────────────────────────────────────────────────────────

def test_schedule_awaitable_runtime_error_logged(caplog):
    from hermes_cli.tui.widgets import thinking as thinking_mod

    class _Awaitable:
        def __await__(self):
            yield None

    with patch.object(thinking_mod.asyncio, "ensure_future", side_effect=RuntimeError("no loop")):
        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.widgets.thinking"):
            thinking_mod._schedule_awaitable(_Awaitable())
    assert any(
        "_schedule_awaitable" in rec.getMessage() and "no running event loop" in rec.getMessage()
        for rec in caplog.records
    )


def test_schedule_awaitable_unexpected_logged_with_exception(caplog):
    from hermes_cli.tui.widgets import thinking as thinking_mod

    class _Awaitable:
        def __await__(self):
            yield None

    with patch.object(thinking_mod.asyncio, "ensure_future", side_effect=ValueError("unexpected")):
        with caplog.at_level(logging.ERROR, logger="hermes_cli.tui.widgets.thinking"):
            thinking_mod._schedule_awaitable(_Awaitable())
    assert any(
        "_schedule_awaitable" in rec.getMessage() and rec.levelno >= logging.ERROR
        for rec in caplog.records
    )


# ── I-3 ────────────────────────────────────────────────────────────────────────

def test_attachment_bar_has_hasattr_guards():
    import inspect

    from hermes_cli.tui.widgets.inline_media import AttachmentBar

    src = inspect.getsource(AttachmentBar.add_image)
    assert 'hasattr(self, "_highlight_existing")' in src
    assert 'hasattr(self, "_sync_oldness_chip")' in src


# ── I-4 ────────────────────────────────────────────────────────────────────────

def test_prerender_halfblock_dispatch_failure_logged():
    import inspect

    from hermes_cli.tui.widgets.prose import InlineProseLog

    src = inspect.getsource(InlineProseLog)
    assert "_prerender_halfblock: worker dispatch failed" in src


# ── I-5 / I-6 / I-7 ────────────────────────────────────────────────────────────

def test_nameplate_on_mount_split_hooks_and_watch_logged():
    import inspect

    from hermes_cli.tui.widgets.nameplate import AssistantNameplate

    src = inspect.getsource(AssistantNameplate.on_mount)
    # Watcher warning
    assert "failed to register phase watcher" in src
    # Two independent try-blocks: distinct warnings
    assert "failed to register on_error_set hook" in src
    assert "failed to register on_error_clear hook" in src


def test_nameplate_unregister_failure_logged():
    import inspect

    from hermes_cli.tui.widgets.nameplate import AssistantNameplate

    src = inspect.getsource(AssistantNameplate.on_unmount)
    assert "hooks.unregister_owner failed" in src
    assert "_log.warning" in src


# ── I-8 ────────────────────────────────────────────────────────────────────────

def test_message_panel_badge_increment_split():
    import inspect

    from hermes_cli.tui.widgets.message_panel import MessagePanel

    src = inspect.getsource(MessagePanel.on_mount)
    assert "except NoMatches:" in src
    assert "badge increment failed" in src


# ── I-11 ───────────────────────────────────────────────────────────────────────

def test_streaming_code_block_timer_failure_falls_back():
    import inspect

    from hermes_cli.tui.widgets.code_blocks import StreamingCodeBlock

    src = inspect.getsource(StreamingCodeBlock)
    assert "failed to schedule class-removal timer" in src
    assert "remove_class(\"--browse-newly-anchored\")" in src


# ── I-12 ───────────────────────────────────────────────────────────────────────

def test_plan_entry_escape_stops_event_unconditionally():
    import inspect

    from hermes_cli.tui.widgets.plan_panel import _PlanEntry

    src = inspect.getsource(_PlanEntry)
    # event.stop() must precede the try/except focus block on escape
    escape_block = src.split('event.key == "escape"')[1].split("def ")[0]
    idx_stop = escape_block.find("event.stop()")
    idx_try = escape_block.find("try:")
    assert idx_stop != -1 and idx_try != -1
    assert idx_stop < idx_try


# ── I-13 ───────────────────────────────────────────────────────────────────────

def test_copyable_block_clipboard_failure_shows_hint():
    import inspect

    from hermes_cli.tui.widgets.renderers import CopyableBlock

    src = inspect.getsource(CopyableBlock.on_click)
    assert "clipboard copy failed" in src
    assert "flash_hint(" in src
    assert "Copy failed" in src
