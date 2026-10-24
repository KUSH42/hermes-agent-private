"""One capacity owner for retained history content and pending worker results."""
from __future__ import annotations

from dataclasses import dataclass
import threading

from .policy import POLICY, text_slices

HISTORY_UNAVAILABLE_TEXT = "History unavailable · Retry"
ARCHIVE_PREPARING_TEXT = "Preparing archive…"

CAPACITY_TEXT = "Output capacity reached"
COPY_CAPACITY_TEXT = "Complete copy exceeds output capacity"
PAGED_CAPTION = "Large output · paged text"


def utf8_size(text):
    """Measure borrowed input without creating a complete encoded copy."""
    return sum(len(part.encode("utf-8")) for part in text_slices(text, POLICY.source_chunk_bytes))


class CapacityError(RuntimeError):
    """The requested owner cannot fit without releasing existing capacity."""


@dataclass
class Reservation:
    ledger: "ResidentLedger"
    owner: str
    payload_bytes: int
    widgets: int
    metadata: int
    released: bool = False

    def transfer(self, owner: str) -> "Reservation":
        if self.released:
            raise RuntimeError("Reservation already released")
        self.owner = owner
        return self

    def resize(self, payload_bytes: int, *, widgets=None, metadata=None):
        """Change one reservation atomically, without charging two workspaces."""
        widgets = self.widgets if widgets is None else widgets
        metadata = self.metadata if metadata is None else metadata
        with self.ledger.lock:
            if self.released:
                raise RuntimeError("Reservation already released")
            differences = (payload_bytes - self.payload_bytes,
                           widgets - self.widgets, metadata - self.metadata)
            if (self.ledger.payload_bytes + differences[0] > self.ledger.policy.resident_payload_bytes
                    or self.ledger.widgets + differences[1] > self.ledger.policy.mounted_widget_limit
                    or self.ledger.metadata + differences[2] > self.ledger.policy.metadata_cache_entries):
                raise CapacityError(CAPACITY_TEXT)
            if min(payload_bytes, widgets, metadata) < 0:
                raise ValueError("Invalid reservation")
            self.ledger.payload_bytes += differences[0]
            self.ledger.widgets += differences[1]
            self.ledger.metadata += differences[2]
            self.payload_bytes, self.widgets, self.metadata = payload_bytes, widgets, metadata
        return self

    def release(self) -> None:
        with self.ledger.lock:
            if not self.released:
                self.ledger.payload_bytes -= self.payload_bytes
                self.ledger.widgets -= self.widgets
                self.ledger.metadata -= self.metadata
                self.released = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.release()


class ResidentLedger:
    """Reserve before allocation; transfer ownership without double charging."""

    def __init__(self, policy=POLICY):
        self.policy = policy
        self.payload_bytes = self.widgets = self.metadata = 0
        self.lock = threading.RLock()

    @property
    def available_bytes(self):
        with self.lock:
            return self.policy.resident_payload_bytes - self.payload_bytes

    def reserve(self, owner, payload_bytes=0, *, widgets=0, metadata=0):
        if any(type(value) is not int or value < 0 for value in (payload_bytes, widgets, metadata)):
            raise ValueError("Invalid reservation")
        with self.lock:
            if (self.payload_bytes + payload_bytes > self.policy.resident_payload_bytes
                    or self.widgets + widgets > self.policy.mounted_widget_limit
                    or self.metadata + metadata > self.policy.metadata_cache_entries):
                raise CapacityError(CAPACITY_TEXT)
            self.payload_bytes += payload_bytes
            self.widgets += widgets
            self.metadata += metadata
            return Reservation(self, owner, payload_bytes, widgets, metadata)
