"""ImageBar — outgoing-direction attachment bar with shimmer animation.

X-CON-3 Part A: ImageBar is an AttachmentBar subclass that owns outgoing-specific
behaviour (input attachments). Moved from widgets/__init__.py as part of ARC2-8
god-package refactor.
"""
from __future__ import annotations

from hermes_cli.tui.animation import FrameRefreshMixin

from hermes_cli.tui.animation import frame_interval

import logging
from typing import Any, TYPE_CHECKING

from textual.reactive import reactive as _reactive
from rich.text import Text as _Text

from hermes_cli.tui.animation import shimmer_text as _shimmer_text
from hermes_cli.tui.widgets.inline_media import AttachmentBar
from hermes_cli.tui.widgets.status_bar import (
    AttachmentChip,
    _ATTACHMENT_CSS_DEFAULTS,
    _check_attachment_tokens,
    _get_attachment_css_vars,
)

if TYPE_CHECKING:
    from textual.app import RenderResult

_log = logging.getLogger(__name__)



class ImageBar(FrameRefreshMixin, AttachmentBar):
    """Shim for outgoing (input attachments) direction.

    Owns outgoing-specific behaviour NOT ported to AttachmentBar:
      - update_images() diff-mount (primary entry point for watchers.py:234)
      - render() shimmer animation
      - _shimmer_once(), _shimmer_stop() helpers

    Backwards-compat alias — callers and query_one(ImageBar) continue to work.
    """

    _shimmer_tick: _reactive[int] = _reactive(0, repaint=True)  # type: ignore[assignment]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(direction="outgoing", **kwargs)
        self._shimmer_timer: object | None = None
        self._shimmer_base: "_Text | None" = None
        self._shimmer_skip: list[tuple[int, int]] = []
        self._static_content: "_Text" = _Text()
        self._tokens_checked: bool = False

    def _shimmer_stop(self) -> None:
        """Stop shimmer. Idempotent."""
        if self._shimmer_timer is not None:
            self._shimmer_timer.stop()  # type: ignore[union-attr]
            self._shimmer_timer = None
        _motion = getattr(getattr(self, "app", None), "motion", None)
        if _motion is not None:
            from hermes_cli.tui.services.motion import Channel as _Ch
            _motion.unregister(_Ch.SHIMMER)
        self._shimmer_base = None
        self._shimmer_skip = []
        self._shimmer_tick = 0

    def _shimmer_once(self, base_text: "_Text", fps: int = 15, period: int = 15) -> None:
        """Run one shimmer pass then settle to static. Used on image attach."""
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        _motion = getattr(getattr(self, "app", None), "motion", None)
        try:
            _no_anim = (_motion is not None
                        and not _motion.should_animate_widget(self, _Ch.SHIMMER, _Ti.EXPRESSIVE))
        except Exception:  # il-ex-1-exempt: motion service unavailable during teardown
            _no_anim = True
        if _no_anim:
            self._static_content = base_text
            self.refresh()
            return

        if _motion is not None:
            _motion.register(_Ch.SHIMMER)

        self._shimmer_base = base_text
        self._shimmer_skip = []
        self._shimmer_tick = 0
        _ticks_remaining = [period]

        def _step() -> None:
            if not self.is_mounted:
                self._shimmer_stop()
                return
            self._shimmer_tick += 1
            _ticks_remaining[0] -= 1
            if _ticks_remaining[0] <= 0:
                self._shimmer_stop()
                self._static_content = base_text
                self.refresh()

        if self._shimmer_timer is not None:
            self._shimmer_timer.stop()  # type: ignore[union-attr]
        self._shimmer_timer = frame_interval(self, 1 / fps, _step)  # il-timer-exempt: ImageBar.on_unmount calls _shimmer_stop

    def on_reduced_motion_changed(self, event: object) -> None:
        if getattr(event, "enabled", False):
            self._shimmer_stop()

    def render(self) -> "RenderResult":
        if self._shimmer_base is not None and self._shimmer_timer is not None:
            try:
                _raw = self.app.get_css_variables()
                _av = _get_attachment_css_vars(_raw)
                if not self._tokens_checked:
                    _check_attachment_tokens(_raw, self.__class__.__name__)
                    self._tokens_checked = True
            except Exception:
                _log.debug("get_css_variables failed in ImageBar.render", exc_info=True)
                _av = dict(_ATTACHMENT_CSS_DEFAULTS)
            return _shimmer_text(
                self._shimmer_base,
                self._shimmer_tick,
                dim=_av["attachment-chip-shimmer-dim"],
                peak=_av["attachment-chip-shimmer-peak"],
                period=15,
                skip_ranges=self._shimmer_skip,
            )
        return self._static_content

    def update_images(self, images: list) -> None:
        """Diff-mount AttachmentChips and keep tracking dicts in sync."""
        current = {chip._path: chip for chip in self.query(AttachmentChip)}
        desired = list(images)
        desired_set = set(desired)

        # Remove stale chips and drop their dict entries.
        for path, chip in current.items():
            if path not in desired_set:
                chip.remove()
                key = self._dedupe_key(str(path))
                self._chips_by_key.pop(key, None)
                if key in self._chip_order:
                    self._chip_order.remove(key)
                sp = str(path)
                if sp in self._paths:
                    self._paths.remove(sp)

        # Add / reorder.
        for i, path in enumerate(desired):
            if path in current:
                current[path]._index = i
                continue
            live = self.query(AttachmentChip)
            anchor = live[i] if i < len(live) else None
            chip = AttachmentChip(path=path, index=i)
            if anchor:
                self.mount(chip, before=anchor)
            else:
                self.mount(chip)
            key = self._dedupe_key(str(path))
            self._chips_by_key[key] = chip
            if key not in self._chip_order:
                self._chip_order.append(key)
            sp = str(path)
            if sp not in self._paths:
                self._paths.append(sp)

        # Dual-call: private toggles CSS; public writes app.status_attachment_count_hidden.
        self._recompute_visibility()
        self.recompute_visibility()

    def on_unmount(self) -> None:
        """HYG4-12: stop shimmer interval on widget removal to prevent in-flight tick races."""
        self._shimmer_stop()


__all__ = ["ImageBar"]
