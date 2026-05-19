"""Prose and math display widgets for the Hermes TUI.

Contains: InlineProseLog, MathBlockWidget.
"""

from __future__ import annotations

import bisect
import logging
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Any

_log = logging.getLogger(__name__)

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.geometry import Size
from textual.selection import Selection
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Static

from .renderers import CopyableRichLog, _WriteOp, _apply_span_style
from hermes_cli.tui._dedup_utils import _ring_norm  # M-SR-6: single-source dedup normalisation
from hermes_cli.tui.services._thread_utils import safe_call_from_thread
from hermes_cli.tui.widgets._grapheme import suffix_grapheme_count as _suffix_grapheme_count


if TYPE_CHECKING:
    pass


class InlineProseLog(CopyableRichLog):
    """CopyableRichLog subclass that supports mixed text + image inline lines.

    Lines added via write_inline(InlineLine) are rendered with images
    embedded at their x-position rather than as sibling widgets.

    Plain write() / write_with_source() calls take a zero-overhead code path
    identical to CopyableRichLog.
    """

    DEFAULT_CSS = "InlineProseLog { height: auto; overflow-y: hidden; overflow-x: hidden; }"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        from hermes_cli.tui.inline_prose import _get_image_cache
        # Maps logical-line index → InlineLine (sparse; only inline lines have keys)
        self._inline_lines: dict[int, list] = {}
        # Maps logical-line index → list of visual-row paint plans
        self._inline_paint: dict[int, list[list]] = {}
        # Total logical lines written (our own counter; RichLog has no line_count)
        self._logical_count: int = 0
        # Visual row count per logical line (tracked in write() override)
        self._logical_visual_rows: dict[int, int] = {}
        # Prefix-sum array for O(log N) render_line dispatch.
        # Invariant: _visual_row_offsets[i] = sum(_logical_visual_rows[j] for j in range(i)).
        # Length is always _logical_count + 1.
        self._visual_row_offsets: list[int] = [0]
        self._image_cache = _get_image_cache()
        self._last_cell_px: tuple[int, int] = (0, 0)
        # Track column width for paint-plan rebuild on terminal resize.
        self._last_content_width: int = 0
        # Cached _RenderMode — avoids ioctl on every render_line call.
        # Set to None to force recompute on first use or after resize.
        self._render_mode_cache: "Any | None" = None
        # Set to True inside write_inline() before calling super().write_with_source()
        # so the base write_with_source() does not record a duplicate "wws" op
        # (the "inline" op stored by write_inline() already covers this write).
        self._inline_source_appending: bool = False
        # MSG-DEDUP-H1: plain-text → first-seen logical index (capped at 256).
        # Guards against producer re-emitting the same paragraph twice.
        self._inline_emit_seen: OrderedDict[str, int] = OrderedDict()
        # MSG-DEDUP-M2: True inside _do_reflow; new writes are queued, not appended.
        self._reflowing: bool = False
        self._pending_during_reflow: list[_WriteOp] = []

    # ------------------------------------------------------------------ #
    # Write API
    # ------------------------------------------------------------------ #

    def write_inline(self, line: list) -> bool:  # line: InlineLine
        """Append a mixed-content line. Images are rendered at their x-offset.

        plain write() / write_with_source() continue to work unchanged.
        After writing, images are pre-rendered so render_line always reads from
        cache (never runs PIL or emits terminal sequences inside the render path).
        """
        # MSG-DEDUP-M2 guard: queue writes that arrive mid-reflow replay.
        if self._reflowing and not self._replaying:
            self._pending_during_reflow.append(_WriteOp(kind="inline", content=line))
            _cap = self._SOURCE_OPS_CAP // 4
            if len(self._pending_during_reflow) > _cap:
                _log.warning(
                    "write_inline: pending_during_reflow queue overflow (%d); dropping oldest",
                    len(self._pending_during_reflow),
                )
                del self._pending_during_reflow[0]
            return False  # STR6-2: queue path returns False — no new line committed

        from hermes_cli.tui.inline_prose import ImageSpan
        text = self._line_to_text(line)
        plain = self._line_to_plain(line)
        line_index = self._logical_count  # incremented by write() below

        # MSG-DEDUP-H1 Sub-fix A: index-collision guard (reflow race).
        # If _logical_count was reset mid-replay, the new line lands at an already-stored
        # index. Skip the write — the caller will re-emit on the next tick. Atomicity
        # guarantee: no mutation occurs when returning False (STR6-2).
        if line_index in self._inline_lines:
            return False  # STR5-3: signal dup to _commit_with_ring; counters must not advance

        # MSG-DEDUP-H1 Sub-fix B: plain-text dedup guard (producer re-emit).
        # M-SR-6: key on _ring_norm so ":tada:" and ":tada: 🎉" hash identically.
        _plain_norm = _ring_norm(plain) if plain else plain
        if _plain_norm and _plain_norm in self._inline_emit_seen and not self._replaying:
            self._inline_emit_seen.move_to_end(_plain_norm)
            _log.warning(
                "write_inline: duplicate plain text emit at idx=%d, prior idx=%d — skipping append",
                line_index,
                self._inline_emit_seen[_plain_norm],
            )
            return False  # STR5-3: signal dup to _commit_with_ring; counters must not advance

        # MSG-DEDUP-H1 Sub-fix C: prefix-extension dedup (producer trailing-glyph re-emit).
        # If the immediately preceding *inline* line is a strict prefix of the new plain,
        # treat the new emission as a rewrite of that prior row, not a new row.
        # Guard: skip for any line containing an ImageSpan on either side — image identity
        # (span_index, image key) must be preserved and cannot be inferred from plain text alone.
        # Note: `ImageSpan` is already imported at the top of write_inline (line 94); no
        # re-import is needed here.
        # EOPD-3: cap removed; ratchet in commit_paragraph handles prose-kind; this branch
        # covers inline-kind continuations regardless of suffix length.
        if (
            plain
            and not self._replaying
            and line_index > 0
            and (line_index - 1) in self._inline_lines
            and not any(isinstance(s, ImageSpan) for s in line)
            and not any(isinstance(s, ImageSpan) for s in self._inline_lines[line_index - 1])
        ):
            prev_plain = self._line_to_plain(self._inline_lines[line_index - 1])
            if (
                prev_plain
                and plain.startswith(prev_plain)
                and plain != prev_plain
            ):
                # Skip — caller re-emits on next tick. No mutation (STR6-2 atomicity).
                return False  # STR5-3: signal dup to _commit_with_ring; counters must not advance

        self._inline_lines[line_index] = line
        self._inline_paint[line_index] = self._build_paint_plan(line, text)
        # Record the "inline" op for reflow replay (REFLOW-H2).
        # Note: NOT guarded by _replaying — _source_ops is cleared before _do_reflow's
        # replay loop, so _replay_inline_op → write_inline re-populates it exactly once
        # (no doubling). _inline_source_appending suppresses the duplicate "wws" op that
        # write_with_source would otherwise record for the same write.
        self._source_ops.append(_WriteOp(kind="inline", content=line))
        if len(self._source_ops) > self._SOURCE_OPS_CAP:
            drop = len(self._source_ops) - self._SOURCE_OPS_CAP
            del self._source_ops[:drop]

        # Register in emit_seen — happens even during replay so replay re-populates the map.
        # M-SR-6: key on _ring_norm so :tada: and :tada: 🎉 hash identically.
        if plain:
            _norm_key = _ring_norm(plain)
            self._inline_emit_seen[_norm_key] = line_index
            self._inline_emit_seen.move_to_end(_norm_key)
            if len(self._inline_emit_seen) > 256:
                self._inline_emit_seen.popitem(last=False)

        # Suppress write_with_source from also recording a "wws" op for this call
        # (the "inline" op above already covers it for reflow purposes).
        self._inline_source_appending = True
        try:
            # super().write_with_source() → self.write() → increments _logical_count
            super().write_with_source(text, plain)
        finally:
            self._inline_source_appending = False
        # Pre-render images outside of render_line to avoid PIL/stdout writes
        # during Textual's render phase (which causes kitty screen glitches).
        has_images = any(isinstance(s, ImageSpan) for s in line)
        if has_images:
            self._prerender_line_images(line_index, line)
        return True  # STR5-3: signal successful write to _commit_with_ring

    def _rewrite_inline(self, line_index: int, line: list, text: "Any | None" = None, plain: "str | None" = None) -> None:
        """Patch an already-stored inline line in place (index-collision during reflow race).

        Does NOT increment _logical_count or call super().write_with_source().
        """
        if text is None:
            text = self._line_to_text(line)
        if plain is None:
            plain = self._line_to_plain(line)

        # Remove stale emit_seen entry for the old line at this index.
        old_line = self._inline_lines.get(line_index)
        if old_line is not None:
            old_plain = self._line_to_plain(old_line)
            if old_plain:
                _old_norm_key = _ring_norm(old_plain)
                if self._inline_emit_seen.get(_old_norm_key) == line_index:
                    del self._inline_emit_seen[_old_norm_key]

        self._inline_lines[line_index] = line
        self._inline_paint[line_index] = self._build_paint_plan(line, text)

        # Update the matching source_op in place (the line_index-th "inline" op).
        inline_idx = 0
        for i, op in enumerate(self._source_ops):
            if op.kind == "inline":
                if inline_idx == line_index:
                    self._source_ops[i].content = line
                    break
                inline_idx += 1

        # Register new plain text in emit_seen.
        # M-SR-6: key on _ring_norm so :tada: and :tada: 🎉 hash identically.
        if plain:
            _new_norm_key = _ring_norm(plain)
            self._inline_emit_seen[_new_norm_key] = line_index
            self._inline_emit_seen.move_to_end(_new_norm_key)
            if len(self._inline_emit_seen) > 256:
                self._inline_emit_seen.popitem(last=False)

        self.refresh()

    def _render_text_to_strips(self, text: "Any", width: int) -> "list[Strip]":
        """Render Rich Text to Strip objects at the given width.

        Mirrors the pipeline RichLog.write uses so spliced rows are visually
        indistinguishable from append-rendered rows.
        """
        from rich.console import Console
        console = self.app.console if self.app is not None else Console()
        options = console.options.update_width(width)
        segments_per_line = console.render_lines(text, options, new_lines=False, pad=False)
        # adjust_cell_length(width) pads each strip to the canvas width so spliced
        # rows match RichLog's append-path output (which pads via _render_line).
        # Without this, wrap-to-shorter rewrites leave a narrower strip at the
        # spliced index, producing visual fragments at the right margin.
        return [Strip(segs).adjust_cell_length(width) for segs in segments_per_line]

    def _rewrite_text_at(self, logical_index: int, new_text: "Any", new_plain: str) -> None:
        """In-place prose rewrite — patches widget state without appending a new row.

        Only callable from _apply_write_to_log, which has already mutated
        _log_texts[logical_index] / _log_plains[logical_index]. This method updates
        the widget-side mirrors (_plain_lines, self.lines, _logical_visual_rows,
        _visual_row_offsets, virtual_size) so copy_content() and the scrollbar
        reflect the canonical single-entry state.

        Preserves _inline_lines / _inline_paint for any inline-image lines at other
        indices — the spliced range is scoped to logical_index only.

        Precondition: prose writes at indices 0..logical_index precede any inline-image
        writes in widget write order (holds under the EOPD-3 ratchet: prose first,
        images embedded after the prose tail). This is not checked at runtime to avoid
        an O(N) scan in the hot path.
        """
        # Guard: engine/widget desync — logical_index beyond widget's known range.
        # The second condition (>= len) is logically redundant (len == _logical_count + 1)
        # but defends against the invariant itself being broken.
        if logical_index >= self._logical_count or logical_index >= len(self._visual_row_offsets):
            _log.warning(
                "_rewrite_text_at: logical_index %d out of range "
                "(_logical_count=%d, _visual_row_offsets len=%d); skipping",
                logical_index, self._logical_count, len(self._visual_row_offsets),
            )
            return

        # Patch the matching "wws" source op so a future _do_reflow replays the new content.
        # Note: _source_ops is a capped FIFO (_SOURCE_OPS_CAP = 2000). For very long
        # responses where logical_index > cap, the loop exits silently without patching.
        # This is acceptable — display and copy_content() are corrected by the parallel-array
        # patches below; _do_reflow replays from the capped buffer anyway.
        wws_idx = 0
        for i, op in enumerate(self._source_ops):
            if op.kind == "wws":
                if wws_idx == logical_index:
                    self._source_ops[i] = type(op)(kind="wws", content=new_text, plain=new_plain, link=None)
                    break
                wws_idx += 1

        # Resolve write width using the same cascade CopyableRichLog.write uses.
        width = self._render_width
        if width is None:
            width = self.scrollable_content_region.width or self.size.width or 80

        try:
            new_strips = self._render_text_to_strips(new_text, width)
        except Exception:
            _log.exception(
                "_rewrite_text_at: _render_text_to_strips failed for logical_index=%d; "
                "aborting in-place rewrite to avoid partial state corruption",
                logical_index,
            )
            return

        new_row_count = max(1, len(new_strips))

        start = self._visual_row_offsets[logical_index]
        old_row_count = self._logical_visual_rows.get(logical_index, 1)
        end = start + old_row_count

        # Splice visual rows in place (no append).
        self.lines[start:end] = new_strips

        # Patch parallel arrays in place (no append).
        if logical_index < len(self._plain_lines):
            self._plain_lines[logical_index] = new_plain
            if logical_index < len(self._line_links):
                self._line_links[logical_index] = None

        self._logical_visual_rows[logical_index] = new_row_count
        self._rebuild_visual_row_offsets()
        self.virtual_size = Size(self.virtual_size.width, self._visual_row_offsets[-1])
        self.refresh()

    # ------------------------------------------------------------------ #
    # Prefix-sum helpers
    # ------------------------------------------------------------------ #

    def _rebuild_visual_row_offsets(self) -> None:
        """Full O(N) rebuild of _visual_row_offsets from _logical_visual_rows.

        Called after on_resize and _do_reflow where multiple entries are mutated
        non-incrementally.  Do NOT call from write() — that uses incremental append.
        """
        offsets: list[int] = [0]
        for i in range(self._logical_count):
            offsets.append(offsets[-1] + self._logical_visual_rows.get(i, 1))
        self._visual_row_offsets = offsets

    def get_content_height(self, container: "Size", viewport: "Size", width: int) -> int:
        """Return actual visual row count for correct scrollbar calculation.

        RichLog.get_content_height returns len(self.lines) (logical count).
        InlineProseLog tracks visual rows via _visual_row_offsets to account for
        multi-row inline-image lines after on_resize.
        """
        visual_h = self._visual_row_offsets[-1] if len(self._visual_row_offsets) > 1 else len(self.lines)
        return max(visual_h, super().get_content_height(container, viewport, width))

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
    ) -> "InlineProseLog":
        """Track visual row count for each logical line, then delegate.

        H16: idx is captured before the super() call.  When the super() defers
        the write (returning early with delta==0, _deferred=False) the parent
        schedules self.write(c, _deferred=True) which re-enters here.  At that
        point _logical_count may have advanced; the _deferred=True branch detects
        this and triggers a full reflow rather than appending a stale offset.
        """
        idx = self._logical_count
        before = len(self.lines)
        result = super().write(
            content,
            width=width,
            expand=expand,
            shrink=shrink,
            scroll_end=scroll_end,
            animate=animate,
            link=link,
            _deferred=_deferred,
        )
        after = len(self.lines)
        delta = after - before
        if delta > 0:
            # Actual write happened: record and increment. O(1) append.
            self._logical_visual_rows[idx] = delta
            self._visual_row_offsets.append(self._visual_row_offsets[-1] + delta)
            self._logical_count += 1
            # EOPD-5 (write path): keep virtual_size.height in sync so the scrollbar
            # reflects the new row count immediately, without waiting for on_resize.
            new_height = self._visual_row_offsets[-1]
            if new_height != self.virtual_size.height:
                self.virtual_size = Size(self.virtual_size.width, new_height)
        elif _deferred:
            # _deferred=True: either the actual write succeeded (handled above)
            # or we're in the extreme fallback path (still no width after retry).
            # H16: if _logical_count has advanced past idx, the offsets array is
            # already inconsistent — rebuild from scratch rather than append a
            # stale entry.
            if idx < self._logical_count:
                self._rebuild_visual_row_offsets()
            else:
                n_rows = self._logical_visual_rows.get(idx, 1)
                self._visual_row_offsets.append(self._visual_row_offsets[-1] + n_rows)
                self._logical_count += 1
        # else: enqueue path (delta==0, _deferred=False) — super() queued a
        # call_after_refresh(_deferred=True) replay; we do nothing here.
        return result  # type: ignore[return-value]

    # ------------------------------------------------------------------ #
    # render_line — dispatch
    # ------------------------------------------------------------------ #

    def render_line(self, y: int) -> Strip:
        """Dispatch to inline renderer only when visual row belongs to an InlineLine."""
        scroll_x, scroll_y = self.scroll_offset
        content_y = scroll_y + y
        owner_index, row_in_line = self._owner_line_for_visual_y(content_y)
        if owner_index in self._inline_lines:
            return self._render_inline_line(owner_index, row_in_line, scroll_x, content_y)
        return super().render_line(y)

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #

    # il-fm-5-disabled-1-exempt
    def on_resize(self, _event: "events.Resize") -> None:
        """Resize handler.

        FM-5: this override does NOT chain to super().on_resize. CopyableRichLog's
        reflow scheduler is intentionally disabled for InlineProseLog because the
        inline rendering path owns its own _build_paint_plan recompute below.
        Promoting reflow to this widget is a separate spec; see streaming-concept.md
        FM-5 for the failure-mode catalogue entry.
        """
        from hermes_cli.tui.kitty_graphics import _cell_px, _reset_cell_px_cache
        # Reset the public-wrapper cache so cell_width_px()/cell_height_px()
        # reflect new dims after this resize.
        _reset_cell_px_cache()
        new_px = _cell_px()
        new_width = self.scrollable_content_region.width
        cell_px_changed = new_px != self._last_cell_px
        width_changed = new_width != self._last_content_width and new_width > 0
        if cell_px_changed or width_changed:
            self._last_cell_px = new_px
            self._last_content_width = new_width
            self._render_mode_cache = None
            if cell_px_changed:
                self._image_cache.invalidate_for_resize()
            for idx, iline in list(self._inline_lines.items()):
                plan = self._build_paint_plan(iline, self._line_to_text(iline))
                self._inline_paint[idx] = plan
                self._logical_visual_rows[idx] = max(len(plan), 1)
            if cell_px_changed:
                # Re-pre-render all inline lines with updated cell dims
                for idx, iline in list(self._inline_lines.items()):
                    self._prerender_line_images(idx, iline)
            # Rebuild prefix-sum after non-incremental mutations to _logical_visual_rows.
            self._rebuild_visual_row_offsets()
            # EOPD-5: sync virtual_size so scrollbar reflects post-resize row count.
            new_height = self._visual_row_offsets[-1] if self._visual_row_offsets else 0
            self.virtual_size = Size(self.virtual_size.width, new_height)
            # CHR-1: notify owning engine to re-derive committed HRs at the new
            # width. Only fires on actual width change. If width grew/shrank,
            # the engine's reflow_hrs_for_width may call _prose_log.clear() and
            # replay — that re-runs the prefix-sum work above (acceptable
            # redundancy; once per resize tick).
            if width_changed:
                engine = getattr(self, "_response_engine", None)
                if engine is not None:
                    engine.reflow_hrs_for_width(new_width)
                else:
                    frozen = getattr(self, "_frozen_reflow", None)
                    if frozen is not None:
                        frozen.reflow(self, new_width)
        self.refresh()

    def on_unmount(self) -> None:
        """Decrement refcounts in the image cache; emit TGP deletions when last ref drops."""
        mode = self._current_render_mode()
        wid = id(self)
        for iline in self._inline_lines.values():
            for span in iline:
                from hermes_cli.tui.inline_prose import ImageSpan
                if isinstance(span, ImageSpan):
                    self._image_cache.decrement_refcount(span, mode, wid)

    # ------------------------------------------------------------------ #
    # Reflow overrides (REFLOW-H2)
    # ------------------------------------------------------------------ #

    def _do_reflow(self) -> None:
        """Override: reset inline-specific state before replaying ops.

        Clears _inline_lines/_inline_paint/_logical_visual_rows/_logical_count
        so that write_inline() calls during replay rebuild them at the new width.

        MSG-DEDUP-M2: sets _reflowing=True so concurrent writes are queued rather
        than appended mid-replay; drained after replay completes.
        """
        self._reflowing = True
        try:
            self._inline_lines.clear()
            self._inline_paint.clear()
            self._logical_visual_rows.clear()
            self._logical_count = 0
            self._inline_emit_seen.clear()
            self._visual_row_offsets = [0]
            self._render_mode_cache = None  # OUT-5: stale cell_px must not survive reflow
            super()._do_reflow()
        finally:
            self._reflowing = False
        # Drain ops that arrived during the reflow replay window.
        pending = list(self._pending_during_reflow)
        self._pending_during_reflow.clear()
        for op in pending:
            self.write_inline(op.content)
        # Ensure prefix-sum is consistent after the drain step.
        self._rebuild_visual_row_offsets()

    def _replay_inline_op(self, op: "_WriteOp") -> None:
        """Replay a single "inline" op by delegating to write_inline."""
        self.write_inline(op.content)

    def clear(self) -> "InlineProseLog":  # OUT-8: reset InlineProseLog-owned state
        super().clear()  # resets RichLog base + _source_ops + _rendered_max_width
        self._inline_lines.clear()
        self._inline_paint.clear()
        self._logical_visual_rows.clear()
        self._inline_emit_seen.clear()
        self._visual_row_offsets = [0]
        self._logical_count = 0
        self._render_mode_cache = None
        return self

    # ------------------------------------------------------------------ #
    # get_selection — prefer _plain_lines for inline lines
    # ------------------------------------------------------------------ #

    def get_selection(self, selection: "Selection") -> "tuple[str, str] | None":
        """For lines in _inline_lines, always read from _plain_lines (alt_text subs)."""
        has_inline = bool(self._inline_lines)
        if has_inline:
            if self._plain_lines:
                text = "\n".join(self._plain_lines)
            else:
                return None
            return selection.extract(text), "\n"
        return super().get_selection(selection)

    # ------------------------------------------------------------------ #
    # Image pre-render — keeps render_line free of PIL ops / stdout writes
    # ------------------------------------------------------------------ #

    def _prerender_line_images(self, line_index: int, line: list) -> None:
        """Pre-populate cache for all ImageSpans in *line*.

        TGP path: emits the Kitty TGP sequence to stdout on the event loop
        (before render_line runs) so the image data arrives at the terminal
        before placeholder characters are drawn.

        Halfblock path: offloads PIL resize to a worker thread; render_line
        shows alt_text until the worker finishes and calls refresh().
        """
        from hermes_cli.tui.inline_prose import ImageSpan
        from hermes_cli.tui.kitty_graphics import GraphicsCap
        mode = self._current_render_mode()
        wid = id(self)
        hb_spans: list = []
        rendered_tgp = False
        for span in line:
            if not isinstance(span, ImageSpan):
                continue
            if mode.cap == GraphicsCap.TGP:
                # Emit TGP sequence synchronously here (safe — we are on the
                # event loop but NOT inside render_line's call stack).
                self._image_cache.get_strips(span, mode, wid)
                rendered_tgp = True
            else:
                hb_spans.append(span)
        if hb_spans:
            # @work requires an app context; skip silently when not mounted
            # (e.g. unit tests). render_line shows alt_text until repaint.
            try:
                self._prerender_halfblock(mode, wid, hb_spans)
            except Exception:
                _log.debug("_prerender_halfblock: worker dispatch failed; image will not render", exc_info=True)
        elif rendered_tgp:
            self.refresh()

    # il-w1: lazy import precedes try; ImageSpan render failure logged via .exception
    @work(thread=True, exclusive=False)
    def _prerender_halfblock(self, mode: "Any", wid: int, spans: "list") -> None:
        """Worker: PIL resize for halfblock emoji renders, then trigger repaint."""
        from hermes_cli.tui.inline_prose import ImageSpan
        try:
            for span in spans:
                if isinstance(span, ImageSpan):
                    self._image_cache.get_strips(span, mode, wid)
            if not self.is_mounted:
                return  # guard: app may have torn down between PIL work and callback dispatch
            # il-cft-route: safe_call_from_thread
            safe_call_from_thread(self.app, self.refresh)
        except Exception:
            _log.exception("_prerender_halfblock: PIL resize or refresh failed")

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    def _line_to_text(self, line: list) -> Text:
        """Convert InlineLine to Rich Text. ImageSpans → spaces with sentinel meta."""  # il-glyph-exempt: pre-DSR literal
        from hermes_cli.tui.inline_prose import ImageSpan
        result = Text(no_wrap=False)
        for i, span in enumerate(line):
            if isinstance(span, ImageSpan):
                placeholder = " " * span.cell_width
                result.append(placeholder, style=Style(meta={"__inline_image_idx__": i}))
            else:
                result.append_text(span.text)
        return result

    def _line_to_plain(self, line: list) -> str:
        """Convert InlineLine to plain string (alt_text for images)."""
        from hermes_cli.tui.inline_prose import ImageSpan
        parts: list[str] = []
        for span in line:
            if isinstance(span, ImageSpan):
                parts.append(span.alt_text or "")
            else:
                parts.append(span.text.plain)
        return "".join(parts)

    def _current_render_mode(self) -> "Any":  # -> _RenderMode
        """Build (or return cached) _RenderMode based on detected terminal caps.

        Uses cell_width_px()/cell_height_px() (cached) instead of _cell_px()
        (raw ioctl) to avoid a syscall on every render_line invocation.
        Cache is invalidated by on_resize().
        """
        if self._render_mode_cache is not None:
            return self._render_mode_cache
        from hermes_cli.tui.kitty_graphics import (
            get_caps, GraphicsCap, cell_width_px, cell_height_px,
            _supports_unicode_placeholders,
        )
        from hermes_cli.tui.inline_prose import _RenderMode
        cap = get_caps()
        cw, ch = cell_width_px(), cell_height_px()
        placeholders = (cap == GraphicsCap.TGP and _supports_unicode_placeholders())
        self._render_mode_cache = _RenderMode(
            cap=cap, placeholders=placeholders, cell_px_w=cw, cell_px_h=ch,
        )
        return self._render_mode_cache

    def _build_paint_plan(self, line: list, synth_text: Text) -> list[list]:
        """Pre-compute paint ops for line at current widget width.

        Renders synth_text through Rich Console at widget width to get the
        visual-row split. Segments carrying __inline_image_idx__ meta map to
        _PaintOp(kind="image"), all others to _PaintOp(kind="text").
        """
        from rich.cells import cell_len
        from rich.console import Console
        from hermes_cli.tui.inline_prose import _PaintOp

        width = self.scrollable_content_region.width or 80
        console = Console(width=width, force_terminal=True, highlight=False, markup=False)
        opts = console.options.update(width=width, no_wrap=False)
        raw_segs = list(console.render(synth_text, opts))
        rows = list(Segment.split_lines(raw_segs))

        paint_plan: list[list[_PaintOp]] = []
        for row_segs in rows:
            ops: list[_PaintOp] = []
            i = 0
            while i < len(row_segs):
                seg = row_segs[i]
                meta: dict = (getattr(seg.style, "meta", None) or {}) if seg.style else {}
                img_idx = meta.get("__inline_image_idx__")
                if img_idx is not None:
                    w = cell_len(seg.text)
                    ops.append(_PaintOp(kind="image", span_index=img_idx, image_row=0, width=w))
                    i += 1
                else:
                    text_segs: list[Segment] = []
                    while i < len(row_segs):
                        s = row_segs[i]
                        s_meta: dict = (getattr(s.style, "meta", None) or {}) if s.style else {}
                        if "__inline_image_idx__" in s_meta:
                            break
                        text_segs.append(s)
                        i += 1
                    if text_segs:
                        total_w = sum(cell_len(s.text) for s in text_segs)
                        ops.append(_PaintOp(kind="text", text_segments=text_segs, width=total_w))
            paint_plan.append(ops)

        return paint_plan if paint_plan else [[]]

    def _render_inline_line(
        self,
        owner_index: int,
        row_in_line: int,
        scroll_x: int,
        content_y: int,
    ) -> Strip:
        """Assemble Strip for one visual row of an InlineLine."""
        from hermes_cli.tui.inline_prose import ImageSpan, _PaintOp

        width = self.scrollable_content_region.width or 80
        plan_rows = self._inline_paint.get(owner_index, [])
        if row_in_line >= len(plan_rows):
            return Strip.blank(width).apply_style(self.rich_style)

        spans = self._inline_lines[owner_index]
        mode = self._current_render_mode()
        ops = plan_rows[row_in_line]
        wid = id(self)

        segments: list[Segment] = []
        for op in ops:
            if op.kind == "text":
                segments.extend(op.text_segments)
            else:
                span = spans[op.span_index]
                if not isinstance(span, ImageSpan):
                    continue
                strips = self._image_cache.get_strips_or_alt(span, mode, wid)
                if strips and op.image_row < len(strips):
                    img_strip = strips[op.image_row]
                    if op.width != span.cell_width:
                        img_strip = img_strip.crop(0, op.width)
                    segments.extend(img_strip)
                else:
                    alt = (span.alt_text or "?")
                    seg_text = alt[:op.width].ljust(op.width)
                    segments.append(Segment(seg_text))

        strip = Strip(segments).simplify().adjust_cell_length(width).apply_style(self.rich_style)

        selection = self.text_selection
        if selection is not None:
            sel_span = selection.get_span(content_y)
            if sel_span is not None:
                try:
                    sel_style = self.screen.get_component_rich_style("screen--selection")
                    strip = _apply_span_style(strip, sel_span[0], sel_span[1], sel_style)
                except Exception:  # il-ex-1-exempt: swallow
                    # Rich markup render failed; prose widget shows empty content
                    pass

        return strip.apply_offsets(scroll_x, content_y)

    def _owner_line_for_visual_y(self, content_y: int) -> tuple[int, int]:
        """Map a content-row index to (logical_line_index, row_in_line).

        Returns (-1, 0) for plain text lines (caller falls back to parent render_line).

        O(log N) via bisect on _visual_row_offsets prefix-sum array.
        Falls back to a full rebuild when the array is stale (e.g. tests that set
        _logical_visual_rows directly without calling write()).
        """
        if self._logical_count == 0:
            return (-1, 0)
        # Guard: if the prefix-sum array is stale (e.g. set from tests or direct dict
        # mutations without going through write()), rebuild it before querying.
        if len(self._visual_row_offsets) != self._logical_count + 1:
            # STR-15: warn once when stale prefix-sum triggers a full rebuild in production
            if not getattr(self, "_stale_rebuild_warned", False):
                self._stale_rebuild_warned = True
                _log.warning(
                    "InlineProseLog: stale prefix-sum (offsets=%d expected=%d); "
                    "triggering full rebuild — check for direct _logical_visual_rows mutations",
                    len(self._visual_row_offsets),
                    self._logical_count + 1,
                )
            self._rebuild_visual_row_offsets()
        # bisect_right gives the first offset strictly greater than content_y;
        # subtract 1 to get the logical line that owns this visual row.
        logical_idx = bisect.bisect_right(self._visual_row_offsets, content_y) - 1
        logical_idx = max(0, min(logical_idx, self._logical_count - 1))
        is_inline = logical_idx in self._inline_lines
        row_in_line = content_y - self._visual_row_offsets[logical_idx]
        return (logical_idx if is_inline else -1, row_in_line)


class MathBlockWidget(Widget):
    """Rendered block-math formula: label + InlineImage child."""

    DEFAULT_CSS = """
    MathBlockWidget {
        width: 100%;
        height: auto;
        padding: 0 1;
        border-left: vkey $accent 40%;
    }
    MathBlockWidget .--math-label {
        color: $text-muted;
    }
    """

    def __init__(self, image_path: Path, max_rows: int = 12, latex: str = "", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._image_path = image_path
        self._max_rows = max_rows
        self._latex = latex

    def compose(self) -> ComposeResult:
        from hermes_cli.tui.widgets.inline_media import InlineImage
        if self._latex:
            try:
                from hermes_cli.tui.math_renderer import _get_math_renderer
                label_text = _get_math_renderer().render_unicode(self._latex)
            except Exception:  # il-ex-1-exempt: swallow
                label_text = self._latex
        else:
            label_text = "∫ Math expression"
        yield Static(Text.from_ansi(label_text), classes="--math-label", markup=False)
        yield InlineImage(image=self._image_path, max_rows=self._max_rows)

    def copy_content(self) -> str:
        """Return the original LaTeX source, or the image path if unavailable."""
        return self._latex or str(self._image_path)
