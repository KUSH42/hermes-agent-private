"""Right-click context menu items service extracted from _app_context_menu.py."""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..transcript.copy import archive_copy

from textual.css.query import NoMatches

from .base import AppService
from hermes_cli.tui.constants import GLYPH_COLLAPSE, GLYPH_EXPAND
from .feedback import WARN as _WARN
from hermes_cli.tui.io_boundary import safe_open_url

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)

# WIRE-11-PASTE-GATE: clipboard payloads longer than this are routed through
# the PastePreviewModal so the user can confirm before commit. 8000 chars
# (~100 lines of 80-col code) is the empirical inflection where a preview
# starts adding value; flagged for tuning post-merge.
_PASTE_PREVIEW_THRESHOLD: int = 8000


class ContextMenuService(AppService):
    """
    Right-click context menu display, clipboard copy, and tool panel path actions.
    Migrated from _ContextMenuMixin in _app_context_menu.py.

    Methods:
      handle_click             — core logic of on_click (button routing)
      show_context_menu_for_focused
      show_context_menu_at
      on_path_search_provider_batch
      build_context_items
      copy_code_block          — was _copy_code_block
      copy_tool_output         — was _copy_tool_output
      build_tool_block_menu_items  — was _build_tool_block_menu_items
      copy_path_action         — was _copy_path_action
      open_external_url        — was _open_external_url
      on_copyable_rich_log_link_clicked
      open_path_action         — was _open_path_action
      copy_all_output          — was _copy_all_output
      copy_panel               — was _copy_panel
      copy_text                — was _copy_text
      paste_into_input         — was _paste_into_input
      clear_input              — was _clear_input
      on_tool_panel_path_focused
      dismiss_all_info_overlays — was _dismiss_all_info_overlays
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self._paste_done: bool = True  # sentinel; set to False before each async paste
        self._paste_gen: int = 0  # generation counter; incremented on each paste_into_input call

    def offer_history_export(self,snapshot):
        """Own the export dialog for copies that exceed resident capacity."""
        from ..transcript.resources import CapacityError
        try:
            from ..transcript.export import HistoryExportDialog
            cwd = getattr(self.app.cli,'cwd',None) or os.getcwd()
            if snapshot.incomplete and not snapshot.incomplete_accepted:
                from ..transcript.confirmation import IncompleteHistoryDialog
                from dataclasses import replace
                def confirmed(accepted):
                    if accepted and snapshot.valid(self.app._svc_transcript):
                        self.offer_history_export(replace(snapshot,incomplete_accepted=True))
                self.app.push_screen(IncompleteHistoryDialog(self.app._svc_transcript),confirmed)
            else:
                self.app.push_screen(HistoryExportDialog(self.app._svc_transcript,snapshot,cwd))
        except CapacityError:
            _log.debug('History dialog capacity unavailable',exc_info=True)
            self.app._svc_transcript.show_capacity()

    def open_history_detail(self,locator):
        from ..transcript.detail import HistoryDetailDialog
        from ..transcript.resources import CapacityError
        try:
            self.app.push_screen(HistoryDetailDialog(self.app._svc_transcript,locator))
        except CapacityError:
            _log.debug('History dialog capacity unavailable',exc_info=True)
            self.app._svc_transcript.show_capacity()

    async def handle_click(self, event: Any) -> None:
        """Core logic of on_click — routes left/right button events."""
        app = self.app
        if event.button == 1:
            from hermes_cli.tui.widgets import OutputPanel as _OP, HistorySearchOverlay as _HSO
            node = getattr(event, "widget", None)
            while node is not None:
                if isinstance(node, (_OP, _HSO)):
                    return
                node = getattr(node, "parent", None)
            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                app.query_one(_HI).focus()
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return
        if event.button != 3:
            return
        items = self.build_context_items(event)
        if not items:
            return
        event.prevent_default()
        sx = event.screen_x if event.screen_x is not None else event.x
        sy = event.screen_y if event.screen_y is not None else event.y
        await self.show_context_menu_at(items, sx, sy)

    async def show_context_menu_for_focused(self) -> None:
        """Show context menu at the center of the currently focused widget."""
        app = self.app
        widget = app.focused
        items: list = []
        if widget is not None:
            class _FakeEvent:
                button = 3
                widget = None
            fake = _FakeEvent()
            fake.widget = widget
            items = self.build_context_items(fake)
        if not items:
            return
        x, y = 0, 0
        if widget is not None:
            try:
                region = widget.content_region
                x = region.x + region.width // 2
                y = region.y + region.height // 2
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                # Region unavailable; use (0, 0) as fallback position — correct for menu placement
                pass
        await self.show_context_menu_at(items, x, y)

    async def show_context_menu_at(self, items: list, x: int, y: int) -> None:
        """Position and reveal the ContextMenu at given screen coordinates."""
        try:
            from hermes_cli.tui.context_menu import ContextMenu as _CM
            await self.app.query_one(_CM).show(items, x, y)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def on_path_search_provider_batch(self, message: Any) -> None:
        """Relay PathSearchProvider.Batch to HermesInput (siblings can't bubble)."""
        try:
            from hermes_cli.tui.input.widget import HermesInput
            self.app.query_one(HermesInput).on_path_search_provider_batch(message)
        except (NoMatches, ImportError):  # il-ex-1-exempt: safe to skip — NoMatches or ImportError relaying PathSearchProvider.Batch to HermesInput; sibling absent, message dropped intentionally
            pass

    def build_context_items(self, event: Any) -> list:
        """Walk the clicked widget's parent chain and return context menu items.  # il-glyph-exempt: pre-DSR literal

        Priority (first match wins):
        1. ToolBlock / ToolHeader → tool copy + expand/collapse + copy-all
        2. MessagePanel          → copy selected (if any) + copy full response
        3. HermesInput / #input-row → paste hint + clear input
        4. Fallback              → copy selected only (if selection is active)
        """
        from hermes_cli.tui.context_menu import MenuItem
        from hermes_cli.tui.constants import ICON_COPY

        widget = getattr(event, "widget", None)
        if widget is None:
            return []

        node = widget
        while node is not None:
            from ..transcript.replay import HistoricalEntry
            if isinstance(node,HistoricalEntry):
                from ..transcript.navigation import ArchiveLocator
                locator = ArchiveLocator(node.descriptor['session_id'],node.descriptor['entry_id'],
                                         revision=node.descriptor['current_revision'])
                items = [MenuItem('Copy output','',lambda w=node:archive_copy(self.app,w)),
                         MenuItem('View detail','d',lambda target=locator:self.open_history_detail(target))]
                if self.app._svc_transcript.capture_history_selection() is not None:
                    items.insert(0,MenuItem('Copy selected','',lambda:archive_copy(self.app,selection=True)))
                return items
            try:
                from hermes_cli.tui.tool_blocks import ToolBlock as _TB
                if isinstance(node, _TB):
                    return self.build_tool_block_menu_items(node)
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading ToolBlock during context walk; module absent in test harness, walker continues to next widget type
                pass

            try:
                from hermes_cli.tui.tool_blocks import ToolHeader as _TH, ToolBlock as _TB
                if isinstance(node, _TH):
                    parent = node.parent
                    if isinstance(parent, _TB):
                        return self.build_tool_block_menu_items(parent)
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading ToolHeader during context walk; module absent in test harness, walker continues to next widget type
                pass

            try:
                from hermes_cli.tui.widgets import StreamingCodeBlock as _SCB
                if isinstance(node, _SCB):
                    cb = node
                    items = [
                        MenuItem("⎘  Copy code block", "", lambda b=cb: self.copy_code_block(b)),
                    ]
                    if cb.can_toggle():
                        items.append(MenuItem(f"{GLYPH_EXPAND}/{GLYPH_COLLAPSE}  Expand/Collapse", "", lambda b=cb: b.toggle_collapsed()))
                    return items
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading StreamingCodeBlock during context walk; module absent in test harness, walker continues to next widget type
                pass

            try:
                from hermes_cli.tui.widgets import UserMessagePanel as _UMP
                if isinstance(node, _UMP):
                    if getattr(getattr(self.app, "_svc_transcript", None), "enabled", False):
                        return [MenuItem("⎘  Copy message", "", lambda w=node: archive_copy(self.app, w))]
                    msg_text = getattr(node, "_message", "")
                    if msg_text:
                        return [MenuItem("⎘  Copy message", "", lambda t=msg_text: self.app._svc_theme.copy_text_with_hint(t))]
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading UserMessagePanel during context walk; module absent in test harness, walker continues to next widget type
                pass

            try:
                from hermes_cli.tui.widgets import MessagePanel as _MP
                if isinstance(node, _MP):
                    panel = node
                    items = []
                    selected = self.app._svc_theme.get_selected_text()
                    if selected:
                        sel_text = selected
                        items.append(MenuItem("⎘  Copy selected", "", lambda t=sel_text: self.app._svc_theme.copy_text_with_hint(t)))
                    items.append(MenuItem("⎘  Copy full response", "", lambda p=panel: self.copy_panel(p)))
                    if self.app._svc_transcript.enabled:
                        items.append(MenuItem('Copy raw response','',lambda p=panel:archive_copy(self.app,p,raw=True)))
                    return items
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading MessagePanel during context walk; module absent in test harness, walker continues to fallback selection handler
                pass

            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                if isinstance(node, _HI):
                    items = []
                    sel = getattr(node, "selection", None)
                    if sel is not None and not sel.is_empty:
                        try:
                            sel_text = node.get_text_range(sel.start, sel.end)
                        except Exception:  # il-ex-1-exempt: fallback — AttributeError from get_text_range not available in this widget version; falls back to selected_text attribute
                            # get_text_range not available in this widget version; fall back to selected_text
                            sel_text = getattr(node, "selected_text", "")
                        if sel_text:
                            items.append(MenuItem("⎘  Copy selected", "ctrl+c", lambda t=sel_text: self.app._svc_theme.copy_text_with_hint(t)))
                    items += [
                        MenuItem(f"{ICON_COPY}  Paste", "ctrl+v", lambda: self.paste_into_input()),
                        MenuItem("✕  Clear input", "", lambda: self.clear_input()),  # il-glyph-exempt: pre-DSR literal
                    ]
                    return items
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading HermesInput during context walk; module absent in test harness, walker continues to input-row id fallback
                pass

            try:
                # il-arc-3-exempt: context-menu walker must isinstance-check the plan_panel widget; module is the canonical owner — no public alias exists and routing through an indirection layer would add a fragile second source of truth (matches the pre-existing _TB/_TH/_SCB/_UMP/_MP/_HI walk pattern above)
                from hermes_cli.tui.widgets.plan_panel import _PlanEntry as _PE
                if isinstance(node, _PE):
                    return self._build_plan_entry_menu(node)
            except ImportError:  # il-ex-1-exempt: safe to skip — ImportError loading _PlanEntry during context walk; module absent in test harness, walker continues to input-row id fallback
                pass

            if getattr(node, "id", None) == "input-row":
                return [
                    MenuItem(f"{ICON_COPY}  Paste", "ctrl+v", lambda: self.paste_into_input()),
                    MenuItem("✕  Clear input", "", lambda: self.clear_input()),  # il-glyph-exempt: pre-DSR literal
                ]

            node = getattr(node, "parent", None)

        items = []
        selected = self.app._svc_theme.get_selected_text()
        if selected:
            sel_text = selected
            items.append(MenuItem("⎘  Copy selected", "", lambda t=sel_text: self.app._svc_theme.copy_text_with_hint(t)))
        from hermes_cli.tui.constants import ICON_COPY
        items.append(MenuItem(f"{ICON_COPY}  Paste", "ctrl+v", lambda: self.paste_into_input()))
        return items

    # --- Context menu action helpers ---

    def copy_code_block(self, block: Any) -> None:
        """Copy a StreamingCodeBlock's plain-text content to clipboard and flash footer."""
        if archive_copy(self.app, block, code_only=True):
            return
        try:
            content = block.copy_content()
            self.app._svc_theme.copy_text_with_hint(content)
            if hasattr(block, "flash_copy"):
                block.flash_copy()
        except Exception:
            _log.debug("copy action failed", exc_info=True)
            self.app._flash_hint("copy failed", 1.5, level=_WARN)

    def copy_tool_output(self, block: Any) -> None:
        """Copy a ToolBlock's plain-text content to clipboard and flash hint."""
        if archive_copy(self.app, block):
            return
        try:
            content = block.copy_content()
            self.app._svc_theme.copy_text_with_hint(content)
        except Exception:
            _log.debug("copy action failed", exc_info=True)
            self.app._flash_hint("copy failed", 1.5, level=_WARN)

    def build_tool_block_menu_items(self, block: Any) -> list:
        """Build context menu items for a ToolBlock, including path actions."""
        from hermes_cli.tui.context_menu import MenuItem
        items: list[MenuItem] = []
        opener = "open" if sys.platform == "darwin" else "xdg-open"

        header = getattr(block, "_header", None)
        header_path = getattr(header, "_full_path", None) if header is not None else None
        diff_path = getattr(block, "_diff_file_path", None)
        path = header_path or diff_path
        is_url = getattr(header, "_is_url", False) if path == header_path and header is not None else False

        if path:
            if is_url:
                items += [
                    MenuItem("Open link",  "", lambda p=path, h=header, o=opener: self.open_path_action(h, p, o, False)),
                    MenuItem("Copy link",  "", lambda p=path, h=header:            self.copy_path_action(h, p)),
                ]
            else:
                items += [
                    MenuItem("Open",                   "", lambda p=path, h=header, o=opener: self.open_path_action(h, p, o, False)),
                    MenuItem("Copy path",              "", lambda p=path, h=header:            self.copy_path_action(h, p)),
                    MenuItem("Open containing folder", "", lambda p=path, h=header, o=opener: self.open_path_action(h, p, o, True)),
                ]

        sep = bool(path)
        items += [
            MenuItem("⎘  Copy tool output", "", lambda b=block: self.copy_tool_output(b), separator_above=sep),
            MenuItem(f"{GLYPH_EXPAND}/{GLYPH_COLLAPSE}  Expand/Collapse", "", lambda b=block: b.toggle()),
            MenuItem("⎘  Copy all output",  "", lambda: self.copy_all_output(), separator_above=True),
        ]
        return items

    def copy_path_action(self, header: Any, path: str) -> None:
        """Copy path/URL to clipboard. Event-loop only."""
        self.app._svc_theme.copy_text_with_hint(path)
        if header is not None:
            header.flash_success()

    def open_external_url(self, url: str) -> None:
        """Open a URL or file:// path in the system browser/file manager."""
        _ALLOWED = ("http://", "https://", "file://")
        if not any(url.startswith(s) for s in _ALLOWED):
            return
        safe_open_url(self.app, url)

    def on_copyable_rich_log_link_clicked(self, event: Any) -> None:
        """Handle link clicks bubbled from CopyableRichLog widgets."""
        if getattr(event, "ctrl", False):
            self.open_external_url(event.url)
        else:
            self.app._svc_theme.copy_text_with_hint(event.url)

    def open_path_action(self, header: Any, path: str, opener: str, folder: bool) -> None:  # noqa: ARG002
        """Open file/URL or containing folder via safe_open_url."""
        target = str(Path(path).parent) if folder else path
        _err_fired = False

        def _on_error(exc: Exception, h: Any = header) -> None:
            nonlocal _err_fired
            _err_fired = True
            if h is not None and h.is_mounted:
                h.flash_error()

        safe_open_url(
            self.app,
            Path(target).resolve().as_uri(),
            on_error=_on_error if header is not None else None,
        )
        if header is not None and not _err_fired:
            header.flash_success()

    def copy_all_output(self) -> None:
        """Copy plain text from every CopyableRichLog in the output panel."""
        if archive_copy(self.app):
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog as _CRL
            parts = [log.copy_content() for log in self.app.query(_CRL)]
            content = "\n".join(p for p in parts if p)
            self.app._svc_theme.copy_text_with_hint(content)
        except Exception:
            _log.debug("copy action failed", exc_info=True)
            self.app._flash_hint("copy failed", 1.5, level=_WARN)

    def copy_panel(self, panel: Any) -> None:
        """Copy a MessagePanel's response log content to clipboard."""
        if archive_copy(self.app, panel):
            return
        try:
            from hermes_cli.tui.widgets import MessagePanel as _MP, CopyableRichLog as _CRL
            if isinstance(panel, _MP):
                content = panel.all_prose_text()
            elif isinstance(panel, _CRL):
                content = panel.copy_content()
            else:
                return
            self.app._svc_theme.copy_text_with_hint(content)
        except Exception:
            _log.debug("copy action failed", exc_info=True)
            self.app._flash_hint("copy failed", 1.5, level=_WARN)

    def copy_text(self, text: str) -> None:
        """Copy arbitrary text to clipboard and flash hint."""
        self.app._svc_theme.copy_text_with_hint(text)

    # ------------------------------------------------------------------
    # WIRE-8-CTXMENU: plan-entry context menu
    # ------------------------------------------------------------------

    def _build_plan_entry_menu(self, entry: Any) -> list:
        """Build the context menu for a _PlanEntry widget.

        Returns an empty list when the entry has no tool_call_id (LOW-2:
        nothing actionable). When the live view is gone, falls back to the
        two history-safe items (detail + copy tool name).
        """
        from hermes_cli.tui.context_menu import MenuItem
        from hermes_cli.tui.constants import ICON_COPY

        tid = entry._tool_call_id
        if not tid:
            return []

        live = None
        try:
            live = self.app._svc_tools.live_by_id(tid)
        except Exception:  # il-ex-1-exempt: service may be detached in test harness; treat as no-live-view fallback below
            _log.debug("_build_plan_entry_menu: live_by_id failed", exc_info=True)
            live = None

        copy_item = MenuItem(
            f"{ICON_COPY}  Copy tool name",
            "",
            lambda e=entry: self._copy_plan_tool_name(e),
        )
        detail_item = MenuItem(
            "ℹ  View detail", "d", lambda e=entry: e.action_detail(),  # il-glyph-exempt: pre-DSR literal
        )

        if live is None:
            # Live view archived — only history-safe actions remain.
            return [detail_item, copy_item]

        return [
            MenuItem("→  Jump to tool", "enter", lambda e=entry: e._jump()),  # il-glyph-exempt: pre-DSR literal
            MenuItem("✕  Cancel", "c", lambda e=entry: e.action_cancel()),  # il-glyph-exempt: pre-DSR literal
            copy_item,
            detail_item,
        ]

    def _copy_plan_tool_name(self, entry: Any) -> None:
        """Copy the tool name for a plan entry; falls back to a flash on miss."""
        broker = None
        try:
            broker = self.app._svc_tools._plan_broker
        except Exception:  # il-ex-1-exempt: service chain may be detached; broker None falls through to flash branch below
            _log.debug("_copy_plan_tool_name: broker lookup failed", exc_info=True)
            broker = None

        name = ""
        if broker is not None:
            try:
                call = broker.lookup_planned_call(entry._tool_call_id)
                name = getattr(call, "tool_name", "") if call else ""
            except Exception:  # il-ex-1-exempt: lookup_planned_call should never raise but defensive path keeps menu click safe
                _log.debug("_copy_plan_tool_name: lookup_planned_call failed", exc_info=True)
                name = ""

        if name:
            self.app._svc_theme.copy_text_with_hint(name)
        else:
            entry._flash("no tool name", tone="warn", duration=0.8)

    def paste_into_input(self) -> None:
        """Paste into input: app clipboard first, then OS clipboard fallback."""
        text = self.app.clipboard
        if text:
            self._paste_text_into_input(text)
            return
        # Fall back to OS clipboard via ClipboardService (off-thread, no UI freeze).
        # _paste_done tracks whether the callback fired before the 50 ms flicker guard.
        self._paste_done = False
        self._paste_gen += 1
        gen = self._paste_gen

        def _show_checking() -> None:
            if not self._paste_done and self._paste_gen == gen:
                self.app._flash_hint("⏳ checking…", 1.0)

        self.app._track_timer(0.05, _show_checking, name="context_menu.checking_hint")
        self.app._svc_clipboard.read_text(self._paste_text_into_input)

    def _paste_text_into_input(self, text: str, *, force_preview: bool = False) -> None:
        """Insert text at cursor and flash hint; focus input even on empty.

        WIRE-11-PASTE-GATE: when ``force_preview`` is True (slash entry) or
        ``len(text) > _PASTE_PREVIEW_THRESHOLD``, the text is routed through
        ``PastePreviewModal`` instead of being committed directly. The
        ``force_preview`` kwarg is keyword-only and defaults False so existing
        callbacks that pass the bound method positionally remain source-
        compatible.
        """
        self._paste_done = True
        if not text:
            try:
                self.app.query_one("#input-area").focus()
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            self.app._flash_hint("clipboard empty", 1.5)
            return
        if force_preview or len(text) > _PASTE_PREVIEW_THRESHOLD:
            from hermes_cli.tui.overlays.paste_preview import PastePreviewModal
            self.app.push_screen(
                PastePreviewModal(text=text),
                self._on_paste_preview_result,
            )
            return
        self._insert_text_into_input(text)

    def _insert_text_into_input(self, text: str) -> None:
        """Direct commit path — insert text into the input widget and flash."""
        try:
            inp = self.app.query_one("#input-area")
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        if hasattr(inp, "insert_text"):
            inp.insert_text(text)
        else:
            inp.value = f"{getattr(inp, 'value', '')}{text}"
        inp.focus()
        self.app._flash_hint(f"⎘  {len(text)} chars pasted", 1.2)

    def _on_paste_preview_result(self, result: "str | None") -> None:
        """WIRE-11-PASTE-GATE: dispatch the modal's dismiss result."""
        if result is None:
            self.app._flash_hint("paste cancelled", 1.5)
            return
        self._insert_text_into_input(result)

    def clear_input(self) -> None:
        """Clear the input content."""
        try:
            inp = self.app.query_one("#input-area")
            if hasattr(inp, "clear"):
                inp.clear()
            elif hasattr(inp, "value"):
                inp.value = ""
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    # --- ToolPanel events ---

    def on_tool_panel_path_focused(self, event: Any) -> None:
        """Flash one-shot 'press o to open file' hint when OSC 8 not available."""
        app = self.app
        if app._path_open_hint_shown:
            return
        try:
            from hermes_cli.tui.osc8 import is_supported as _osc8_supported
            if _osc8_supported():
                return
        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — Exception from osc8.is_supported check; assumes unsupported and shows plain path-open hint to user
            # osc8 support check failed; assume unsupported and show plain hint
            pass
        app._path_open_hint_shown = True
        app._flash_hint("press o to open file", 3.0)

    # --- Overlay management ---

    def dismiss_all_info_overlays(self) -> None:
        """Dismiss all info overlays — uses dismiss_overlay() for modal-registered widgets."""
        from hermes_cli.tui.overlays import (
            CommandsOverlay, ConfigOverlay, HelpOverlay, SessionOverlay,
            UsageOverlay, WorkspaceOverlay,
            ToolPanelHelpOverlay as _TPHO,
        )
        from hermes_cli.tui.context_menu import ContextMenu as _CM
        app = self.app
        # Widgets with dismiss_overlay() registered in the modal stack
        for cls in (
            HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay,
            SessionOverlay, ConfigOverlay, _TPHO, _CM,
        ):
            for widget in app.query(cls):
                # M-OV2-6: each widget is visited once per class; the elif branch below
                # catches stale entries (registered but never visible); it does NOT run
                # for widgets we just dismissed in the if-branch.
                if widget.has_class("--visible"):
                    try:
                        widget.dismiss_overlay()
                    except Exception:
                        _log.debug(
                            "dismiss_all_info_overlays: dismiss_overlay() failed for %r",
                            widget,
                            exc_info=True,
                        )
                elif widget.has_class("--modal"):
                    # Stale stack entry: widget is not visible but still registered.
                    # Pop it from the stack and strip the CSS class so HermesInput
                    # can receive focus again. This heals entries left by prior bugs
                    # (e.g. dismiss_all_info_overlays using remove_class instead of
                    # dismiss_overlay) without needing an app restart.
                    _log.warning(
                        "dismiss_all_info_overlays: stale --modal entry %r (not visible); "
                        "healing modal stack",
                        widget,
                    )
                    try:
                        widget.dismiss_overlay()
                    except Exception:
                        # Fallback: at minimum strip the CSS and pop the stack directly
                        _log.debug(
                            "dismiss_all_info_overlays: dismiss_overlay() failed for stale %r",
                            widget,
                            exc_info=True,
                        )
                        try:
                            widget.remove_class("--modal")  # il-m1: fallback in dismiss_all_info_overlays
                        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — Exception from remove_class("--modal") in dismiss_all fallback; CSS strip best-effort, pop_modal still attempted below
                            pass
                        try:
                            app.pop_modal(widget)
                        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — Exception from pop_modal in dismiss_all fallback; widget already removed from stack, focus chain restored by remove_class
                            pass
        app._svc_watchers._sync_workspace_polling_state()

    def heal_stale_modal_entries(self) -> None:
        """Pop non-visible overlays that are stuck in the modal stack.

        Called after agent stop so HermesInput can receive focus even when a
        prior overlay was dismissed via remove_class (not dismiss_overlay) and
        left a stale entry in _modal_stack.

        Regression tests: tests/tui/test_aud_i_input_overlay.py::TestModalClassCleanup.
        """
        from hermes_cli.tui.overlays import (
            CommandsOverlay, ConfigOverlay, HelpOverlay, SessionOverlay,
            UsageOverlay, WorkspaceOverlay,
            ToolPanelHelpOverlay as _TPHO,
        )
        from hermes_cli.tui.context_menu import ContextMenu as _CM
        app = self.app
        for cls in (
            HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay,
            SessionOverlay, ConfigOverlay, _TPHO, _CM,
        ):
            try:
                for widget in app.query(cls):
                    if widget.has_class("--modal") and not widget.has_class("--visible"):
                        _log.warning(
                            "heal_stale_modal_entries: stale %r in modal stack; healing",
                            type(widget).__name__,
                        )
                        try:
                            widget.dismiss_overlay()
                        except Exception:
                            _log.debug(
                                "heal_stale_modal_entries: dismiss_overlay() failed for %r",
                                widget,
                                exc_info=True,
                            )
                            try:
                                widget.remove_class("--modal")  # il-m1: fallback in heal_stale_modal_entries
                            except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — Exception from remove_class("--modal") in heal_stale fallback; CSS strip best-effort, pop_modal still attempted below
                                pass
                            try:
                                app.pop_modal(widget)
                            except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — Exception from pop_modal in heal_stale fallback; widget already removed from stack, focus chain restored by remove_class
                                pass
            except Exception:
                _log.debug(
                    "heal_stale_modal_entries: query(%s) failed", cls.__name__, exc_info=True
                )
