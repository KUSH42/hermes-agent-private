"""Frozen archive copies reserve complete content before asynchronous reads."""
from __future__ import annotations

import asyncio
from contextlib import aclosing
import logging
import html

from .resources import HISTORY_UNAVAILABLE_TEXT, CapacityError, COPY_CAPACITY_TEXT
from textual.widgets import Button

_log = logging.getLogger(__name__)


class CopyRetry(Button):
    """One bounded retry selector; each click freezes a new archive snapshot."""
    def __init__(self, service, generation, entries, code_only, reservation, turn_id=None, prefix="", as_html=False):
        super().__init__(HISTORY_UNAVAILABLE_TEXT, id="history-copy-retry")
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


def archive_copy(app, widget=None, *, code_only=False, prefix="", as_html=False,raw=False,selection=False,
                 reasoning_source=None):
    """Route complete copies through the archive; return false for legacy mode."""
    service = getattr(app, "_svc_transcript", None)
    if service is None:
        return False
    if len(prefix.encode("utf-8")) > service.policy.descriptor_metadata_bytes:
        app._flash_hint(COPY_CAPACITY_TEXT, 2)
        return True
    entries = None
    turn_id = None
    if code_only and not getattr(widget, "_history_entries", None):
        app._flash_hint(HISTORY_UNAVAILABLE_TEXT, 2)
        return True
    if widget is not None and reasoning_source is None:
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
            app._flash_hint(HISTORY_UNAVAILABLE_TEXT, 2)
            return True
    # Locators and generation freeze on the event loop before the worker starts.
    generation = service.generation
    from .snapshot import CopySnapshot
    endpoints = service.capture_history_selection() if selection else None
    if selection and endpoints is None:
        app._flash_hint('History target unavailable',2)
        return True
    snapshot = CopySnapshot.freeze(service,None if selection else entries,turn_id=None if selection else turn_id,
        code_only=code_only,source_copy=raw or (entries is not None and not selection),
        start=endpoints[0] if endpoints else None,end=endpoints[1] if endpoints else None,raw=raw,
        reasoning_source=reasoning_source)
    app.run_worker(copy_archive(app, service, generation, entries, code_only=code_only, turn_id=turn_id,
                                prefix=prefix, as_html=as_html, snapshot=snapshot, flash=getattr(widget, "flash_copy", None)),
                   group="history-copy", exclusive=True)
    return True


async def _worker(function, *args, **kwargs):
    """Keep reservations charged until an interrupted worker releases its result."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError as cancelled:
        try:
            while not task.done():
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    # Repeated cancellation cannot stop the thread or release its charge early.
                    _log.debug("Canceled archive copy waits for its worker", exc_info=True)
            discarded = task.result()
            discarded = None
        except Exception:
            _log.exception("Canceled archive copy worker failed")
        finally:
            task = None
        raise cancelled


async def copy_archive(app, service, generation, entries=None, *, code_only=False, turn_id=None,
                       prefix="", as_html=False, snapshot=None, flash=None):
    """Copy an action snapshot completely or offer streaming export.

    ``flash`` is called after a completed copy so the source entry shows confirmation.
    """
    from .snapshot import CopySnapshot,resolve_snapshot,snapshot_plan,snapshot_text
    snapshot = snapshot or CopySnapshot.freeze(service,entries,turn_id=turn_id,
                                               code_only=code_only,source_copy=entries is not None)
    reservations,parts = [],[]
    operation = service.begin_history_operation() if hasattr(service,'begin_history_operation') else None
    failed = False
    try:
        await clear_copy_retry(service)
        snapshot = await resolve_snapshot(service, snapshot)
        if snapshot.incomplete and not snapshot.incomplete_accepted:
            from dataclasses import replace
            from .confirmation import IncompleteHistoryDialog
            if not await app.push_screen_wait(IncompleteHistoryDialog(service)):
                return
            snapshot = replace(snapshot,incomplete_accepted=True)
        content_bytes,count = 0,0
        async for item in snapshot_plan(service,snapshot):
            content_bytes += item['content_bytes']
            count += 1
        if not snapshot.valid(service) or generation!=service.generation:
            return
        # Both page parts and the final string are resident until handoff.
        size = (content_bytes+max(0,count-1)+len(prefix.encode('utf-8'))) * (14 if as_html else 2)
        reservations.append(service.ledger.reserve('copy-content',size+service.store.policy.read_page_bytes))
        async with aclosing(snapshot_text(service,snapshot)) as stream:
            async for text in stream:
                parts.append(text)
        if not snapshot.valid(service):
            return
        text = prefix+''.join(parts)
        parts.clear()
        if as_html:
            text = '<pre>'+html.escape(text)+'</pre>'
        if snapshot.valid(service):
            app._svc_theme.copy_text_with_hint(text)
            if flash is not None:
                flash()
        text = ''
    except CapacityError:
        _log.debug('Copy requires export capacity',exc_info=True)
        if snapshot.valid(service):
            app._flash_hint(COPY_CAPACITY_TEXT,2)
            owner = getattr(app,'_svc_context',None)  # il-gal-exempt: Headless copy hosts have no export dialog owner.
            if owner is not None:
                owner.offer_history_export(snapshot)
    except asyncio.CancelledError:
        raise
    except Exception:
        _log.exception('Archive copy failed')
        if snapshot.valid(service):
            app._flash_hint(HISTORY_UNAVAILABLE_TEXT,2)
            failed = True
    finally:
        if operation is not None:
            service.end_history_operation(operation)
        parts.clear()
        for reservation in reversed(reservations):
            reservation.release()
    if failed and snapshot.reasoning_source is None:
        await install_copy_retry(app,service,generation,entries,code_only,turn_id,prefix,as_html)
