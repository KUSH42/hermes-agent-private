# Transcript and message-history audit

The transcript has bounded display storage, but archive queries still scale
with total history. Search has two confirmed navigation defects. Existing
painted-frame evidence also records failed visual acceptance.

This audit covers the current working tree on 2026-10-18. Existing changes
remain untouched. Production code, tests, dependencies, and concepts are not
changed. Current terminal frame timing, whole-process memory, and large-session
resume latency remain unverified.

The base revision is `e6fd36ba4d7adcae330d87819df75eeb2514648b`.
The environment uses Python 3.11.13 and Textual 8.2.8.

## Findings

Findings use HIGH for major responsiveness or visibility failures and MEDIUM
for narrower behavior or resource gaps. Proposed fixes require separate
implementation work.

### HIGH: bounded pages still rebuild complete archive order

`hermes_state.py:767-816` builds `chosen` over archive entries and revisions,
then assigns `ROW_NUMBER()` before applying page boundaries. A lookup at
`hermes_state.py:822` uses the same view before filtering one entry.
`transcript_view_extent`, at line 833, also sums historical segment rows.

`hermes_cli/tui/transcript/window.py:971-995` resolves each descriptor's mount
order sequentially, then reads the extent on every reconciliation. Mount
boundaries with an anchor call the full-view lookup through
`transcript/store.py:61-75`. Tool-heavy pages therefore multiply archive-wide
work. Moving reads to threads preserves event-loop access but does not bound
navigation latency or database lock occupancy.

A synthetic, single-session probe measures five warm reads per operation.
Each entry contains one revision and one short segment. Values are medians
in milliseconds. The probe does not isolate machine load:

| Entries | Page of 32 | One lookup | Extent |
| ---: | ---: | ---: | ---: |
| 100 | 1.45 | 0.38 | 0.51 |
| 1,000 | 4.65 | 3.06 | 4.87 |
| 5,000 | 19.06 | 14.98 | 25.90 |
| 10,000 | 37.53 | 30.71 | 54.24 |

`EXPLAIN QUERY PLAN` reports entry scans, `SCAN chosen`, and
`USE TEMP B-TREE FOR ORDER BY`. These measurements establish scaling;
they are not isolated navigation percentiles.

Recommend an indexed path for sessions without compression ancestry and a
versioned ordering index for inherited history. Batch boundary resolution and
invalidate cached extent data on relevant commits. Verify actual mounted
navigation at increasing archive sizes, including tool anchors and ancestors.

### HIGH: existing visual acceptance remains failed

The current [viewport spec](../../specs/2026-10-18-transcript-visibility-viewport-spec.md)
records blank code frames in both 80×24 delayed cases. Both isolated traces
end pinned 61 rows below the live edge. Stored source bytes remain present.
This is a display and navigation failure, rather than established source loss.

This audit does not reproduce those terminal cases. Treat the existing
failure as open until painted-frame checks pass. Fix visibility and reader
position before reducing overscan or increasing eviction frequency.
`docs/concept.md`, UX guarantees 4 and 8, owns placement stability;
`docs/streaming-concept.md`, I-1 archive path and stream preview, owns archive
and preview responsibilities.

### MEDIUM: session resume eagerly restores model message history

`hermes_state.py:2784-2859` fetches and decodes every message in the selected
session, including reasoning fields and provider replay items. The CLI calls
this before completing resume at `cli.py:8796-8816` and retains the result in
`conversation_history`. Transcript eviction does not release that model state.
The transcript's 16 MiB decoded-payload limit is not a whole-process limit.

This behavior preserves model context. Blindly discarding older messages
would change answers and can break tool-call pairs. Recommend separating
immediate archive browsing from model-context restoration, with restoration
completed before the next agent call. Measure restore allocations and latency
with large tool bodies and reasoning. Preserve compression and replay rules.
Whole-process memory and resume timing are unverified here.

### MEDIUM: automatic unloading changes which history search can find

`hermes_cli/tui/widgets/overlays.py:728-770` builds search exclusively from
`controller.views`. It includes user text and prose, excludes reasoning and
code, and searches only loaded segments. Scrolling and eviction therefore
change results for unchanged stored content. The label correctly says
"Search loaded output", but the feature does not provide complete conversation
history search.

Recommend bounded archive search that returns source locators and loads only
the selected result. Keep the scope visible. Verify that unloading a matching
entry does not remove its search result, and that searches remain cancellable.
This is a product gap against the requested history experience, not a violation
of the documented loaded-output search contract.

### MEDIUM: all-session search can remain in a false loading state

`overlays.py:827-833` sets `_cross_session_loading` and shows
"Searching all sessions…" before checking `_search_cross_session`.
The class has no such method; the repository search finds no implementation
or installation of that method. The query never starts and loading persists.

A direct callback probe confirms `search_method_exists=False` and
`loading=True`. Recommend hiding the unavailable mode or connecting a real,
cancellable search with explicit empty, error, and completion states.
Verify typing after Tab changes search mode, not only the initial toggle.

### MEDIUM: formatted search hits use incorrect source offsets

`overlays.py:1035-1041` adds the displayed match prefix length to a raw source
start. Markdown and ANSI formatting make those byte coordinates different.
The loaded index also retains only the first source range, losing the segment
mapping needed to recover the correct position.

For raw `Before **bold**. target`, the displayed match begins at byte 13;
the raw match begins at byte 17. A direct probe confirms that
`transcript/anchor.py:77::source_offset_at` returns 17. The search calculation
returns 13. Larger formatted prefixes can move the jump to a different row.

Recommend retaining bounded segment mapping in the frozen search snapshot and
using `source_offset_at`. Use an entry-level fallback when a source coordinate
cannot be mapped. Verify Markdown, ANSI, Unicode, and multiple source ranges.

## Resource behavior that already works

The resource policy defaults to 32 entries per page, two overscan viewports,
four unload viewports, 1,024 charged widgets, and 16 MiB of charged payload.
`ResidentLedger` reserves reads, metadata, and widgets. Canceled reads retain
their charges until their worker completes. Cached views retain their charges.

`window.py:1555::prune_offscreen` releases nested archive views before removing
acknowledged live shells. `services/transcript.py:1540::detach_view` clears
style caches, stops widget work, removes the shell, and clears references.
Focus, selection, active tools, and modal targets pin controls. These pins
protect interaction but can limit reclamation. Current-turn shells also remain
until a later turn; archive segment bodies can unload during the active turn.

Keep these distinctions visible in performance measurements: stored archive,
charged display state, model context, and whole-process memory are separate.
Do not shrink all limits together without painted-frame and interaction checks.

## Verification and recommended order

The scoped command completes with **76 passed, 16 deselected**, no failures,
and no skipped selected tests:

```sh
scripts/run_tests.sh tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_resources.py tests/tui/test_transcript_sessions.py \
  tests/tui/test_transcript_navigation.py -k 'not history_workloads' \
  -n 0 --tb=short -q
```

The 16 deselected cases are opt-in performance benchmarks. Existing published
benchmark values do not verify this dirty tree. The full suite does not run:
this read-only audit changes no runtime code, and project rules require
targeted TUI checks. No test changes require an individual regression run.

Prioritize visual continuity and reader position, then archive-query scaling.
Restore complete history search and correct source jumps next. Measure model
history restoration separately before designing further memory reductions.

Skill hygiene records the reusable query-scaling and source-mapping findings.
Project, feedback, user, and reference memory updates are skipped: the findings
derive from code and existing evidence, with no new external constraint or
user correction. No concept amendment is made.
