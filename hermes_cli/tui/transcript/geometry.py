"""Disposable entry geometry identities; source positions remain archive-owned."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib

from .policy import canonical_json, encoded_size

GEOMETRY_FORMAT_VERSION = 1


@dataclass(frozen=True)
class GeometryProfile:
    """View-wide layout inputs, independent of color theme and resolved density."""

    width: int
    accessibility: bool
    skin: str
    format_version: int

    @property
    def key(self):
        return hashlib.sha256(canonical_json(asdict(self)).encode('utf-8')).hexdigest()

    @classmethod
    def from_panel(cls, panel):
        from hermes_cli.skin_engine import get_active_skin_name
        from ..constants import accessibility_mode
        return cls(panel.content_size.width, accessibility_mode(),
                   get_active_skin_name(), GEOMETRY_FORMAT_VERSION)


@dataclass(frozen=True)
class GeometryHintKey:
    """Selected source revision and display state; never a viewing-session alias."""

    session_id: str
    entry_id: str
    revision: int
    profile_key: str
    collapsed: bool

    def __post_init__(self):
        if (not isinstance(self.session_id, str) or not isinstance(self.entry_id, str)
                or type(self.revision) is not int or self.revision < 1
                or not isinstance(self.profile_key, str) or len(self.profile_key) != 64
                or any(char not in '0123456789abcdef' for char in self.profile_key)
                or type(self.collapsed) is not bool):
            raise ValueError('Invalid geometry hint key')

    @property
    def values(self):
        return (self.session_id, self.entry_id, self.revision, self.profile_key, self.collapsed)

    @classmethod
    def from_descriptor(cls, descriptor, profile_key, collapsed):
        return cls(descriptor.get('source_session_id', descriptor['session_id']),
                   descriptor['entry_id'], descriptor['current_revision'], profile_key, collapsed)


@dataclass(frozen=True)
class GeometryHint:
    key: GeometryHintKey
    rows: int
    logical_rows: int

    def __post_init__(self):
        if (type(self.rows) is not int or self.rows < 0
                or type(self.logical_rows) is not int or self.logical_rows < 0):
            raise ValueError('Invalid geometry hint rows')

    @property
    def payload(self):
        return (self.key.values, self.rows, self.logical_rows)


@dataclass(frozen=True)
class GeometryHints:
    hints: tuple[GeometryHint, ...] = ()
    corrupt: tuple[GeometryHintKey, ...] = ()

    @property
    def byte_size(self):
        return encoded_size(dict(hints=[hint.payload for hint in self.hints],
                                 corrupt=[key.values for key in self.corrupt]))


@dataclass(frozen=True)
class GeometrySlot:
    """Stored descriptor inputs; estimates never read a body or a moving cache."""

    sequence: int
    key: GeometryHintKey
    logical_rows: int
    root: tuple | None = None
    root_collapsed: bool = False
    hint: tuple[int, int] | None = None

    @property
    def rows(self):
        if self.root is not None and self.root_collapsed:
            return 0
        if self.hint is None:
            return max(1, self.logical_rows) + 1
        rows, logical_rows = self.hint
        if logical_rows == self.logical_rows or logical_rows == 0:
            return rows
        return (rows * self.logical_rows + logical_rows - 1) // logical_rows

    @property
    def payload(self):
        return (self.sequence, self.key.values, self.logical_rows,
                self.root, self.root_collapsed, self.hint)


@dataclass(frozen=True)
class GeometryBlock:
    """An applied block retains its own values when preparation becomes stale."""

    slots: tuple[GeometrySlot, ...] = ()
    state: str = 'unprepared'
    total: int = field(init=False)
    roots: frozenset = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, 'total', sum(slot.rows for slot in self.slots))
        object.__setattr__(self, 'roots', frozenset(slot.root for slot in self.slots
                                                  if slot.root is not None))

    @property
    def payload(self):
        return (self.state, tuple(slot.payload for slot in self.slots),
                self.total, sorted(self.roots))

    def range_rows(self, start, end, average_rows):
        if self.state in ('unprepared', 'refused'):
            return (end - start + 1) * average_rows
        if self.slots and start <= self.slots[0].sequence and end >= self.slots[-1].sequence:
            return self.total + (end - start + 1 - len(self.slots)) * average_rows
        slots = [slot for slot in self.slots if start <= slot.sequence <= end]
        return sum(slot.rows for slot in slots) + (end - start + 1 - len(slots)) * average_rows


@dataclass
class GeometryTable:
    """Applied range geometry, separate from queued inputs and table replacement."""

    session_id: str
    generation: int
    profile_key: str
    serial: int
    page_entries: int
    end: int
    average_rows: int
    token: tuple
    blocks: dict[int, GeometryBlock] = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    refused: set = field(default_factory=set)
    side: int = 0

    def block_index(self, sequence):
        return (sequence - 1) // self.page_entries

    def latest_input(self, index, kind, identity=None):
        for old_index, old_kind, value in reversed(tuple(self.pending.values())):
            if (old_index == index and old_kind == kind
                    and (identity is None or value[0] == identity)):
                return value
        return None

    def range_rows(self, start, end):
        if start is None or end is None or end < start:
            return 0
        total = 0
        for index in range(self.block_index(start), self.block_index(end) + 1):
            low = max(start, index * self.page_entries + 1)
            high = min(end, (index + 1) * self.page_entries)
            block = self.blocks.get(index)
            total += (block.range_rows(low, high, self.average_rows) if block is not None
                      else (high - low + 1) * self.average_rows)
        return total

    def sequence_at(self, start, end, distance):
        """Map through the same applied sums that set the spacer height."""
        for index in range(self.block_index(start), self.block_index(end) + 1):
            low = max(start, index * self.page_entries + 1)
            high = min(end, (index + 1) * self.page_entries)
            rows = self.range_rows(low, high)
            if distance >= rows:
                distance -= rows
                continue
            block = self.blocks.get(index)
            if block is None or block.state in ('unprepared', 'refused'):
                return min(high, low + int(distance // self.average_rows))
            slots = {slot.sequence: slot.rows for slot in block.slots}
            for sequence in range(low, high + 1):
                rows = slots.get(sequence, self.average_rows)
                if distance < rows:
                    return sequence
                distance -= rows
        return end

    def pick(self, edges, end):
        """Alternate nearest spacer edges; pending results cannot be read twice."""
        waiting = {index for index, kind, _value in self.pending.values() if kind == 'block'}
        candidates = [index for index in range((end + self.page_entries - 1) // self.page_entries)
                      if index not in waiting and index not in self.refused and (index not in self.blocks
                          or self.blocks[index].state in ('unprepared', 'stale'))]
        if not candidates:
            return None
        edge = edges[self.side % len(edges)] if edges else end
        self.side += 1
        return min(candidates, key=lambda index: (abs(index - self.block_index(max(1, edge))), index))
