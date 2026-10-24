"""Stream archive snapshots to an explicitly confirmed destination."""

from __future__ import annotations

from .resources import HISTORY_UNAVAILABLE_TEXT

from dataclasses import dataclass
import asyncio
from contextlib import aclosing
import logging
import os
from pathlib import Path
import stat
import tempfile

from textual.screen import ModalScreen
from textual.binding import Binding
from textual.containers import Vertical, Horizontal
from textual.widgets import Input, Button, Static

from .copy import _worker
from .snapshot import snapshot_text

_log = logging.getLogger(__name__)


def destination_identity(path):
    try:
        value = path.lstat()
    except FileNotFoundError:  # il-ex-1-exempt: A new export destination records absence before confirmation.
        # An absent destination is valid only while the recorded absence holds.
        return None
    if not stat.S_ISREG(value.st_mode):
        raise ValueError(
            "Destination must be a regular file; symbolic links are rejected"
        )
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns


@dataclass(frozen=True)
class ExportTarget:
    path: Path
    identity: tuple | None

    @classmethod
    def validate(cls, value, cwd):
        if not value.strip():
            raise ValueError("Enter a destination path")
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = Path(cwd) / path
        # Check the destination before resolving its parent to reject link files.
        destination_identity(path)
        parent = path.parent.resolve(strict=True)
        if not parent.is_dir() or not os.access(parent, os.W_OK):
            raise ValueError(
                "Destination parent must be an existing writable directory"
            )
        resolved = parent / path.name
        return cls(resolved, destination_identity(resolved))


class DestinationChanged(RuntimeError):
    pass


def replace_export(temporary, target, snapshot, service):
    """Check identity and replace in one worker step; external writers can race."""
    if not snapshot.valid(service):
        raise asyncio.CancelledError()
    try:
        identity = destination_identity(target.path)
    except ValueError as exc:
        raise DestinationChanged(
            "Destination changed; choose or confirm again"
        ) from exc
    if identity != target.identity:
        raise DestinationChanged("Destination changed; choose or confirm again")
    os.replace(temporary, target.path)


async def export_snapshot(service, snapshot, target):
    """Remove only the export temporary file after cancellation or failure."""
    temporary = None
    handle = None
    operation = (
        service.begin_history_operation()
        if hasattr(service, "begin_history_operation")
        else None
    )
    try:
        fd, name = tempfile.mkstemp(
            prefix=".hermes-output-", suffix=".tmp", dir=target.path.parent
        )
        temporary = Path(name)
        handle = os.fdopen(fd, "w", encoding="utf-8", newline="")
        async with aclosing(snapshot_text(service, snapshot)) as stream:
            async for text in stream:
                if not snapshot.valid(service):
                    raise asyncio.CancelledError()
                await _worker(handle.write, text)
        await _worker(handle.flush)
        await _worker(os.fsync, handle.fileno())
        handle.close()
        handle = None
        await _worker(replace_export, temporary, target, snapshot, service)
        temporary = None
    except asyncio.CancelledError:
        raise
    except Exception:
        _log.exception("Archive export failed session=%s", snapshot.session_id)
        raise
    finally:
        if operation is not None:
            service.end_history_operation(operation)
        if handle is not None:
            handle.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class HistoryExportDialog(ModalScreen):
    BINDINGS = [Binding("escape", "cancel", "Cancel", priority=True)]
    DEFAULT_CSS = """
    HistoryExportDialog { align: center middle; }
    HistoryExportDialog > Vertical { width: 70; height: auto; padding: 1 2; border: solid $accent; background: $surface; }
    HistoryExportDialog Horizontal { height: auto; }
    """

    def __init__(self, service, snapshot, cwd):
        self.charge = service.ledger.reserve(
            "export-dialog",
            service.policy.descriptor_metadata_bytes,
            widgets=8,
            metadata=1,
        )
        try:
            super().__init__()
        except BaseException:
            self.charge.release()
            raise
        self.service, self.snapshot, self.cwd = service, snapshot, cwd
        self.target = None
        self._export_task = None

    def compose(self):
        with Vertical():
            yield Static(
                "Export retained output"
                if self.snapshot.incomplete
                else "Export complete output"
            )
            yield Input(
                placeholder="Destination path",
                id="history-export-path",
                max_length=self.service.policy.descriptor_metadata_bytes // 4,
            )
            yield Static("", id="history-export-error", markup=False)
            with Horizontal():
                yield Button("Export", id="history-export-start", variant="primary")
                yield Button("Cancel", id="history-export-cancel")

    # il-super-chain-1-exempt: Textual base has no mount hook; this hook owns archive resources.
    def on_mount(self):
        self.query_one(Input).focus()

    async def on_button_pressed(self, event):
        event.stop()
        if event.button.id == "history-export-cancel":
            self.action_cancel()
            return
        if self._export_task is not None and not self._export_task.done():
            return
        error = self.query_one("#history-export-error", Static)
        try:
            observed = ExportTarget.validate(self.query_one(Input).value, self.cwd)
            if observed.identity is not None and observed != self.target:
                self.target = observed
                error.update(f"Replace existing file: {observed.path}?")
                event.button.label = "Confirm replacement"
                self.query_one(Input).disabled = True
                return
            self.target = observed
        except (ValueError, OSError) as exc:
            # Validation stays in the dialog and starts no archive read.
            _log.debug("Export path validation failed", exc_info=True)
            error.update(str(exc))
            return
        self._export_task = asyncio.create_task(self._export())

    async def _export(self):
        try:
            await export_snapshot(self.service, self.snapshot, self.target)
            if self.snapshot.valid(self.service):
                self.app._flash_hint(f"Output exported · {self.target.path}", 2)
                self.dismiss()
        except asyncio.CancelledError:
            # Session change or explicit cancellation preserves the destination.
            _log.debug(
                "Export canceled session=%s", self.snapshot.session_id, exc_info=True
            )
        except Exception as exc:
            _log.exception("Export dialog failed session=%s", self.snapshot.session_id)
            if self.snapshot.valid(self.service) and self.is_mounted:
                self.query_one("#history-export-error", Static).update(
                    "Destination changed; choose or confirm again"
                    if isinstance(exc, DestinationChanged)
                    else HISTORY_UNAVAILABLE_TEXT
                )
                self.query_one(Input).disabled = False
                self.query_one("#history-export-start", Button).label = "Export"
                if isinstance(exc, DestinationChanged):
                    self.target = None
                else:
                    self.query_one("#history-export-start", Button).label = "Retry"

    def action_cancel(self):
        if self.target is not None and self._export_task is None:
            self.target = None
            self.query_one(Input).disabled = False
            self.query_one("#history-export-error", Static).update("")
            self.query_one("#history-export-start", Button).label = "Export"
            return
        if self._export_task is not None:
            self._export_task.cancel()
        self.dismiss()

    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    async def on_unmount(self):
        if self._export_task is not None and not self._export_task.done():
            self._export_task.cancel()
            await self._export_task
        if self.charge is not None:
            self.charge.release()
        self.snapshot = None
