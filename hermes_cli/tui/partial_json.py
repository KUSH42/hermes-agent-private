"""Incremental partial-JSON string field extractor for tool_gen_args_delta streaming."""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


class PartialJSONCodeExtractor:
    """Extracts the value of a named string field from streaming JSON chunks.

    Given chunks like '{"code":"import ya', 'ml\\n"}', returns the decoded
    python characters in order as they become available: 'import ya' then 'ml\n'.

    Handles JSON string escapes (\\n \\t \\" \\\\ \\uXXXX) incrementally.
    Does NOT attempt to parse the full JSON structure — it's a targeted
    field extractor that seeks the opening of "<field_name>":" and then
    decodes the string body chunk by chunk until the closing unescaped ".

    STR2-4: feed() is O(n) in chunk size — uses a position index into _buf
    rather than per-character slicing, avoiding the O(n²) behaviour from
    repeated self._buf[1:] operations on large code fields.

    STR2-5: surrogate pairs (\\uD83D\\uDE00) are combined into a single
    codepoint (😀). Lone high surrogates are replaced with U+FFFD (�).
    """

    def __init__(self, field: str = "code") -> None:
        self._field = field
        self._seek_needle = f'"{field}"'
        self._buf = ""          # unprocessed chars
        self._pos = 0           # STR2-4: read index into _buf
        self._state = "seek"   # seek | after_colon | before_open_quote | in_string | unicode_escape | done
        self._escape_next = False
        self._unicode_buf = ""
        self._pending_high: int | None = None  # STR2-5: held high surrogate codepoint

    def reset(self) -> None:
        """Reset incremental parse state. Safe to call mid-stream.

        Resets _buf, _pos, _state, _escape_next, _unicode_buf, _pending_high to their
        __init__ values. Does NOT reset _field or _seek_needle — those are
        construction-time constants.

        Used by WriteFileBlock.reset_partial_state() when a new file path is
        adopted before the previous extraction reached end-of-string.
        STR2-21: also called at end of flush() to clear lookahead state.
        """
        self._buf = ""
        self._pos = 0
        self._state = "seek"
        self._escape_next = False
        self._unicode_buf = ""
        self._pending_high = None

    def feed(self, chunk: str) -> str:
        """Append chunk, return any newly-decoded field characters."""
        if self._state == "done":
            return ""
        # M-IC-8: pre-trim seek buffer before appending to bound allocation to O(len(needle) + len(chunk))
        # rather than growing proportionally to total input before needle arrives.
        if self._state == "seek":
            keep = len(self._seek_needle) - 1
            if len(self._buf) > keep:
                self._buf = self._buf[-keep:]
        self._buf += chunk
        return self._drain()

    def _drain(self) -> str:
        """Consume buffered input through the seek → after_colon → before_open_quote
        → in_string state machine.

        STR4-10 perf note: _seek_needle is `f'"{field}"'` (no trailing colon).
        For JSON keys that are prefixes of OTHER keys (e.g. extracting "code" from
        a doc that also has "code_block"), each false-positive match costs an
        O(n) re-scan. Worst case is quadratic in chunk-count × overlapping-key-count.
        Today's only consumer field is "code"; no observed schema triggers this.
        If a future consumer hits the quadratic, switch to a colon-strict needle
        (requires whitespace lookahead — see comment block below for sketch).
        """
        out: list[str] = []
        needle = self._seek_needle

        while True:
            if self._state == "seek":
                # Seek state manages its own buffer directly (not position-indexed).
                # We search from the start of _buf on each entry; _pos is irrelevant here.
                pos = self._buf.find(needle)
                if pos == -1:
                    # Keep last len(needle)-1 chars for cross-chunk matching.
                    keep = len(needle) - 1
                    if len(self._buf) > keep:
                        self._buf = self._buf[-keep:]
                    self._pos = 0  # buffer was trimmed; reset pos
                    break
                self._buf = self._buf[pos + len(needle):]
                self._pos = 0  # after slice, start from beginning
                self._state = "after_colon"

            elif self._state == "after_colon":
                moved = False
                while self._pos < len(self._buf):
                    ch = self._buf[self._pos]
                    self._pos += 1
                    if ch in ' \t\n\r':
                        continue
                    if ch == ':':
                        self._state = "before_open_quote"
                        moved = True
                        break
                    else:
                        # unexpected char, bail back to seek; slice consumed portion
                        self._buf = self._buf[self._pos:]
                        self._pos = 0
                        self._state = "seek"
                        moved = True
                        break
                if not moved:
                    break  # need more data

            elif self._state == "before_open_quote":
                moved = False
                while self._pos < len(self._buf):
                    ch = self._buf[self._pos]
                    self._pos += 1
                    if ch in ' \t\n\r':
                        continue
                    if ch == '"':
                        self._state = "in_string"
                        moved = True
                        break
                    else:
                        # unexpected char, bail back to seek; slice consumed portion
                        self._buf = self._buf[self._pos:]
                        self._pos = 0
                        self._state = "seek"
                        moved = True
                        break
                if not moved:
                    break

            elif self._state == "in_string":
                while self._pos < len(self._buf):
                    ch = self._buf[self._pos]
                    self._pos += 1
                    if self._escape_next:
                        self._escape_next = False
                        if ch == 'u':
                            # STR2-5: \u does NOT flush pending_high here — handled in unicode_escape
                            self._state = "unicode_escape"
                            self._unicode_buf = ""
                            break  # handle in unicode branch
                        else:
                            # STR2-5: non-\u escape after a held high surrogate → emit replacement char first
                            if self._pending_high is not None:
                                out.append('�')
                                self._pending_high = None
                            if ch == 'n':
                                out.append('\n')
                            elif ch == 't':
                                out.append('\t')
                            elif ch == 'r':
                                out.append('\r')
                            elif ch == '"':
                                out.append('"')
                            elif ch == '\\':
                                out.append('\\')
                            elif ch == '/':
                                out.append('/')
                            elif ch == 'b':
                                out.append('\b')
                            elif ch == 'f':
                                out.append('\f')
                            else:
                                out.append(ch)
                    elif ch == '\\':
                        self._escape_next = True
                    elif ch == '"':
                        # STR2-5: flush any pending high surrogate before close
                        if self._pending_high is not None:
                            out.append('�')
                            self._pending_high = None
                        self._state = "done"
                        # Slice consumed portion to keep _buf manageable
                        self._buf = self._buf[self._pos:]
                        self._pos = 0
                        return "".join(out)
                    else:
                        # STR2-5: literal non-escape char after held high surrogate
                        if self._pending_high is not None:
                            out.append('�')
                            self._pending_high = None
                        out.append(ch)
                else:
                    break  # need more data; stay in in_string

            elif self._state == "unicode_escape":
                while self._pos < len(self._buf):
                    ch = self._buf[self._pos]
                    self._pos += 1
                    self._unicode_buf += ch
                    if len(self._unicode_buf) == 4:
                        try:
                            cp = int(self._unicode_buf, 16)
                        except ValueError:  # il-ex-1-exempt: swallow
                            _log.warning(
                                "partial_json: bad \\u escape %r — emitting literal",
                                self._unicode_buf,
                            )
                            # Flush any pending high surrogate first
                            if self._pending_high is not None:
                                out.append('�')
                                self._pending_high = None
                            out.append("\\u" + self._unicode_buf)
                            self._unicode_buf = ""
                            self._state = "in_string"
                            break

                        # STR2-5: surrogate pair handling
                        if 0xD800 <= cp <= 0xDBFF:
                            # High surrogate: hold, wait for low
                            if self._pending_high is not None:
                                # Previous high was never paired: emit replacement char
                                out.append('�')
                            self._pending_high = cp
                            self._unicode_buf = ""
                            self._state = "in_string"
                            break
                        elif 0xDC00 <= cp <= 0xDFFF:
                            # Low surrogate
                            if self._pending_high is not None:
                                # Combine with held high surrogate
                                combined = (
                                    ((self._pending_high - 0xD800) << 10)
                                    | (cp - 0xDC00)
                                ) + 0x10000
                                out.append(chr(combined))
                                self._pending_high = None
                            else:
                                # Lone low surrogate: emit replacement char
                                out.append('�')
                            self._unicode_buf = ""
                            self._state = "in_string"
                            break
                        else:
                            # Normal BMP codepoint
                            if self._pending_high is not None:
                                # Held high never got a low: emit replacement char first
                                out.append('�')
                                self._pending_high = None
                            out.append(chr(cp))
                            self._unicode_buf = ""
                            self._state = "in_string"
                            break
                else:
                    break  # need more data

            elif self._state == "done":
                break

        # Slice off consumed portion of buf to keep memory bounded
        self._buf = self._buf[self._pos:]
        self._pos = 0
        return "".join(out)
