"""Disposable entry geometry identities; source positions remain archive-owned."""
from __future__ import annotations

from dataclasses import asdict, dataclass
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
