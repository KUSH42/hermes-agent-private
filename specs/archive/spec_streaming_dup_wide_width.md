# Streaming — Wide-Width Duplication (FM-7) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Streaming-duplication regression visible at 192-col terminal in
`deepseek-v4-pro` responses (paragraphs reappearing as partial duplicates that
start mid-sentence). Proposes failure-mode catalogue addition **FM-7 — SCP-2
tail-commit bypasses EOPD-3 ratchet** under `docs/streaming-concept.md`.
**Test file:** `tests/tui/test_streaming_dup_wide_width_repro.py`
**Estimated tests:** 13

---

## Summary

`_write_prose` (`hermes_cli/tui/response_flow.py:1452`) calls
`_guard_cumulative_prefix` **before** the I-1 chokepoint
`commit_paragraph`. SCP-2 shrinks `plain` to the tail delta
(`tail = plain[len(last):]`, line 1398) when it detects a cumulative-prefix
extension. `commit_paragraph` then receives the tail; the EOPD-3 ratchet
(lines 1068–1088) cannot fire because the tail does not `startswith`
`prev_plain`. Result: the tail commits as its own log entry — visually
identical to a duplicate paragraph that begins mid-sentence.

This is the **producer-cumulative-snapshots** dup class. It maps cleanly
onto streaming-concept invariant I-2 (exactly-once paragraph delivery) and
adjoins FM-4 (prefix-extension leak); the two are *sibling* mechanisms
(producer-sends-tail-only-on-its-side vs. producer-sends-full-cumulative)
and must share a single fix surface in `commit_paragraph`.

Width-conditional visibility: at narrow widths, list wrap merges the prior
short paragraph onto two visual lines and the tail looks like a third
continuation line. At ≥ ~120-col widths the prior paragraph fits on one
line and the tail appears as a separate, indented continuation paragraph —
making the regression visible.

**Concept-doc impact:** adds new failure-mode entry FM-7 to
`docs/streaming-concept.md`. Per `.claude/CLAUDE.md` the streaming concept
is APPROVED v0.1; the doc allows append-only `FM-N` catalogue additions
without a version bump. Per user-level CLAUDE.md, the concept-doc freeze
referenced for `docs/concept.md` lifted 2026-05-11; today is 2026-05-19,
so additions are permitted but require user approval before merge.

---

## H-SD-1 — `_write_prose` bypasses EOPD-3 by shrinking `plain` before commit

### Problem

`hermes_cli/tui/response_flow.py:1452-1482`:

```python
def _write_prose(self, rich_text: "Text", plain: str) -> None:
    plain, rich_text = _strip_stray_role_glyph_prefix(plain, rich_text)
    guarded = self._guard_cumulative_prefix(plain)  # <-- may shrink plain to tail
    if guarded is None:
        return
    if guarded is not plain:
        offset = len(plain) - len(guarded)
        rich_text = rich_text[offset:]
        plain = guarded
    ...
    self._commit_to_log(rich_text, plain)  # commit_paragraph sees the tail only
```

`_guard_cumulative_prefix` (lines 1396–1405) returns the tail delta on a
forward cumulative extension:

```python
if plain.startswith(last) and len(plain) > len(last):
    ...
    self._guard_tracking = True
    self._guard_last_plain = plain
    return tail  # <-- delta, not full plain
```

`commit_paragraph`'s EOPD-3 ratchet (lines 1068–1088) requires
`plain.startswith(prev_plain)`. With `plain` set to the tail, that check
fails; the tail commits as a new log row at index `_logical_index`.

On the fixed path the ratchet at line 1086 calls `_apply_write_to_log`,
which at line 1304 invokes `_ring_rewrite(old_norm, new_norm)`. So the
ring entry for the prior plain is rotated to the extended plain's norm
without an explicit ring-prime on the forward-extension branch.

Repro (test `test_cumulative_prefix_tail_does_not_commit_as_orphan`):

```
process_line(":dollar: Trump DOJ ... \"politically targeted.\"")
process_line(":dollar: Trump DOJ ... \"politically targeted.\" It's part of a deal...")
# Result on HEAD 712632ad3:
#   _log_plains[0] = ':dollar: Trump DOJ ... "politically targeted."'
#   _log_plains[1] = ' It\'s part of a deal to drop an IRS lawsuit.'   <-- ORPHAN TAIL
```

### Fix

Move the SCP-2 cumulative-prefix logic out of the producer-shrink role and
into a `commit_paragraph` participant role. The chokepoint already has the
ratchet; SCP-2 must surface the *full extended* string and rely on the
ratchet to do the in-place rewrite.

Concretely:

1. In `_write_prose`, do **not** shrink `plain` to the tail. Drop the
   `if guarded is not plain` branch (lines 1458–1466) and the local
   `guarded` binding entirely; replace with a single
   `if self._guard_cumulative_prefix(plain) is None: return` early-out.
   Remove the stale identity comment at 1461–1463 — it asserts the
   guard returns the same object on pass-through and a different object
   on stripping; under the fix the guard always returns `plain` (or
   `None`), so there is no identity contract left to document.

2. Adjust `_guard_cumulative_prefix` to return one of three sentinels:
   - `plain` (pass-through; arm baseline or independent line)
   - `None` (drop; exact-equal idempotent re-emit)
   - `plain` again on the forward-extension branch (lines 1396–1405), so
     the chokepoint sees the full string and the ratchet fires.

3. Leave the SCP-2 ring-prime side-effects (`_ring_add(_scp2_norm)`,
   `_scp2_passthrough_norm = _scp2_norm`) intact for non-extension
   branches. Do not add a ring-prime on the forward-extension branch:
   the EOPD-3 ratchet path (`commit_paragraph` line 1086 →
   `_apply_write_to_log` line 1304) calls `_ring_rewrite(old_norm,
   new_norm)`, which both removes the prior plain's norm and inserts
   the extended plain's norm while preserving FIFO position. A
   duplicate `_ring_add` here would race the rewrite. `_scp2_passthrough_norm`
   does NOT need seeding on this branch either: on the second emit the
   ring contains only the prior plain's norm (different from the
   extended plain's norm), so the ring check at `commit_paragraph:1056-1061`
   passes naturally without a bypass. The ordering matters: the ring
   check runs BEFORE the EOPD-3 ratchet (1068-1088), so a non-matching
   `_norm` here means we fall straight into the ratchet — which then
   invokes `_apply_write_to_log:1304` → `_ring_rewrite(old, new)` to
   rotate the ring entry atomically with the in-place log rewrite.

```python
# response_flow.py: replace forward-extension branch (lines 1396–1405)
if plain.startswith(last) and len(plain) > len(last):
    _log.debug(
        "SCP-2: cumulative extension; prior_len=%d full_len=%d",
        len(last), len(plain),
    )
    self._guard_tracking = True
    self._guard_last_plain = plain
    # FM-7 fix: return full plain so EOPD-3 ratchet in commit_paragraph fires.
    # The ratchet's _apply_write_to_log path handles ring rotation via
    # _ring_rewrite — no SCP-2 ring prime needed here.
    return plain
```

```python
# response_flow.py: simplify _write_prose body (lines 1452–1482)
def _write_prose(self, rich_text: "Text", plain: str) -> None:
    plain, rich_text = _strip_stray_role_glyph_prefix(plain, rich_text)
    if self._guard_cumulative_prefix(plain) is None:
        return
    # FM-7: SCP-2 no longer shrinks `plain` to a tail. The full extended
    # string flows into commit_paragraph; the EOPD-3 ratchet collapses it
    # against the prior committed entry in place.
    if plain.strip():
        prev = getattr(self, "_last_prose_plain", None)
        if prev == plain.strip():
            _log.debug("_write_prose: DOUBLE-EMIT detected plain=%r", plain)
        self._last_prose_plain = plain.strip()
    self._dup_trace("prose_main", plain)
    self._commit_to_log(rich_text, plain)
    if self._prose_callback is not None and plain.strip():
        try:
            self._prose_callback(plain)
        except Exception:
            _log.exception("prose callback failed in _write_prose")
```

### Behavior table

| Sequence (per turn) | SCP-2 branch | Pre-fix log | Post-fix log |
|---|---|---|---|
| `"foo"` then `"foo bar baz"` | forward-extension | `["foo", " bar baz"]` | `["foo bar baz"]` (ratchet) |
| `"foo"` then `"foo"` (idempotent) | tracking-mode re-emit | `["foo"]` (dropped by SCP-2) | `["foo"]` (unchanged) |
| `"foo"` then `"bar"` (independent) | non-prefix | `["foo", "bar"]` | `["foo", "bar"]` (unchanged) |
| `"---"` then `"---"` (separator) | exact-equal non-tracking | `["---", "---"]` | `["---", "---"]` (unchanged) |
| `"foo"` then `"foo 🐸"` (short emoji) | forward-extension | `["foo 🐸"]` via ISPD-1/ratchet today | `["foo 🐸"]` (ratchet only) |

### Tests (8)

- `test_cumulative_prefix_collapses_via_ratchet` — short → extended cumulative
  pair produces exactly one log entry containing the extended text.
- `test_cumulative_prefix_preserves_independent_lines` — non-prefix second
  line yields two distinct entries (no false collapse).
- `test_cumulative_prefix_idempotent_re_emit_dropped` — second emit equal to
  first is dropped (one entry).
- `test_cumulative_prefix_tail_delta_never_orphans` — `_log_plains` never
  contains an entry whose `plain` starts mid-word (`re.match(r"^\s", plain)`
  is None for non-blank entries) when only cumulative-prefix sequences
  have been emitted.
- `test_cumulative_prefix_ring_state_after_ratchet` — after ratchet fires
  on a cumulative extension, `_dup_body_ring` contains the new normalised
  key and not the old one. Mechanism: `commit_paragraph:1086` →
  `_apply_write_to_log:1304` → `_ring_rewrite(old_norm, new_norm)`.
- `test_three_step_cumulative_collapses_to_one_entry` — emit
  `"A"` → `"A B"` → `"A B C"`. `_log_plains` must contain exactly one
  entry `"A B C"`. Pins the rewrite-then-rewrite path where the second
  ratchet operates on a row that was itself produced by a prior ratchet.
- `test_prose_callback_receives_full_plain_not_tail` — pin the
  semantic shift: post-fix `_prose_callback` is invoked with the full
  extended plain, not the tail. Asserts callback payloads equal the
  arguments passed to `_write_prose` directly (no producer-shrink).
- `test_extension_with_image_tail_falls_through_to_append` — set
  `_log_texts[-1]` to a Text containing an `ImageSpan` so EOPD-3 skips
  the ratchet. Drive a forward-extension and assert that the full
  extended plain is committed as a NEW row (post-fix behaviour),
  documenting the §Out-of-scope edge case. Test fails-loud if a future
  fix changes the gate.

---

## H-SD-2 — Add invariant test pinning EOPD-3 ratchet against cumulative-snapshot input

### Problem

`tests/tui/test_exactly_once_paragraph_delivery.py::TestEOPD3Ratchet` covers
the case where the same paragraph is emitted twice through
`commit_paragraph` directly. It does **not** cover the path that flows
through `_write_prose` → `_guard_cumulative_prefix` → `commit_paragraph`.
H-SR-1 fixed FM-4 at the chokepoint but did not pin the upstream path; the
regression slipped in because no test forced a producer-cumulative-snapshot
sequence through `_write_prose`.

### Fix

Add a parametrised regression test that drives `engine.process_line` with
each of the five sequences in the H-SD-1 behavior table and asserts on the
final `_log_plains` content. Name them with the FM-7 issue ID so they stay
grep-able per `.claude/CLAUDE.md` static-analysis discipline rule 4.

### Tests (3)

- `test_regression_h_sd_1_cumulative_through_write_prose` — drives
  `_write_prose` directly (not the full `process_line` parser, which
  branches into `_write_prose_inline_emojis` and other arms — those
  remain out of scope per §Out-of-scope). Verifies the exact-once
  outcome.
- `test_regression_h_sd_1_tail_no_orphan_under_renderer_width_186` —
  same content at the wide width that exposed the regression in the wild;
  ensures the wrap path does not re-enable the bug via a separate code
  branch.
- `test_regression_h_sd_1_scp2_baseline_unchanged_when_no_extension` —
  drives independent paragraphs and asserts SCP-2's non-extension
  branches still pass-through unchanged.

---

## Out of scope

- **`_dispatch_prose` direct-commit path.** `_dispatch_prose` already routes
  the full `plain` through `_stash_or_commit_prose` → `_commit_prose_line` →
  `commit_paragraph(kind="prose")`. This spec touches only `_write_prose`
  and `_guard_cumulative_prefix`. If a regression surfaces on the
  `_dispatch_prose` path it is a separate FM and a separate spec.
- **`_write_prose_inline_emojis` path.** `_write_prose_inline_emojis`
  at `response_flow.py:2090` does NOT call `_guard_cumulative_prefix`
  and does not exhibit the FM-7 mechanism (no producer-shrink). If
  cumulative-snapshot input arrives via the inline-emoji arm it is a
  separate FM and a separate spec.
- **EOPD-3 ratchet-skip edge cases.** EOPD-3 (lines 1077–1085) gates on
  `prev_has_image == False` (STR2-2 forbids rewriting `ImageSpan`
  rows) and `_last_prose_idx == len(_log_plains) - 1` (tail must be
  the prose row, not something else). When either gate is false, the
  full extended `plain` falls through to the append arm at lines
  1095–1106 — committing a full duplicate paragraph rather than the
  pre-fix orphan tail. This is rare in practice (requires
  cumulative-snapshot streaming AND an inline-image-bearing tail row,
  OR an interleaving non-prose commit between snapshots). Pinning the
  current post-fix behaviour is the test
  `test_extension_with_image_tail_falls_through_to_append` below; a
  defensive fix for this edge case belongs in a follow-up spec.
- **Reasoning flow.** `ReasoningFlowEngine` overrides `_sync_prose_log` but
  inherits `_write_prose` and `_guard_cumulative_prefix`. The fix flows
  through inheritance; no reasoning-flow-specific changes are needed.
- **Producer-side semantics.** Whether DeepSeek emits cumulative snapshots
  is a producer concern; this spec is the consumer chokepoint defence per
  `docs/streaming-concept.md` "Out of scope" §1.
- **Width-conditional rendering.** The width-conditional visibility is a
  *symptom*, not the cause. The fix is not width-dependent; the fix is at
  the chokepoint and removes the producer-shrink path entirely. No changes
  to `_apply_cont_indent_ansi` or `_get_prose_width`.
- **Concept-doc edit.** Adding the FM-7 entry to
  `docs/streaming-concept.md` requires user approval per project rule
  (concept docs require explicit approval for catalogue additions).
  Implementation lands first; the FM-7 doc edit is a follow-up PR with
  the user's go-ahead.

---

## Implementation order

1. **H-SD-1** first — fixes `_guard_cumulative_prefix` forward-extension
   branch and simplifies `_write_prose`. Dependency-free.
2. **H-SD-2** second — adds the regression invariant tests. Depends on
   H-SD-1 because the test names encode the H-SD-1 issue ID, and the
   tests assert the post-fix behaviour.

---

## Test file layout

```python
# tests/tui/test_streaming_dup_wide_width_repro.py

class TestWideWidthStreamingDup:
    def test_wide_width_no_duplicate_paragraphs(self): ...        # passes pre-fix
    def test_cumulative_prefix_tail_does_not_commit_as_orphan(self): ...  # FAILS pre-fix

class TestFM7CumulativePrefixViaWriteProse:        # H-SD-1 tests (5)
    def test_cumulative_prefix_collapses_via_ratchet(self): ...
    def test_cumulative_prefix_preserves_independent_lines(self): ...
    def test_cumulative_prefix_idempotent_re_emit_dropped(self): ...
    def test_cumulative_prefix_tail_delta_never_orphans(self): ...
    def test_cumulative_prefix_ring_state_after_ratchet(self): ...
    def test_three_step_cumulative_collapses_to_one_entry(self): ...
    def test_prose_callback_receives_full_plain_not_tail(self): ...
    def test_extension_with_image_tail_falls_through_to_append(self): ...

class TestFM7Regression:                            # H-SD-2 tests (3)
    def test_regression_h_sd_1_cumulative_through_write_prose(self): ...
    def test_regression_h_sd_1_tail_no_orphan_under_renderer_width_186(self): ...
    def test_regression_h_sd_1_scp2_baseline_unchanged_when_no_extension(self): ...

# Total: 13 tests (2 already in repro file + 8 H-SD-1 + 3 H-SD-2 new)
```

All tests use the `_make_engine_wide()` helper already in
`test_streaming_dup_wide_width_repro.py`: a `ResponseFlowEngine` built via
`__new__` + `_init_fields` with a `_WideProseLogStub` that advertises a
configurable width through `scrollable_content_region.width`. No full app
runs; no DOM mounts.
