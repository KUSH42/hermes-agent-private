"""Frozen archive copies reserve complete content before asynchronous reads."""
from __future__ import annotations

import asyncio
import logging
import html

from .resources import CapacityError, COPY_CAPACITY_TEXT
from textual.widgets import Button

_log = logging.getLogger(__name__)


class CopyRetry(Button):
    """One bounded retry selector; each click freezes a new archive snapshot."""
    def __init__(self, service, generation, entries, code_only, reservation, turn_id=None, prefix="", as_html=False):
        super().__init__("History unavailable · Retry", id="history-copy-retry")
        self.service = service
        self.generation = generation
        self.entries = entries
        self.turn_id = turn_id
        self.code_only = code_only
        self.prefix, self.as_html = prefix, as_html
        self.reservation = reservation

    def on_button_pressed(self, event):
        event.stop()
        app, service = self.app, self.service
        generation, entries, code_only, turn_id = self.generation, self.entries, self.code_only, self.turn_id
        prefix, as_html = self.prefix, self.as_html
        if generation != service.generation or service.closed:
            app.run_worker(clear_copy_retry(service))
            return
        async def retry():
            await clear_copy_retry(service)
            await copy_archive(app, service, generation, entries, code_only=code_only, turn_id=turn_id,
                               prefix=prefix, as_html=as_html)
        app.run_worker(retry(), group="history-copy", exclusive=True)

    def on_unmount(self):
        self.entries = None
        self.turn_id = None
        self.prefix = ""
        self.reservation.release()
        if getattr(self.service, "_copy_retry_control", None) is self:
            self.service._copy_retry_control = None


async def clear_copy_retry(service):
    """Release retry selectors after removing the fixed control."""
    control = getattr(service, "_copy_retry_control", None)
    if control is not None:
        service._copy_retry_control = None
        try:
            await control.remove()
        finally:
            control.entries = None
            control.turn_id = None
            control.prefix = ""
            control.reservation.release()


async def install_copy_retry(app, service, generation, entries, code_only, turn_id=None, prefix="", as_html=False):
    await clear_copy_retry(service)
    if generation != service.generation or service.closed:
        return
    panel = getattr(app, "_output_panel", None)
    if panel is None:
        return  # Headless callers use their existing copy action to retry.
    locator_bytes = sum(len(entry) * 4 for entry in entries or ()) + len(turn_id or "") * 4 + len(prefix.encode("utf-8"))
    reservation = None
    try:
        reservation = service.ledger.reserve("copy-retry", locator_bytes + 128,
                                             widgets=1, metadata=len(entries or ()) + 1)
        control = CopyRetry(service, generation, entries, code_only, reservation, turn_id, prefix, as_html)
        service._copy_retry_control = control
        await panel.mount(control)
    except CapacityError:
        _log.debug("History fallback preserves the current view", exc_info=True)
        # Existing copy controls remain usable when a retry control cannot fit.
        await clear_copy_retry(service)
        if reservation is not None:
            reservation.release()
    except asyncio.CancelledError:
        await clear_copy_retry(service)
        if reservation is not None:
            reservation.release()
        raise
    except Exception:
        _log.exception("Copy retry control failed")
        await clear_copy_retry(service)
        if reservation is not None:
            reservation.release()


def archive_copy(app, widget=None, *, code_only=False, prefix="", as_html=False):
    """Route complete copies through the archive; return false for legacy mode."""
    service = getattr(app, "_svc_transcript", None)
    if service is None or not service.enabled:
        return False
    if len(prefix.encode("utf-8")) > service.policy.descriptor_metadata_bytes:
        app._flash_hint(COPY_CAPACITY_TEXT, 2)
        return True
    entries = None
    turn_id = None
    if code_only and not getattr(widget, "_history_entries", None):
        app._flash_hint("History unavailable · Retry", 2)
        return True
    if widget is not None:
        current = widget
        while current is not None:
            turn_id = getattr(current, "_history_turn_id", None) if not code_only else None
            if turn_id is not None:
                break
            mapping = getattr(current, "_history_entries", None)
            if mapping:
                entries = tuple(mapping)
                break
            current = getattr(current, "parent", None)
        if entries is None and turn_id is None:
            app._flash_hint("History unavailable · Retry", 2)
            return True
    # Locators and generation freeze on the event loop before the worker starts.
    generation = service.generation
    app.run_worker(copy_archive(app, service, generation, entries, code_only=code_only, turn_id=turn_id,
                                prefix=prefix, as_html=as_html),
                   group="history-copy", exclusive=True)
    return True


async def _worker(function, *args, **kwargs):
    """Keep reservations charged until an interrupted worker releases its result."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError as cancelled:
        try:
            discarded = await task
            discarded = None
        except Exception:
            _log.exception("Canceled archive copy worker failed")
        finally:
            task = None
        raise cancelled


async def copy_archive(app, service, generation, entries=None, *, code_only=False, turn_id=None,
                       prefix="", as_html=False):
    """Copy immutable projections without exposing partial clipboard content."""
    reservations = []
    failed = False
    page = None
    entry_parts = []
    text = ""
    plan = None
    parts = []
    try:
        await clear_copy_retry(service)
        store = service.store
        ledger = service.ledger
        policy = store.policy
        reservations.append(ledger.reserve("copy-format", len(prefix.encode("utf-8")) * 2))
        # Reserve bounded plan capacity before the worker allocates locators.
        available_metadata = policy.metadata_cache_entries - ledger.metadata
        plan_budget = min(ledger.available_bytes, policy.read_page_bytes)
        if available_metadata <= 0 or plan_budget <= 0:
            raise CapacityError(COPY_CAPACITY_TEXT)
        reservations.append(ledger.reserve("copy-plan", plan_budget,
                                           metadata=available_metadata))
        plan = await _worker(store.freeze_copy_plan, entries, available_metadata,
                             plan_budget, code_only=code_only, source_copy=entries is not None, turn_id=turn_id, prose_only=turn_id is not None)
        if generation != service.generation or service.closed:
            return
        content_bytes = sum(item["content_bytes"] for item in plan)
        if as_html:
            # HTML escaping expands one ASCII quote to six bytes.
            reservations.append(ledger.reserve("copy-html", (content_bytes + len(prefix.encode("utf-8"))) * 12 + 64))
        # Parts, joined clipboard text, and an in-flight page can coexist.
        reservations.append(ledger.reserve("copy-content", content_bytes * 2 +
                                           len(plan) + policy.read_page_bytes))
        for item in plan:
            cursor = None
            entry_parts = []
            if entries is not None and item.get("sources"):
                for source in item["sources"]:
                    offset = 0
                    while offset < source["end_byte"]:
                        if generation != service.generation or service.closed:
                            return
                        page = await _worker(store.read_source_bounded, source["source_id"], offset,
                                             policy.read_page_bytes, end_byte=source["end_byte"])
                        if page.status != "ok" or not page.records:
                            raise RuntimeError("Archive source copy unavailable")
                        for chunk in page.records:
                            entry_parts.append(chunk["text"])
                        offset = page.cursor
                parts.append("".join(entry_parts))
                entry_parts.clear()
                continue
            while True:
                if generation != service.generation or service.closed:
                    return
                page = await _worker(store.read_segments, item["entry_id"],
                                     item["revision"], cursor, policy.read_page_bytes)
                if page.status != "ok":
                    raise RuntimeError("Archive copy read unavailable")
                for segment in page.records:
                    if segment["segment_seq"] <= item["last_segment_seq"]:
                        entry_parts.append(segment["text"])
                if not page.has_more or not page.records or page.records[-1]["segment_seq"] >= item["last_segment_seq"]:
                    break
                cursor = page.cursor
            parts.append("".join(entry_parts))
            entry_parts.clear()
        text = "\n".join(parts)
        parts.clear()
        if prefix:
            text = prefix + text
        if as_html:
            text = "<pre>" + html.escape(text) + "</pre>"
        if generation == service.generation and not service.closed:
            app._svc_theme.copy_text_with_hint(text)
        text = ""
    except CapacityError:
        _log.debug("History fallback preserves the current view", exc_info=True)
        if generation == service.generation and not service.closed:
            app._flash_hint(COPY_CAPACITY_TEXT, 2)
    except asyncio.CancelledError:
        raise
    except Exception:
        _log.exception("Archive copy failed")
        if generation == service.generation and not service.closed:
            app._flash_hint("History unavailable · Retry", 2)
            failed = True
    finally:
        parts.clear()
        entry_parts.clear()
        text = ""
        page = None
        source = segment = chunk = item = None
        plan = None
        for reservation in reversed(reservations):
            reservation.release()
    if failed:
        await install_copy_retry(app, service, generation, entries, code_only, turn_id, prefix, as_html)
