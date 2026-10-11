"""Message display classes for the Hermes TUI.

Contains: MessagePanel, ThinkingWidget, _EchoBullet, UserMessagePanel, ReasoningPanel.
"""

from __future__ import annotations

import datetime
import itertools
import logging
import threading
import time as _time
from typing import TYPE_CHECKING, Any

_log = logging.getLogger(__name__)

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.app import ComposeResult, RenderResult
from textual.css.query import NoMatches
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Static

from hermes_cli.tui.animation import PulseMixin, lerp_color
from hermes_cli.tui.constants import GLYPH_CHEVRON
from .renderers import (
    CopyableBlock,
    CopyableRichLog,
    TitledRule,
)
from .utils import _boost_layout_caches

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp


# ThinkingWidget has been migrated to hermes_cli/tui/widgets/thinking.py
from hermes_cli.tui.widgets.thinking import ThinkingWidget  # noqa: F401


class ReasoningPanel(Widget):
    """Collapsible reasoning display with left gutter marker.

    Hidden by default via CSS ``display: none``. Toggled visible via the
    ``visible`` CSS class when reasoning output arrives. Each committed
    line is rendered in dim italic text, with the gutter supplied by CSS.

    After ``close_box()`` is called, clicking anywhere on the panel toggles
    the body between expanded and collapsed states.
    """

    # il-glyph-exempt: pre-DSR literal
    DEFAULT_CSS = """
    ReasoningPanel {
        display: none;
        height: auto;
        margin: 0;              /* was: 0 2; LP-GUTTER-3: margin removed, rail owns col 0 */
        padding: 0 1;           /* new: rail compensation, text → col 2 */
    }
    ReasoningPanel.visible {
        display: block;
    }
    ReasoningPanel #reasoning-collapsed {
        background: $primary 5%;
        padding: 0;             /* was: 0 1; parent padding-left:1 already applied */
        height: 1;
        display: none;
    }
    ReasoningPanel.--closeable.--collapsed #reasoning-collapsed {
        display: block;
    }
    ReasoningPanel.--closeable:hover {
        background: $accent 5%;
    }
    """
    _content_type: str = "reasoning"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        _boost_layout_caches(self)
        from hermes_cli.tui.widgets.prose import InlineProseLog
        self._reasoning_log = InlineProseLog(markup=False, highlight=False, wrap=True, id="reasoning-log")
        self._reasoning_logs = [self._reasoning_log]
        self._live_line = Static("", id="reasoning-live")
        self._collapsed_stub = Static("", id="reasoning-collapsed")
        self._live_buf = ""
        self._plain_lines: list[str] = []
        self._is_closed: bool = False
        self._body_collapsed: bool = False
        self._reasoning_engine = None  # set in on_mount when MARKDOWN_ENABLED

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        from hermes_cli.tui.response_flow import MARKDOWN_ENABLED, ReasoningFlowEngine
        if MARKDOWN_ENABLED:
            engine = ReasoningFlowEngine(panel=self)
            engine._skin_vars = self.app.get_css_variables()
            engine._pygments_theme = engine._skin_vars.get("preview-syntax-theme", "monokai")
            self._reasoning_engine = engine

    def on_unmount(self) -> None:
        # il-super-chain-1-exempt: leaf widget; parent Widget has no on_unmount
        _super_unmount = getattr(super(), "on_unmount", None)
        if callable(_super_unmount):
            _super_unmount()
        engine = self._reasoning_engine
        if engine is not None:
            teardown = getattr(engine, "teardown", None)
            if callable(teardown):
                try:
                    teardown()
                except Exception:
                    _log.debug("ReasoningFlowEngine.teardown failed", exc_info=True)
            self._reasoning_engine = None

    def compose(self) -> ComposeResult:
        yield self._collapsed_stub
        yield self._reasoning_log
        yield self._live_line

    def current_prose_log(self) -> CopyableRichLog:
        """Return the prose section after the most recent reasoning code block."""
        return self._reasoning_log

    def _mount_reasoning_code_block(self, block: Widget) -> None:
        """Mount code and a new prose section in stream order."""
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = InlineProseLog(markup=False, highlight=False, wrap=True)
        log.set_streaming(True)
        self.mount(block, log, before=self._live_line)
        self._reasoning_logs.append(log)
        self._reasoning_log = log
        _log.debug("[REASONING-SECTION] sections=%d", len(self._reasoning_logs))

    def _gutter_line(self, content: str) -> Text:
        """Build a dim italic line for the reasoning log.

        The left gutter marker is rendered as a CSS ``border-left: vkey`` on
        the whole ``ReasoningPanel``, so it appears on every visual row of a
        wrapped line — not just the first row (which was the bug with the old
        text-prepended ``▌`` approach).
        """
        return Text(content, style="dim italic")

    def _update_collapsed_stub(self) -> None:
        """Rebuild the one-line collapsed summary using shared ToolHeader segment anatomy."""
        from hermes_cli.tui.tool_panel.layout_resolver import default_resolver, DensityTier as _DT
        from hermes_cli.tui.widgets.utils import _nf_or_text
        n = len(self._plain_lines)
        gutter = Text("  ┊ ", style="dim")
        icon_glyph = _nf_or_text("", "[R]", app=self.app)
        icon = Text(f" {icon_glyph}", style="dim")
        label = Text(" Reasoning", style="bold")
        segments: list[tuple[str, Text]] = [
            ("linecount", Text(f"  {n}L", style="dim")),
            ("chevron",   Text(f"  {GLYPH_CHEVRON}", style="dim")),
        ]
        w = self.size.width or 80
        budget = max(0, w - 4 - 2 - len(" Reasoning") - 2)
        trimmed = default_resolver().trim_header_tail(segments, budget, _DT.DEFAULT)
        tail = Text()
        for _, seg in trimmed:
            tail.append_text(seg)
        t = Text()
        t.append_text(gutter)
        t.append_text(icon)
        t.append_text(label)
        t.append_text(tail)
        self._collapsed_stub.update(t)

    def _sync_collapsed_state(self) -> None:
        for child in self.children:
            if child is not self._collapsed_stub and child is not self._live_line:
                child.styles.display = "none" if self._body_collapsed else "block"
        self.set_class(self._body_collapsed, "--collapsed")
        if self._body_collapsed:
            self._update_collapsed_stub()

    def on_click(self, event: Any | None = None) -> None:
        """Toggle body visibility after streaming completes."""
        if not self._is_closed:
            return
        if event is not None and getattr(event, "button", 1) != 1:
            return
        if event is not None:
            event.prevent_default()
        self._body_collapsed = not self._body_collapsed
        self._sync_collapsed_state()

    def open_box(self, title: str) -> None:
        """Show the reasoning panel."""
        # Note: previously deactivated any active ThinkingWidget here under
        # the D10 "spatial handoff" rationale. That made the widget vanish
        # at the first reasoning/tool-call boundary and never come back
        # within the same turn, which users found jarring. Keep the
        # ThinkingWidget alive across reasoning + tool calls; the streaming
        # path (services/io.py) still deactivates it when prose tokens
        # start arriving for the user-visible response.
        has_content = bool(self._plain_lines or self._live_buf or len(self._reasoning_logs) > 1)
        # Only clear the log if no content committed yet.
        # Guard prevents wiping content when open_box fires after early deltas (race).
        if not has_content:
            self._reasoning_log.clear()
        self._is_closed = False
        self._body_collapsed = False
        if not has_content:
            self._live_line.styles.display = "none"
            self._live_line.update("")
        self.remove_class("--closeable")
        self.remove_class("--collapsed")
        self._sync_collapsed_state()
        self.add_class("visible")
        if self._reasoning_engine is not None and not has_content:
            from agent.rich_output import StreamingBlockBuffer
            self._reasoning_engine._block_buf = StreamingBlockBuffer()
            self._reasoning_engine._state = "NORMAL"
            self._reasoning_engine._active_block = None
            self._reasoning_engine._pending_code_intro = False
            self._reasoning_engine._list_cont_indent = ""
            self._reasoning_engine._fence_char = "`"
            self._reasoning_engine._fence_depth = 3
        # Gate reflow so it does not fire while reasoning tokens are arriving (REFLOW-M1)
        self._reasoning_log.set_streaming(True)
        # Force a layout refresh so the RichLog receives a Resize event and
        # sets _size_known=True, enabling deferred writes to be committed.
        self.call_after_refresh(self.refresh, layout=True)

    def append_delta(self, text: str) -> None:
        """Append a reasoning text delta, streaming character-by-character.

        Buffers partial lines and commits on newlines so the RichLog
        shows complete lines while still updating in real-time.
        Each committed line gets dim italic styling (via engine or gutter fallback).
        """
        # Ensure panel stays visible even if open_box raced with first delta
        self.add_class("visible")
        self._live_buf += text
        engine = self._reasoning_engine
        if engine is not None:
            reason = None
            if engine._detached:
                reason = "detached engine would discard incoming reasoning"
            elif engine._panel is not self:
                reason = "engine belongs to another reasoning panel"
            elif engine._tracked_prose_log is not self._reasoning_log:
                reason = "engine targets a stale prose section"
            if reason is not None:
                message = f"ReasoningPanel.append_delta: {reason}"
                _log.error(
                    "%s owner=%s thread=%s state=%s incoming_chars=%d buffered_chars=%d sections=%d",
                    message, type(engine).__name__, threading.current_thread().name,
                    engine._state, len(text), len(self._live_buf), len(self._reasoning_logs),
                    stack_info=True,
                )
                raise RuntimeError(message)
        while "\n" in self._live_buf:
            line, self._live_buf = self._live_buf.split("\n", 1)
            if self._reasoning_engine is not None:
                self._reasoning_engine.process_line(line)
                _log.debug(
                    "reasoning commit line=%r plain_lines=%d log_rows=%d log_h=%d deferred=%d",
                    line[:60], len(self._plain_lines), len(self._reasoning_log.lines),
                    self._reasoning_log.size.height, len(self._reasoning_log._deferred_renders),
                )
            else:
                self._reasoning_log.write(self._gutter_line(line), expand=True)
                self._plain_lines.append(line)
        if self._reasoning_log._deferred_renders:
            self.call_after_refresh(self.refresh, layout=True)
        if self._live_buf:
            self._live_line.update(self._gutter_line(self._live_buf))
            self._live_line.styles.display = "block"
        else:
            self._live_line.styles.display = "none"
            self._live_line.update("")
        if self._reasoning_log._deferred_renders:
            self.refresh(layout=True)
        else:
            self.refresh()

    def close_box(self) -> None:
        """Flush remaining buffer and activate collapse affordance."""
        buf = self._live_buf
        self._live_buf = ""
        # Hide live line BEFORE writing buf to the log — prevents a render
        # frame where both _live_line and _reasoning_log show the same content.
        self._live_line.styles.display = "none"
        self._live_line.update("")
        if buf:
            if self._reasoning_engine is not None:
                self._reasoning_engine.process_line(buf)
                self._reasoning_engine.flush()
            else:
                self._reasoning_log.write(self._gutter_line(buf), expand=True)
                self._plain_lines.append(buf)
        elif self._reasoning_engine is not None:
            self._reasoning_engine.flush()
        if self._reasoning_log._deferred_renders:
            self.call_after_refresh(self.refresh, layout=True)
        self._is_closed = True
        self.add_class("visible")
        self.add_class("--closeable")
        self._sync_collapsed_state()
        # Release reflow gate — reasoning stream is complete (REFLOW-M1)
        for log in self._reasoning_logs:
            log.set_streaming(False)
        # Don't remove "visible" — reasoning stays shown as part of the
        # message so it isn't lost when tool output or the next response
        # pushes new content into the same MessagePanel.


class MessagePanel(Widget):
    """Owns all assistant-turn content blocks for one message."""

    DEFAULT_CSS = """
    MessagePanel {
        height: auto;
    }
    MessagePanel RichLog {
        height: auto;
        overflow-y: hidden;
        overflow-x: hidden;
    }
    MessagePanel TitledRule {
        display: none;
    }
    MessagePanel TitledRule.visible {
        display: block;
    }
    """

    # H18: thread-safe instance ID generator; each next() call is atomic under the lock.
    _msg_id_counter: itertools.count = itertools.count(1)
    _msg_id_lock: threading.Lock = threading.Lock()

    @classmethod
    def _msg_counter_next(cls) -> int:
        """Return next unique message ID, safe for concurrent construction."""
        with cls._msg_id_lock:
            return next(cls._msg_id_counter)

    def __init__(self, user_text: str = "", show_header: bool = True, **kwargs: Any) -> None:
        import datetime as _dt
        super().__init__(**kwargs)
        _boost_layout_caches(self, box_model_maxsize=256, arrangement_maxsize=32)
        self._msg_id = MessagePanel._msg_counter_next()
        self._show_header = show_header
        self._created_at = _dt.datetime.now()
        self._response_rule = TitledRule(
            id=f"response-rule-{self._msg_id}",
            created_at=self._created_at,
        )
        self._response_block = CopyableBlock(
            id=f"response-block-{self._msg_id}",
            _log_id=f"response-{self._msg_id}",
        )
        self._prose_blocks: list[CopyableBlock] = [self._response_block]
        self._thinking_blocks: list[ReasoningPanel] = []
        self._active_thinking_block: ReasoningPanel | None = None
        self._active_prose_block: CopyableBlock = self._response_block
        self._user_text: str = user_text
        self._response_engine: "Any | None" = None   # ResponseFlowEngine, set in on_mount
        self._carry_pending: "str | None" = None    # setext line migrated from prev panel
        self._carry_partial: "str | None" = None    # partial chunk (no \n) migrated from prev engine
        self._last_file_tool_block: "Any | None" = None   # tracks most-recent file-tool STB for diff connector
        self._adj_anchors: dict = {}
        self._subagent_panels: dict[str, Any] = {}
        self._child_buffer: dict[str, list] = {}
        self._flush_scheduled: set[str] = set()
        self._raw_text: str = ""
        # Path-level dedup at the mount site: defense-in-depth so the same image
        # cannot be mounted twice regardless of engine-level dedup state. The
        # engine's _emitted_media_urls handles most cases, but a re-attach or a
        # path normalisation mismatch (relative vs absolute) would otherwise let
        # the same chart render twice in the prose section.
        self._mounted_media_paths: set[str] = set()

    def _finish_fade(self) -> None:
        """Stub kept for API compatibility — fade handled by CSS transition on --entering class."""

    def compose(self) -> ComposeResult:
        yield self._response_rule
        yield self._response_block

    def show_response_rule(self) -> None:
        """Show the response title rule (called when first content arrives)."""
        if not self._show_header:
            return
        self._response_rule.add_class("visible")
        # Trigger a metrics refresh so header shows tok/s immediately
        try:
            self.app._refresh_live_response_metrics()
        except Exception:
            _log.exception("metric refresh failed in show_response_rule")

    def set_response_metrics(
        self,
        *,
        tok_s: float | None = None,
        elapsed_s: float | None = None,
        streaming: bool = False,
    ) -> None:
        """Update right-side response metrics on this turn's header."""
        self._response_rule.set_response_metrics(
            tok_s=tok_s,
            elapsed_s=elapsed_s,
            streaming=streaming,
        )

    @property
    def reasoning(self) -> ReasoningPanel:
        if self._active_thinking_block is not None:
            return self._active_thinking_block
        if self._thinking_blocks:
            return self._thinking_blocks[-1]
        rp = ReasoningPanel(id=f"reasoning-{self._msg_id}-1")
        self._thinking_blocks.append(rp)
        self._mount_nonprose_block(rp)
        return rp

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount to chain (on_unmount below calls super)
    def on_mount(self) -> None:
        """Lazy engine init — panel.app is guaranteed available at mount time."""
        if getattr(getattr(self.app, "_svc_transcript", None), "enabled", False):
            self._raw_text = ""
        for block in self._thinking_blocks:
            if block.parent is None:
                self._mount_nonprose_block(block)
        from hermes_cli.tui.response_flow import MARKDOWN_ENABLED, ResponseFlowEngine
        self._response_engine = (
            ResponseFlowEngine(panel=self) if MARKDOWN_ENABLED else None
        )
        if self._response_engine is not None:
            mount_media = getattr(self.app, "_mount_inline_media_widget", None)
            if mount_media is not None:
                self._response_engine._mount_media_callback = mount_media
            # Wire inline-split callback so MEDIA: image lines are mounted adjacent
            # to their prose position rather than appended after the whole message.
            engine = self._response_engine
            mp = self
            def _do_inline_media(path: str) -> None:
                try:
                    new_log = mp.insert_inline_media(path)
                except Exception:
                    _log.warning("insert_inline_media failed: path=%s", path, exc_info=True)
                    return
                # Mirror _sync_prose_log switch (response_flow.py:1649-1676):
                # CHR-1: snapshot frozen reflow so old segment can self-reflow on resize.
                old_log = engine._prose_log
                if (engine._hr_logical_indices or engine._footnote_divider_indices) and not getattr(old_log, "_inline_lines", None):
                    from hermes_cli.tui.response_flow import _FrozenReflowState
                    old_log._frozen_reflow = _FrozenReflowState(  # type: ignore[attr-defined]
                        engine._log_texts,
                        engine._log_plains,
                        engine._hr_logical_indices,
                        engine._footnote_divider_indices,
                    )
                # Reset tracking state BEFORE pointing at new log.
                # _reset_log_state preserves engine/turn-relative state (ring,
                # media, SCP-2 baseline) by design — see its docstring.
                engine._reset_log_state()
                # Clear old backref, point engine at new log.
                if getattr(old_log, "_response_engine", None) is engine:
                    old_log._response_engine = None
                engine._tracked_prose_log = new_log
                engine._prose_log = new_log
                # Arm new backref and streaming guard.
                new_log._response_engine = engine  # type: ignore[attr-defined]
                if hasattr(new_log, "set_streaming"):
                    new_log.set_streaming(True)
            engine._inline_media_callback = _do_inline_media
            if self._carry_pending is not None:
                _log.debug(
                    "MessagePanel.on_mount: replaying carry_pending=%r", self._carry_pending
                )
                try:
                    self._response_engine.process_line(self._carry_pending)
                except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                    # widget absent during update; skip gracefully
                    pass
                self._carry_pending = None
            if self._carry_partial is not None:
                _log.debug(
                    "MessagePanel.on_mount: replaying carry_partial=%r", self._carry_partial
                )
                try:
                    self._response_engine.feed(self._carry_partial)
                except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                    # widget absent during refresh; skip gracefully
                    pass
                self._carry_partial = None
            # EOPD-1 follow-up: drain LiveLineWidget._pre_engine_lines on engine
            # attach. Without this, lines committed before the engine was ready
            # remain buffered until the next chunk triggers a drain — which
            # never happens if the stream stops after the first chunk (e.g.
            # single-chunk auto-create test path).
            try:
                from hermes_cli.tui.widgets.renderers import LiveLineWidget
                live = self.app.query_one(LiveLineWidget)
                pe_buf = getattr(live, "_pre_engine_lines", None)
                if pe_buf:
                    for buffered in pe_buf:
                        try:
                            self._response_engine.process_line(buffered)
                        except Exception:  # il-ex-1-exempt: swallow, replay best-effort
                            pass
                    pe_buf.clear()
                    try:
                        self._response_engine.flush()
                    except Exception:  # il-ex-1-exempt: swallow, replay best-effort
                        pass
            except NoMatches:  # il-ex-1-exempt: detached; LiveLineWidget absent in some test harnesses
                pass
        # Signal cli.py that the engine is ready — streaming may now start.
        try:
            ev = getattr(self.app, "_panel_ready_event", None)
            if ev is not None:
                self.app._panel_ready_event = None
                _t0 = getattr(self.app, "_mount_start_monotonic", 0.0)
                if _t0 > 0.0:
                    _panels_ms = (_time.monotonic() - _t0) * 1000.0
                    _log.debug("[STARTUP] panels_ready_ms=%.1f", _panels_ms)
                ev.set()
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # widget absent during refresh; skip gracefully
            pass
        # STR-2: notify OutputPanel of new content arrival for badge counting.
        try:
            from hermes_cli.tui.widgets.output_panel import OutputPanel
            op = self.app.query_one(OutputPanel)
            op._increment_anchored_pending_count()
        except NoMatches:
            pass  # il-ex-1-exempt: OutputPanel not yet mounted; safe to skip
        except Exception:
            _log.warning("message_panel: badge increment failed", exc_info=True)

    def on_unmount(self) -> None:
        """TDB-E E-7: release ResponseFlowEngine strong refs before parent teardown."""
        engine = getattr(self, "_response_engine", None)
        if engine is not None:
            try:
                engine.teardown()
            except Exception:
                _log.debug("MessagePanel.on_unmount: engine teardown failed", exc_info=True)
        parent_fn = getattr(super(), "on_unmount", None)
        if callable(parent_fn):
            parent_fn()

    @property
    def response_log(self) -> CopyableRichLog:
        return self._response_block.log

    def current_prose_log(self) -> CopyableRichLog:
        return self.ensure_prose_block().log

    def _has_any_prose_content(self) -> bool:
        return any(block.log._plain_lines for block in self._prose_blocks)

    def _maybe_insert_type_gap(self, block: Widget) -> None:
        """Insert a spacer line if the previous sibling is a different content type."""
        if not self.children:
            return
        prev = self.children[-1]
        # Skip non-content children (TitledRule, hidden separators, etc.)
        prev_type = getattr(prev, "_content_type", None)
        if prev_type is None:
            return
        new_type = getattr(block, "_content_type", None)
        if new_type is None or new_type == prev_type:
            return
        spacer = Static("")
        spacer.styles.height = 1
        spacer.styles.min_height = 1
        self.mount(spacer)

    def _mount_nonprose_block(self, block: Widget, parent_tool_call_id: "str | None" = None) -> None:
        """Mount a non-prose block in timeline order.

        If parent_tool_call_id is set, mount as a child of the corresponding SubAgentPanel.
        """
        if not self.is_attached:
            return
        if parent_tool_call_id is not None:
            parent = self._subagent_panels.get(parent_tool_call_id)
            if parent is not None:
                parent.add_child_panel(block)
                return
            # Race: child arrives before parent — buffer
            self._child_buffer.setdefault(parent_tool_call_id, []).append(block)
            if parent_tool_call_id not in self._flush_scheduled:
                self._flush_scheduled.add(parent_tool_call_id)
                self.call_after_refresh(self._flush_child_buffer, parent_tool_call_id)
            return
        # Top-level path
        try:
            from hermes_cli.tui.tool_group import _maybe_start_group
            _maybe_start_group(self, block)
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # CSS variable lookup failed; use default colour
            pass
        if (
            self._response_block.parent is self
            and self.children
            and self.children[-1] is self._response_block
            and not self._has_any_prose_content()
        ):
            # Bootstrap: mount before response_block, then add type gap
            # between the new block and response_block if types differ.
            self.mount(block, before=self._response_block)
            block_type = getattr(block, "_content_type", None)
            resp_type = getattr(self._response_block, "_content_type", None)
            if block_type and resp_type and block_type != resp_type:
                spacer = Static("")
                spacer.styles.height = 1
                spacer.styles.min_height = 1
                self.mount(spacer, before=self._response_block)
        else:
            self._maybe_insert_type_gap(block)
            self.mount(block)

    def _flush_child_buffer(self, parent_tool_call_id: str) -> None:
        self._flush_scheduled.discard(parent_tool_call_id)
        children = self._child_buffer.pop(parent_tool_call_id, [])
        parent = self._subagent_panels.get(parent_tool_call_id)
        if parent is None:
            for child in children:
                self._mount_nonprose_block(child, parent_tool_call_id=None)
            return
        for child in children:
            parent.add_child_panel(child)

    def ensure_prose_block(self) -> CopyableBlock:
        """Return the current prose destination, creating a trailing block if needed."""
        active = self._active_prose_block
        if active is self._response_block and active.parent is None:
            return active
        if active.parent is self and self.children and self.children[-1] is active:
            return active

        new_prose = CopyableBlock(
            id=f"prose-{self._msg_id}-{len(self._prose_blocks)}",
            _log_id=f"prose-log-{self._msg_id}-{len(self._prose_blocks)}",
        )
        self._maybe_insert_type_gap(new_prose)
        self.mount(new_prose)
        self._prose_blocks.append(new_prose)
        self._active_prose_block = new_prose
        return new_prose

    def insert_inline_media(self, image_path: str) -> "CopyableRichLog":
        """Mount image + new trailing prose block inline; return the new block's log.

        The caller (ResponseFlowEngine via _inline_media_callback) must redirect
        _prose_log to the returned log so subsequent prose writes go to the new block.
        """
        from hermes_cli.tui.widgets.inline_media import InlineImage
        # Normalise so relative vs absolute paths for the same file don't both mount.
        try:
            from pathlib import Path as _Path
            norm = str(_Path(image_path).resolve())
        except Exception:  # il-ex-1-exempt: best-effort path resolve; fall back to raw path for dedup key
            norm = image_path
        mounted = getattr(self, "_mounted_media_paths", None)
        if mounted is None:
            mounted = set()
            self._mounted_media_paths = mounted
        if norm in mounted:
            _log.debug("insert_inline_media: skipping duplicate path=%s", image_path)
            return self._active_prose_block.log
        mounted.add(norm)
        img = InlineImage(image=image_path, max_rows=24)
        self.mount(img)
        new_block = CopyableBlock(
            id=f"prose-{self._msg_id}-{len(self._prose_blocks)}",
            _log_id=f"prose-log-{self._msg_id}-{len(self._prose_blocks)}",
        )
        self._prose_blocks.append(new_block)
        self._active_prose_block = new_block
        self.mount(new_block)
        return new_block.log

    def open_thinking_block(self, title: str = "Reasoning") -> ReasoningPanel:
        """Open a new thinking block for this message."""
        if self._active_thinking_block is not None:
            self._active_thinking_block.close_box()
            self._active_thinking_block = None

        prev = self._thinking_blocks[-1] if self._thinking_blocks else None
        if (
            prev is not None
            and prev.parent is self
            and len(prev._reasoning_logs) == 1
            and not prev._plain_lines
            and not prev._live_buf
            and not prev._reasoning_log.lines
        ):
            block = prev
        else:
            block = ReasoningPanel(
                id=f"reasoning-{self._msg_id}-{len(self._thinking_blocks) + 1}"
            )
            self._thinking_blocks.append(block)
            self._mount_nonprose_block(block)
        self._active_thinking_block = block
        block.open_box(title)
        if _log.isEnabledFor(logging.DEBUG):
            _log.debug(
                "MessagePanel.open_thinking_block: msg_id=%s block_id=%s",
                self._msg_id, getattr(block, "id", None),
            )
        return block

    def append_thinking(self, delta: str) -> None:
        if not delta:
            return
        block = self._active_thinking_block or self.open_thinking_block("Reasoning")
        block.append_delta(delta)

    def close_thinking_block(self) -> None:
        block = self._active_thinking_block
        if block is None:
            return
        block.close_box()
        self._active_thinking_block = None
        if _log.isEnabledFor(logging.DEBUG):
            _log.debug("MessagePanel.close_thinking_block: msg_id=%s", self._msg_id)

    def has_open_thinking_block(self) -> bool:
        """APV-F-1: True iff a ReasoningPanel is currently the active thinking block."""
        return self._active_thinking_block is not None

    def mount_tool_block(
        self,
        label: str,
        lines: list[str],
        plain_lines: list[str],
        tool_name: str | None = None,
        rerender_fn=None,
        header_stats=None,
        parent_id: str | None = None,
        is_error: bool = False,
    ) -> Widget | None:
        if not lines:
            return None
        from hermes_cli.tui.tool_blocks import ToolBlock as _ToolBlock
        from hermes_cli.tui.tool_panel import ToolPanel as _ToolPanel
        from hermes_cli.tui.tool_result_parse import ResultSummaryV4

        block = _ToolBlock(
            label,
            lines,
            plain_lines,
            tool_name=tool_name,
            rerender_fn=rerender_fn,
            header_stats=header_stats,
        )
        if label == "diff":
            block._header._compact_tail = True  # stats/toggle/timer inline after label
            block._header._is_child_diff = True
        panel = _ToolPanel(block, tool_name=tool_name)
        if label == "diff":
            panel.add_class("tool-panel--child-diff")
        self._mount_nonprose_block(panel)

        _summary = ResultSummaryV4(
            primary=None,
            exit_code=None,
            chips=(),
            stderr_tail="",
            actions=(),
            artifacts=(),
            is_error=is_error,
        )

        # CRITICAL: Use only captured names (_b, _p, _s, _err) in body, never outer names.
        def _finalize(_b=block, _p=panel, _s=_summary, _err=is_error):
            if not _b.is_mounted or not _p.is_mounted:
                return
            _p.set_result_summary_v4(_s)   # sets _is_complete, _tool_icon_error, _line_count
            _b._header._duration = ""      # clear spurious "0.0s" from set_result_summary_v4
            _b._complete_static(is_error=_err)

        self.call_after_refresh(_finalize)
        return block

    def open_streaming_tool_block(
        self,
        label: str,
        tool_name: "str | None" = None,
        panel_id: "str | None" = None,
        is_first_in_turn: bool = False,
        parent_tool_call_id: "str | None" = None,
        depth: int = 0,
        tool_call_id: "str | None" = None,
    ) -> Widget:
        # il-arc-3-exempt: pre-existing cross-subpkg import of tool_blocks private names; scheduled for cleanup
        from hermes_cli.tui.tool_blocks import StreamingToolBlock as _STB, _FILE_TOOL_NAMES
        from hermes_cli.tui.tool_panel import ToolPanel as _ToolPanel
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory

        from hermes_cli.tui.transcript.live import reserve_shell
        history = getattr(self.app, "_svc_transcript", None)
        lease = reserve_shell(history, "tool") if history is not None and history.enabled is True else None
        block = _STB(label=label, tool_name=tool_name, tool_call_id=tool_call_id)

        cat_enum = classify_tool(tool_name or "")

        if cat_enum == ToolCategory.AGENT:
            from hermes_cli.tui.sub_agent_panel import SubAgentPanel
            panel = SubAgentPanel(depth=depth)
            block._tool_panel = panel
            if tool_call_id:
                self._subagent_panels[tool_call_id] = panel
                pending = self._child_buffer.pop(tool_call_id, [])
                self._flush_scheduled.discard(tool_call_id)
            else:
                pending = []
            self._mount_nonprose_block(panel, parent_tool_call_id=parent_tool_call_id)
            # Drain after mount — add_child_panel needs self._body in the DOM for
            # correct sibling-gutter styling.
            for child in pending:
                panel.add_child_panel(child)
        elif parent_tool_call_id is not None:
            from hermes_cli.tui.tool_panel import ChildPanel
            parent_sap = self._subagent_panels.get(parent_tool_call_id)
            panel = ChildPanel(
                block,
                tool_name=tool_name,
                depth=depth,
                parent_subagent=parent_sap,
            )
            block._tool_panel = panel
            self._mount_nonprose_block(panel, parent_tool_call_id=parent_tool_call_id)
        else:
            panel = lease.construct(_ToolPanel, block, tool_name=tool_name, id=panel_id) if lease else _ToolPanel(block, tool_name=tool_name, id=panel_id)
            panel._plan_tool_call_id = tool_call_id  # P1-1: wire for BrowseService.scroll_to_tool
            block._tool_panel = panel
            self._mount_nonprose_block(panel)

        if lease is not None and not hasattr(panel, "_history_live_lease"):
            panel._history_live_lease = lease


        if tool_name in _FILE_TOOL_NAMES:
            self._last_file_tool_block = block
        # Register adj anchor for adjacent-mount tracking
        if tool_name:
            self._adj_anchors[tool_name] = panel
        if panel_id:
            self._adj_anchors[panel_id] = panel
        # Bash syntax highlight on header label for shell-category tools
        if label:
            try:
                if cat_enum == ToolCategory.SHELL:
                    from pygments import highlight as _hl
                    from pygments.lexers import BashLexer
                    from pygments.formatters import TerminalTrueColorFormatter
                    from rich.text import Text as _Text
                    ansi = _hl(label, BashLexer(), TerminalTrueColorFormatter(style="monokai")).rstrip("\n")
                    block._header._label_rich = _Text.from_ansi(ansi)
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                # scroll-to position failed; panel is already rendered
                pass
        return block

    def all_prose_text(self) -> str:
        """Plain text from all prose sections — for copy-all and history search."""
        parts = []
        for block in self._prose_blocks:
            text = block.log.copy_content()
            if text:
                parts.append(text)
        return "\n".join(parts)

    def record_raw(self, text: str) -> None:
        """Accumulate raw streamed text for this message."""
        if not text:
            return
        if self.is_mounted and getattr(getattr(self.app, "_svc_transcript", None), "enabled", False):
            return
        self._raw_text += text

    def raw_response_text(self) -> str:
        """Return the raw unprocessed text captured during streaming."""
        return self._raw_text

    def first_response_line(self) -> str:
        """First non-empty display line from any prose section — for history search preview."""
        for block in self._prose_blocks:
            for line in block.log._plain_lines:
                if line.strip():
                    return line
        return ""


class _EchoBullet(PulseMixin, Widget):
    """Single-line user message display with a pulsing ● circle glyph.  # il-glyph-exempt: pre-DSR literal

    Pulses from mount until the FIRST agent turn that follows this message
    completes.  Subsequent turns leave the bullet static (one-shot guard).

    When the message is multiline, click toggles between truncated (first line
    + "(+N lines)") and full expanded display.
    """

    DEFAULT_CSS = "_EchoBullet { height: auto; }"

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._message = message
        self._expanded: bool = False
        self._bullet_peak: str = "#FFBF00"  # il-hex-1-exempt: instance init default — resolved from CSS vars on mount
        self._bullet_dim: str = "#6e6e6e"  # il-hex-1-exempt: instance init default — resolved from CSS vars on mount
        self._turn_started: bool = False
        self._turn_complete: bool = False
        self._watcher_registered: bool = False
        # Local send time; shown as dim HH:MM only when display.timestamps is on.
        self._sent_at = datetime.datetime.now()
        self._show_timestamp: bool = False

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        try:
            cfg = getattr(getattr(self.app, "cli", None), "_cfg", None)
            display = cfg.get("display", {}) if isinstance(cfg, dict) else {}
            self._show_timestamp = bool(display.get("timestamps", False))
        except Exception:
            _log.warning("echo bullet: display.timestamps lookup failed", exc_info=True)
        try:
            v = self.app.get_css_variables()
            self._bullet_peak = (
                v.get("user-echo-bullet-color") or v.get("primary", "#5f87d7")  # il-hex-1-exempt: instance init default — resolved from CSS vars on mount
            )
            self._bullet_dim = v.get("shimmer-dim",
                          v.get("running-indicator-dim-color", "#6e6e6e"))  # il-hex-1-exempt: instance init default instance init default — resolved from CSS vars on mount
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # widget absent during cleanup; skip gracefully
            pass
        self.watch(self.app, "agent_running", self._on_agent_running, init=False)
        self._watcher_registered = True
        # Check current state explicitly — avoids init=True timing issues
        # where the watcher fires before _turn_started is meaningful.
        try:
            if getattr(self.app, "agent_running", False):
                self._turn_started = True
                if getattr(self.app, "_animations_enabled", True):
                    self._pulse_start()
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            # widget absent during cleanup; skip gracefully
            pass

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_unmount(self) -> None:
        """Explicit cleanup — ensure pulse stops even if MRO or watcher is disrupted."""
        self._pulse_stop()
        super().on_unmount()

    def _on_agent_running(self, running: bool) -> None:
        if self._turn_complete:
            return
        if running:
            if not self._turn_started:
                self._turn_started = True
                if getattr(self.app, "_animations_enabled", True):
                    self._pulse_start()
        elif self._turn_started:
            self._pulse_stop()
            self._turn_complete = True

    def on_click(self, event: Any) -> None:
        """Toggle expanded/collapsed state for multiline messages."""
        if "\n" not in self._message:
            return
        if getattr(event, "button", 1) != 1:
            return
        event.prevent_default()
        self._expanded = not self._expanded
        self.refresh(layout=True)

    def render(self) -> RenderResult:
        if self._pulse_timer is not None:
            color = lerp_color(self._bullet_dim, self._bullet_peak, self._pulse_t)
        else:
            color = self._bullet_peak
        t = Text()
        t.append("● ", style=f"bold {color}")  # il-glyph-exempt: pre-DSR literal
        msg = self._message
        ts = f" {self._sent_at.strftime('%H:%M')}" if self._show_timestamp else ""
        if "\n" in msg:
            lines = msg.split("\n")
            line_count = len(lines)
            if self._expanded:
                t.append(lines[0], style="bold")
                t.append(ts, style="dim")
                for line in lines[1:]:
                    t.append(f"\n  {line}", style="bold")
                t.append(f"\n  ▴ collapse", style="dim")
            else:
                t.append(lines[0], style="bold")
                t.append(ts, style="dim")
                t.append(f" (+{line_count - 1} lines)", style="dim")
        else:
            t.append(msg, style="bold")
            t.append(ts, style="dim")
        return t

    def get_text(self) -> Text:
        # Always return the collapsed-view text for external consumers
        # (e.g. history search preview) — full text is shown only on expand.
        if self._pulse_timer is not None:
            color = lerp_color(self._bullet_dim, self._bullet_peak, self._pulse_t)
        else:
            color = self._bullet_peak
        t = Text()
        t.append("● ", style=f"bold {color}")  # il-glyph-exempt: pre-DSR literal
        msg = self._message
        if "\n" in msg:
            first_line = msg.split("\n")[0]
            line_count = msg.count("\n") + 1
            t.append(first_line, style="bold")
            t.append(f" (+{line_count - 1} lines)", style="dim")
        else:
            t.append(msg, style="bold")
        return t


class UserMessagePanel(Widget):
    """Displays the user's submitted message framed by short fade rulers.

    Mounted into OutputPanel when the user sends a message, before the new
    MessagePanel.
    """

    DEFAULT_CSS = """
    UserMessagePanel {
        height: auto;
        margin: 0;            /* trailing gap owned by margin-bottom: 1 in hermes.tcss (LP-RHYTHM-2) */
        padding: 0 1;         /* was: 0 2; rail(1)+padding(1)=col 2 (LP-GUTTER-2) */
        border-left: vkey $user-accent 60%;
    }
    """

    def __init__(self, message: str, images: int = 0, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._message = message
        self._images = images

    def compose(self) -> ComposeResult:
        yield _EchoBullet(self._message, id="echo-text")
        if self._images:
            yield Static(self._format_images(), id="echo-images")

    def _format_images(self) -> Text:
        n = self._images
        from hermes_cli.tui.constants import ICON_ATTACHMENT
        return Text(f"  {ICON_ATTACHMENT} {n} image{'s' if n > 1 else ''} attached", style="dim")
