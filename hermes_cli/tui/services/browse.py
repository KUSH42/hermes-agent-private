"""Browse mode, anchors, pips, minimap service extracted from _app_browse.py."""
from __future__ import annotations

import logging
import asyncio
import weakref
from typing import TYPE_CHECKING

from textual.css.query import NoMatches

from hermes_cli.tui.browse_types import (
    BrowseAnchor,
    BrowseAnchorType,
    _BROWSE_TYPE_GLYPH_NARROW as _BROWSE_TYPE_GLYPH,
    _is_in_reasoning,
)
from hermes_cli.tui.constants import GLYPH_COLLAPSE, GLYPH_EXPAND
from hermes_cli.tui.widgets import ScrollState
from .base import AppService

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)


class BrowseService(AppService):
    """Browse mode, anchors, pips, minimap."""

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        # Service-owned browse state
        self._browse_anchors: list[BrowseAnchor] = []
        self._browse_cursor: int = 0
        self._archive_index_charge = None
        self.archive_minimap = ()

    @property
    def browse_anchors(self) -> "list[BrowseAnchor]":
        """ANIM-2: public read-only view; avoids leaking private naming across modules."""
        return self._browse_anchors

    @property
    def browse_cursor(self) -> int:
        """ANIM-2: public read-only view; avoids leaking private naming across modules."""
        return self._browse_cursor

    def reset_for_session_resume(self) -> None:
        """D3 / H-OV2-2: clear anchor list, cursor, and minimap flag so the next
        browse-mode entry remounts a fresh BrowseMinimap inside the rebuilt OutputPanel."""
        self._browse_anchors = []
        self.archive_minimap = ()
        if self._archive_index_charge is not None:
            self._archive_index_charge.release()
            self._archive_index_charge = None
        self._browse_cursor = 0
        self.app._browse_minimap = False  # H-OV2-2: paired with panel.remove_children() in handle_session_resume

    # --- browse_mode watcher target ---

    def on_browse_mode(self, value: bool) -> None:
        """Called by App.watch_browse_mode — full logic lives here."""
        app = self.app
        if value:
            app._browse_uses += 1
            self._browse_cursor = 0
            app.add_class("--browse-active")
            self.rebuild_browse_anchors()
            self.apply_browse_pips()
            # Markers off blocks the toggle (action_toggle_minimap), so it blocks auto-mount too.
            if (
                getattr(app, "_browse_minimap_default", False)
                and app._browse_markers_enabled
                and getattr(app, "_browse_minimap", False) is not True
            ):
                app.call_after_refresh(self._mount_minimap)  # MMP-M6: unified mount path
        else:
            app._browse_hint = ""
            self.clear_browse_highlight()
            app.remove_class("--browse-active")
            self.clear_browse_pips()
            self._refresh_minimap()
        try:
            inp = app.query_one("#input-area")
            inp.disabled = value
            if not value:
                inp.display = True
                inp.focus()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        self.apply_browse_focus()
        app._svc_spinner.set_hint_phase("browse" if value else app._svc_spinner.compute_hint_phase())

    async def _mount_minimap(self) -> bool:
        """Mount BrowseMinimap inside OutputPanel. Returns True on success.

        MMP-M6: single mount helper used by both auto-mount (on_browse_mode) and
        the toggle action.  Sets app._browse_minimap=True only on success so the
        flag is never ahead of the DOM.
        """
        from hermes_cli.tui.widgets import OutputPanel
        from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
        app = self.app
        try:
            output = app.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: OutputPanel not mounted — minimap cannot be inserted
            _log.debug("_mount_minimap: OutputPanel not found", exc_info=True)
            app._browse_minimap = False  # reset any stale True from a prior unmounted minimap
            return False
        try:
            await output.mount(_BM())
        except (AttributeError, RuntimeError):  # il-ex-1-exempt: Textual mount failure — minimap not inserted
            _log.debug("_mount_minimap: mount() failed", exc_info=True)
            app._browse_minimap = False
            return False
        app._browse_minimap = True
        return True

    async def _mount_minimap_default_compat(self) -> None:
        """Pre-MMP-M6 compatibility shim for tests that still call this name.

        DEPRECATED: prefer BrowseService._mount_minimap (async, gated on
        app._browse_minimap). This shim exists only for legacy tests; it logs a
        warning on each call so accidental production use is visible.
        """
        from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
        from hermes_cli.tui.widgets import OutputPanel

        _log.warning(
            "BrowseService._mount_minimap_default_compat is deprecated; "
            "use _mount_minimap instead"
        )
        try:
            output = self.app.query_one(OutputPanel)
            await output.mount(_BM())
        except Exception:  # il-ex-1-exempt: shim is best-effort; failure is logged and safe to skip
            _log.debug("mount_minimap_default_compat: failed", exc_info=True)

    async def action_toggle_minimap(self) -> None:
        """Toggle the BrowseMinimap widget inside OutputPanel.

        MMP-M5: gate on app._browse_minimap flag synchronously before any await
        to prevent double-mount on rapid keypresses.
        MMP-M7: flash hint when markers are disabled.
        """
        app = self.app
        from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
        if not app.browse_mode:
            return  # defensive gate for programmatic calls; binding only fires in browse mode
        if not app._browse_markers_enabled:
            app._flash_hint("Anchor markers disabled — toggle in /config", 2.0)
            return
        if getattr(app, "_browse_minimap", False) is True:
            # In-flight or mounted: unmount path
            app._browse_minimap = False
            try:
                existing = app.query_one(_BM)
            except NoMatches:  # il-ex-1-exempt: swallow
                return  # mount never completed; flag now consistent
            await existing.remove()
            return
        # Mount path — delegate to unified helper (MMP-M6)
        await self._mount_minimap()

    def _refresh_minimap(self) -> None:
        """Refresh the minimap if mounted. No-op otherwise."""
        from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
        try:
            self.app.query_one(_BM).refresh()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass  # minimap not mounted; nothing to refresh

    def on_browse_index(self, _value: int) -> None:
        """Called by App.watch_browse_index."""
        self.apply_browse_focus()
        self._refresh_minimap()

    # --- Core browse methods ---

    def apply_browse_focus(self) -> None:
        """Update .focused CSS class on all ToolHeaders based on browse state."""
        app = self.app
        from hermes_cli.tui.tool_blocks import ToolHeader as _TH
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        headers = list(app.query(_TH))
        for i, h in enumerate(headers):
            if app.browse_mode and i == app.browse_index:
                h.add_class("focused")
                p = h.parent
                while p is not None and not isinstance(p, _TP):
                    p = p.parent
                if isinstance(p, _TP):
                    app.browse_detail_level = p.detail_level
            else:
                h.remove_class("focused")

    def rebuild_browse_anchors(self) -> None:
        """Rebuild anchor list in DOM (document) order. Clamp cursor to valid range."""
        app = self.app
        transcript = getattr(app,'_svc_transcript',None)
        if transcript is not None and transcript.enabled:
            app.run_worker(self._archive_anchors(),group='history-browse-index',exclusive=True)
            return
        from hermes_cli.tui.tool_blocks import ToolHeader as _TH
        from hermes_cli.tui.widgets import OutputPanel, StreamingCodeBlock, UserMessagePanel
        # L-SV-5: hoist InlineMediaWidget import out of the per-widget loop
        try:
            from hermes_cli.tui.widgets import InlineMediaWidget as _IMW
            from hermes_cli.tui.media_player import _short_url as _su
        except ImportError:  # il-ex-1-exempt: InlineMediaWidget absent in headless builds; _IMW=None guard below is the fallback, intentional_fire_and_forget
            _IMW = None  # type: ignore[assignment]
            _su = None
        try:
            output = app.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: swallow
            self._browse_anchors = []
            self._browse_cursor = 0
            return
        anchors: list[BrowseAnchor] = []
        turn_id = 0
        _tool_group_cls = None
        try:
            from hermes_cli.tui.tool_group import ToolGroup as _TG, GroupBody as _GB
            _tool_group_cls = _TG
            _group_body_cls = _GB
        except ImportError:
            _log.debug("rebuild_browse_anchors: ToolGroup import failed", exc_info=True)
            _group_body_cls = None
        for widget in output.walk_children(with_self=False):
            if isinstance(widget, UserMessagePanel):
                turn_id += 1
                anchors.append(BrowseAnchor(
                    anchor_type=BrowseAnchorType.TURN_START,
                    widget=widget,
                    label=f"Turn {turn_id}",
                    turn_id=turn_id,
                ))
            elif _tool_group_cls is not None and isinstance(widget, _tool_group_cls):
                header = widget._header
                label_text = (header._summary_text if header is not None else "") or "Group"
                child_count = 0
                if widget._body is not None:
                    try:
                        from hermes_cli.tui.tool_panel import ToolPanel as _TP
                        child_count = sum(1 for c in widget._body.children if isinstance(c, _TP))
                    except AttributeError:  # il-ex-1-exempt: swallow
                        # child_count is best-effort; zero is a safe fallback for display
                        pass
                collapsed_mark = f" {GLYPH_EXPAND}" if widget.collapsed else f" {GLYPH_COLLAPSE}"
                anchors.append(BrowseAnchor(
                    anchor_type=BrowseAnchorType.TOOL_BLOCK,
                    widget=widget,
                    label=f"Group{collapsed_mark} · {label_text} ({child_count})",
                    turn_id=turn_id,
                ))
            elif isinstance(widget, StreamingCodeBlock):
                if widget.is_mounted and widget._state != "STREAMING":
                    anchors.append(BrowseAnchor(
                        anchor_type=BrowseAnchorType.CODE_BLOCK,
                        widget=widget,
                        label=f"Code · {widget._lang or 'text'}",
                        turn_id=turn_id,
                    ))
            elif isinstance(widget, _TH):
                if _group_body_cls is not None and _tool_group_cls is not None:
                    parent = getattr(widget, "parent", None)
                    grandparent = getattr(parent, "parent", None)
                    if isinstance(grandparent, _tool_group_cls) and grandparent.collapsed:
                        continue
                label = widget._label or "Tool"
                if widget.has_class("--diff-header"):
                    label = f"Diff · {label}"
                anchors.append(BrowseAnchor(
                    anchor_type=BrowseAnchorType.TOOL_BLOCK,
                    widget=widget,
                    label=label,
                    turn_id=turn_id,
                ))
            else:
                try:
                    from hermes_cli.tui.sub_agent_panel import SubAgentPanel as _SAP, CollapseState as _CS
                    if isinstance(widget, _SAP) and widget._depth == 0:
                        hdr_label = getattr(getattr(widget, "_header", None), "_label", None)
                        hdr_text = ""
                        if hdr_label is not None:
                            try:
                                hdr_text = str(hdr_label.renderable)
                            except (AttributeError, TypeError):  # il-ex-1-exempt: swallow AttributeError/TypeError from str(hdr_label.renderable); hdr_text stays empty string, anchor label falls back to plain "Agent"
                                # hdr_text string conversion failed; empty label is a safe display fallback
                                pass
                        anchors.append(BrowseAnchor(
                            anchor_type=BrowseAnchorType.SUBAGENT_ROOT,
                            widget=widget,
                            label=f"Agent · {hdr_text}" if hdr_text else "Agent",
                            turn_id=turn_id,
                        ))
                        if widget.collapse_state == _CS.COLLAPSED:
                            continue
                except (ImportError, AttributeError):  # il-ex-1-exempt: swallow ImportError/AttributeError from SubAgentPanel import; widget absent from build or unmounted, anchor skipped safely
                    pass  # SubAgentPanel not available in this build or widget unmounted; skip anchor safely
                if _IMW is not None and isinstance(widget, _IMW):
                    anchors.append(BrowseAnchor(
                        anchor_type=BrowseAnchorType.MEDIA,
                        widget=widget,
                        label=f"Media · {widget._kind} · {_su(widget._url)}",
                        turn_id=turn_id,
                    ))
        self._browse_anchors = anchors
        # MMP-M4: BrowseService is the single owner; no dual-write to app needed.
        if anchors:
            self._browse_cursor = min(self._browse_cursor, len(anchors) - 1)
        else:
            self._browse_cursor = 0
        if app.browse_mode and not anchors:
            app._flash_hint("No turns to browse — start a conversation first", 2.0)
        if app.browse_mode:
            self.apply_browse_pips()
        self._refresh_minimap()

    def jump_anchor(
        self,
        direction: int,
        filter_type: "BrowseAnchorType | None" = None,
    ) -> None:
        """Jump to next/previous anchor, optionally filtered by type."""
        transcript = getattr(self.app,'_svc_transcript',None)
        if transcript is not None and transcript.enabled:
            self.app.run_worker(self._archive_jump(direction,filter_type),group='history-browse',exclusive=True)
            return
        if not self._browse_anchors:
            self.rebuild_browse_anchors()
        if not self._browse_anchors:
            return
        candidates = [
            (i, a) for i, a in enumerate(self._browse_anchors)
            if filter_type is None or a.anchor_type == filter_type
        ]
        if not candidates:
            return
        cur = self._browse_cursor  # MMP-M4: service is single owner
        if direction == 1:
            for idx, anchor in candidates:
                if idx > cur:
                    self.focus_anchor(idx, anchor)
                    return
            self.focus_anchor(*candidates[0])
        else:
            for idx, anchor in reversed(candidates):
                if idx < cur:
                    self.focus_anchor(idx, anchor)
                    return
            self.focus_anchor(*candidates[-1])

    def focus_anchor(self, idx: int, anchor: "BrowseAnchor", *, _retry: bool = True) -> None:
        """Scroll to and highlight the given anchor."""
        from hermes_cli.tui.widgets import OutputPanel
        app = self.app
        if anchor.locator is not None:
            app.run_worker(app._svc_transcript.reveal(anchor.locator),group='history-browse',exclusive=True)
            return
        w = anchor.widget
        if not getattr(w, "is_mounted", False):
            if _retry:
                self.rebuild_browse_anchors()
                for new_idx, new_anchor in enumerate(self._browse_anchors):
                    if new_anchor.anchor_type == anchor.anchor_type:
                        self.focus_anchor(new_idx, new_anchor, _retry=False)
                        return
            return
        self._browse_cursor = idx  # MMP-M4: service is single owner; app property proxies here
        try:
            output = app.query_one(OutputPanel)
            output._last_scroll_origin = "browse_jump"
            output.scroll_state = ScrollState.JUMPED
            output.scroll_to_widget(w, animate=True, center=True)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        self.clear_browse_highlight()
        w.add_class("--browse-focused")
        self.update_browse_status(anchor)
        self._refresh_minimap()

    def clear_browse_highlight(self) -> None:
        """Remove --browse-focused CSS class from all widgets."""
        for w in self.app.query(".--browse-focused"):
            w.remove_class("--browse-focused")

    def clear_browse_pips(self) -> None:
        """Remove all pip CSS classes and clear badge attrs from tracked widgets."""
        app = self.app
        for w in app.query(".--has-pip"):
            try:
                w.remove_class(
                    "--has-pip",
                    "--anchor-pip-turn",
                    "--anchor-pip-code",
                    "--anchor-pip-tool",
                    "--anchor-pip-diff",
                    "--anchor-pip-media",
                    "--anchor-pip-subagent",
                )
            except (AttributeError, NoMatches):  # il-ex-1-exempt: swallow AttributeError/NoMatches from remove_class on widget unmounted mid-pip-clear; skip safely, next apply_browse_pips re-applies
                # Widget unmounted between is_mounted check and mutation; skip safely
                pass
        for r in app._browse_badge_widgets:
            w = r()
            if w is None:
                continue  # DA-I M2: widget already GC'd; skip safely
            try:
                w._browse_badge = ""
            except (AttributeError, NoMatches):  # il-ex-1-exempt: swallow AttributeError/NoMatches from _browse_badge write on unmounted widget; skip safely, badge list cleared on next line
                # Widget unmounted between is_mounted check and mutation; skip safely
                pass
        app._browse_badge_widgets = []

    def apply_browse_pips(self) -> None:
        """Apply pip CSS classes and badge attrs to all anchored widgets."""
        app = self.app
        if not app._browse_markers_enabled:
            return
        # DA-I M2: prune dead weakrefs before re-applying pips.
        app._browse_badge_widgets = [r for r in app._browse_badge_widgets if r() is not None]
        self.clear_browse_pips()
        anchors = self._browse_anchors  # MMP-M4: single source of truth on service
        code_anchors = [a for a in anchors if a.anchor_type == BrowseAnchorType.CODE_BLOCK]
        total_code = len(code_anchors)
        code_seq: dict[int, int] = {id(a.widget): i + 1 for i, a in enumerate(code_anchors)}
        for anchor in anchors:
            w = anchor.widget
            try:
                if not w.is_mounted:
                    continue
            except (AttributeError, NoMatches):  # il-ex-1-exempt: swallow AttributeError/NoMatches from is_mounted probe on pip anchor; skip safely, anchor excluded from this render pass
                # Widget unmounted between is_mounted check and mutation; skip safely
                continue
            in_reasoning = _is_in_reasoning(w)
            if in_reasoning and not app._browse_reasoning_markers:
                continue
            if anchor.anchor_type == BrowseAnchorType.TURN_START:
                pip_cls = "--anchor-pip-turn"
            elif anchor.anchor_type == BrowseAnchorType.CODE_BLOCK:
                pip_cls = "--anchor-pip-code"
            elif anchor.anchor_type == BrowseAnchorType.TOOL_BLOCK:
                try:
                    pip_cls = "--anchor-pip-diff" if w.has_class("--diff-header") else "--anchor-pip-tool"
                except AttributeError:  # il-ex-1-exempt: swallow
                    pip_cls = "--anchor-pip-tool"  # has_class() unavailable on unmounted widget; fall back to tool pip
            elif anchor.anchor_type == BrowseAnchorType.MEDIA:
                pip_cls = "--anchor-pip-media"
            elif anchor.anchor_type == BrowseAnchorType.SUBAGENT_ROOT:
                pip_cls = "--anchor-pip-subagent"
            else:
                continue
            try:
                w.add_class("--has-pip", pip_cls)
            except (AttributeError, NoMatches):  # il-ex-1-exempt: swallow AttributeError/NoMatches from add_class on pip widget unmounted mid-apply; skip safely, pip absent this frame
                # Widget unmounted between is_mounted check and mutation; skip safely
                continue
            if anchor.anchor_type == BrowseAnchorType.CODE_BLOCK and len(app._browse_badge_widgets) < 200:
                seq = code_seq.get(id(w), 0)
                lang = getattr(w, "_lang", "") or "text"
                badge = f"{lang} · {seq}/{total_code}"
                try:
                    w._browse_badge = badge
                    app._browse_badge_widgets.append(weakref.ref(w))  # DA-I M2
                except (AttributeError, NoMatches):  # il-ex-1-exempt: swallow AttributeError/NoMatches from _browse_badge write on unmounted code-block widget; badge skipped, pip already applied
                    # Widget unmounted between is_mounted check and mutation; skip safely
                    pass
            elif pip_cls == "--anchor-pip-diff" and len(app._browse_badge_widgets) < 200:
                try:
                    w._browse_badge = "± diff"  # il-glyph-exempt: pre-DSR literal
                    app._browse_badge_widgets.append(weakref.ref(w))  # DA-I M2
                    w.refresh()
                except (AttributeError, NoMatches):  # il-ex-1-exempt: swallow AttributeError/NoMatches from diff badge write on unmounted widget; badge skipped, pip class already applied
                    # Widget unmounted between is_mounted check and mutation; skip safely
                    pass

    def update_browse_status(self, anchor: "BrowseAnchor") -> None:
        """Update _browse_hint reactive with current anchor context."""
        app = self.app
        if anchor.locator is not None:
            app._browse_hint = f'{anchor.label} · Output {anchor.turn_id}'
            self._refresh_minimap()
            return
        anchors = self._browse_anchors
        typed = [a for a in anchors if a.anchor_type == anchor.anchor_type]
        pos = next((i + 1 for i, a in enumerate(typed) if a is anchor), 1)
        total = len(typed)
        glyph = _BROWSE_TYPE_GLYPH.get(anchor.anchor_type.value, "")
        prefix = f"{glyph} " if glyph else ""
        hint = f"{prefix}{anchor.label} {pos}/{total} · Turn {anchor.turn_id}"
        if app._browse_markers_enabled:
            hint += "  \\ map"
        app._browse_hint = hint

    # --- Plan panel tool scroll ---

    def scroll_to_tool(self, tool_call_id: str, locator=None):
        """Scroll and highlight the ToolPanel with the given tool_call_id.

        Returns True if found, False if not mounted yet.
        """
        transcript = getattr(self.app,'_svc_transcript',None)
        if transcript is not None and transcript.enabled:
            return self._archive_tool(tool_call_id,locator)
        from hermes_cli.tui.tool_panel import ToolPanel
        from hermes_cli.tui.widgets import OutputPanel
        try:
            output = self.app.query_one(OutputPanel)
            for panel in output.query(ToolPanel):
                if getattr(panel, "_plan_tool_call_id", None) == tool_call_id:
                    output._last_scroll_origin = "browse_jump"
                    output.scroll_state = ScrollState.JUMPED
                    output.scroll_to_widget(panel, animate=True, center=True)
                    self.clear_browse_highlight()
                    # F-2 contract (concept v0.7 FA-4): scroll_to_tool flashes --browse-focused, does NOT call panel.focus().
                    panel.add_class("--browse-focused")
                    return True
        except NoMatches:  # il-ex-1-exempt: swallow
            # OutputPanel not mounted; scroll unavailable — correct to skip
            pass
        except Exception:  # il-ex-1-exempt: scroll is best-effort; failure is logged and safe to skip
            _log.debug("scroll_to_tool: scroll failed for tool_call_id=%r", tool_call_id, exc_info=True)
        return False

    # --- SubAgent browse navigation ---

    def action_jump_subagent_prev(self) -> None:
        self.jump_anchor(-1, BrowseAnchorType.SUBAGENT_ROOT)

    def action_jump_subagent_next(self) -> None:
        self.jump_anchor(+1, BrowseAnchorType.SUBAGENT_ROOT)

    # --- ToolPanel J/K navigation ---

    def focus_tool_panel(self, direction: int) -> None:
        """Focus the next (direction=+1) or prev (direction=-1) ToolPanel."""
        app = self.app
        transcript = getattr(app,'_svc_transcript',None)
        if transcript is not None and transcript.enabled:
            app.run_worker(self._archive_jump(direction,BrowseAnchorType.TOOL_BLOCK,focus=True),
                           group='history-browse',exclusive=True)
            return
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        try:
            navigable = [w for w in app.query(_TP) if w.is_attached]
        except (AttributeError, NoMatches):  # il-ex-1-exempt: DOM partly unmounted during teardown; navigation is a no-op
            _log.debug("focus_tool_panel: query failed", exc_info=True)
            return
        if not navigable:
            return
        focused = app.focused
        try:
            idx = navigable.index(focused)
            next_idx = (idx + direction) % len(navigable)
        except ValueError:  # il-ex-1-exempt: swallow ValueError from navigable.index when focused widget not in list; falls back to first or last panel index
            next_idx = 0 if direction > 0 else len(navigable) - 1
        navigable[next_idx].focus()

    ARCHIVE_KINDS = {
        BrowseAnchorType.TURN_START: ('user',),
        BrowseAnchorType.CODE_BLOCK: ('code',),
        BrowseAnchorType.TOOL_BLOCK: ('tool',),
        BrowseAnchorType.MEDIA: ('image','media','audio','video'),
        BrowseAnchorType.SUBAGENT_ROOT: ('subagent',),
    }

    def _archive_anchor(self,descriptor):
        from ..transcript.copy import _worker
        from ..transcript.navigation import ArchiveLocator
        kind = (descriptor['metadata'].get('browse_anchor_kind') or descriptor['metadata'].get('projection_kind') or descriptor['kind'])
        anchor_type = next((anchor for anchor,kinds in self.ARCHIVE_KINDS.items() if kind in kinds),None)
        if anchor_type is None:
            return None
        window = self.app._output_panel.history_window
        widget = window.views.get(descriptor['entry_id']) if window else None
        locator = ArchiveLocator(descriptor.get('source_session_id',descriptor['session_id']),
                                 descriptor['entry_id'],revision=descriptor['current_revision'])
        label = str(descriptor['metadata'].get('title') or descriptor['metadata'].get('tool_name') or kind)[:80]
        return BrowseAnchor(anchor_type,widget,label,descriptor['entry_seq'],locator)

    async def _archive_anchors(self):
        from ..transcript.copy import _worker
        service = self.app._svc_transcript
        if service.store is None:
            return
        generation = service.generation
        charge = service.ledger.reserve('browse-index-read',service.policy.read_page_bytes,metadata=service.policy.page_entries)
        try:
            page = await _worker(service.store.page_entries,service.store.session_id,None,
                                          'backward',service.policy.page_entries,service.policy.read_page_bytes)
            aggregates = await _worker(service.store.db.transcript_minimap,service.store.session_id,
                                                 service.policy.page_entries,
                                                 tuple(kind for values in self.ARCHIVE_KINDS.values() for kind in values))
            if generation != service.generation:
                return
            anchors = [anchor for item in reversed(page.records) if (anchor:=self._archive_anchor(item)) is not None]
            from ..transcript.policy import encoded_size
            charge.resize(sum(encoded_size(vars(anchor.locator))+len(anchor.label.encode('utf-8')) for anchor in anchors)
                          +encoded_size(aggregates),metadata=len(anchors)+len(aggregates))
            if self._archive_index_charge is not None:
                self._archive_index_charge.release()
            self._archive_index_charge = charge.transfer('browse-index')
            self.archive_minimap = aggregates
            self._browse_anchors = anchors
            self._refresh_minimap()
        finally:
            if charge is not self._archive_index_charge:
                charge.release()

    async def _archive_jump(self,direction,filter_type=None,focus=False):
        from ..transcript.copy import _worker
        service = self.app._svc_transcript
        if service.store is None:
            return
        generation,store = service.generation,service.store
        kinds = self.ARCHIVE_KINDS.get(filter_type) if filter_type else tuple(k for values in self.ARCHIVE_KINDS.values() for k in values)
        order = 'forward' if direction>0 else 'backward'
        charge = service.ledger.reserve('browse-target',service.policy.descriptor_metadata_bytes,metadata=1)
        try:
            cursor = self._browse_cursor or None
            focused = self.app.focused
            if focus and hasattr(focused,'descriptor'):
                current = await _worker(store.lookup_entry,store.session_id,focused.descriptor['entry_id'],
                                                  source_session_id=focused.descriptor['session_id'])
                if current is not None:
                    cursor = current['entry_seq']
            descriptor = await _worker(store.db.transcript_view_anchor,store.session_id,
                                                cursor,order,kinds)
            if descriptor is None:
                descriptor = await _worker(store.db.transcript_view_anchor,store.session_id,None,order,kinds)
            if generation != service.generation or descriptor is None:
                return
            anchor = self._archive_anchor(descriptor)
            result = await service.reveal(anchor.locator,focus)
            if result.status=='revealed':
                self._browse_cursor = descriptor['entry_seq']
                self.update_browse_status(anchor)
        finally:
            charge.release()

    async def _archive_tool(self,tool_call_id,locator=None):
        from ..transcript.copy import _worker
        from ..transcript.navigation import ArchiveLocator,RevealResult
        service = self.app._svc_transcript
        if locator is None:
            generation,store = service.generation,service.store
            if store is None:
                return RevealResult('unavailable','read_failure')
            descriptor = await _worker(store.db.transcript_view_anchor,store.session_id,None,'backward',None,tool_call_id)
            if generation != service.generation:
                return RevealResult('stale_session')
            if descriptor is None:
                self.app._flash_hint('History target unavailable',2)
                return RevealResult('missing')
            locator = ArchiveLocator(descriptor['source_session_id'],descriptor['entry_id'],revision=descriptor['current_revision'])
        return await service.reveal(locator,focus=False)
