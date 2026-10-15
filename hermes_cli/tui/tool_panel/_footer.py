"""Standalone footer/body widget classes for ToolPanel."""
from __future__ import annotations

import dataclasses
import logging
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rich.cells import cell_len, split_graphemes
from rich.text import Text

from textual import events, work
from textual.timer import Timer

_log = logging.getLogger(__name__)

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Button, Static
from ..transcript.live import BudgetButton, reserve_buttons, build_renderer_widget, release_renderer_widget, reserve_components, BudgetStatic
from ..transcript.resources import CapacityError, CAPACITY_TEXT, utf8_size

from hermes_cli.tui.io_boundary import safe_open_url
from hermes_cli.tui.services._thread_utils import safe_call_from_thread
from hermes_cli.tui.resize_utils import THRESHOLD_NARROW, crosses_threshold
from hermes_cli.tui.tooltip import TooltipMixin

from hermes_cli.tui.tool_panel.density import DensityTier

if TYPE_CHECKING:
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4


# VOC-3: _format_age replaced by format_relative_time from tool_blocks._shared


_TONE_STYLES: dict[str, str] = {
    "success": "bold green",
    "warning": "bold yellow",
    "error": "bold red",
    "accent": "",  # resolved dynamically
    "neutral": "dim",
}

# Footer action kinds that have real BINDINGS wired.
_IMPLEMENTED_ACTIONS: frozenset[str] = frozenset({
    "copy_body", "open_first", "copy_err", "copy_paths", "retry",
    "copy_invocation", "copy_urls",
    "edit_cmd", "open_url",
    "edit_args",
    "copy_json",  # TB3-4: MCP JSON-copy chip
})

# Recovery action kinds — sorted first in the action row (ER-4).
# edit_args between retry and copy_err per concept §Hint priority.
_RECOVERY_KINDS: tuple[str, ...] = ("retry", "edit_args", "copy_err")
_RECOVERY_ORDER: dict[str, int] = {k: i for i, k in enumerate(_RECOVERY_KINDS)}

# Maps every implemented action kind to the ToolPanel method name it calls.
ACTION_KIND_TO_PANEL_METHOD: dict[str, str] = {
    "retry": "action_retry",
    "copy_err": "action_copy_err",
    "open_first": "action_open_primary",
    "copy_body": "action_copy_body",
    "copy_paths": "action_copy_paths",
    "copy_invocation": "action_copy_invocation",
    "copy_urls": "action_copy_urls",
    "edit_cmd": "action_edit_cmd",
    "open_url": "action_open_url",
    "edit_args": "action_edit_args",
    "copy_json": "action_copy_json",  # TB3-4: MCP JSON-copy chip
}


def _sort_actions_for_render(actions: "list") -> "list":
    """ER-4: recovery first (in _RECOVERY_ORDER), then non-F1 body, then F1 pinned last."""
    recovery = [a for a in actions if a.kind in _RECOVERY_KINDS]
    recovery.sort(key=lambda a: _RECOVERY_ORDER[a.kind])
    rest  = [a for a in actions if a.kind not in _RECOVERY_KINDS]
    f1    = [a for a in rest if a.kind == "help"]
    body  = [a for a in rest if a.kind != "help"]
    return recovery + body + f1


class _ArtifactButton(TooltipMixin, BudgetButton):
    """Artifact chip button with tooltip support for full path/URL."""


# Per-category collapsed action strip definitions.
def _build_collapsed_actions_map() -> "dict":
    from hermes_cli.tui.tool_category import ToolCategory
    return {
        ToolCategory.SHELL:  [("r", "retry"), ("e", "err"), ("c", "copy"), ("?", "keys")],
        ToolCategory.FILE:   [("o", "open"), ("c", "copy"), ("?", "keys")],
        ToolCategory.SEARCH: [("c", "copy"), ("o", "open"), ("?", "keys")],
        ToolCategory.WEB:    [("o", "open"), ("c", "copy"), ("?", "keys")],
        ToolCategory.CODE:   [("c", "copy"), ("r", "retry"), ("?", "keys")],
        ToolCategory.AGENT:  [("?", "keys")],
        ToolCategory.MCP:    [("c", "copy"), ("?", "keys")],
    }


def _get_collapsed_actions(category: "object") -> "list[tuple[str, str]]":
    # Built per-call (not cached) so newly-registered tool categories
    # (MCP, dynamic) pick up affordances without invalidation hooks.
    try:
        return _build_collapsed_actions_map().get(category, [("?", "keys")])  # type: ignore[arg-type]
    except Exception:
        _log.exception("collapsed-action map build failed for %r", category)
        return [("?", "keys")]


class _CollapsedActionStrip(Static):
    """One-line action strip shown below header when panel is collapsed+focused."""

    can_focus = False  # TBV-FF-H1: must never receive keyboard focus — would trigger :focus-within on parent ToolPanel

    DEFAULT_CSS = """
    _CollapsedActionStrip {
        display: none;
        height: 1;
        color: $text-muted 70%;
        padding: 0 2;
    }
    _CollapsedActionStrip.--visible { display: block; }
    """


def _artifact_icon(kind: str) -> str:
    from agent.display import get_tool_icon_mode as _gim
    _mode = _gim()
    if _mode in ("auto", "nerdfont"):
        _icons = {"file": "", "url": "", "image": ""}
    elif _mode == "emoji":
        from hermes_cli.tui.constants import ICON_ATTACHMENT, ICON_IMAGE, ICON_URL
        _icons = {"file": ICON_ATTACHMENT, "url": ICON_URL, "image": ICON_IMAGE}
    else:
        _icons = {"file": "[F]", "url": "[L]", "image": "[I]"}
    return _icons.get(kind, "[?]")


_ACCENT_FALLBACK: str = "#5f87d7"  # used when CSS accent-interactive/primary vars are missing; il-hex-1-exempt: module-level fallback constant

_SLOW_DEADLINE_S: float = 0.25
_HARD_DEADLINE_S: float = 2.0


class BodyPane(Widget):
    """Container for the streaming/static block body."""

    DEFAULT_CSS = "BodyPane { height: auto; }"

    def __init__(
        self,
        block: Widget | None = None,
        category: "object | None" = None,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self._block = block
        self._renderer_degraded: bool = False
        self._slow_worker_active: bool = False
        self._hard_timer: "Timer | None" = None
        self._last_tier: "object | None" = None
        self._err_body_locked: bool = False
        # L-A1: renderer whose body this pane has attached (None when no such body).
        self._installed_renderer: "object | None" = None
        if category is not None:
            try:
                # il-arc-3-exempt: pre-existing cross-subpkg import of body_renderers private names; scheduled for cleanup
                from hermes_cli.tui.body_renderers import (
                    pick_renderer,
                    _STREAMING_EMPTY_CLS,
                )
                from hermes_cli.tui.tool_payload import ToolPayload
                from hermes_cli.tui.services.tools import ToolCallState

                _payload = ToolPayload(
                    tool_name="",
                    category=category,
                    args={},
                    input_display=None,
                    output_raw="",
                    line_count=0,
                )
                # Initial phase is STREAMING; pick_renderer is re-invoked on first append_tool_output.
                renderer_cls = pick_renderer(
                    _STREAMING_EMPTY_CLS, _payload,
                    phase=ToolCallState.STREAMING,
                    density=DensityTier.DEFAULT,
                )
                self._renderer = renderer_cls(_payload, _STREAMING_EMPTY_CLS)
            except Exception:
                _log.debug("BodyPane renderer init failed for %r", category, exc_info=True)
                from hermes_cli.tui.body_renderers.streaming import PlainBodyRenderer
                self._renderer = PlainBodyRenderer()
                self._renderer_degraded = True
        else:
            self._renderer = None

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        if self._renderer_degraded:
            self.add_class("--body-degraded")
        self._set_installed_renderer(self._renderer)

    @property
    def installed_renderer(self) -> "object | None":
        """L-A1: renderer whose body is attached, or None. Single writer: _set_installed_renderer."""
        return self._installed_renderer

    def _set_installed_renderer(self, renderer: "object | None") -> None:
        """L-A1: record the installed renderer and tell ToolRenderingService to refresh eligibility."""
        self._installed_renderer = renderer
        if not self.is_attached:
            return  # detached widget has no app to notify
        svc = getattr(self.app, "_svc_tools", None)  # il-gal-exempt: _svc_tools assigned in app.py HermesApp.__init__, not within hermes_cli/tui/
        if svc is None:
            return
        try:
            svc.on_installed_renderer_changed(self)
        except Exception:
            _log.warning("on_installed_renderer_changed failed", exc_info=True)

    def _update_preview(self, preview_widget: "Any") -> None:
        block = self._block
        if block is None:
            return
        lines: list[str] = getattr(block, "_all_plain", []) or []
        is_streaming = getattr(block, "_streaming", False) or getattr(block, "_is_streaming", False)
        if not lines:
            return
        if is_streaming:
            tail = lines[-1:]
        else:
            tail = lines[-5:]
        try:
            from rich.text import Text
            t = Text("\n".join(tail))
            preview_widget.update(t)
        except Exception:
            _log.debug("preview update failed", exc_info=True)

    def compose(self) -> ComposeResult:
        if self._block is not None:
            yield self._block

    def mount_static(self, widget: Widget) -> None:
        """ER-3: bypass renderer pipeline — unmount existing children and mount widget verbatim."""
        if self._block is not None:
            _old_block = self._block  # TB3-6: capture before nulling
            # TB5-6: mark replaced BEFORE reassigning parent._block so any deferred
            # view.kind writes on the old block see _replaced=True and bail out.
            _old_block._replaced = True
            try:
                # TB5-13: is_replaced=True skips flash/media path on the doomed block.
                _old_block.complete(duration="", is_replaced=True)
            except Exception:
                _log.exception("TB3-6: block.complete() during mount_static failed")
            try:
                _old_block.remove()
            except Exception:
                _log.exception("TB3-6: block.remove() during mount_static failed")
            self._block = None
            # Also null the parent's view of the block so _swap_renderer no-ops.
            parent = getattr(self, "parent", None)
            if parent is not None and getattr(parent, "_block", None) is _old_block:
                parent._block = None
        self.query("*").remove()
        self.mount(widget)
        self._set_installed_renderer(None)
        self._err_body_locked = True
        # TB5-3: BlockRemoved must carry the PANEL's tool_call_id (the registry key),
        # not the old block's id. The panel is self.parent here.
        # TB4-8: notify owning panel to prune stale slow-renderer registry entry.
        try:
            from hermes_cli.tui.tool_blocks._shared import BlockRemoved
            _panel = getattr(self, "parent", None)
            _panel_tc_id = getattr(_panel, "tool_call_id", None)
            self.post_message(BlockRemoved(tool_call_id=_panel_tc_id))
        except Exception:
            _log.exception("TB4-8: BlockRemoved post failed")

    def _unlock_err_body(self) -> None:
        """TB3-14: clear err-body lock when view transitions back to streaming.

        Caller is responsible for re-running apply_density / renderer rebuild.
        """
        if not self._err_body_locked:
            return
        self._err_body_locked = False
        try:
            self.query("*").remove()  # drop the stderr widget
        except Exception:  # il-ex-1-exempt: widget already absent; safe no-op; intentional_fire_and_forget
            pass
        self._renderer = None     # force rebuild
        self._set_installed_renderer(None)

    def apply_density(self, tier: "object") -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier, DensityTier
        if self._err_body_locked:
            return
        if self._renderer is None:
            return
        # Blocks that own their body rendering (e.g. ExecuteCodeBlock with
        # CodeSection / OutputSection) must never be replaced by a generic
        # renderer widget — none of the destructive branches below (clamp==0,
        # COMPACT, _mount_body_with_deadline) may run. Just re-attach the
        # block if it was detached, then bail.
        if self._block is not None and getattr(self._block, "_owns_rendering", False):
            if not getattr(self._block, "is_attached", True):
                self.query("*").remove()
                self.mount(self._block)
            self._last_tier = tier
            return
        # TB3-8: when block is None (renderer-driven body), enforce single-widget invariant.
        if self._block is None and self.children:
            self.query("*").remove()
        self._last_tier = tier
        clamp = _clamp_for_tier(tier)  # type: ignore[arg-type]
        if clamp == 0:
            self.query("*").remove()
            self._set_installed_renderer(None)
            return
        if tier == DensityTier.COMPACT:
            self._render_compact_body()
            return
        self._mount_body_with_deadline(tier)

    def _render_compact_body(self) -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        from hermes_cli.tui.body_renderers import BodyFrame
        try:
            reservation = reserve_components(self, ("compact-frame", "compact-summary"))
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        summary = self._renderer.summary_line(
            density=DensityTier.COMPACT,
            cls_result=getattr(self._renderer, "cls_result", None),
        )
        # TB5-15: summary_line returns None when the renderer payload is empty.
        # Fall back to block's actual line count; display "(no output)" only
        # when the block also has no lines (legitimately empty result).
        if summary is None and self._block is not None:
            for attr in ("_all_plain", "_content_lines", "_plain_lines"):
                lines = getattr(self._block, attr, None)
                if isinstance(lines, list) and lines:
                    summary = f"({len(lines)} rows)"
                    break
        if summary is None:
            summary = "(no output)"
        try:
            widget = BodyFrame(header=None, body=Static(summary, classes="compact-summary"),
                               footer=None, density=DensityTier.COMPACT)
            widget._history_render_reservation = reservation
        except BaseException:
            if reservation is not None:
                reservation.release()
            raise
        self.query("*").remove()
        self.mount(widget)
        self._set_installed_renderer(None)  # compact frame is not the renderer's body

    def _make_slow_placeholder(self, icon: str) -> Widget:
        reservation = reserve_components(self, ("slow-placeholder",))
        try:
            w = BudgetStatic(f"{icon}  rendering…")
            w._history_render_reservation = reservation
        except BaseException:
            if reservation is not None:
                reservation.release()
            raise
        w.add_class("slow-placeholder")
        return w

    def _get_block_id(self) -> str:
        """Return the block ID for slow-renderer bookkeeping (panel-side dict key)."""
        panel = getattr(self, "parent", None)
        vs = getattr(panel, "_view_state", None)
        if vs is not None:
            tid = getattr(vs, "tool_call_id", None)
            if tid:
                return tid
        return str(id(panel)) if panel is not None else str(id(self))

    def _mount_body_with_deadline(self, tier: "object") -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
        # Blocks that own their own rendering (e.g. ExecuteCodeBlock with
        # CodeSection/OutputSection) must never be replaced by a generic
        # renderer widget — the swap would destroy the block's structure.
        if self._block is not None and getattr(self._block, "_owns_rendering", False):
            if not getattr(self._block, "is_attached", True):
                self.query("*").remove()
                self.mount(self._block)
            return
        # TB4-13: restore the block if detached by _render_compact_body, regardless of
        # which tier we're entering. Mid-stream cycles COMPACT → TRACE → DEFAULT must
        # always re-attach before the renderer tries to query the body.
        if self._block is not None and not getattr(self._block, "is_attached", True):
            self.query("*").remove()
            self.mount(self._block)
            # Streaming blocks own their renderer state; don't mount a separate
            # renderer widget on top.
            if not getattr(self._block, "_completed", True):
                self._set_installed_renderer(self._renderer)
                return
        renderer = self._renderer
        clamp = _clamp_for_tier(tier)  # type: ignore[arg-type]

        # TBC-3: if this renderer class was previously tagged slow on this block,
        # dispatch directly to the worker path to avoid blocking the event loop.
        block_id = self._get_block_id()
        panel = getattr(self, "parent", None)
        slow_tag: "set[type]" = {}  # type: ignore[assignment]
        if panel is not None:
            slow_tag = getattr(panel, "_slow_renderer_classes_by_block", {}).get(block_id, set())
        if type(renderer) in slow_tag:
            self._start_slow_render(tier)
            return

        start = time.monotonic()
        built_by: "object | None" = renderer
        try:
            widget = build_renderer_widget(self, renderer, density=tier, clamp_rows=clamp)
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        except Exception:
            _log.exception("renderer %s raised; falling back", type(renderer).__name__)
            from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
            widget = build_renderer_widget(self, FallbackRenderer(renderer.payload, renderer.cls_result), density=tier, clamp_rows=clamp)
            built_by = None
        elapsed = time.monotonic() - start
        self.query("*").remove()
        self.mount(widget)
        self._set_installed_renderer(built_by)
        if elapsed > _SLOW_DEADLINE_S:
            _log.warning(
                "renderer %s exceeded %.0fms on first build; future re-renders will use worker path",
                type(renderer).__name__, elapsed * 1000,
            )
            # TBC-3: tag this renderer class as slow for this block on the panel.
            if panel is not None:
                slow_classes = getattr(panel, "_slow_renderer_classes_by_block", None)
                if slow_classes is not None:
                    slow_classes.setdefault(block_id, set()).add(type(renderer))
                    # FOOTER-SLOW-RENDERER-CACHE-GROWS: evict oldest entry when cap exceeded.
                    from hermes_cli.tui.tool_panel._core import _SLOW_RENDERER_CACHE_MAXSIZE
                    while len(slow_classes) > _SLOW_RENDERER_CACHE_MAXSIZE:
                        slow_classes.popitem(last=False)

    def _start_slow_render(self, tier: "object") -> None:
        renderer = self._renderer
        try:
            placeholder = self._make_slow_placeholder(renderer.kind_icon)
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        self.query("*").remove()
        self.mount(placeholder)
        self._set_installed_renderer(None)
        self._slow_worker_active = True
        self._render_in_worker(tier)
        self._hard_timer = self.set_timer(_HARD_DEADLINE_S, self._slow_kill)  # il-timer-exempt: stored in handle; one-shot hard deadline

    def _clear_slow_placeholder(self) -> None:
        """Remove all slow-render placeholder widgets. Event-loop only."""
        self.query(".slow-placeholder").remove()

    def _slow_kill(self) -> None:
        if not self._slow_worker_active:
            return
        self.app.workers.cancel_group(self, "slow-render")
        _log.warning("renderer %s hard-deadline 2s exceeded; falling back",
                     type(self._renderer).__name__)
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
        cls_result = dataclasses.replace(self._renderer.cls_result, confidence=0.0)
        try:
            fallback_widget = build_renderer_widget(self, FallbackRenderer(self._renderer.payload, cls_result),
                density=self._last_tier, clamp_rows=_clamp_for_tier(self._last_tier)  # type: ignore[arg-type]
            )
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        except Exception:
            _log.exception("_slow_kill: fallback build_widget failed; mounting placeholder")
            fallback_widget = Static("(render failed — see log)")
        # Clear flag and mount directly (bypass _swap_in_real_widget since we are
        # already on the event loop and _slow_worker_active must stay True through
        # _swap_in_real_widget's guard).
        self._slow_worker_active = False
        if self._hard_timer:
            self._hard_timer.stop()
            self._hard_timer = None
        self._clear_slow_placeholder()
        self.mount(fallback_widget)
        self._set_installed_renderer(None)

    # il-w1: non-raising preamble (imports + clamp) before try; widget assigned inside try
    @work(thread=True, exclusive=True, group="slow-render")
    def _render_in_worker(self, tier: "object") -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
        renderer = self._renderer
        clamp = _clamp_for_tier(tier)  # type: ignore[arg-type]
        built_by: "object | None" = renderer
        try:
            widget = build_renderer_widget(self, renderer, density=tier, clamp_rows=clamp)
        except CapacityError:
            _log.debug("Worker renderer capacity unavailable", exc_info=True)
            safe_call_from_thread(self.app, self.app._flash_hint, CAPACITY_TEXT, 2)
            return
        except Exception:
            _log.exception("worker render raised; falling back")
            from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
            cls_result = dataclasses.replace(renderer.cls_result, confidence=0.0)
            widget = build_renderer_widget(self, FallbackRenderer(renderer.payload, cls_result), density=tier, clamp_rows=clamp)
            built_by = None
        # Do NOT clear _slow_worker_active here — _swap_in_real_widget owns that flag.
        # THR2-5: always marshal; _swap_in_real_widget re-checks is_mounted on the event loop.
        self._do_swap_from_thread(widget, built_by)

    def _do_swap_from_thread(self, widget: "Widget", renderer: "object | None" = None) -> None:
        """Marshal widget swap to event loop. Called from @work thread.

        THR2-5: uses safe_call_from_thread; if app is shut down the call is
        silently dropped, so we reset _slow_worker_active here since
        _swap_in_real_widget won't run to clear it.
        """
        app = getattr(self, "app", None)
        if app is None:
            self._slow_worker_active = False
            release_renderer_widget(widget)
            return
        safe_call_from_thread(app, self._swap_in_real_widget, widget, renderer)
        if not getattr(app, "_is_running", True):
            self._slow_worker_active = False
            release_renderer_widget(widget)

    def _swap_in_real_widget(self, widget: Widget, renderer: "object | None" = None) -> None:
        if not self._slow_worker_active:
            release_renderer_widget(widget)
            return
        if self._hard_timer:
            self._hard_timer.stop()
            self._hard_timer = None
        self._slow_worker_active = False
        self._clear_slow_placeholder()
        if not self.is_mounted:
            _log.debug("_swap_in_real_widget: BodyPane unmounted; skipping mount")
            release_renderer_widget(widget)
            return
        self.mount(widget)
        self._set_installed_renderer(renderer)

    def clear_streaming_lines(self) -> None:
        """AUD7-JSON: remove transient logs while retaining the installed body.

        Called by _swap_renderer before mounting a Phase-C widget when the
        target renderer has supports_streaming=False, ensuring streaming-tier
        raw JSON never persists alongside the clean Phase-C render.
        """
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            installed = getattr(self._block, "_rendered_body_widget", None)
            for rl in list(self.query(CopyableRichLog)):
                if rl is installed or installed is not None and installed in rl.ancestors:
                    continue
                try:
                    rl.remove()
                except Exception:
                    _log.debug("clear_streaming_lines: rl.remove() failed; widget may already be detached", exc_info=True)
        except Exception:
            _log.debug("clear_streaming_lines: query failed", exc_info=True)


class ArtifactWrapRow(Widget):
    """Keep artifact actions inside the content box without replacing buttons."""

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._layout_dirty = True
        self._layout_width = 0

    def on_resize(self, event: events.Resize) -> None:
        width_changed = self.content_size.width != self._layout_width
        if self._layout_dirty or width_changed:
            self.reflow()

    def reflow(self) -> None:
        width = self.content_size.width
        if not self.is_attached or not self.display or width <= 0:
            return
        if not self._layout_dirty and width == self._layout_width:
            return
        x = y = row_height = 0
        for button in self.children:
            if not isinstance(button, Button) or button._pruning or not button.display:
                continue
            source = button._source_label
            padding = (
                button.styles.padding.left + button.styles.padding.right
                + 2 * button.styles.line_pad
            )
            assigned_width = min(width, cell_len(source) + padding)
            text_width = max(1, assigned_width - padding)
            if x and x + assigned_width > width:
                y += row_height
                x = row_height = 0
            lines = [""]
            line_width = 0
            spans, _ = split_graphemes(source)
            for start, end, _ in spans:
                grapheme = source[start:end]
                cells = cell_len(grapheme)
                if line_width + cells > text_width and lines[-1]:
                    lines.append("")
                    line_width = 0
                lines[-1] += grapheme
                line_width += cells
            button.label = Text("\n".join(lines), justify="left", no_wrap=True)
            button.styles.position = "absolute"
            button.styles.offset = (x, y)
            button.styles.width = assigned_width
            button.styles.height = len(lines)
            x += assigned_width
            row_height = max(row_height, len(lines))
        self.styles.height = y + row_height
        self._layout_width = width
        self._layout_dirty = False


class FooterPane(Widget):
    """Exit-code chip, stat badges, stderr tail, retry hint."""

    DEFAULT_CSS = """
    FooterPane {
        height: auto;
        /* padding-left: 1 here + the reserved ToolPanel left border (1, hermes.tcss LP-COL-2) = $body-indent (2). */
        /* Do not change without updating the hermes.tcss ToolPanel border-left rule. */
        padding: 0 1;
        display: none;
        color: $text-muted;
        layout: vertical;
    }
    FooterPane > .footer-main { height: 1; }
    FooterPane > .artifact-row {
        height: 0;
        layout: vertical;
        display: none;
    }
    FooterPane.has-artifacts > .artifact-row { display: block; }
    FooterPane.compact > .artifact-row { display: none; }
    FooterPane > .artifact-row > .--artifact-chip,
    FooterPane > .artifact-row > .--artifact-overflow,
    FooterPane > .artifact-row > .--artifact-collapse {
        height: 1;
        border: none;
        background: transparent;
        min-width: 0;
        color: $accent-muted;
        text-align: left;
    }
    FooterPane > .artifact-row > .--artifact-chip:hover,
    FooterPane > .artifact-row > .--artifact-overflow:hover,
    FooterPane > .artifact-row > .--artifact-collapse:hover {
        border: none;
        color: $accent;
        background: $accent 10%;
    }
    FooterPane > .action-row {
        height: 1;
        layout: horizontal;
        display: none;
        padding-left: 2;   /* indent to match body text column */
    }
    /* visibility now gated by ToolPanel:focus-within (see hermes.tcss) */
    FooterPane > .action-row > .--action-chip {
        height: 1;
        border: none;
        background: transparent;
        min-width: 0;
        color: $text-muted 80%;
        padding: 0 1;
    }
    FooterPane > .action-row > .--action-chip:hover {
        color: $accent;
        background: $accent 10%;
    }
    FooterPane > .action-row > .--action-chip.--recovery-action {
        color: $accent;
        text-style: bold;
    }
    FooterPane > .action-row > .--action-chip.--recovery-action:hover {
        color: $accent;
        background: $accent 20%;
    }
    """

    COMPONENT_CLASSES = {"footer--exit-chip", "footer--badge", "footer--retry-hint"}

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._show_all_artifacts: bool = False
        self._last_summary: "ResultSummaryV4 | None" = None
        self._last_promoted: "frozenset[str]" = frozenset()
        self._last_resize_w: int = 0
        self._diff_kind: str = ""
        self._narrow_diff_glyph: str = "±"  # il-glyph-exempt: pre-DSR literal
        self._density: "DensityTier" = DensityTier.DEFAULT
        # TB4-14: explicit streaming gate set/cleared by panel axis watcher.
        self._is_streaming: bool = False

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        if getattr(self, "_mounted_once", False):
            raise RuntimeError("FooterPane is not re-mountable; create a new instance")
        self._mounted_once = True

    # ------------------------------------------------------------------
    # DR-3: tier-aware visibility
    # ------------------------------------------------------------------

    def set_density(self, tier: "object") -> None:
        """Update the density tier and refresh visibility accordingly."""
        self._density = tier  # type: ignore[assignment]
        self._refresh_visibility()

    def _refresh_visibility(self) -> None:
        # FH-3 / TB4-14: streaming gate. Set by panel axis watcher on STARTED/STREAMING entry;
        # cleared on COMPLETING/ERROR/CANCELLED/DONE. The explicit flag replaces the
        # fragile _block._completed read that broke after mount_static nulled _block (TB4-14).
        if self._is_streaming:
            self.styles.display = "none"
            return
        if self._density == DensityTier.TRACE:
            if not self._show_all_artifacts:
                self._show_all_artifacts = True
                self._rebuild_chips()
            self.styles.display = "block" if self._has_footer_content() else "none"
            return
        if self._density == DensityTier.COMPACT:
            self.styles.display = "none"
            return
        self.styles.display = "block" if self._has_footer_content() else "none"

    def _has_footer_content(self) -> bool:
        rs = self._last_summary
        if rs is None:
            return False
        return bool(
            rs.chips or rs.actions or rs.artifacts
            or (rs.exit_code not in (None, 0))
        )

    def compose(self) -> ComposeResult:
        self._content = Static("", classes="footer-main")
        self._artifact_row = ArtifactWrapRow(classes="artifact-row")
        self._action_row = Horizontal(classes="action-row")
        yield self._content
        yield self._artifact_row
        yield self._action_row

    def update_summary_v4(
        self,
        summary: "ResultSummaryV4",
        promoted_chip_texts: "frozenset[str]" = frozenset(),
    ) -> None:
        self._last_summary = summary
        self._last_promoted = promoted_chip_texts
        self._render_footer(summary, promoted_chip_texts)

    def _render_footer(
        self,
        summary: "ResultSummaryV4",
        promoted_chip_texts: "frozenset[str]",
    ) -> None:
        from rich.text import Text
        self._diff_kind = getattr(summary, "kind", "") or ""

        parts = Text()

        # TB4-14: read streaming state from the axis-bus value set by the panel
        # axis watcher (_is_streaming). Reading block flags here can diverge from
        # the axis bus when flags lag (e.g. after mount_static reassignment).
        _is_streaming = self._is_streaming

        chips = [c for c in summary.chips if c.text not in promoted_chip_texts]
        for chip in chips:
            tone_style = _TONE_STYLES.get(chip.tone, "dim")
            if not tone_style and chip.tone == "accent":
                try:
                    css = self.app.get_css_variables()
                    _ac = css.get("accent-interactive") or css.get("primary") or _ACCENT_FALLBACK
                    tone_style = f"bold {_ac}"
                except Exception as exc:
                    _log.debug("accent css lookup failed: %s", exc, exc_info=True)
                    tone_style = f"bold {_ACCENT_FALLBACK}"
            parts.append(f" {chip.text} ", style=tone_style)
            remediation = getattr(chip, "remediation", None)
            if remediation:
                parts.append(f" hint: {remediation} ", style="dim italic")

        if any(getattr(a, "payload_truncated", False) for a in summary.actions):
            # VOC-2: glyph lives in level=WARN (VOC-1), not in the literal string
            parts.append(" payload truncated ", style="bold " + _TONE_STYLES["warning"])

        # P-4: recovery actions are injected at parse time (inject_recovery_actions in
        # tool_result_parse.py); render uses summary.actions directly without mutation.
        actions_to_render = list(summary.actions)

        self._content.update(parts)

        self._rebuild_action_buttons(summary, actions_to_render if not _is_streaming else [])
        self._rebuild_artifact_buttons(summary)

    def _rebuild_chips(self) -> None:
        if self._last_summary is not None:
            self._render_footer(self._last_summary, self._last_promoted)

    def _rebuild_artifact_buttons(self, summary: "ResultSummaryV4") -> None:
        from hermes_cli.tui.tool_result_parse import _ARTIFACT_DISPLAY_CAP
        row = self._artifact_row
        if isinstance(row, ArtifactWrapRow):
            row._layout_dirty = True
            if row.is_attached:
                self.call_after_refresh(row.reflow)
        visible = summary.artifacts if self._show_all_artifacts else summary.artifacts[:_ARTIFACT_DISPLAY_CAP]
        count = len(visible)
        if count:
            count += bool(not self._show_all_artifacts and summary.artifacts_truncated)
            count += bool(self._show_all_artifacts)
        try:
            history_buttons = reserve_buttons(self, count,
                sum(utf8_size(artifact.label) * 4 + 64 for artifact in visible))
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        try:
            for btn in list(self._artifact_row.query(".--artifact-chip")):
                btn.remove()
        except Exception:  # il-ex-1-exempt: artifact button may have been removed by a concurrent refresh; teardown safe; intentional_fire_and_forget
            pass
        try:
            for btn in list(self._artifact_row.query(".--artifact-overflow")):
                btn.remove()
        except Exception:  # il-ex-1-exempt: artifact button may have been removed by a concurrent refresh; teardown safe; intentional_fire_and_forget
            pass
        try:
            for btn in list(self._artifact_row.query(".--artifact-collapse")):
                btn.remove()
        except Exception:  # il-ex-1-exempt: artifact button may have been removed by a concurrent refresh; teardown safe; intentional_fire_and_forget
            pass

        if not summary.artifacts:
            self.remove_class("has-artifacts")
            return

        # B3b: suppress artifact row when header already shows the single file path
        block = getattr(getattr(self, "parent", None), "_block", None)
        header = getattr(block, "_header", None)
        header_path = getattr(header, "_full_path", None)
        if (
            header_path
            and len(summary.artifacts) == 1
            and summary.artifacts[0].kind == "file"
            and summary.artifacts[0].path_or_url == header_path
        ):
            self.remove_class("has-artifacts")
            if history_buttons is not None:
                history_buttons.reservation.release()
            return

        artifacts_to_show = (
            summary.artifacts
            if self._show_all_artifacts
            else summary.artifacts[:_ARTIFACT_DISPLAY_CAP]
        )
        buttons = []
        for artifact in artifacts_to_show:
            icon = _artifact_icon(artifact.kind)
            label = f"{icon} {artifact.label}"
            btn = _ArtifactButton(label, classes="--artifact-chip", history_buttons=history_buttons)
            btn._artifact_path = artifact.path_or_url  # type: ignore[attr-defined]
            btn._artifact_kind = artifact.kind          # type: ignore[attr-defined]
            btn._tooltip_text = artifact.path_or_url
            buttons.append(btn)

        if (
            not self._show_all_artifacts
            and getattr(summary, "artifacts_truncated", False)
        ):
            n_hidden = len(summary.artifacts) - _ARTIFACT_DISPLAY_CAP
            overflow_artifacts = summary.artifacts[_ARTIFACT_DISPLAY_CAP:]
            if any(a.kind == "url" for a in overflow_artifacts):
                overflow_tooltip = "press u to copy all URLs"
            else:
                overflow_tooltip = "press p to copy paths"
            overflow_btn = BudgetButton(f"+{n_hidden} more", classes="--artifact-overflow", history_buttons=history_buttons)
            overflow_btn._overflow_remediation = overflow_tooltip  # type: ignore[attr-defined]
            buttons.append(overflow_btn)

        if self._show_all_artifacts:
            collapse_btn = BudgetButton("↑ fewer", classes="--artifact-collapse", history_buttons=history_buttons)
            buttons.append(collapse_btn)

        if buttons:
            for button in buttons:
                button._source_label = button.label.plain
            self._artifact_row.mount(*buttons)
        self.add_class("has-artifacts")


    def _rebuild_action_buttons(self, summary: "ResultSummaryV4", actions_to_render: list) -> None:
        from rich.text import Text as RichText
        from textual.css.query import NoMatches
        action_row = getattr(self, "_action_row", None)
        if action_row is None:
            return
        filtered = _sort_actions_for_render([a for a in actions_to_render if a.kind in _IMPLEMENTED_ACTIONS])
        try:
            history_buttons = reserve_buttons(self, len(filtered),
                sum((utf8_size(action.label) + utf8_size(action.hotkey)) * 4 + 32 for action in filtered))
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        try:
            for btn in list(action_row.query(".--action-chip")):
                btn.remove()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass  # no chips mounted yet — expected on first call
        filtered = [a for a in actions_to_render if a.kind in _IMPLEMENTED_ACTIONS]
        filtered = _sort_actions_for_render(filtered)
        if not filtered:
            self.remove_class("has-actions")
            return
        buttons = []
        for action in filtered:
            from hermes_cli.tui.services.chip_format import format_chip as _fc
            label = RichText(_fc(action.hotkey, action.label), no_wrap=True)
            cls = "--action-chip"
            if action.kind in _RECOVERY_KINDS:
                cls += " --recovery-action"
            btn = BudgetButton(label, classes=cls, name=action.kind, history_buttons=history_buttons)
            buttons.append(btn)
        if buttons:
            action_row.mount(*buttons)
        self.add_class("has-actions")

    def on_button_pressed(self, event: "Button.Pressed") -> None:
        if "--action-chip" in event.button.classes:
            kind = event.button.name
            panel = self.parent
            if panel is not None:
                method_name = ACTION_KIND_TO_PANEL_METHOD.get(kind)
                if method_name is None:
                    if getattr(panel, "is_mounted", False):
                        panel._flash_header("Action unavailable", tone="error")
                else:
                    handler = getattr(panel, method_name, None)
                    if handler is None:
                        if getattr(panel, "is_mounted", False):
                            panel._flash_header("Action unavailable", tone="error")
                    else:
                        try:
                            handler()
                        except Exception:
                            _log.exception("tool panel action %r failed", method_name)
                            if getattr(panel, "is_mounted", False):
                                panel._flash_header("Action failed (see log)", tone="error")
                            raise
            event.stop()
            return
        if "--artifact-overflow" in event.button.classes:
            self._show_all_artifacts = True
            self._rebuild_chips()
            event.stop()
            return
        if "--artifact-collapse" in event.button.classes:
            self._show_all_artifacts = False
            self._rebuild_chips()
            event.stop()
            return
        if "--artifact-chip" in event.button.classes:
            path = getattr(event.button, "_artifact_path", None)
            if path:
                target = path if "://" in path else Path(path).resolve().as_uri()
                safe_open_url(
                    self,
                    target,
                    on_error=lambda exc: (
                        self.parent._flash_header(f"open failed: {exc}", tone="error")
                        if self.parent.is_mounted else None
                    ),
                )
            event.stop()

    def notify_style_update(self) -> None:
        super().notify_style_update()
        compact = self.has_class("compact")
        was_compact = getattr(self, "_was_compact", False)
        self._was_compact = compact
        row = getattr(self, "_artifact_row", None)
        if was_compact and not compact and isinstance(row, ArtifactWrapRow) and row.is_attached:
            self.call_after_refresh(row.reflow)

    def on_resize(self, event: "events.Resize") -> None:
        width = event.size.width
        if crosses_threshold(self._last_resize_w, width, THRESHOLD_NARROW):
            self.set_class(width < THRESHOLD_NARROW, "compact")
        self._last_resize_w = width
