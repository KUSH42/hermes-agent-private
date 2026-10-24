"""Rendering widget classes for the Hermes TUI.

Contains: CopyableRichLog, CopyableBlock, CodeBlockFooter, LiveLineWidget,
StreamingCodeBlock, _fade_rule, TitledRule, PlainRule, InlineProseLog,
InlineImage, MathBlockWidget, InlineThumbnail, InlineImageBar.
"""

from __future__ import annotations

from hermes_cli.tui.animation import FrameRefreshMixin

from hermes_cli.tui.animation import FRAME_POLICY, frame_interval

import os
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal

# Matches orphaned CSI tails (missing leading ESC): e.g. "[38;2;...m" or "[0m"
_ORPHANED_CSI_RE = re.compile(r"\[[0-9;]+[A-Za-z]")

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import ComposeResult, RenderResult
from textual.containers import Horizontal
from textual.css.query import NoMatches
from textual.message import Message
from textual.reactive import reactive
from textual.selection import Selection
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import RichLog, Static

from hermes_cli.tui.tooltip import TooltipMixin
from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin

from hermes_cli.tui.animation import AnimationClock, PulseMixin, ease_out_cubic, lerp_color
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS
from hermes_cli.tui.messages import ReducedMotionChanged
from .utils import (
    _ANSI_SEQ_RE,
    _apply_span_style,
    _boost_layout_caches,
    _cursor_blink_enabled,
    _format_elapsed_compact,
    _skin_branding,
    _skin_color,
    _strip_ansi,
    _TW_CHAR_QUEUE_MAX,  # noqa: F401 — compat re-export; tests import from here
    _typewriter_cursor_enabled,
    _typewriter_delay_s,
    _typewriter_enabled,
)

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.widgets.prose import InlineProseLog, MathBlockWidget

import logging
_log = logging.getLogger(__name__)

# SS-PH-M1: no-data placeholder (U+2014 em dash). Matches GLYPH_NO_DATA in body_renderers/_grammar.py.
# Inlined to avoid circular import: body_renderers/__init__ → streaming → services → widgets (partial).
_GLYPH_NO_DATA = "—"


@dataclass

class _WriteOp:
    """Stored write operation for reflow replay.

    kind: "text"   — content is a Rich Text or str; written via write()
          "wws"    — content is a Rich Text; written via write_with_source()
          "inline" — content is an InlineLine (list); written via write_inline()
                     Only InlineProseLog produces/replays "inline" ops.
    """
    kind: Literal["text", "wws", "inline"]
    content: Any            # Text or str for "text"/"wws"; InlineLine for "inline"
    plain: str = ""         # populated for "wws" ops (plain text for copy)
    link: "str | None" = None


class CopyableRichLog(RichLog, can_focus=False):
    class LinkClicked(Message):
        def __init__(self, url: str, ctrl: bool = False) -> None:
            super().__init__()
            self.url = url
            self.ctrl = ctrl
    # il-glyph-exempt: pre-DSR literal
    """RichLog that stores plain text for clipboard operations.

    ``can_focus=False`` prevents Textual's focus machinery from calling
    ``Screen.scroll_to_center`` → ``scroll_to_widget`` → ``OutputPanel.
    scroll_to_region`` when this widget is clicked, which would scroll the
    output to y=0 (scroll-to-top regression).

    Text selection still works: in Textual 8.x selection is gated on
    ``ALLOW_SELECT`` / ``allow_select()`` (default True), not on ``can_focus``.
    Mouse events (MouseDown/Move/Up) are delivered by cursor position, not
    focus, so drag-to-select is unaffected.

    Overrides ``overflow-y: scroll`` from RichLog.DEFAULT_CSS to ``hidden``
    so that mouse-scroll events are NOT stopped here and can bubble up to
    the parent OutputPanel (the intended scroll container).  Without this,
    Textual's ``_on_mouse_scroll_up`` sees ``allow_vertical_scroll=True``
    on CopyableRichLog, calls ``event.stop()``, and OutputPanel never scrolls.
    Note: the ``MessagePanel RichLog`` CSS rule doesn't help here because
    Textual matches on ``_css_type_name`` ("CopyableRichLog"), not on the
    base-class name "RichLog".
    """

    DEFAULT_CSS = """
    CopyableRichLog {
        height: auto;
        overflow-y: hidden;
        overflow-x: hidden;
    }
    """

    _SOURCE_OPS_CAP: ClassVar[int] = 2000  # max stored ops per widget (REFLOW-M2)

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        _boost_layout_caches(self)
        self._plain_lines: list[str] = []
        self._line_links: list[str | None] = []
        self._render_width: int | None = None
        # Set to True inside write_with_source() so write() knows not to
        # re-append plain text (write_with_source already does it explicitly).
        self._wws_active: bool = False
        # Reflow buffer (REFLOW-H1)
        self._source_ops: list[_WriteOp] = []
        self._rendered_max_width: int = 0
        self._reflow_scheduled: bool = False
        self._replaying: bool = False
        self._streaming_active: bool = False

    # il-super-chain-1-exempt: RichLog base has no custom lifecycle ops at this subclass level
    def on_mount(self) -> None:
        # Best-effort pre-warm only; on_resize is authoritative.
        self.call_after_refresh(self._capture_width)

    def _capture_width(self) -> None:
        if self.size.width > 0:
            self._render_width = self.size.width

    def on_resize(self, event: events.Resize) -> None:
        w = event.size.width
        if w <= 0:
            _log.debug("CopyableRichLog.on_resize: event.size.width == 0; skipping update")
            return
        self._render_width = w
        # Trigger reflow when viewport narrows below the widest rendered width (REFLOW-H1)
        if (
            self._source_ops
            and w < self._rendered_max_width
            and not self._reflow_scheduled
            and not self._replaying
        ):
            self._reflow_scheduled = True
            self.call_after_refresh(self._do_reflow)

    def render_line(self, y: int) -> Strip:
        """Override to add offset metadata and selection highlighting.

        RichLog.render_line() returns strips without ``style.meta["offset"]``,
        so ``Compositor.get_widget_and_offset_at()`` always returns offset
        ``None`` — Textual's selection system can't track position within the
        widget and drag-to-select silently fails.

        RichLog._render_line() also does not paint the ``screen--selection``
        highlight (unlike ``Log._render_line_strip``).  We apply the selection
        style here so the visual highlight matches the tracked region.

        Selection is applied before ``apply_offsets`` so the final strip
        carries both correct metadata and the correct background color.
        """
        scroll_x, scroll_y = self.scroll_offset
        content_y = scroll_y + y
        line = self._render_line(content_y, scroll_x, self.scrollable_content_region.width)
        strip = line.apply_style(self.rich_style)

        selection = self.text_selection
        if selection is not None:
            span = selection.get_span(content_y)
            if span is not None:
                start_x, end_x = span
                try:
                    sel_style = self.screen.get_component_rich_style("screen--selection")
                    strip = _apply_span_style(strip, start_x, end_x, sel_style)
                except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                    # skin color lookup failed; use hardcoded fallback
                    pass

        return strip.apply_offsets(scroll_x, content_y)

    def write(  # type: ignore[override]
        self,
        content: Any,
        width: "int | None" = None,
        expand: bool = True,
        shrink: bool = True,
        scroll_end: "bool | None" = None,
        animate: bool = False,
        link: "str | None" = None,
        *,
        _deferred: bool = False,
    ) -> "CopyableRichLog":
        """Override to use the full widget width regardless of layout timing.

        RichLog.write(expand=True) computes: max(scrollable_content_region.width, 0).
        When the first streaming token arrives before layout completes,
        scrollable_content_region.width is 0, collapsing text to ~1-14 chars.
        Fix: resolve the target width here and pass it explicitly. _render_width
        (set authoritatively by on_resize) is preferred; pre-layout writes are
        deferred once via call_after_refresh so on_resize fires first.
        """
        # Capture plain text for clipboard when write() is called directly
        # (not via write_with_source, which already appends to _plain_lines).
        # Done at the top, before the deferred-return branch, so the capture
        # happens exactly once — even when the render is deferred for layout.
        if not self._wws_active and not _deferred:
            plain_text: str | None = None
            if isinstance(content, Text):
                plain_text = content.plain
            elif isinstance(content, str):
                plain_text = content
            if plain_text is not None:
                replay_idx = int(getattr(self, "_plain_replay_index", 0) or 0)
                if replay_idx < len(self._plain_lines) and plain_text == self._plain_lines[replay_idx]:
                    self._plain_replay_index = replay_idx + 1
                elif getattr(self, "_size_known", True):
                    self._plain_lines.append(plain_text)
                    self._line_links.append(None)
        # Append to reflow buffer (REFLOW-H1). Done before deferred branch so each
        # logical write is recorded exactly once regardless of layout deferral.
        # _wws_active: skip — write_with_source handles "wws" op storage itself
        # _deferred: skip — the non-deferred call already recorded it
        # Note: NOT guarded by _replaying — during _do_reflow, _source_ops is cleared
        # before the replay loop, so replay writes re-populate it exactly once (no doubling).
        if not _deferred and not self._wws_active:
            if isinstance(content, (Text, str)):
                self._source_ops.append(_WriteOp(kind="text", content=content, link=link))
                # Cap enforcement (REFLOW-M2)
                if len(self._source_ops) > self._SOURCE_OPS_CAP:
                    drop = len(self._source_ops) - self._SOURCE_OPS_CAP
                    del self._source_ops[:drop]
        if width is None:
            if self._render_width is not None:
                width = self._render_width
            else:
                region_w = self.scrollable_content_region.width
                if region_w > 0:
                    width = region_w
                elif self.size.width > 0:
                    # Post-layout: widget size accounts for parent scrollbar + margins
                    width = self.size.width
                else:
                    if not _deferred:
                        # One-shot defer; capture content now to avoid mutation races.
                        self.call_after_refresh(
                            lambda c=content: self.write(c, _deferred=True)
                        )
                        return self
                    # Second attempt: fall through to app-width fallback; do not
                    # defer again to avoid indefinite queuing if layout never fires.
                    try:
                        width = max(self.app.size.width - 5, 20)
                    except Exception:  # il-ex-1-exempt: swallow
                        # CSS variable unavailable; use default value
                        width = 80
        # Track widest rendered width for reflow trigger (REFLOW-H1)
        if width is not None and not self._replaying:
            self._rendered_max_width = max(self._rendered_max_width, width)
        return super().write(  # type: ignore[return-value]
            content,
            width=width,
            expand=False,  # width already resolved above
            shrink=False,  # don't shrink the explicit width
            scroll_end=scroll_end,
            animate=animate,
        )

    def write_with_source(
        self,
        styled: Text,
        plain: str,
        link: "str | None" = None,
        *,
        auto_links: bool = True,
        **kwargs: Any,
    ) -> "CopyableRichLog":
        """Write styled text to display, store plain text for copy.

        link: optional URL stored in _line_links for click-to-open navigation.
        auto_links: disable automatic OSC links for literal producer text.
        """
        self._plain_lines.append(plain)
        self._line_links.append(link)
        # Append to reflow buffer (REFLOW-H1).
        # Guard: skip when _inline_source_appending (InlineProseLog stores an "inline"
        # op instead; the "wws" duplicate would break reflow for inline lines).
        # Note: NOT guarded by _replaying — _source_ops is cleared before replay loop,
        # so replay writes re-populate it exactly once (no doubling).
        if not getattr(self, "_inline_source_appending", False):
            self._source_ops.append(_WriteOp(kind="wws", content=styled, plain=plain, link=link))
            self._rendered_max_width = max(
                self._rendered_max_width,
                self._render_width if self._render_width is not None else 0,
            )
            # Cap enforcement (REFLOW-M2)
            if len(self._source_ops) > self._SOURCE_OPS_CAP:
                drop = len(self._source_ops) - self._SOURCE_OPS_CAP
                del self._source_ops[:drop]
        # Suppress write()'s automatic plain-capture — we've already appended above.
        self._wws_active = True
        try:
            try:
                from hermes_cli.tui.osc8 import inject_osc8, _osc8_supported
                if auto_links and _osc8_supported():
                    import io as _io
                    from rich.console import Console as _Console
                    buf = _io.StringIO()
                    _Console(file=buf, force_terminal=True, width=10000, highlight=False).print(styled, end="")
                    ansi_str = buf.getvalue().rstrip("\n")
                    return self.write(Text.from_ansi(inject_osc8(ansi_str, _enabled=True)), **kwargs)
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                pass  # OSC8 hyperlink injection failed; fall through to plain write below
            return self.write(styled, **kwargs)
        finally:
            self._wws_active = False

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        """Return plain text for the selected region.

        Prefers ``self.lines`` (visual strips) so that selection ``y`` indices
        — which are visual-line indices — align exactly with the text passed to
        ``Selection.extract``.  Segment text is plain (Rich renders ANSI to
        Style objects, not escape codes).

        Falls back to ``_plain_lines`` when ``self.lines`` is empty (e.g. in
        tests where the widget is not mounted and writes are still deferred).
        """
        if self.lines:
            text = "\n".join("".join(seg.text for seg in line) for line in self.lines)
        elif self._plain_lines:
            text = "\n".join(self._plain_lines)
        else:
            return None
        return selection.extract(text), "\n"

    # il-super-chain-1-exempt: RichLog has no parent unmount hook to chain.
    def on_unmount(self):
        from ..transcript.live import release_renderer_widget
        release_renderer_widget(self)

    def copy_content(self) -> str:
        """Plain text for clipboard — no ANSI, no markup."""
        return "\n".join(self._plain_lines)

    @staticmethod
    def _filter_non_copyable(text: "Text") -> str:
        """Return plain text with non-copyable spans removed."""
        result: list[str] = []
        prev_end = 0
        for span in text._spans:  # type: ignore[attr-defined]
            if span.start > prev_end:
                result.append(text.plain[prev_end:span.start])
            meta = getattr(span.style, "meta", None) or {}
            if meta.get("copyable", True) is not False:
                result.append(text.plain[span.start:span.end])
            prev_end = max(prev_end, span.end)
        if prev_end < len(text.plain):
            result.append(text.plain[prev_end:])
        return "".join(result)

    def clear(self) -> "CopyableRichLog":
        self._plain_lines.clear()
        self._line_links.clear()
        self._plain_replay_index = 0
        self._source_ops.clear()
        self._rendered_max_width = 0
        return super().clear()

    # ------------------------------------------------------------------ #
    # Reflow API (REFLOW-H1)
    # ------------------------------------------------------------------ #

    def set_streaming(self, active: bool) -> None:
        """Mark whether content is actively streaming into this log.

        When active=False, any pending reflow is dispatched immediately.
        Call set_streaming(True) before the first write, set_streaming(False)
        when the stream ends to release the reflow gate.
        """
        self._streaming_active = active
        if not active and self._reflow_scheduled:
            self.call_after_refresh(self._do_reflow)

    def _do_reflow(self) -> None:
        """Clear the log and replay all stored write ops at the current width.

        Called via call_after_refresh when the viewport narrows below the
        widest-ever rendered width and streaming is inactive.
        """
        self._reflow_scheduled = False
        if not self._source_ops:
            return
        # Guard: don't reflow during active streaming (content may arrive concurrently)
        if self._streaming_active:
            # Reschedule; set_streaming(False) will clear this and dispatch
            self._reflow_scheduled = True
            self.call_after_refresh(self._do_reflow)
            return
        ops = list(self._source_ops)
        self._replaying = True
        try:
            # Reset all accumulated state before replaying
            self._source_ops.clear()
            self._plain_lines.clear()
            self._line_links.clear()
            self._rendered_max_width = 0
            self.clear()  # RichLog.clear() resets _lines and virtual size
            for op in ops:
                if op.kind == "text":
                    self.write(op.content, link=op.link)
                elif op.kind == "wws":
                    self.write_with_source(op.content, op.plain, link=op.link)
                elif op.kind == "inline":
                    self._replay_inline_op(op)
        finally:
            self._replaying = False

    def _replay_inline_op(self, op: "_WriteOp") -> None:
        """Replay a single "inline" op. Overridden by InlineProseLog."""
        raise NotImplementedError("only InlineProseLog handles 'inline' ops")

    def on_click(self, event: Any) -> None:
        if getattr(event, "button", 1) != 1:
            return
        line_links = getattr(self, "_line_links", [])
        if not line_links:
            return
        scroll_y = getattr(getattr(self, "scroll_offset", None), "y", 0)
        row = getattr(event, "y", 0) + scroll_y
        if 0 <= row < len(line_links):
            url = line_links[row]
            if url:
                ctrl = bool(getattr(event, "ctrl", False))
                self.post_message(self.LinkClicked(url, ctrl=ctrl))
                event.stop()


class _CopyBtn(TooltipMixin, Static):
    """Copy button with tooltip for CopyableBlock."""
    _tooltip_text: str = "Copy block"
    DEFAULT_CSS = "_CopyBtn { display: none; }"


class CopyableBlock(Widget):
    """Wraps CopyableRichLog with a hover-reveal copy button."""

    DEFAULT_CSS = """
CopyableBlock {
    height: auto;
    margin: 0;
    padding: 0 1;
}
"""
    _content_type: str = "prose"

    def __init__(self, _log_id: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        log_kwargs: dict[str, Any] = {"markup": False, "highlight": False, "wrap": True}
        if _log_id:
            log_kwargs["id"] = _log_id
        from hermes_cli.tui.widgets.prose import InlineProseLog
        self._log = InlineProseLog(**log_kwargs)

    def compose(self) -> ComposeResult:
        yield self._log
        # Copy button is lazy-mounted on first hover to avoid layout interference
        # with sibling RichLog deferred renders.  See on_click for implementation.

    @property
    def log(self) -> "CopyableRichLog":
        return self._log

    def on_click(self, event: Any) -> None:
        if getattr(event.widget, "id", None) == "copy-btn":
            from ..transcript.copy import archive_copy
            if archive_copy(self.app, self):
                return
            text = self.log.copy_content()
            try:
                self.app.theming.copy_text_with_hint(text)
            except Exception:
                _log.warning("CopyableBlock: clipboard copy failed", exc_info=True)
                try:
                    self.app.theming.flash_hint("Copy failed — check clipboard access", duration=2.0)
                except Exception:  # il-ex-1-exempt: theming unavailable during teardown; nothing left to surface
                    pass
            event.prevent_default()

    def on_mouse_enter(self, _event: Any) -> None:
        """Lazily mount the copy button on first hover."""
        try:
            from hermes_cli.tui.constants import accessibility_mode, ICON_COPY
        except ImportError:  # il-ex-1-exempt: swallow
            ICON_COPY = "⎘"
            def accessibility_mode() -> bool:  # type: ignore[no-redef]
                return False
        if accessibility_mode():
            try:
                self.query_one("#copy-btn")
            except NoMatches:  # il-ex-1-exempt: swallow
                self.mount(Static("[Copy]", id="copy-btn"))
            return
        try:
            self.query_one("#copy-btn")
        except NoMatches:  # il-ex-1-exempt: swallow
            self.mount(Static(ICON_COPY, id="copy-btn"))

    def set_streaming(self, active: bool) -> None:
        """Delegate streaming flag to the inner log for reflow gating (REFLOW-M1)."""
        self._log.set_streaming(active)


class LiveLineWidget(FrameRefreshMixin, ManagedTimerMixin, Widget):
    """Renders the current in-progress streaming chunk before it is committed.

    Accumulates text via :meth:`append` (direct) or :meth:`feed` (typewriter).
    When a newline arrives, all complete lines are committed to the parent
    OutputPanel's RichLog and only the trailing partial line remains in the buffer.

    Typewriter animation is opt-in via config (``terminal.typewriter.enabled``).
    When disabled, :meth:`feed` falls through to :meth:`append` with zero overhead.
    """

    DEFAULT_CSS = "LiveLineWidget { height: auto; }"

    _buf: reactive[str] = reactive("", repaint=True)
    _animating: reactive[bool] = reactive(False, repaint=True)

    _PRE_ENGINE_CAP: ClassVar[int] = 2000
    # Memory math: 2000 lines × ~512 B/line typical ≈ 1 MiB; ANSI-heavy
    # worst case ~5 MiB. Pre-engine window is normally zero lines and at most
    # a handful before mount completes; 2000 bounds pathological scenarios
    # without truncating any realistic stream.

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        self._blink_visible: bool = True  # reset on every mount/remount
        self._last_committed_blank: bool = False  # M-MD-2: blank-collapse state
        self._pre_engine_lines: list[str] = []
        self._pre_engine_warned: bool = False  # one-shot warning latch
        self._pre_engine_cap_warned: bool = False  # M-ST4-6: cap-drop one-shot latch
        import hermes_cli.tui.widgets as _w
        self._tw_enabled: bool = _w._typewriter_enabled()
        self._tw_delay: float = _w._typewriter_delay_s()
        self._tw_cursor: bool = _w._typewriter_cursor_enabled()
        self._tw_pacer: object | None = None
        if self._tw_enabled:
            from hermes_cli.tui.character_pacer import CharacterPacer
            cps = int(round(1.0 / max(self._tw_delay, 1e-9)))
            self._tw_pacer = self._register_pacer(
                CharacterPacer(
                    cps=cps,
                    on_reveal=self._reveal_chars,
                    app=self.app,
                    owner_widget=self,
                )
            )
        self._se_timer = None
        self._presentation_input = None
        self._pacing_units = []
        # Stream effects
        from hermes_cli.tui.widgets._stream_effect import _stream_effect_cfg
        se_cfg = _stream_effect_cfg()
        self._se_lock: threading.Lock = threading.Lock()
        self._se_effect: object | None = None
        if se_cfg.get("stream_effect", "none") != "none":
            try:
                from hermes_cli.stream_effects import make_stream_effect
                self._se_effect = make_stream_effect(se_cfg, self._se_lock)
                self._se_timer = None
            except Exception:
                _log.warning("LiveLineWidget: failed to load stream effect; disabling", exc_info=True)
                self._se_effect = None
        # Non-typewriter blink state — initialized here (not __init__) to avoid
        # event-loop resource issues on Python ≤ 3.9.
        self._blink_timer: object | None = None
        self._blink_enabled: bool = _cursor_blink_enabled()
        # Suppress blink when motion service disallows cursor animation.
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        _motion = getattr(getattr(self, "app", None), "motion", None)
        if self._blink_enabled and (
            _motion is not None
            and not _motion.should_animate(_Ch.CURSOR, _Ti.EXPRESSIVE)
        ):
            self._blink_enabled = False

    def on_reduced_motion_changed(self, message: ReducedMotionChanged) -> None:
        self._se_suppressed = message.enabled
        if message.enabled:
            self._stop_effect_timer()
            pacer = getattr(self, "_tw_pacer", None)
            if pacer is not None:
                pacer.flush()
            self._blink_enabled = False
            if getattr(self, "_blink_timer", None) is not None:
                self._blink_timer.stop()
                self._blink_timer = None
        else:
            self._blink_enabled = _cursor_blink_enabled()

    def _stop_effect_timer(self) -> None:
        timer = getattr(self, "_se_timer", None)
        if timer is not None:
            timer.stop()
            self._se_timer = None

    def on_hide(self) -> None:
        self._stop_effect_timer()

    def on_show(self) -> None:
        se = getattr(self, "_se_effect", None)
        if se is not None:
            se.tick_tui()
        self._sync_effect_timer()

    def on_unmount(self) -> None:
        self._animating = False
        assembler = getattr(self, "_presentation_input", None)
        if assembler is not None:
            assembler.close()
            self._presentation_input = None
        self._pacing_units = []
        super().on_unmount()  # ManagedTimerMixin.on_unmount → _stop_all_managed

    def get_content_height(self, container, viewport, width: int) -> int:
        # Collapse to 0 when idle so it doesn't add a blank row below the banner.
        if not self._buf and not self._animating:
            return 0
        return super().get_content_height(container, viewport, width)

    def render(self) -> RenderResult:
        if not self._buf and not self._animating:
            return Text("")
        buf, _n = _ORPHANED_CSI_RE.subn("", self._buf) if self._buf else ("", 0)
        if _n:
            _log.debug("stripped %d orphaned CSI sequences from chunk", _n)
        # Stream effect path — takes priority over apply_block_line when active.
        se = getattr(self, "_se_effect", None)
        if se is not None and buf and not getattr(self, "_se_retired", False) and not getattr(self, "_se_suppressed", False):
            accent_hex = "#00d7ff"  # il-hex-1-exempt: safe fallback default — overwritten by CSS var
            text_hex = "#ffffff"    # il-hex-1-exempt: safe fallback default — overwritten by CSS var
            try:
                css_vars = self.app.get_css_variables()
                _a = css_vars.get("accent", "")
                if _a.startswith("#") and len(_a) in (4, 7, 9):
                    accent_hex = _a
                _t = css_vars.get("text", "")
                if _t.startswith("#") and len(_t) in (4, 7, 9):
                    text_hex = _t
            except Exception:  # il-ex-1-exempt: swallow — best-effort CSS var lookup; widget may be detached
                pass
            with self._se_lock:
                effect_text = se.render_tui(se._source.plain, accent_hex, text_hex)
            if self._animating and getattr(self, "_tw_cursor", True):
                effect_text.append("▌", style="blink")
            return effect_text
        if buf:
            from agent.rich_output import apply_block_line, apply_inline_markdown  # AUD7-MD H-MD-1
            # MDR-1: thread widget content width into apply_block_line so HRs match
            # the scrollable region (not the OS pty width).
            region_w = self.scrollable_content_region.width
            if region_w <= 0 and self.size.width > 0:
                region_w = self.size.width
            block_styled = apply_block_line(buf, width=region_w or None)
            styled = apply_inline_markdown(block_styled, partial_line=True)
            t = Text.from_ansi(styled)
        else:
            t = Text("")
        # Typewriter cursor (existing path — typewriter on):
        if self._animating and getattr(self, "_tw_cursor", True):
            t.append("▌", style="blink")
        # Non-typewriter blink (only when typewriter is off and blink timer active):
        elif (
            not getattr(self, "_tw_enabled", False)
            and getattr(self, "_blink_timer", None) is not None
            and getattr(self, "_blink_visible", True)
        ):
            t.append("▌", style="dim")
        return t

    def _write_raw_line(self, rl: "CopyableRichLog", committed: str) -> None:
        """HERMES_MARKDOWN=0 kill switch: write the raw line now.

        No engine attaches in this mode, so no replay can deliver the line twice.
        """
        rl.write_with_source(Text.from_ansi(committed), _strip_ansi(committed))

    def _commit_lines(self) -> None:
        """Commit all complete lines in _buf to the current MessagePanel's RichLog."""
        if "\n" not in self._buf:
            return
        lines = self._buf.split("\n")
        try:
            from hermes_cli.tui.response_flow import MARKDOWN_ENABLED
            from hermes_cli.tui.widgets import OutputPanel
            panel = self.app.query_one(OutputPanel)
            msg = panel.current_message
            if msg is None:
                msg = panel.new_message()
            rl = msg.current_prose_log()
            msg.show_response_rule()
            for committed in lines[:-1]:
                # M-MD-2: collapse consecutive blank lines to a single blank row.
                is_blank = not committed.strip()
                if is_blank and getattr(self, "_last_committed_blank", False):
                    continue
                self._last_committed_blank = is_blank
                engine = getattr(msg, "_response_engine", None)
                if engine is None and not MARKDOWN_ENABLED:
                    self._write_raw_line(rl, committed)
                    continue
                if engine is None:
                    # EOPD-1: no direct write — line is buffered for replay when engine attaches.
                    # Prose rendering is deferred; structural routing (Code/Markdown mounts) is preserved.
                    buf = getattr(self, "_pre_engine_lines", None)
                    if buf is None:
                        buf = self._pre_engine_lines = []
                        self._pre_engine_warned = False
                    if len(buf) < self._PRE_ENGINE_CAP:
                        buf.append(committed)
                    elif not getattr(self, "_pre_engine_cap_warned", False):
                        _log.warning(
                            "LiveLineWidget: _pre_engine_lines cap=%d hit; dropping further lines",
                            self._PRE_ENGINE_CAP,
                        )
                        self._pre_engine_cap_warned = True
                    if not self._pre_engine_warned:
                        _log.debug(
                            "LiveLineWidget._commit_lines: engine missing on first chunk; "
                            "buffered for replay (recovered race, Streaming Exception Sweep H4)"
                        )
                        self._pre_engine_warned = True
                    continue
                # Engine attached. Drain any buffered lines first, in arrival order.
                buf = getattr(self, "_pre_engine_lines", None)
                _se = getattr(self, "_se_effect", None)
                if buf:
                    for buffered in buf:
                        try:
                            engine.process_line(buffered)
                        except Exception:
                            # M-SR-3: one malformed buffered line must not abort the
                            # drain — keep processing the remainder, then clear.
                            _log.exception(
                                "LiveLineWidget: pre-engine drain line failed, skipping: %r",
                                buffered,
                            )
                        if _se is not None:
                            with self._se_lock:
                                _se.clear_tui()
                    buf.clear()
                engine.process_line(committed)
                if _se is not None:
                    with self._se_lock:
                        _se.clear_tui()
            if rl._deferred_renders:
                self.call_after_refresh(msg.refresh, layout=True)
        except NoMatches:  # il-ex-1-exempt: detached during commit; safe to skip
            _log.debug("LiveLineWidget._commit_lines: detached during commit; safe to skip")
        self._buf = lines[-1]

    def _input(self):
        from hermes_cli.tui.ansi import StreamPresentationInput
        if getattr(self, "_presentation_input", None) is None:
            self._presentation_input = StreamPresentationInput()
            self._pacing_units = []
        return self._presentation_input

    def _accept_units(self, units) -> None:
        """Register decoded units on the current raw line before committing it."""
        se = getattr(self, "_se_effect", None)
        if units:
            self._se_retired = False
        for unit in units:
            self._buf += unit.raw
            if se is not None:
                with self._se_lock:
                    se.register_token_tui(unit.text)
            if "\n" in unit.raw:
                self._commit_lines()
        self._sync_effect_timer()

    def _assemble(self, chunk):
        from hermes_cli.tui.transcript.resources import CapacityError
        assembler = self._input()
        pending = assembler.pending_raw
        try:
            return assembler.feed(chunk)
        except CapacityError:
            _log.debug("LiveLine assembly promotes to immediate text", exc_info=True)
            pacer = getattr(self, "_tw_pacer", None)
            if pacer is not None:
                pacer.flush()
            assembler.close()
            self._presentation_input = None
            self._presentation_plain = True
            self._se_retired = True
            self._stop_effect_timer()
            self._buf += pending + chunk
            self._commit_lines()
            return []

    def append(self, chunk: str) -> None:
        """Assemble complete controls and clusters before immediate presentation."""
        if getattr(self, "_presentation_plain", False):
            self._buf += chunk
            self._commit_lines()
            return
        self._accept_units(self._assemble(chunk))

    def _reveal_chars(self, chars: str) -> None:
        """Consume finalized pacing units without decoding source a second time."""
        units = []
        count = 0
        pending = getattr(self, "_pacing_units", [])
        while pending and count < len(chars):
            unit = pending.pop(0)
            units.append(unit)
            count += len(unit.raw)
        if not units:
            # Direct legacy callers supply a complete reveal batch.
            assembler = self._input()
            units = assembler.feed(chars) + assembler.finish()
        self._accept_units(units)
        self._animating = bool(getattr(self, "_tw_pacer", None) and self._tw_pacer._buf)

    def _sync_effect_timer(self) -> None:
        if not getattr(self, "_is_mounted", False):
            return
        se = getattr(self, "_se_effect", None)
        wanted = (se is not None and bool(self._buf) and se.needs_frame_tui()
                  and not getattr(self.app, "_reduced_motion", False))
        timer = getattr(self, "_se_timer", None)
        if wanted and timer is None and self.is_attached:
            self._se_timer = self._register_timer(frame_interval(
                self, 1 / FRAME_POLICY.hz, self._se_tick))
        elif not wanted and timer is not None:
            timer.stop()
            self._se_timer = None

    def _se_tick(self) -> None:
        """Keep pending stagger work subscribed even when this frame is unchanged."""
        se = getattr(self, "_se_effect", None)
        if se is None:
            return
        with self._se_lock:
            changed = se.tick_tui()
        if changed and self._buf:
            self.refresh()
        self._sync_effect_timer()

    def _toggle_blink(self) -> None:
        """Blink timer callback — plain def required (no await)."""
        self._blink_visible = not self._blink_visible
        self.refresh()

    def feed(self, chunk: str) -> None:
        """Enqueue *chunk* for typewriter animation (falls through to append when disabled).

        ANSI escape sequences are enqueued as atomic items so _buf never contains
        a partial escape code between render frames.  Must be called from the event loop.
        """
        if getattr(self, "_presentation_plain", False):
            self.append(chunk)
            return
        if not getattr(self, "_tw_enabled", False):
            # Non-typewriter path: start blink timer on first chunk (if enabled)
            if (
                getattr(self, "_blink_timer", None) is None
                and getattr(self, "_blink_enabled", True)
            ):
                clock: AnimationClock | None = getattr(
                    getattr(self, "app", None), "_anim_clock", None
                )
                if clock is not None:
                    self._blink_timer = self._register_timer(clock.subscribe(8, self._toggle_blink))
                else:
                    self._blink_timer = self._register_timer(frame_interval(self, 0.5, self._toggle_blink))
            self.append(chunk)
            return
        pacer = self._tw_pacer
        for unit in self._assemble(chunk):
            self._pacing_units.append(unit)
            if unit.text.plain:
                pacer.feed_atomic(unit.raw)
            else:
                self._reveal_chars(unit.raw)
        # Show cursor immediately when chars are buffered (timer mode).
        # Pass-through mode (no app) has already revealed chars; _reveal_chars sets _animating.
        if pacer._buf:
            self._animating = True

    def flush(self) -> None:
        """Synchronously drain all pending chars via the pacer.

        Called from OutputPanel.flush_live() on the event loop when the None
        sentinel arrives.  Safe because asyncio is single-threaded.
        Also stops the non-typewriter blink timer.
        """
        assembler = getattr(self, "_presentation_input", None)
        if assembler is not None:
            units = assembler.finish()
            if getattr(self, "_tw_enabled", False):
                for unit in units:
                    self._pacing_units.append(unit)
                    self._tw_pacer.feed_atomic(unit.raw)
            else:
                self._accept_units(units)
        # Stop non-typewriter blink timer
        if getattr(self, "_blink_timer", None) is not None:
            self._blink_timer.stop()
            self._blink_timer = None
        self._blink_visible = True  # reset to visible for next turn

        if getattr(self, "_tw_enabled", False):
            pacer = getattr(self, "_tw_pacer", None)
            if pacer is not None:
                pacer.flush()  # calls _reveal_chars synchronously for each char
        self._animating = False
        se = getattr(self, "_se_effect", None)
        if se is not None:
            with self._se_lock:
                se.settle_tui()
                if se.continuous_tui:
                    se.clear_tui()
        self._se_retired = True
        self._sync_effect_timer()



# ---------------------------------------------------------------------------
# Titled rule helpers + classes
# ---------------------------------------------------------------------------

def _fade_rule(count: int, start_hex: str, end_hex: str) -> Text:
    """Build a run of ``─`` chars that fade from *start_hex* to *end_hex*.

    Uses Rich's ``blend_rgb`` for interpolation — no extra dependencies.
    """
    from rich.color import Color, blend_rgb

    if count <= 0:
        return Text()
    c_start = Color.parse(start_hex).get_truecolor()
    c_end = Color.parse(end_hex).get_truecolor()
    t = Text()
    for i in range(count):
        factor = i / max(count - 1, 1)
        c = blend_rgb(c_start, c_end, factor)
        t.append("─", style=f"rgb({c.red},{c.green},{c.blue})")  # il-tok-1-exempt: dynamically computed RGB from Color object blend; not a hardcoded literal
    return t


_PHASE_GLYPH: dict[str, str] = {
    "idle":      "●",  # il-glyph-exempt: pre-DSR literal
    "streaming": "▶",  # il-glyph-exempt: pre-DSR literal
    "settled":   "◆",  # il-glyph-exempt: pre-DSR literal
    "error":     "⚠",  # il-glyph-exempt: pre-DSR literal
}


def _strip_leading_glyph(name: str) -> str:
    """Strip exactly one leading non-alphanumeric character plus surrounding whitespace."""
    stripped = name.lstrip()
    if stripped and not stripped[0].isalnum():
        return stripped[1:].lstrip()
    return name


class TitledRule(PulseMixin, Widget):
    """Horizontal rule with an embedded title and fading rule chars.

    Pass ``show_state=True`` on the input-rule instance to get a right-side
    state glyph (``⟳`` amber when agent/command is running, hidden when idle).
    """

    DEFAULT_CSS = """
    TitledRule {
        height: 1;
        padding: 0 2 0 0;
    }
    """

    title_text: reactive[str] = reactive("Hermes")
    progress: reactive[float] = reactive(0.0, repaint=True)

    def __init__(
        self,
        title: str | None = None,
        fade_start: str | None = None,
        fade_end: str | None = None,
        accent: str | None = None,
        title_color: str | None = None,
        show_state: bool = False,
        created_at: "Any | None" = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        # Track whether the caller supplied an explicit title; only the default
        # response_label case opts in to nameplate-driven animation, so callers
        # like ReasoningPanel(title=" ⟁ Matrix") keep their static glyph + name.
        self._auto_title: bool = title is None
        _raw_title = title or _skin_branding("response_label", "⚕ Hermes")
        self.title_text = _strip_leading_glyph(_raw_title)
        # Preserve the skin-specific brand glyph so show_state=True (input-rule) can
        # display it unchanged on the left while the right side carries phase indicators.
        _stripped = _raw_title.lstrip()
        self._brand_glyph: str = (_stripped[0] if _stripped and not _stripped[0].isalnum() else "●")  # il-glyph-exempt: pre-DSR literal
        self._fade_start = fade_start or _skin_color("rule_start", "#555555")    # il-tok-1-exempt: _skin_color fallback; skin-resolved at construction
        self._fade_end = fade_end or _skin_color("rule_end", "#2A2A2A")          # il-tok-1-exempt: _skin_color fallback; skin-resolved at construction
        self._accent = accent or _skin_color("banner_title", "#FFD700")          # il-tok-1-exempt: _skin_color fallback; skin-resolved at construction
        self._title_color = title_color or _skin_color("banner_title", "#FFD700")  # il-tok-1-exempt: _skin_color fallback; skin-resolved at construction
        self._show_state = show_state
        self._created_at = created_at  # datetime | None — shown as HH:MM when set
        self._nameplate: "Any | None" = None
        self._glyph_error: bool = False
        self._settled: bool = False
        self._settled_timer: "object | None" = None
        self._was_running: bool = False
        self._response_tok_s: float | None = None
        self._response_elapsed_s: float | None = None
        self._response_streaming: bool = False

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        if self._show_state:
            self.watch(self.app, "agent_running", self._on_state_change)
            self.watch(self.app, "command_running", self._on_state_change)
        # Wire the app-level AssistantNameplate singleton so render() picks up
        # its animated text (decrypt at startup, idle pulse/shimmer/decrypt
        # beats, active wave during agent_running). The nameplate widget
        # itself is display:none; its render() output is embedded here.
        # Only wire when the caller did not supply an explicit title — other
        # TitledRule uses (custom headings, test stubs) keep their literal text.
        if self._nameplate is None and self._auto_title:
            try:
                from hermes_cli.tui.widgets.nameplate import AssistantNameplate
                self._nameplate = self.app.query_one(AssistantNameplate)
                # Link the latest rule so the nameplate's timer also triggers
                # rule.refresh() directly. Multi-rule refresh fan-out is also
                # handled inside nameplate._advance for completeness.
                if hasattr(self._nameplate, "link_to_rule"):
                    self._nameplate.link_to_rule(self)
            except NoMatches:  # il-ex-1-exempt: nameplate widget absent in headless/test apps; static title is correct fallback
                self._nameplate = None
            except Exception:  # il-ex-1-exempt: best-effort wire-up; static title is correct fallback
                _log.debug("TitledRule on_mount: AssistantNameplate lookup failed", exc_info=True)
                self._nameplate = None

    def _compute_phase_glyph(self) -> str:
        if self._glyph_error:
            return _PHASE_GLYPH["error"]
        # Input-rule (show_state=True) already carries right-side phase indicators
        # (▶▶▶ sweep or ⟳ spinner). Its left-side glyph is the skin brand identity;
        # only swap it out on error. Response headers (show_state=False) use full
        # phase cycle since they have no right-side state display.
        if self._show_state:
            return self._brand_glyph
        if getattr(self.app, "agent_running", False):
            return _PHASE_GLYPH["streaming"]
        if self._settled:
            return _PHASE_GLYPH["settled"]
        return _PHASE_GLYPH["idle"]

    def _compute_phase_color(self, v: dict[str, str]) -> str:
        """Return phase-keyed glyph color for show_state=True (footer) instances only."""
        if self._glyph_error:
            return v.get("status-error-color", "#EF5350")   # il-tok-1-exempt: CVARS default fallback
        if getattr(self.app, "agent_running", False):
            return v.get("rule-streaming-color", v.get("primary", "#5f87d7"))   # il-tok-1-exempt: CVARS default fallback
        if self._settled:
            return v.get("rule-settled-color", v.get("primary-darken-3", "#4a7aaa"))   # il-tok-1-exempt: CVARS default fallback
        return v.get("brand-glyph-color", v.get("primary-darken-3", _CVARS["brand-glyph-color"]))

    def _clear_settled(self) -> None:
        self._settled = False
        self._settled_timer = None
        self.refresh()

    def _on_state_change(self, _value: object = None) -> None:
        now_running = (
            getattr(self.app, "agent_running", False)
            or getattr(self.app, "command_running", False)
        )
        was_running = self._was_running
        if now_running:
            self._settled = False
            self._pulse_start()
        elif was_running and not now_running:
            self._pulse_stop()
            self._settled = True
            if self._settled_timer is not None:
                try:
                    self._settled_timer.stop()
                except Exception:
                    _log.debug("TitledRule: settled timer stop failed", exc_info=True)
            self._settled_timer = self.set_timer(2.0, self._clear_settled)  # il-timer-exempt: stored in handle; stopped before re-arming
        else:
            self._pulse_stop()
        self._was_running = now_running
        self.refresh()

    def set_error(self, is_error: bool) -> None:
        """Set error state — hard red glyph, no animation."""
        self._glyph_error = is_error
        if is_error:
            self._pulse_stop()
        self.refresh()

    def set_response_metrics(
        self,
        *,
        tok_s: float | None = None,
        elapsed_s: float | None = None,
        streaming: bool = False,
    ) -> None:
        """Update per-response header metrics shown left of timestamp."""
        self._response_tok_s = tok_s if tok_s and tok_s > 0 else None
        if elapsed_s is not None:
            self._response_elapsed_s = elapsed_s
        self._response_streaming = streaming
        self.refresh()

    def _response_metrics_text(self) -> str:
        if self._show_state:
            return ""
        parts: list[str] = []
        if self._response_tok_s is not None:
            parts.append(f"{self._response_tok_s:.0f} tok/s")
        elif self._response_streaming:
            from hermes_cli.tui.body_renderers import GLYPH_NO_DATA  # avoid circular at module init
            parts.append(f"{GLYPH_NO_DATA} tok/s")
        if self._response_elapsed_s is not None:
            parts.append(_format_elapsed_compact(self._response_elapsed_s))
        return " · ".join(parts)

    def _live_colors(self) -> tuple[str, str, str, str]:
        """Read rule colours from CSS variables for hot-reload support.

        Returns (fade_start, fade_end, accent, title_color). Falls back to
        the instance variables set at construction time so pre-mount renders
        (e.g. during test setup) are safe.
        """
        try:
            v = self.app.get_css_variables()
            # rule-bg-color is the foreground colour the gradient fades *to* —
            # it should match the app background so the rule "disappears" at the
            # right edge.  Fall through to app-bg if rule-bg-color is not
            # explicitly overridden in the skin.
            fade_end = v.get("rule-bg-color") or v.get("app-bg", self._fade_end)
            return (
                v.get("rule-dim-color",        self._fade_start),
                fade_end,
                v.get("rule-accent-color",     self._accent),
                v.get("rule-accent-color",     self._title_color),
            )
        except Exception:  # il-ex-1-exempt: swallow
            # fade/accent lookup failed; return cached fallback values
            return self._fade_start, self._fade_end, self._accent, self._title_color

    def render(self) -> RenderResult:
        if self.progress >= 0.5:
            return self._render_progress_bar()
        return self._render_normal()

    def _rule_width(self) -> int:
        """Return render width accounting for OutputPanel scrollbar column."""
        w = self.size.width
        try:
            from hermes_cli.tui.widgets.output_panel import OutputPanel
            op = self.app.query_one(OutputPanel)
            w = min(w, op.scrollable_content_region.width)
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # banner color lookup failed; skip colour update
            pass
        return max(1, w)

    def _render_normal(self) -> RenderResult:
        fade_start, fade_end, accent, title_color = self._live_colors()
        w = self._rule_width()
        title = self.title_text  # glyph already stripped by _strip_leading_glyph in __init__

        # Determine glyph color: error → hard red; running → pulse; idle → brand-glyph-color
        # brand-glyph-color gives skins a dedicated var for the ⟁/⚕ glyph,
        # independent of the title text color and the pulse active color.
        v = {}
        try:
            v = self.app.get_css_variables()
            glyph_idle = v.get("brand-glyph-color", v.get("primary-darken-3", _CVARS["brand-glyph-color"]))
            glyph_active = v.get("primary", _skin_color("banner_title", "#5f87d7"))   # il-tok-1-exempt: _skin_color fallback; skin-resolved from css_vars
            glyph_err = v.get("status-error-color", "#EF5350")   # il-tok-1-exempt: CVARS default fallback
        except Exception:  # il-ex-1-exempt: swallow
            # SkinColors lookup failed; use hardcoded gold fallback
            glyph_idle = _skin_color("banner_title", "#FFD700")    # il-tok-1-exempt: exception-path fallback only
            glyph_active = _skin_color("banner_title", "#5f87d7")  # il-tok-1-exempt: exception-path fallback only
            glyph_err = "#EF5350"   # il-tok-1-exempt: exception-path fallback only
        meta_color = v.get("foreground", "#aaaaaa")   # il-tok-1-exempt: foreground CSS fallback; no CVARS equivalent

        if self._glyph_error:
            glyph_color = glyph_err
        elif self._pulse_t > 0:
            glyph_color = lerp_color(glyph_idle, glyph_active, self._pulse_t)
        else:
            glyph_color = glyph_idle

        if self._show_state:
            glyph_color = self._compute_phase_color(v)

        # Right-side state glyph — only on instances with show_state=True.
        # agent_running  → 3 staggered ▶ triangles with ease fade-in/out
        # command_running (no agent) → ⟳ spinner
        state_suffix = Text()
        if self._show_state and not self._glyph_error:
            agent_running = getattr(self.app, "agent_running", False)
            cmd_running = getattr(self.app, "command_running", False)
            warn_color = v.get("status-warn-color", "#FFA726")   # il-tok-1-exempt: CVARS default fallback
            dim_color = v.get("primary-darken-3", glyph_idle)
            if agent_running:
                state_suffix = Text(" live ")
                # Marquee sweep L→R with trailing fade: a bright head walks
                # positions 0..N-1 (N>3 leaves a dark gap between sweeps); each
                # triangle's brightness = 1 - dist_behind_head / trail_len.
                N = 5
                period_ticks = 30
                trail_len = 2.0
                head = (self._pulse_tick / period_ticks) * N
                for i in (0, 1, 2):
                    d = (head - i) % N  # forward distance from triangle to head (positions head has passed)
                    t = max(0.0, 1.0 - d / trail_len)
                    t = ease_out_cubic(t)
                    state_suffix.append("▶", style=lerp_color(dim_color, warn_color, t))  # il-glyph-exempt: pre-DSR literal
            elif cmd_running:
                state_suffix = Text(" ⟳", style=warn_color)

        # Right-side timestamp — HH:MM when created_at is set (response rules only)
        ts_text = ""
        if self._created_at is not None and not self._show_state:
            try:
                ts_text = self._created_at.strftime("%H:%M")
            except Exception:  # il-ex-1-exempt: swallow
                # best-effort render hook; widget may be absent
                ts_text = ""
        metrics_text = self._response_metrics_text()
        # Compute fill width: total minus every rendered segment.
        # render appends: f" {metrics}" and f" · {ts}" directly after the fill.
        _np_text = self._nameplate.render() if self._nameplate is not None else None
        if _np_text is not None:
            # glyph(1) + space(1) + animated name + space(1)
            title_w = 2 + _np_text.cell_len + 1
        else:
            # glyph(1) + space(1) + name + space(1)
            title_w = 2 + len(title) + 1
        fill = w - title_w
        fill -= state_suffix.cell_len
        if metrics_text:
            fill -= 1 + len(metrics_text)          # leading " "
        if ts_text:
            fill -= 3 + len(ts_text)               # leading " · "
        right = max(0, fill)
        glyph = self._compute_phase_glyph()
        t = Text()
        t.append(glyph, style=f"bold {glyph_color}")
        if _np_text is not None:
            t.append(" ")
            t.append_text(_np_text)
            t.append(" ")
        else:
            t.append(f" {title} ", style=f"{title_color}")
        # Right fill: fade out (start → end), then optional timestamp + state glyph
        t.append_text(_fade_rule(right, fade_start, fade_end))
        if metrics_text:
            t.append(f" {metrics_text}", style=meta_color)
        if ts_text:
            t.append(f" · {ts_text}", style=meta_color)
        t.append_text(state_suffix)
        return t

    def _render_progress_bar(self) -> RenderResult:
        fade_start, fade_end, accent, _title_color = self._live_colors()
        width = self._rule_width()
        filled = int(width * self.progress)
        if self.progress >= 0.9:
            bar_color = _skin_color("error_color", "#E06C75")    # il-tok-1-exempt: _skin_color fallback; skin-resolved at call site
        elif self.progress >= 0.75:
            bar_color = _skin_color("warning_color", "#FFA726")  # il-tok-1-exempt: _skin_color fallback; skin-resolved at call site
        else:
            bar_color = _skin_color("caution_color", "#FFBF00")  # il-tok-1-exempt: _skin_color fallback; skin-resolved at call site
        empty_color = fade_start  # use live-reloaded dim colour
        t = Text()
        t.append("━" * filled, style=bar_color)
        t.append("─" * (width - filled), style=empty_color)
        return t


class PlainRule(Widget):
    """Plain horizontal rule that fades out."""

    DEFAULT_CSS = """
    PlainRule {
        height: 1;
    }
    """

    def __init__(
        self,
        fade_start: str | None = None,
        fade_end: str | None = None,
        max_width: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._fade_start = fade_start or _skin_color("rule_start", "#555555")  # il-tok-1-exempt: _skin_color fallback; skin-resolved at construction
        self._fade_end = fade_end or _skin_color("rule_end", "#2A2A2A")        # il-tok-1-exempt: _skin_color fallback; skin-resolved at construction
        self._max_width = max_width

    def render(self) -> RenderResult:
        w = self.size.width
        try:
            from hermes_cli.tui.widgets.output_panel import OutputPanel
            op = self.app.query_one(OutputPanel)
            w = min(w, op.scrollable_content_region.width)
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # best-effort render hook; widget may be absent
            pass
        if self._max_width:
            w = min(w, self._max_width)
        w = max(1, w)
        fade_start = self._fade_start
        fade_end = self._fade_end
        try:
            v = self.app.get_css_variables()
            fade_start = v.get("rule-dim-color", fade_start)
            # Same fallback chain as TitledRule: rule-bg-color → app-bg → default
            fade_end = v.get("rule-bg-color") or v.get("app-bg", fade_end)
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # best-effort render hook; widget may be absent
            pass
        return _fade_rule(w, fade_start, fade_end)




# ---------------------------------------------------------------------------
# Re-exports for backward compatibility
# ---------------------------------------------------------------------------

from hermes_cli.tui.widgets.code_blocks import CodeBlockFooter, StreamingCodeBlock  # noqa: F401, E402
from hermes_cli.tui.widgets.inline_media import InlineImage, InlineThumbnail, InlineImageBar  # noqa: F401, E402

def __getattr__(name: str) -> Any:
    # Prose subclasses CopyableRichLog, so defer its compatibility exports.
    if name in {"InlineProseLog", "MathBlockWidget"}:
        from hermes_cli.tui.widgets import prose

        value = getattr(prose, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
