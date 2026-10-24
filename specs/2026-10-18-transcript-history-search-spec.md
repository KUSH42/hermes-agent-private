# Transcript history — Archive search and correct jumps

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `850b2de741f61889aff3cc9de777c5c6d25e3704`
**Concept owners:** `docs/output-history-b.md`, Owners and behavior;
`docs/output-history-c.md`, Contract owners; `docs/streaming-concept.md`, I-1;
`docs/concept.md`, UX guarantees 4 and 8.
**Addresses:** MEDIUM unloading removes matches; false all-session loading;
formatted match jumps use incorrect source offsets.
**Test file:** proposed `tests/tui/test_transcript_archive_search.py`.
**Estimated tests:** 28 cases: THS-1 10, THS-2 4, THS-3 14.

## Summary

Search the complete stored conversation text independently of loaded widgets.
Keep unavailable modes out of the interface and reveal matches at their
recorded source position.

## Scope and owners

`SessionDB` owns bounded archive search reads and frozen cutoffs.
`TranscriptStore` exposes the typed pages. `HistorySearchOverlay` owns query
lifecycle, result widgets, and labels. `transcript/anchor.py::source_offset_at`
owns projection-to-source conversion. `TranscriptService.reveal` and
`ArchiveLocator` own cold navigation. The window owns viewport placement.

The [remediation index](2026-10-18-transcript-history-remediation-index.md)
owns cross-spec order. THS-1 needs THQ's ready indexed pages. THS-2 and THS-3
can receive independent review, but runtime rollout follows that order.
No search implementation changes model context, persisted source, live-tool
placement, or PHASE/KIND/DENSITY values.

This draft replaces only output history B's loaded-output search scope.
Recommend an approved amendment to that reference for complete conversation
text search and removal of the all-session placeholder. Existing source maps,
locators, reservations, and navigation generations remain their owners.
A separate shared concept is not required. The reference is unchanged here.

## THS-1 — Search the session archive with bounded pages

### Problem

`hermes_cli/tui/widgets/overlays.py:728-770` copies only `controller.views`
into `_TurnEntry` objects. Unloading a segment removes its matches even when
stored bytes do not change. This meets the old loaded-output label but does
not provide complete stored conversation search.

### Fix

Replace the mounted-view index on the archive path with a worker that pages
committed archive projections through `TranscriptStore`. Freeze viewing
session, session generation, local receipt cutoff, and inherited cutoffs when
a query starts. Include user text and assistant prose, including inherited
entries visible through those cutoffs. Preserve the old content categories:
exclude reasoning, code, tools, banners, and session chrome. Label the scope
**Conversation text · user and assistant prose**. State that results cover
committed text at search start; reopen or edit the query to include new output.
Do not describe this as search of every content category.

Match case-insensitive literal substrings within each projection segment.
Use Unicode `casefold()` and retain a map from folded positions to original
string character positions. Convert to UTF-8 bytes only after mapping back.
Do not rank all stored messages in memory. Order results newest entry first,
then ascending segment and match position within that entry. Emit one result
per matched segment, selecting its first match for reveal. A match crossing
a segment boundary is excluded; expose that scope in search help.

Reuse the overlay's existing `_max_results` as the only result-cap definition.
Retain a bounded page, match workspace, and capped result metadata/widgets.
Use existing `TranscriptPolicy` entry and read-byte limits for every archive
read. Reserve strings, fold expansion, source maps, snippets, results, and
widgets before allocation. Release page charges after scanning each page.
Keep result charges until widget removal finishes. Cancellation retains the
read reservation until its worker completes, as output history B requires.
Never retain references to unloaded view widgets in results.

If results reach the cap, stop scanning and label **Result limit reached**;
do not claim the whole archive was scanned. A completed scan labels its exact
result count. An empty query shows the scope/help without starting a scan.
A missing archive reports unavailable; no fallback silently searches only the
mounted subset. Full no-match scans can cost linear total archive bytes, but
each read, allocation, lock interval, and cancellation boundary stays bounded.
This search cost does not weaken THQ's bounded navigation requirement.

Increment a query generation on edit, close, or session change. Cancel the
previous worker, and recheck session/query generation before every publish
and selection commit. Publish incremental capped results with an explicit
searching state until completion or cap. On read failure, clear the searching
state, retain the transcript viewport, and show **Search failed · Retry**. Log the
traceback. Retry starts a new cutoff and query generation. A canceled or late
worker cannot clear, replace, or dismiss results from a newer query.

| Condition | Expected result |
| --- | --- |
| Same committed content, matching segment unloaded | Identical ordered results for the same frozen query |
| New output after query starts | Excluded until next query; cutoff scope stays visible |
| No match after full scan | Completed empty state, no loading flag |
| Result cap reached | Capped results and explicit incomplete-coverage label |
| Query replaced, overlay closed, or session switched | Uncommitted work cannot publish or jump; charges release after completion |
| Capacity refusal or archive read error | Explicit terminal failure state; current viewport preserved |

### Acceptance criteria

These tests use real temporary archive stores and mounted overlay entry
points. Retain evidence in `specs/transcript-search-verification/` during
implementation, with exact runtime and file identities.

- **THS-AC1:** Seed a match in an early segment and enough later output to
  unload it. Open search, enter the literal, and compare results before and
  after eviction for the same cutoff. Include an inherited matching entry
  and excluded code/reasoning/tool fixtures. Result identities and order must
  remain equal; the label must describe the included categories. Any loss
  caused by eviction or any excluded-category hit fails.
- **THS-AC2:** Search a no-match archive, a cap-exceeding archive, and a session
  receiving new output. Exercise typing, close/reopen, and session switch
  while a read is held by an event. Check empty, complete, capped, and error
  states; inject read failure and capacity refusal. Stale publications,
  persistent searching after completion/failure, and wrong-session reveals
  fail. Ledger charges must remain within policy and release after held work
  ends. Scan calls must respect byte and entry limits.

### Tests

Parameterize these tests for the ten THS-1 cases.

- `test_archive_search_keeps_evicted_and_inherited_conversation_matches` —
  search through the overlay and compare stable ordered locators.
- `test_archive_search_reports_exact_scope_and_committed_cutoff` — verify
  content categories, cutoff, literal semantics, and segment-boundary scope.
- `test_archive_search_caps_results_without_claiming_complete_coverage` —
  assert bounded workspaces and the incomplete-coverage label.
- `test_archive_search_cancellation_and_failures_preserve_the_reader` —
  inject delayed reads, errors, and capacity refusal; check ownership/release.

## THS-2 — Remove the unavailable all-session mode

### Problem

`overlays.py:827-833` sets `_cross_session_loading` before checking an absent
`_search_cross_session` method. `action_toggle_mode` at lines 962–980 also
advertises that unavailable mode. Typing after Tab can leave false loading.

### Fix

Remove the all-session choice, mode label, and toggle binding from this
archive-search overlay. Keep current-session search as its only mode. Remove
entry paths that set the cross-session loading flag here. A stale direct
`action_toggle_mode` invocation must leave current mode and current results
intact without starting a worker. Keep Tab available for ordinary focus
navigation. Do not implement a new whole-account search service in this fix.
A future all-session feature needs a separate bounded backend and spec.

| Input | Expected result |
| --- | --- |
| Open overlay | Current conversation scope; no all-session option |
| Tab, then type | Focus navigation and current search; no cross-session loading |
| Stale direct toggle action | Current mode/results retained; no worker starts |
| Current search completes, fails, or closes | Searching state terminates under THS-1 |

### Acceptance criteria

- **THS-AC3:** Open the mounted overlay, inspect labels/bindings, press Tab,
  focus the query, type, and invoke the stale toggle action. Only current
  conversation search can start. Assert no **Searching all sessions…** text,
  no cross-session loading state, and working current results. Any advertised
  unavailable mode or stuck indicator fails. Use four parameter cases.

### Tests

`test_unavailable_all_session_search_cannot_enter_false_loading` covers open,
Tab/type, stale action, and close/reopen. Its assertions protect truthful
search state, rather than checking method presence alone.

## THS-3 — Map match positions through the canonical source map

### Problem

`overlays.py:1035-1041` adds the visible match-prefix byte length to the first
raw source start. `_build_loaded_index` also discards all other ranges.
For `Before **bold**. target`, the formula yields 13 instead of raw byte 17.
Markdown, ANSI, and Unicode transforms can jump to a different row.

### Fix

Retain the matched segment's immutable text, continuation source map, source
ranges, segment identity, revision, and source session in the charged result
snapshot. Retain only capped results, never a whole-archive mapping copy.
Map the match's original-character prefix to UTF-8 projection bytes. Call
`source_offset_at(segment, projection_byte_offset)`; never add visible byte
lengths to a raw start. For multiple ranges of the same source, preserve all
runs and let that canonical function decide the coordinate. For multiple
source identities or missing/unequal legacy mappings, use entry-header
fallback instead of guessing a source identity or raw byte.

Construct an `ArchiveLocator` with source-session identity, entry, revision,
segment, and the mapped source coordinate where available. Reveal through
`TranscriptService.reveal`, preserving latest-request behavior and focus.
If later revisions cannot map that source coordinate, use the existing
same-entry fallback and show **Exact match position unavailable**. If the
entry/session is unavailable, preserve the current viewport and report the
failure. A revision change must not select another session's same entry ID.
Keyboard and pointer selection use the same locator builder and selection
commit. Before commit, validate the result's query and session generations.
Transfer the immutable locator to `TranscriptService.reveal` as a new
service-owned navigation request before closing the overlay. Closing releases
search state and cancels scanning; it does not cancel that committed request.
Later query edits or overlay closure do not revoke committed navigation.
The navigation owner retains latest-request and session-generation guards:
a newer reveal or session transition prevents the older request from moving
the viewport. Ordinary close before selection commit cancels search work and
starts no reveal. Navigation retains any locator resource charge until its
request completes or cancels; overlay teardown must not release that charge
early.

| Mapping condition | Reveal target |
| --- | --- |
| Markdown/ANSI removal or multibyte prefix with valid map | Recorded raw source coordinate |
| Several runs for one source | Coordinate chosen by `source_offset_at` |
| Several source identities or no valid mapping | Same entry header and explicit position-unavailable hint |
| Entry unavailable or stale session/query | Current viewport retained; no guessed target |

### Acceptance criteria

- **THS-AC4:** Search and select through both Enter and pointer entry points.
  Use Markdown, ANSI, multibyte Unicode, casefold expansion, multiple runs,
  multiple identities, missing mapping, and cold inherited content. Assert
  raw byte 17 for the audit example and exact source-row reveal for mapped
  fixtures. Assert header fallback/hint for unmappable content. A wrong row,
  guessed byte, lost range, or wrong-session reveal fails. Hold reveal with an
  event after Enter or pointer selection commits. Close or edit search state,
  then release the event: the committed request must finish unless a newer
  reveal or session transition supersedes it. Close before selection commit
  must start no reveal. Run the existing anchor and copy tests to detect
  changes to the shared mapping owner.

### Tests

`test_formatted_archive_match_reveals_recorded_source_position` uses eight
mapping parameter cases for THS-AC4.
`test_committed_search_selection_survives_overlay_close_until_superseded`
adds Enter/pointer cases with held reveal, query edits, ordinary close,
newer navigation, and session transition. Test names or docstrings state why
transformed text must preserve the reader's target. Parent TVV owns
real-terminal placement acceptance; headless source-row assertions do not
replace it.

## Implementation order

This table owns search execution. No runtime task starts during drafting.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| THS-T1 | THS-AC1, THS-AC2 | THQ acceptance | Add bounded frozen archive search and query lifecycle | pending | Overlay cases find evicted content and release charges | Review and authorize implementation |
| THS-T2 | THS-AC3 | THS-T1 | Remove unavailable mode and false loading paths | pending | Four interaction cases preserve current search | Record exact node IDs |
| THS-T3 | THS-AC4 | THS-T1 | Preserve maps and use the shared reveal path | pending | Mapping/selection cases and anchor/copy regressions pass | Record locator and row assertions |
| THS-T4 | THS-AC1–AC4 | THS-T2, THS-T3 | Verify combined search/navigation behavior | pending | Scoped final selection and parent TVV checks pass | Record skips and terminal manifest |

## Verification evidence

The audit provides defect evidence, not acceptance of this draft.

| Criterion | Result | Evidence and renewal |
| --- | --- | --- |
| THS-AC1 | unverified | Run eviction and lineage overlay cases |
| THS-AC2 | unverified | Run lifecycle, failure, cap, and capacity cases |
| THS-AC3 | unverified | Audit confirms false loading; verify all entry paths after change |
| THS-AC4 | unverified | Audit confirms 13/17 mismatch; verify mapped jumps and fallbacks |

Use `scripts/run_tests.sh` for baseline selections of existing owner files;
add the new search file to the final selection. Existing targets are `tests/tui/test_transcript_navigation.py`,
`test_transcript_anchor.py`, and `test_transcript_copy.py`.
Run changed cases alone between those selections. Record any missing target
before execution and select its actual owner file; never silently skip it.
Record exact Python/Textual versions, OS, commit and dirty hashes, skips, and
exclusions. Use the parent TVV terminal procedure for frame/focus acceptance.

## Rollout and recovery

This change stores no new durable user data. Roll out after THQ and visual
acceptance pass. On failed search/cancellation or navigation checks, keep the
prior version and its truthful loaded-output label until repair. Do not keep
the archive-wide label with a mounted-only backend. The unavailable all-session
mode stays removed. No source deletion or schema recovery belongs here.

## Open decisions

None. The draft selects complete stored conversation-text coverage, preserves
the old content categories, and removes the unavailable mode. Review can
change these choices only by updating the owning criteria and reference
amendment before implementation.

## Review loop — 2026-10-18

The user requests the next spec review loop in the remediation set. THQ is
APPROVED; this loop reviews THS only. The initial allowance is ten passes.
Each pass uses a fresh reviewer and returns findings only. Fix HIGH, then
MEDIUM, then LOW findings. Stop at zero issues or the applicable pass limit;
the project trend rule can narrow later passes. Review approval authorizes
no implementation. THS-AC1 through THS-AC4 remain unverified.

The review checks output history B, Owners and behavior (reservations and
source maps); output history C, Contract owners (cutoffs, lineage, and
latest-request reveal); streaming I-1 (archive writers); and tool concept
UX guarantees 4 and 8 (focused reflow and placement). Concepts stay unchanged.

| Pass | Findings | Disposition | Reviewed lines |
| --- | --- | --- | --- |
| 1 | 1 HIGH, 0 MEDIUM, 0 LOW | Applied selection commit, navigation ownership, charge lifetime, and held-reveal cases; none rejected | 275 |
| 2 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review checks the complete spec and shared owners; approve THS | 320 |

Baseline, focused, full-suite, benchmark, and terminal checks are skipped
because this review changes only the spec. No tests change. Skill and memory
writes are skipped under the spec-review edit boundary; this spec owns the
review decisions. Document checks cover local links, criterion evidence,
review state, and whitespace before commit.

Pass 1 adds a selection commit to separate query cancellation from committed
navigation. The navigation owner keeps its existing latest-request and
session guards. The review adds no production interface or concept clause.

Pass 2 closes the loop with zero findings. Status becomes APPROVED;
implementation remains not started and runtime acceptance remains unverified.
The review changes only this spec. The remediation index retains its dated
drafting snapshot; this spec header owns the current approval state.

Final document checks validate the local link target, four unique criterion
definitions and matching evidence rows, lifecycle fields, balanced fences,
and whitespace. The reviewed environment is branch `dev` at
`e468f8c272022c0333dc967d83e0a5bb53b8ad98` plus this document diff.
The staged diff contains no credentials or added personal data. No dependency
changes, deployment, or durable user-data changes belong to this review.
