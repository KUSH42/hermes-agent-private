"""ModalOverlayMixin — shared focus-stack and CSS-class discipline for all overlays.  # il-glyph-exempt: pre-DSR literal

Every overlay that uses --modal must inherit this mixin. It owns:
  - Capturing the focus caller on mount
  - push_modal / pop_modal bookkeeping on HermesApp
  - Esc binding (action_dismiss_modal → dismiss_overlay)
  - Focus restoration on unmount

Permanent widgets (InterruptOverlay, ReferenceModal, ContextMenu) override
dismiss_overlay() to hide themselves without removal. Ephemeral widgets
(SkillPickerOverlay) use the default which calls self.remove().
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from textual.binding import Binding
from textual.widget import Widget

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)


class ModalOverlayMixin:
    """Mixin for overlay widgets that participate in the modal focus-arbiter.

    Usage
    -----
    Inherit alongside Widget (or Screen):

        class MyOverlay(ModalOverlayMixin, Widget):
            ...

    The mixin calls ``self.app.push_modal`` / ``self.app.pop_modal`` if
    HermesApp has those methods; gracefully degrades otherwise.

    Subclasses that are *permanent* (never removed from DOM) MUST override
    ``dismiss_overlay()`` to hide themselves and call
    ``self.app.pop_modal(self)`` manually after restoring focus.

    Subclasses that are *ephemeral* (removed on dismiss) can rely on the
    default ``dismiss_overlay()`` which calls ``self.remove()``.

    **BINDINGS declared by this mixin are invisible to subclasses.** Textual's
    ``_merge_bindings`` only visits ``issubclass(base, DOMNode)`` bases, which
    excludes plain Python mixins. Subclasses MUST redeclare their own Esc
    binding (or any other binding) to make it visible to the framework.
    """

    # NOTE: BINDINGS on a mixin are invisible to Textual's key dispatcher.
    # Each concrete overlay (SessionOverlay, ConfigOverlay, etc.) must declare
    # its own Binding("escape", ...) in its BINDINGS class attribute.
    BINDINGS = [
        Binding("escape", "dismiss_modal", "close", priority=True, show=False),
    ]  # dead — kept as documentation of intent only

    # Permanent widgets (never removed from DOM) set this to False so that
    # Textual's MRO-walking dispatch doesn't push them on every app startup.
    # Textual calls ALL on_mount handlers in the MRO — not just the subclass
    # override — so this flag is the correct opt-out for permanent widgets.
    _push_modal_on_mount: bool = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._focus_caller: Widget | None = None  # CMO4-4: per-instance init
        # DA-E H6/H10: tracks whether push_modal was called so on_unmount can
        # pop at most once and permanent overlays never leak a stale registration.
        self._modal_registered: bool = False

    # ------------------------------------------------------------------
    # Focus capture helper (callable before on_mount too)
    # ------------------------------------------------------------------

    def _capture_focus_caller(self) -> None:
        """Record the widget that currently holds focus before we steal it."""
        try:
            focused = self.app.focused  # type: ignore[attr-defined]
            self._focus_caller = focused
        except Exception:
            # app not yet attached or no focused widget — safe to ignore
            _log.debug("ModalOverlayMixin._capture_focus_caller: could not read app.focused", exc_info=True)

    # ------------------------------------------------------------------
    # Textual lifecycle hooks
    # ------------------------------------------------------------------

    def on_mount(self) -> None:
        """Capture caller, register in stack, mark CSS.

        Skipped for permanent widgets (_push_modal_on_mount=False) because
        Textual's MRO-walking dispatcher calls this for every class in the MRO,
        not just the subclass override.  Permanent widgets manage push/pop in
        their own show_overlay()/dismiss_overlay() cycle instead.
        """
        if not self._push_modal_on_mount:
            parent_fn = getattr(super(), "on_mount", None)
            if callable(parent_fn):
                parent_fn()
            return
        self._capture_focus_caller()
        try:
            self.app.push_modal(self)  # type: ignore[attr-defined]
            self._modal_registered = True  # DA-E H6: mark so on_unmount pops exactly once
        except AttributeError:  # il-ex-1-exempt: swallow
            _log.debug("ModalOverlayMixin.on_mount: app has no push_modal (HermesApp not yet patched)")
        self.add_class("--modal")  # il-m1: owned by ModalOverlayMixin; do not set raw --modal elsewhere
        # Textual Widget/Screen do not define on_mount as a method; guard with getattr.
        parent_fn = getattr(super(), "on_mount", None)
        if callable(parent_fn):
            parent_fn()

    def on_unmount(self) -> None:
        """Restore focus, remove CSS class, deregister from stack.

        DA-E H10: only pops modal when _modal_registered is True so that
        permanent overlays that already dismissed cleanly (and set
        _modal_registered=False in their own dismiss_overlay) do not
        double-pop on a forced unmount.
        """
        target = self._restore_focus_to()
        self.remove_class("--modal")  # il-m1: owned by ModalOverlayMixin
        if self._modal_registered:
            self._modal_registered = False
            try:
                self.app.pop_modal(self)  # type: ignore[attr-defined]
            except AttributeError:  # il-ex-1-exempt: swallow
                _log.debug("ModalOverlayMixin.on_unmount: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("ModalOverlayMixin.on_unmount: focus() on target failed", exc_info=True)
        parent_fn = getattr(super(), "on_unmount", None)
        if callable(parent_fn):
            parent_fn()

    # ------------------------------------------------------------------
    # Focus restoration
    # ------------------------------------------------------------------

    def _restore_focus_to(self) -> Widget | None:
        """Return the widget to focus after this overlay closes.

        Priority:
          1. _focus_caller if still mounted
          2. HermesInput if found in app DOM
          3. None (caller decides)
        """
        caller = self._focus_caller
        try:
            if caller is not None:
                try:
                    if caller.is_mounted:
                        return caller
                except Exception:  # il-ex-1-exempt: swallow
                    _log.debug(
                        "_restore_focus_to: is_mounted check on caller %r failed; treating as unmounted",
                        caller,
                        exc_info=True,
                    )  # MOD-R5: diagnostic — race between unmount and focus restore
            # Fallback: try HermesInput
            try:
                from hermes_cli.tui.input.widget import HermesInput  # local import to avoid circular
                return self.app.query_one(HermesInput)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: swallow
                # NoMatches or ImportError — expected if HermesInput not in DOM
                return None
        finally:
            # M-IC-3: clear _focus_caller unconditionally so the calling widget can be GC'd
            self._focus_caller = None

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_dismiss_modal(self) -> None:
        """Esc binding: delegate to dismiss_overlay."""
        self.dismiss_overlay()

    # ------------------------------------------------------------------
    # Override point
    # ------------------------------------------------------------------

    def dismiss_overlay(self) -> None:
        """Close the overlay.  # il-glyph-exempt: pre-DSR literal

        Default (ephemeral): calls self.remove(). on_unmount fires → stack pop + focus restore.
        Permanent widgets override: hide themselves, call app.pop_modal, restore focus directly.

        Public dismiss API has three names by design:
          - dismiss()         — Textual modal convention
          - action_dismiss()  — binding-action convention
          - dismiss_overlay() — concrete implementation
        Each is tested independently; keep the chain even if it looks
        redundant. See audit 2026-05-16 §L-3.
        """
        from textual.css.query import NoMatches
        try:
            self.remove()  # type: ignore[attr-defined]
        except (NoMatches, RuntimeError):
            # Overlay already detached (idempotent dismiss) or modal stack
            # mid-teardown; safe to skip the remove.
            _log.debug("dismiss_overlay: remove on already-detached overlay", exc_info=True)
