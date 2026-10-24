"""Context menu widget for the Hermes TUI.

Right-clicking on interactive TUI elements shows a context-sensitive
floating menu. The menu is position-clamped to stay within viewport
bounds and dismisses on blur, Escape, or item click.

``ContextMenu.can_focus = True`` is required so that ``on_blur`` fires
when the user clicks elsewhere, enabling automatic dismissal.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

logger = logging.getLogger(__name__)

from textual.app import ComposeResult
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin


@dataclass
class MenuItem:
    """A single entry in the context menu.

    ``separator_above=True`` causes a ``_ContextSep`` row to be inserted
    immediately before this item when the menu is built.
    """

    label: str                      # Rich markup supported
    shortcut: str                   # dim right-aligned hint
    action: Callable[[], None]
    separator_above: bool = False   # insert visual separator above this item


class _ContextSep(Static):
    """Visual separator row inside a ContextMenu."""

    DEFAULT_CSS = """
    _ContextSep {
        height: 1;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__("──────────────────────", **kwargs)


class _ContextItem(Static):
    """A single clickable menu item."""

    DEFAULT_CSS = """
    _ContextItem {
        height: 1;
    }
    _ContextItem.--selected {
        background: $accent 25%;
    }
    """

    def __init__(self, item: MenuItem, **kwargs) -> None:
        # Pass content at construction so it renders on first paint without
        # waiting for on_mount, which fires asynchronously as a message.
        label = item.label
        shortcut = item.shortcut
        text = f"{label}  [dim]{shortcut}[/dim]" if shortcut else label
        super().__init__(text, **kwargs)
        self._item = item

    def on_click(self) -> None:
        # L-OV-4: `prev` capture removed — focus restore is handled exclusively by
        # ContextMenu.dismiss_overlay() via _restore_focus_to(); capturing prev here was dead code.
        try:
            self._item.action()
        except Exception:
            logger.exception("ContextMenu: item action %r raised", self._item.label)
            try:
                self.app.notify(f"Action failed: {self._item.label}", severity="error", timeout=4)
            except Exception:
                logger.debug("ContextMenu: app.notify failed during action error report", exc_info=True)
        try:
            self.app.query_one(ContextMenu).dismiss_overlay()  # CMO4-13: call dismiss_overlay directly
        except NoMatches:  # il-ex-1-exempt: swallow
            pass


class ContextMenu(ModalOverlayMixin, Widget):
    """Floating context menu widget.  # il-glyph-exempt: pre-DSR literal

    Positioned absolutely at arbitrary screen coordinates via
    ``position: absolute`` CSS (see ``DEFAULT_CSS``). Rendered on the
    ``overlay`` layer so it floats above all default-layer widgets.

    Lifecycle
    ---------
    - ``show(items, screen_x, screen_y)`` rebuilds children, positions,
      adds ``--visible``, and calls ``self.focus()``.
    - ``dismiss()`` removes ``--visible``.
    - ``on_blur`` fires when focus leaves → calls ``dismiss()``.
    - ``Binding("escape", "dismiss_overlay", priority=True)`` dismisses on Esc.
    - ``_ContextItem.on_click`` calls the item action then ``dismiss()``.

    Keyboard navigation (P0-C)
    --------------------------
    Up/Down move the ``--selected`` highlight; Enter executes the selected item.
    First Down press with no selection jumps to the first non-separator item.
    """

    can_focus = True
    _push_modal_on_mount: bool = False  # permanent widget; push/pop managed in show()/dismiss_overlay()

    DEFAULT_CSS = """
    ContextMenu {
        layer: overlay;
        position: absolute;
        display: none;
        width: auto;
        height: auto;
        background: $surface;
        border: tall $primary 20%;
        padding: 0 1;
    }
    ContextMenu.--visible { display: block; }
    """

    BINDINGS = [
        Binding("escape", "dismiss_overlay", show=False, priority=True),
        Binding("up", "move_up", show=False, priority=True),
        Binding("down", "move_down", show=False, priority=True),
        Binding("enter", "execute_selected", show=False, priority=True),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._selected_index: int = -1  # -1 = no selection
        self._prev_focus: Widget | None = None  # widget focused before menu opened
        self._opener_browse_target: Widget | None = None  # W-8: browse target that opened this menu
        self._show_token: int = 0  # WID2-8/CMO5-14: per-instance init only (no class-level default)

    def on_mount(self) -> None:
        # Intentionally does NOT call ModalOverlayMixin.on_mount().
        # ContextMenu is a permanent pre-mounted widget; modal registration
        # happens lazily in show(), not at DOM mount time.
        # _opener_browse_target captured lazily in show() (MOD-M1)
        # Intentionally bypass ModalOverlayMixin.on_mount; still walk past
        # it via the MRO so future Widget.on_mount hooks are not dropped.
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_unmount(self) -> None:
        # Intentionally does NOT call ModalOverlayMixin.on_unmount().
        # Permanent widget: never removed from DOM.
        pass

    def _items(self) -> "list[_ContextItem]":
        """Return all non-separator item widgets in display order."""
        return list(self.query(_ContextItem))

    def _apply_selection(self) -> None:
        """Update --selected class to match _selected_index."""
        items = self._items()
        for i, item in enumerate(items):
            item.set_class(i == self._selected_index, "--selected")

    def action_move_up(self) -> None:
        """Move selection up, skipping separators (P0-C)."""
        items = self._items()
        if not items:
            return
        if self._selected_index <= 0:
            self._selected_index = 0
        else:
            self._selected_index = max(0, self._selected_index - 1)
        self._apply_selection()

    def action_move_down(self) -> None:
        """Move selection down; first press jumps to item 0 (P0-C)."""
        items = self._items()
        if not items:
            return
        if self._selected_index < 0:
            self._selected_index = 0
        else:
            self._selected_index = min(len(items) - 1, self._selected_index + 1)
        self._apply_selection()

    def action_execute_selected(self) -> None:
        """Execute the highlighted item and dismiss (P0-C)."""
        items = self._items()
        if 0 <= self._selected_index < len(items):
            try:
                items[self._selected_index]._item.action()
            except Exception:
                label = items[self._selected_index]._item.label
                logger.exception("ContextMenu: execute_selected action %r raised", label)
                try:
                    self.app.notify(f"Action failed: {label}", severity="error", timeout=4)
                except Exception:
                    logger.debug("ContextMenu: app.notify failed during execute_selected error report", exc_info=True)
        self.dismiss_overlay()  # CMO4-13: call dismiss_overlay directly

    async def show(self, items: list[MenuItem], screen_x: int, screen_y: int) -> None:
        """Position and reveal the context menu with the given items.

        Removes any existing children, mounts fresh ``_ContextItem`` and
        ``_ContextSep`` widgets, clamps coordinates to viewport, sets
        ``styles.offset``, adds ``--visible``, and calls ``self.focus()``
        to arm ``on_blur`` dismissal.
        """
        if not items:
            if "--modal" in self.classes or "--visible" in self.classes:
                self.dismiss_overlay()
            return

        # WID2-8: increment token; a stale concurrent coroutine will see a mismatch and abort.
        self._show_token += 1
        my_token = self._show_token

        # Capture all caller-side state synchronously BEFORE any await (WID2-8).
        prev_focus = self.app.focused
        opener_browse_target = next(
            (w for w in self.app.query(".--browse-focused")), None
        )
        # Heuristic width: max of (label length + shortcut length + padding)
        estimated_width = max(
            len(item.label) + len(item.shortcut) + 4
            for item in items
        )
        # Row count (items + separator rows)
        total_rows = len(items) + sum(1 for i in items if i.separator_above)
        menu_height = total_rows + 2  # +2 for border top/bottom
        # Clamp to viewport
        app_width = self.app.size.width
        app_height = self.app.size.height
        clamped_x = min(screen_x, max(0, app_width - estimated_width - 2))
        clamped_y = min(screen_y, max(0, app_height - menu_height - 1))

        # Claim the modal slot BEFORE any await so that two concurrent show()
        # coroutines (rapid right-clicks) never accumulate duplicate stack entries.
        # If we already own a slot, pop it first (take-over), then push once.
        if "--modal" in self.classes:
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: swallow
                pass
        try:
            self.app.push_modal(self)
            self._modal_registered = True  # G2: pair push_modal with the flag
        except AttributeError:  # il-ex-1-exempt: swallow
            pass  # app has no push_modal — graceful degrade
        self.add_class("--modal")  # il-m1: owned by ContextMenu.show() (permanent widget)

        # Tear down previous contents (if menu was already visible); await
        # each remove so the DOM is clean before mounting new children.
        for child in list(self.children):
            await child.remove()

        # Abort if a newer show() call started while we were awaiting.
        # H-OV-3: loser coroutine must pop its own push to avoid orphan stack entry.
        if self._show_token != my_token:
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: swallow; app may not implement push_modal during test or headless mode
                pass
            return

        self.styles.offset = (clamped_x, clamped_y)
        # Set explicit dimensions so the menu sizes correctly under
        # position:absolute where width/height:auto may not resolve.
        self.styles.width = estimated_width + 2  # +2 for padding 0 1
        self.styles.height = menu_height

        # Build widget list
        new_widgets: list[Widget] = []
        for item in items:
            if item.separator_above:
                new_widgets.append(_ContextSep())
            new_widgets.append(_ContextItem(item))

        if new_widgets:
            await self.mount(*new_widgets)

        # Abort again after second await.
        # CMO4-6: consolidate on _show_token as the single flow-control gate;
        # the --modal class check below is removed — token is the canonical guard.
        # H-OV-3: loser coroutine must pop its own push to avoid orphan stack entry.
        if self._show_token != my_token:
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: swallow; app may not implement push_modal during test or headless mode
                pass
            return

        self._selected_index = -1  # reset selection on each new show
        self._prev_focus = prev_focus
        self._opener_browse_target = opener_browse_target
        # MOD-8: capture focus caller before stealing focus
        self._capture_focus_caller()  # record focus caller before stealing focus
        # --modal and push_modal already claimed synchronously above (before any await)
        self.add_class("--visible")
        self.focus()

    def _restore_focus_to(self):
        """MOD-8: prefer _prev_focus over mixin default, then fall back to mixin logic."""
        pf = self._prev_focus
        if pf is not None:
            try:
                if pf.is_mounted:
                    return pf
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                pass  # is_mounted check failed — treat as unmounted
        return super()._restore_focus_to()

    def dismiss_overlay(self) -> None:
        """MOD-8: permanent-widget override.  Does NOT remove() self.

        MOD-M2: capture focus target first, then remove CSS, then pop stack, then focus.
        COMP-AUDIT-M4: idempotency guard — on_blur fires after item-click moves focus,
        which would chain a second pop_modal call. Guard on --visible CSS state.
        """
        if not self.has_class("--visible"):
            return
        # CMO3-4 / CMO3-19: invalidate any in-flight show() coroutine before tearing down.
        self._show_token += 1
        target = self._restore_focus_to()  # capture before any state mutation
        # W-8 / R-2: if a browse-focused target opened this menu, restore its highlight
        if self._opener_browse_target is not None:
            try:
                self._opener_browse_target.add_class("--browse-focused")
            except Exception:
                logger.debug("ContextMenu: browse-target restore failed", exc_info=True)
        # H-OV-4: restore focus BEFORE remove_class("--visible") so the focus call is
        # not suppressed by Textual moving focus off ContextMenu synchronously on class removal.
        # The stale guard `self.app.focused is self` is dropped — it was always False by
        # this point and silently skipped every restore.
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                logger.debug("ContextMenu.dismiss_overlay: focus restore failed", exc_info=True)
        self.remove_class("--visible")
        self.remove_class("--modal")  # il-m1: owned by ContextMenu.dismiss_overlay (permanent override)
        try:
            self.app.pop_modal(self)
        except AttributeError:  # il-ex-1-exempt: swallow
            pass  # app has no pop_modal — graceful degrade
        # L-IC-6: clear strong refs so dismissed widgets can be GC'd without waiting for next show().
        self._prev_focus = None
        self._opener_browse_target = None

    def action_dismiss_overlay(self) -> None:
        """Action handler for the escape binding — delegates to dismiss_overlay."""
        self.dismiss_overlay()

    def on_blur(self) -> None:
        """Dismiss when focus leaves the menu."""
        self.dismiss_overlay()

