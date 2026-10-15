# Stream — Shortcode Line-Boundary Substitution Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-11 issue A4
**Test file:** `tests/tui/test_esf_emoji_shortcode.py` (extend)
**Estimated tests:** 8 new

---

## Summary

The ESF project (`_substitute_unicode_shortcodes`, IMPLEMENTED 2026-05-10/11 across 5 call sites) substitutes `:shortcode:` tokens with Unicode glyphs. The audited capture shows two cases the substitution missed:

1. `:skull:` at end of HANTASUS body — terminal-of-line position
2. `:thermometer:` at start of "SUPER EL NIÑO" line — beginning-of-line position

These two misses have different root causes:

- **`:skull:`** is in `SHORTCODE_TO_UNICODE` (maps to 💀). Its literal appearance is a **routing bug** — the line flowed through a writer that never called `_substitute_unicode_shortcodes`. Fix: add substitution at the missing call site.
- **`:thermometer:`** is **not** in `SHORTCODE_TO_UNICODE`. Its literal appearance is a **coverage gap** in the emoji table, not a routing bug. Even after this spec's fix, `:thermometer:` will remain a literal. It is documented via SCLB-2's `KNOWN_UNRESOLVED_ALLOWLIST`.

The regex `_EMOJI_RE = re.compile(r":([a-zA-Z0-9_-]+):")` does not require word boundaries, so position alone does not defeat it. The routing miss for `:skull:` is because its line flowed through a writer that does not call `_substitute_unicode_shortcodes`.

There are exactly two `_write_prose` call sites in `response_flow.py` that do not apply substitution before writing:

| Caller | Location | Description |
|---|---|---|
| `_flush_pending_heading` | line 1059 | Flushes stashed ATX heading text when the next line is not a rule |
| `_render_cite_dim` | line 1182 | Renders unparseable CITE blocks as dim prose so they don't vanish |

Both sites must receive the fix. Section headings (stashed via `_pending_heading`) are the most likely carrier of `:skull:`. CITE blocks are a second vector. Both are fixed regardless.

All other `_write_prose` callers in the file either call `_substitute_unicode_shortcodes` immediately before the write (the ESF-4 pattern at line 1336) or go through the `if not _write_prose_inline_emojis(...): substitute(); _write_prose(...)` guard (lines 1472, 1975, 2034, 2090).

---

## SCLB-1 — Add substitution at the two missing write-prose call sites

### Problem

`_flush_pending_heading` (lines 1053–1059) and `_render_cite_dim` (lines 1175–1182) each call `self._write_prose(rt, plain)` directly without first substituting shortcodes. Any `:shortcode:` token in a stashed heading or in a dim-rendered CITE block passes through as a literal.

### Fix

In both callers, add the substitution call before `_write_prose`, following the same call sequence as the ESF-4 pattern at line 1336 (variable names match each function's local context):

```python
# _flush_pending_heading  (insert before the _write_prose call at line 1059)
plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
self._write_prose(rt, plain)

# _render_cite_dim  (insert before the _write_prose call at line 1182)
plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
self._write_prose(rt, plain)
```

No explicit `if ":" in plain` or `if self._emoji_registry is not None` guards needed — `_substitute_unicode_shortcodes` (line 166) has internal fast-path returns for both cases (`":" not in plain` at line 177; `registry is not None` guard at line 188 handles `None` safely by treating all shortcodes as image-registry misses and falling through to `shortcode_to_unicode`).

**No other changes.** Do not touch the existing substitution calls at lines 1336, 1472, 1975, 2034, 2090. Do not centralize into `_write_prose` itself. Do not add flags or instance-attribute guards. Minimum change only.

### Behavior table

| Input line | Path | Before fix | After fix |
|---|---|---|---|
| `## HANTASUS :skull:` | `_flush_pending_heading` | `:skull:` literal | 💀 glyph |
| `CITE block with :thinking:` | `_render_cite_dim` | `:thinking:` literal | 🤔 glyph |
| `:thermometer:` anywhere | either path | `:thermometer:` literal | `:thermometer:` literal (not in registry — coverage gap, not routing bug) |
| `:fire:` in bullet body | `_write_prose_inline_emojis` path | already substituted | unchanged |
| `:not_a_thing:` anywhere | either path | literal (correct) | literal (correct) |

### Tests (5)

- `test_sclb1_skull_in_pending_heading` — drive `_flush_pending_heading` with `:skull:` plain text; assert glyph in `_log_plains[-1]`, no literal `:skull:` survives
- `test_sclb1_known_shortcode_in_cite_dim` — drive `_render_cite_dim` with `:thinking:` text (which IS in `SHORTCODE_TO_UNICODE`); assert 🤔 glyph in `_log_plains[-1]`, no literal `:thinking:` survives
- `test_sclb1_unknown_shortcode_unchanged_heading` — `:not_a_thing:` in stashed heading passes through as literal (no registry entry)
- `test_sclb1_no_double_substitute_inline_emoji_path` — verify that a line going through `_write_prose_inline_emojis` + existing substitute still produces exactly one substitution (regression guard)
- `test_sclb1_null_registry_uses_unicode_table` — when `_emoji_registry is None`, `_substitute_unicode_shortcodes` does not crash; the image-registry guard is skipped and the shortcode falls through to `shortcode_to_unicode`; verify no exception; if the name is known (e.g. `:skull:`) the glyph still appears; if unknown the literal passes through

---

## SCLB-2 — Invariant: no surviving `:shortcode:` literals after stream commit

### Problem

Coverage gaps in the unicode-glyph table surface as literal `:foo:` text in the rendered log. This is intentional (unknown shortcodes pass through as literals so coverage gaps remain visible). But it makes routing regressions like A4 indistinguishable from coverage gaps until a human spots them in a screenshot.

### Fix

Add invariant `ILEMO-1` to `tests/tui/test_invariants.py`:

After a synthetic streaming-session replay, scan `_log_plains` for any `_EMOJI_RE` match. Each match is allowed only if the shortcode name is in `KNOWN_UNRESOLVED_ALLOWLIST` (a curated set of intentionally-unsupported names, each entry requiring a justifying comment).

```python
KNOWN_UNRESOLVED_ALLOWLIST: frozenset[str] = frozenset({
    # Add names here ONLY with a justifying comment explaining why substitution
    # is intentionally absent (e.g. not in SHORTCODE_TO_UNICODE, or used as literal markup).
    "thermometer",  # not in SHORTCODE_TO_UNICODE; audited literal in 2026-05-11 capture
    # (add to SHORTCODE_TO_UNICODE to remove from allowlist)
})

def test_ilemo_1_no_surviving_shortcode_literals(prose_replay_session):
    """ILEMO-1: no :name: literal survives into _log_plains after a streaming commit."""
    for line in prose_replay_session.log_plains:
        for m in _EMOJI_RE.finditer(line):
            name = m.group(1).lower()
            assert name in KNOWN_UNRESOLVED_ALLOWLIST, (
                f"unresolved shortcode :{name}: leaked into log line: {line!r}"
            )
```

#### `prose_replay_session` fixture

This fixture is a **new pytest fixture** defined in `tests/tui/conftest.py` (or the test file directly if not needed elsewhere). It provides a minimal `ResponseFlow`-like object with:

- `log_plains: list[str]` — the list of plain-text lines written during the replay
- Construction: instantiate a `ResponseFlow` (or a thin subclass/stub) with a test emoji registry containing a known set of shortcodes → shortcode names. Feed it a hardcoded sequence of `process_line` calls that exercise all prose-writer paths (heading path, CITE-dim path, inline-emoji path, bullet path).

No file fixtures needed for SCLB-2. The replay is a synthetic sequence, not a captured session file.

```python
@pytest.fixture
def prose_replay_session(mock_emoji_registry):
    """Return a ResponseFlow-stub with log_plains populated after a synthetic replay."""
    from rich.text import Text as RichText

    flow = _make_test_flow(emoji_registry=mock_emoji_registry)

    # Drive heading path via _flush_pending_heading
    heading_plain = "## Section :skull:"
    flow._pending_heading = (RichText(heading_plain), heading_plain)
    flow._flush_pending_heading()

    # Drive cite-dim path directly
    flow._render_cite_dim(":thinking: hot topic")

    # Drive inline-emoji / bullet path via public API
    flow.process_line("- item :fire: hot")

    return flow
```

Implementer note: `_make_test_flow` is a helper that constructs a minimal `ResponseFlow` with a mock panel and the given registry. The exact construction mirrors existing test helpers in `test_esf_emoji_shortcode.py` (see `_make_engine` / helper patterns in that file).

### Tests (3)

- `test_ilemo1_passes_on_clean_session` — synthetic session with all shortcodes in registry; assert zero literals survive
- `test_ilemo1_fails_on_skull_leak` — construct flow without SCLB-1 fix applied (or patch `_flush_pending_heading` to skip substitution); assert `AssertionError` fires
- `test_ilemo1_allowlist_honors_known_unresolved` — add a name to `KNOWN_UNRESOLVED_ALLOWLIST`; assert that name does not cause assertion failure even when it appears as literal in output

---

## Implementation order

1. **Confirm** that `_flush_pending_heading` and `_render_cite_dim` are the two unguarded sites (read lines 1053–1059 and 1175–1182 in `response_flow.py`). They are as described above — no further audit needed.
2. **SCLB-1**: add the two substitution guards; run `test_esf_emoji_shortcode.py` targeted tests.
3. **SCLB-2**: add `ILEMO-1` invariant and `prose_replay_session` fixture; run `test_invariants.py`.

SCLB-2 must come after SCLB-1; running the invariant gate before the fix causes it to fail on the SCLB-1 test cases.

---

## Test file layout

```python
# tests/tui/test_esf_emoji_shortcode.py  (extended)

class TestSCLB1MissingSiteSubstitution:   # 5 new tests
    test_sclb1_skull_in_pending_heading
    test_sclb1_known_shortcode_in_cite_dim
    test_sclb1_unknown_shortcode_unchanged_heading
    test_sclb1_no_double_substitute_inline_emoji_path
    test_sclb1_null_registry_uses_unicode_table

# tests/tui/test_invariants.py  (extended)

class TestILEMO1NoSurvivingShortcodeLiterals:    # 3 new tests
    test_ilemo1_passes_on_clean_session
    test_ilemo1_fails_on_skull_leak
    test_ilemo1_allowlist_honors_known_unresolved
```
