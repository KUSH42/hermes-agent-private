# Transcript geometry — persisted entry hints

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** `docs/output-history-b.md`, Owners and behavior;
`docs/output-history-c.md`, Contract owners.
**Addresses:** TG-1 geometry hint storage.
**Test file:** proposed `tests/tui/test_transcript_geometry.py`, class
`TestGeometryHints`.
**Estimated tests:** 22 functional cases.

## Summary

Measure entry view heights and store them as disposable hints, so a resumed
window can estimate unloaded output without reading its body. This child
owns the profile, the hint table, hint reads, measurement, and the write
queue.

## Scope and owners

The [geometry index](2026-10-20-transcript-geometry-spec.md) owns the shared
decisions, stopping points, evidence environment, and review record. The
[range child](2026-10-20-transcript-geometry-range-spec.md) reads hints and
owns the slot table. Spacers keep their current estimate until that child
lands.

| Owner | Responsibility |
| --- | --- |
| `agent/transcript_index.py`, through `SessionDB` | New hint table, its caps, and bounded hint reads and writes |
| `transcript/store.py` | Typed, bounded hint reads and writes; no separate SQL owner |
| New `transcript/geometry.py` | New `GeometryProfile` and `GEOMETRY_FORMAT_VERSION` |
| `transcript/policy.py` | Two new budget fields and their validation |
| `transcript/window.py::TranscriptWindowController` | Measurement, known-value map, and write queue |

## TG-1 — Persist entry geometry hints

### Problem

`agent/transcript_index.py:48–53` stores `ui_revision_geometry` with logical
row and segment counts. Those counts omit current-width wrapping and
presentation rows. `window.py:1499–1503` estimates heights from characters
per width. `window.py:1523–1531` writes those estimates into `height_pages`,
keyed partly by theme name. No code reads `height_pages`. Reopening the
application loses every measured height.

### Fix

Keep source, projections, revisions, receipts, and copy endpoints unchanged.
Hints describe geometry only; never persist Textual objects, Rich
renderables, terminal frames, message text, credentials, or absolute screen
coordinates.

#### Profile

`GeometryProfile` serializes through `policy.canonical_json`. Its SHA-256
digest is the profile key. It contains only view-wide inputs:

| Input | Owner |
| --- | --- |
| Content width in cells, after border and padding | `panel.content_size.width`; `scrollbar-gutter: stable` in `hermes.tcss` keeps the scrollbar allocation fixed |
| `GEOMETRY_FORMAT_VERSION` | `transcript/geometry.py` |
| Accessibility mode | `hermes_cli/tui/constants.py::accessibility_mode` |
| Active skin name | `hermes_cli/skin_engine.py::get_active_skin_name` |

A skin can change header text and glyphs, and so cell widths. The Textual
color theme is not an input: no skin variable in `hermes.tcss` sets a size
property, so a theme change reuses hints. Bump `GEOMETRY_FORMAT_VERSION`
when wrapping, structural TCSS, control layout, spacing, or cell-width
behavior changes. The window computes the profile at the start of each
reconcile pass.

Density is not an input. An unmounted entry has no resolved density
(`replay.py:507–526` resolves it on a mounted view). A hint keeps the height
measured at the density shown; a later measurement replaces it.

#### Hint table

Add one table in `agent/transcript_index.py`. The version suffix is the
schema version; a layout change adds a new table, and older code ignores it.

| Column | Type and constraint | Meaning |
| --- | --- | --- |
| `session_id`, `entry_id` | `TEXT NOT NULL` | Source entry |
| `revision` | `INTEGER NOT NULL CHECK(revision >= 1)` | Selected revision; with the entry, a foreign key to `ui_revisions` with `ON DELETE CASCADE` |
| `profile_key` | `TEXT NOT NULL CHECK(length(profile_key) = 64)` | Lowercase hex `GeometryProfile` digest |
| `collapsed` | `INTEGER NOT NULL CHECK(collapsed IN (0, 1))` | Collapse value at measurement |
| `rows` | `INTEGER NOT NULL CHECK(rows >= 0)` | Entry view height |
| `logical_rows` | `INTEGER NOT NULL CHECK(logical_rows >= 0)` | Logical rows of the segments the view held |
| `written` | `INTEGER NOT NULL` | Write order for eviction |

Name the table `ui_geometry_hints_v1`. Its primary key is source entry,
revision, profile key, and collapsed; this tuple is the hint key. Index the
table on `written`. Each write transaction reads `MAX(written)` once and
gives each changed row the next integer in batch order, so concurrent
processes cannot reuse a value.

Session and revision deletion remove hints through the cascade. A lookup
matches the revision exactly; distinct sources stay distinct when entry IDs
match. A new ancestor revision after an inheritance cutoff does not change
the hint for the inheriting session's selected revision. Hint writes change
cache rows only. They never change archive order, source revisions, capture
ownership, or stored user overrides. A corrupt row is a row that fails a
constraint above when read, for example after
`PRAGMA ignore_check_constraints`.

Opening a database without the table creates it with one additive
`CREATE TABLE IF NOT EXISTS` statement and its index. Launch runs no source
migration and no `VACUUM`.

#### Measurement

Measure after `restore_anchor` returns at the end of THQ-D14's pass-end
block. First recompute the profile; measure only when the pass's `valid()`
holds and the profile equals the pass profile. Read each attached view's
height from the last layout; do not start another layout.

Admission already applies SEA-1's `presentation.eligible` rule
([stream effects archive spec](2026-10-16-stream-effects-archive-spec.md#sea-1--animate-archive-presentation-without-pacing-capture));
measurement does not check it again. Measure a view only when its displayed
revision equals the selected revision in its page descriptor. SEA-1 can keep
an older eligible revision on screen; that view is not measured. Skip a view
whose selected revision is 0; it has no `ui_revisions` row. Skip a reasoning
child that a collapsed region hides.

The view height includes its own header and body rows. Region titles, cold
turn headers, page controls, gaps outside entry views, and `LiveTail` are not
entry views and have no hints. An active revision records only its committed
segments.

#### Hint reads

This child owns the hint query and its result handling; the range child's
preparation worker is its only window caller. The new `TranscriptStore`
hint query takes a list of hint keys and a byte limit. It returns the hints
that fit the limit and the keys of corrupt rows; rows past the limit are
misses. `TranscriptWindowController` passes each result to one recording
step. That step sets known values and queues a delete for each corrupt key.
The window checks the caller's table identity, close, and `evict_caches`
before it passes the result to the recording step. A read that fails that
check is not recorded, so it sets no known value and queues no delete. The
step itself takes only the store result. A hint read that raises
`sqlite3.DatabaseError` follows the range child's preparation outcome table.
TG-AC1 drives the store query and the recording step directly, because no
window caller exists at SPR-T3.

#### Known values and the write queue

The window keeps one known-value map from hint key to `(rows,
logical_rows)`. Only recorded hint reads and completed writes set it. It
holds at most `metadata_cache_entries` keys and evicts the least recently
used key. A write that returns after close or `evict_caches` does not
update the map; Hint reads owns the rule for reads.

A measurement is not queued when its pair equals the known pair or the pair
already queued for its key; an unknown key counts as different. The write
upserts the row and leaves `written` unchanged when both values already
match.

The write queue holds hint writes and corrupt-key deletes, at most
`metadata_cache_entries` entries in total and at most one entry per hint
key. A new entry for a queued key takes a new queue serial and reserves its
charge. On success it replaces the old entry, whose charge is released, and
moves to the newest position; the later entry wins, whether it is a write or
a delete. On refusal the old entry stays. At the limit, the oldest
entry is dropped.

One write worker per window takes at most `page_entries` entries per
transaction through `SessionDB._execute_write`, never the capture writer,
and repeats until the queue is empty. Add no per-row commit, startup scan,
frame timer, or full-history pre-layout.

| Charge | Key in `height_reservations` | Released |
| --- | --- | --- |
| Known value | `("known", hint key)` | Eviction, close, or `evict_caches` |
| Queued entry | `("hint", queue serial)` | Moves to the write worker when dequeued, or drops with its entry |

Each charge reserves its encoded payload bytes with `metadata=0`, so
geometry never uses the ledger's metadata budget. A refused charge drops its
entry or known value. The write worker holds dequeued charges outside
`height_reservations` and releases them when its transaction returns, even
after close or `evict_caches`. This follows the pending-worker clause of
output history B, Owners and behavior. Close and `evict_caches` discard the
queued entries and the known-value map and release their charges.

#### Budgets and failure

Define these defaults only in `TranscriptPolicy`:

| Field | Default | Meaning |
| --- | --- | --- |
| `geometry_hint_records` | 8192 | Hint rows per database |
| `geometry_hint_profiles_per_entry` | 4 | Hint rows per source entry and revision |

Policy validation rejects a nonpositive value for either field. Each write
batch deletes the oldest-written rows over either cap in the same
transaction, so both caps hold after every batch. These limits count rows,
not SQLite file bytes.

Write errors after the retries in `SessionDB._execute_write` follow this
table, checked in order. It is the only rule that stops hint writes.

| Error | Result |
| --- | --- |
| `sqlite3.IntegrityError` or `sqlite3.OperationalError`, such as a source deleted by another process or an exhausted busy retry | Drop the batch; log a warning with the traceback; writes continue |
| Any other `sqlite3.DatabaseError` | Log the traceback once; the `SessionDB` instance refuses hint writes, including deletes, for its lifetime |
| Any other exception | `_log.exception`; drop the batch; writes continue |

Browsing continues with existing estimates in every case. Never report
source loss or pause producer admission because a hint is absent or cannot
be saved.

### Acceptance criteria

**TG-AC1:** Through the store and a mounted window, change the revision,
width, collapse value, accessibility mode, skin, and format version
separately. Each change misses; a theme change reuses valid hints. A new
ancestor revision leaves the inheriting session's hint unchanged. Corrupt
rows, session deletion, every error row, and eviction keep archive bytes;
both caps hold after each batch, and policy validation rejects nonpositive
caps. Opening an older database adds the table without a source change or
`VACUUM`. Measurement skips an invalid pass, older displayed revisions,
revision 0, hidden children, and a profile that changed during the pass.
The hint query returns rows past its byte limit as misses and returns corrupt
keys; the recording step sets known values and queues those deletes. The
queue keeps one entry per key; a replacement takes the newest position, the
later entry wins, and a refused replacement keeps the old entry. The queue
drops its oldest entry at the limit, drops refused charges, and deletes at
most `page_entries` corrupt keys per batch. The known-value map stays
within its bound by least-recently-used eviction. Close and `evict_caches`
release queued entries and known values; dequeued charges release when
their transaction returns. An equal value
keeps `written`. A stale reuse, source change, cap breach, leaked charge, or
failed browsing fails. Verify with storage and mounted tests in the index's
evidence location.

### Tests (22 cases)

- `test_geometry_profile_rejects_stale_inputs` (TG-AC1) — six cases:
  revision, width, collapse value, accessibility mode, skin, and format
  version.
- `test_theme_change_reuses_geometry` (TG-AC1) — one case; a color theme
  change keeps every hint valid.
- `test_inherited_geometry_uses_selected_revision` (TG-AC1) — one case; a
  new ancestor revision leaves the inheriting session's hint unchanged.
- `test_disposable_geometry_never_mutates_source` (TG-AC1) — three cases:
  corrupt row, session deletion, and opening an older database; source,
  receipts, and copy hold, and no `VACUUM` runs.
- `test_geometry_caps_hold_after_each_batch` (TG-AC1) — three cases:
  database cap with evict and reopen through the service, per-entry cap,
  and nonpositive policy values.
- `test_geometry_write_errors_follow_error_table` (TG-AC1) — three cases:
  `sqlite3.OperationalError` and a non-SQLite exception keep writes; a
  malformed-database `sqlite3.DatabaseError` stops them; admission never
  blocks.
- `test_measurement_queues_only_changed_hints` (TG-AC1) — four cases:
  skips, including an invalid pass and a changed profile; one entry per key,
  queue limit, refused charge, corrupt-key bound, and the known-value bound;
  release at close and `evict_caches`, a held in-flight write, and an equal
  value keeping `written`; a replacement taking the newest position, the
  later entry winning, and a refused replacement keeping the old entry.
- `test_hint_query_and_recording_step` (TG-AC1) — one case: rows past the
  byte limit miss, and corrupt keys are recorded as deletes with known
  values set.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TG-AC1 | passed | Start tree `7f5064a7277` plus SPR-T3 changes; matching final runtime and test hashes in the evidence | Linux; Python 3.11.13, Textual 8.2.8, SQLite 3.49.1; verified 1 CPU, 2 GiB RAM, zero swap, Nice=15, idle I/O | All 22 named cases; six baseline owner files; fresh configuration import; real mounted profile probe | 22 geometry cases pass. Owner selection: 288 passed, two unchanged baseline failures, zero errors or skips; zero memory events. See [report](session-presentation-verification/geometry/SUMMARY.md). | Spacer-state, recovery, PTY, SPR-T4, and earlier paint gates remain unverified. The two pre-existing frame-continuity failures remain outside this repair. |

## Test file layout

```python
# tests/tui/test_transcript_geometry.py

class TestGeometryHints: ...   # TG-1, 8 tests, 22 cases
```
