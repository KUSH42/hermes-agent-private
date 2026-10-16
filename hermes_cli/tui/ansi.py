"""Canonical ANSI escape-sequence utilities for the Hermes TUI.

All ANSI-stripping regex definitions live here to prevent divergence across
modules.  Consumers must import from this module rather than defining their own.

Gate: ILANSI-1 in tests/tui/test_invariants.py enforces no re.compile() calls
whose first argument starts with ESC+'[' outside this file, and no function
named _strip_ansi or strip_ansi outside this file.
"""

from __future__ import annotations

import re

# Canonical CSI/OSC/Fe escape pattern.  Unified from response_flow._ANSI_STRIP_RE
# and widgets/utils._ANSI_RE (patterns were identical).
_ANSI_RE = re.compile(
    r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]"
)
# Note: does not strip tmux DCS passthrough (\x1bP...\x1b\\); callers must unwrap before stripping.

# Orphaned `;NNm` / `[NNm` fragments left after a stripper removes the ESC byte.
# Looser lookbehind than _NORM_ORPHAN_RE — intentional (see §7 of spec).
_STRIP_ORPHAN_RE = re.compile(r"(?<!\x1b)(?:;[0-9;]+[A-Za-z]|\[[0-9;]*m)")

# Stricter orphan normaliser for Rich rendering: the lookbehind `(?<![\x1b0-9;])`
# prevents matching `;37m` inside `\x1b[1;37m` where `;` is preceded by a digit.
_NORM_ORPHAN_RE = re.compile(r"(?<![\x1b0-9;])(?:;[0-9;]+[A-Za-z]|\[[0-9;]*m)")

# Bare `[digits…]` sequences not preceded by ESC — produced by partial-buffer
# interception.  Used for in-flight buffer cleanup, not for final stripping.
_ORPHANED_CSI_RE = re.compile(r"(?<!\x1b)\[[0-9;]+[A-Za-z]")


def strip_ansi(text: str) -> str:
    """Strip ANSI escape sequences, including orphaned CSI residuals.

    Also strips bare `;digits...m` or `[digits...m` fragments that result from
    interceptors stripping the ESC byte but leaving the rest of the sequence.
    """
    text = _ANSI_RE.sub("", text)
    return _STRIP_ORPHAN_RE.sub("", text)


def normalize_ansi_for_render(text: str) -> str:
    """Normalise ANSI-like text before passing it to Rich.

    Converts C1 CSI shorthand (\\x9b) and strips orphaned CSI fragments that
    would confuse Rich's ANSI parser.  The stricter _NORM_ORPHAN_RE lookbehind
    prevents stripping `;37m` inside a valid `\\x1b[1;37m` sequence.
    """
    if not text:
        return ""
    if "\x9b" in text:
        text = text.replace("\x9b", "\x1b[")
    return _NORM_ORPHAN_RE.sub("", text)


from dataclasses import dataclass

from rich.ansi import AnsiDecoder
from rich.cells import split_graphemes
from rich.text import Text


def _presentation_spans(text):
    """Keep raw line boundaries separate from Rich's zero-cell clusters."""
    result = []
    offset = 0
    for line in text.split("\n"):
        if offset:
            result.append((offset - 1, offset, 0))
        result.extend((offset + a, offset + min(b, len(line)), width)
                      for a, b, width in split_graphemes(line)[0])
        offset += len(line) + 1
    return result


@dataclass(frozen=True)
class PresentationCluster:
    """One decoded pacing unit and its half-open raw UTF-8 source range."""

    text: Text
    raw: str
    start_byte: int
    end_byte: int


class StreamPresentationInput:
    """Hold incomplete controls and the provisional grapheme before reveal.

    Rich owns ANSI interpretation and grapheme boundaries. The transcript
    ledger owns capacity; callers promote canonical text on CapacityError.
    """

    def __init__(self, ledger=None):
        from .transcript.resources import ResidentLedger
        self._ledger = ledger if ledger is not None else ResidentLedger()
        self._reservation = self._ledger.reserve("stream-presentation-input")
        self._decoder = AnsiDecoder()
        self._raw = b""
        self._escape = ""
        self._text = Text()
        self._ends = []
        self._offset = self._accepted = 0

    @property
    def pending_raw(self):
        return self._raw.decode("utf-8")

    @property
    def consumed_bytes(self):
        return self._offset

    def feed(self, raw: str) -> list[PresentationCluster]:
        units = []
        for char in raw:
            encoded = char.encode("utf-8")
            size = len(self._raw) + len(encoded)
            # Charge raw bytes, decoded UTF-8, styles, and codepoint mappings
            # before retaining a new character or control fragment.
            from .transcript.resources import CAPACITY_TEXT, CapacityError
            if size * 8 > self._ledger.policy.descriptor_metadata_bytes:
                raise CapacityError(CAPACITY_TEXT)
            self._reservation.resize(size * 8, metadata=1)
            self._raw += encoded
            self._accepted += len(encoded)
            if self._escape or char in ("\x1b", "\x9b"):
                self._escape += "\x1b[" if char == "\x9b" else char
                osc_open = self._escape.startswith("\x1b]") and not self._escape.endswith(("\x07", "\x1b\\"))
                if not osc_open and _ANSI_RE.fullmatch(self._escape):
                    self._decoder.decode_line(self._escape)
                    self._escape = ""
                continue
            decoded = (Text(char, style=self._decoder.style) if char in "\n\r\t"
                       else self._decoder.decode_line(char))
            self._text.append_text(decoded)
            self._ends.extend([self._accepted] * len(decoded))
            spans = _presentation_spans(self._text.plain)
            ready = len(spans) if char == "\n" else max(0, len(spans) - 1)
            if ready:
                units.extend(self._emit(spans[:ready]))
        return units

    def _emit(self, spans):
        units = []
        consumed = 0
        for start, end, _width in spans:
            end = min(end, len(self._text))
            boundary = self._ends[end - 1]
            size = boundary - self._offset
            units.append(PresentationCluster(self._text[start:end],
                         self._raw[:size].decode("utf-8"), self._offset, boundary))
            self._raw = self._raw[size:]
            self._offset = boundary
            consumed = end
        self._text = self._text[consumed:]
        self._ends = self._ends[consumed:]
        self._reservation.resize(len(self._raw) * 8, metadata=int(bool(self._raw)))
        return units

    def finish(self) -> list[PresentationCluster]:
        """Finalize the suffix; consume unfinished controls without displaying them."""
        if self._ends:
            self._ends[-1] = self._accepted
            units = self._emit(_presentation_spans(self._text.plain))
        elif self._raw:
            units = [PresentationCluster(Text(), self._raw.decode("utf-8"), self._offset, self._accepted)]
            self._offset = self._accepted
            self._raw = b""
        else:
            units = []
        self._escape = ""
        self._reservation.resize(0, metadata=0)
        return units

    def close(self):
        """Release assembly on retirement or plain promotion."""
        self._raw = b""
        self._escape = ""
        self._text = Text()
        self._ends.clear()
        self._reservation.release()
