# Session replay — consistent reasoning and controls

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** `docs/streaming-concept.md`, I-1, I-2, and AC-1;
`docs/concept.md`, UX guarantee 8 and DSR-3a;
`docs/reference_output_panel_mount_order.md`, Order of prose and live widgets;
`docs/output-history-b.md`, Owners and behavior.
**Addresses:** SR-1 replay regions; SR-2 control alignment; SR-3 fallback.
**Test files:** proposed `tests/tui/test_session_rendering.py`; existing
`tests/tui/test_transcript_replay.py` and `tests/tui/test_transcript_window.py`.
**Estimated tests:** 18 functional cases and a four-setting PTY check.

## Summary

Render saved reasoning as a consistent panel when its root is outside the
loaded page. Keep actions in their header rows and preserve recorded
formatting and explicit fallback across resume, paging, and older captures.

## Scope and owners

`TranscriptWindowController` owns bounded region assembly and retirement.
`HistoricalEntry` owns passive controls; `HistoricalSegment` owns body rows.
`projected_widget_count` remains the single reservation-count owner.
`ArchiveParser` owns stored projections and fallback decisions. This change
does not move parsing into the paint path or rewrite saved source.

The [series index](2026-10-20-session-presentation-index.md) owns execution
and diagnosis. The [geometry child](2026-10-20-transcript-geometry-spec.md)
uses this child's composed structure. Tool PHASE × KIND × DENSITY keeps its
existing meaning. A reasoning region groups fragments of one reasoning
source; it must not group independent tool calls or move live tool blocks.
The current renderer contract in `docs/renderers-concept.md`, Lifecycle hooks,
continues to govern live body renderers; passive replay must not instantiate
live workers merely to match their appearance.

Recommend an amendment to output history B documenting page-local reasoning
regions and header ownership. This spec defines the change until that
amendment receives approval. No new shared axis or standalone concept is
required for this rendering repair. Concept files remain unchanged.

## SR-1 — Preserve a reasoning region across page boundaries

### Problem

`transcript/window.py:245–250` attaches reasoning children to their root only
when that root belongs to `page_entry_ids`. `replay.py:554–555` gives each
remaining child a `Reasoning (continued)` header. Long reasoning therefore
becomes separate labeled fragments when its root is outside the page.
`window.py:1320–1322` prepares only roots already in the descriptor page.
The diagnostic fixtures and limitations live in the series index.

### Fix

Resolve the parent descriptor through `TranscriptStore.lookup_entry`, using
the page's selected source identity, revision cutoff, and read token. Admit
one passive region for each reasoning root represented on the page, whether
the root body is loaded or absent. Read root metadata only; never load its
unseen body or all intervening entries. Retain metadata, widget, and pending
worker reservations under the existing ledger before allocation.

Place each child inside that region in selected archive order. Give the
region one title and one collapse action. Suppress per-child continuation
labels inside it. When the root is outside the page, show one
`Reasoning (continued)` title for that region. When the root enters the page,
replace the region's title and ownership atomically; show no duplicate root
body, header, controls, or source rows during any eligible paint.

The region uses the same gutter, padding, text styling, and effective collapse
state as saved reasoning whose root is loaded. Effective collapse follows
the existing persisted override and local-override precedence. A click acts
on the root identity, retains focus on its control, and collapses every
loaded descendant. Expanding loads only the bounded page around the requested
location. Inherited roots keep existing read-only override rules.

Bind ownership to source session, root identity, selected revision, and
viewing generation. Keep identical root IDs in different source sessions
separate. A retired seek, session switch, or close must not attach a late
region. Region removal uses the existing cancellation-safe removal path and
releases charges once. Do not evict an interaction-pinned region.

If parent metadata is missing, unsupported, or unreadable, retain child
content in one explicit incomplete region for that parent. Keep copy
available for readable source; disable actions that require unknown root
ownership. Log an unexpected failure with its traceback. Do not silently
classify children as unrelated assistant prose.

| Case | Required presentation |
| --- | --- |
| Root and children loaded | One root panel; source order; no child continuation headers |
| Root outside page | One continued panel per root; bounded metadata lookup |
| Root begins with code or fallback | Same reasoning region; body-specific actions stay inside it |
| Two reasoning roots in one turn | Separate regions; no merge by title or channel alone |
| User collapse, unload, and resume | Existing override semantics; one focused control |
| Parent unavailable | One explicit incomplete region; readable content remains |

### Acceptance criteria

**SR-AC1:** Seed a real temporary SessionDB with 300 reasoning fragments,
two roots, code between prose, and two captures. Resume through the supported
session flow, then page in both directions at 80×24 and 160×48. Each root has
one region and control row; loaded source appears once and in archive order.
Root lookup reads metadata without loading its body. Collapse, expand,
resize, and a canceled seek preserve source and focus. Any duplicate, missing
row, leaked reservation, or late attachment fails. Verify with mounted tests
and the PTY procedure below; record revision, fixture, and frame evidence.

### Tests (8 cases)

- `test_cold_reasoning_page_keeps_one_panel_when_root_is_outside_page`
  — two terminal sizes; one continued region instead of one label per line.
- `test_reasoning_root_reentry_preserves_each_source_once` — two paging
  directions; no duplicated header or body when the root enters the page.
- `test_reasoning_collapse_survives_capture_and_resume` — overrides target
  the root and focus stays on the mounted action.
- `test_reasoning_identity_keeps_distinct_roots_separate` — two roots and
  inherited source identities cannot merge by title.
- `test_missing_reasoning_root_keeps_readable_children` — explicit incomplete
  region and safe action availability.
- `test_retired_reasoning_lookup_releases_its_reservation` — a late worker
  cannot publish after session replacement.

## SR-2 — Keep controls in the header row

### Problem

`replay.py:543–551` builds a compact code control row. The non-code tool path
at `replay.py:560–561` emits a standalone `Copy output` button. The reasoning
toggle at line 553 uses a third shape. Fallback and orphaned regions expose
these differences. Stored content must not decide action alignment.

### Fix

Use one compact header-row layout for each passive entry that offers actions.
The title occupies the flexible left area; copy and collapse actions occupy
the right area, in that order. Import canonical glyphs and accessibility
labels under the existing AC-1 contract. Retain semantic tool titles, phase,
and kind labels; do not replace recorded outcomes with runtime state.

Reasoning collapse controls belong to the region, code controls to the code
entry, and tool-output copy controls to the tool entry. Do not duplicate an
action on every prose fragment. Keep copy reachable while collapsed and
after fallback. Keyboard activation and pointer activation use the same
source target. Update `projected_widget_count` for the exact composed tree.

At 80 columns, ellipsize the title before shrinking controls. Reserve each
action's complete label width and let the title use the remaining cells;
do not overlap body text. All controls keep tooltips and
keyboard focus indication. This does not change code-collapse eligibility
or inherited-history permissions owned by streaming AC-1.

### Acceptance criteria

**SR-AC2:** Seed prose, code, tool, and explicit fallback entries, including
collapsed and inherited entries. Resume and activate actions through Pilot
and keyboard input. At both terminal sizes and in accessibility mode,
actions stay on the right of their own single header row, remain reachable,
and copy the correct source. No descendant count exceeds its reservation.
Overlap, duplicate actions, hidden copy, or false copy success fails. Verify
cell coordinates, clipboard stubs, focus, and ledger counts in the named tests.

### Tests (6 cases)

- `test_saved_controls_stay_right_aligned_in_fallback` — prose/tool/code
  variants retain their own compact action row.
- `test_reasoning_controls_remain_reachable_after_collapse` — focus and
  copy survive collapsed bodies.
- `test_saved_control_labels_fit_accessibility_mode` — text actions remain
  usable at 80 columns.
- `test_saved_control_reservations_match_composed_tree` — actual descendants
  match the reservation owner for each variant.

## SR-3 — Preserve projection semantics and explicit fallback

### Problem

`parser.py:392–450` deliberately stores raw text when bounded formatting
state cannot fit. `replay.py:590–594` labels fallback segments while composing
each entry. A saved fallback is distinct from a replay failure. The screenshots
do not prove that every recorded fallback is necessary or correctly entered.

### Fix

Render saved annotations, language, projection kind, and source maps through
their current owners. Fallback changes body styling only; it must not remove
the reasoning region, move actions, reinterpret output as a new response,
or change source/copy identity. Show one fallback notice per contiguous loaded
fallback range within a region. A normal formatted range ends that notice's
scope; a later fallback range receives its own notice.

Before approval, classify the observed fallback against parser resource
limits with a synthetic equivalent. If fallback enters below its existing
limit, record the exact state and add a bounded parser issue here; do not
raise limits to hide it. Genuine capacity fallback remains explicit.
Old projections remain immutable. A future re-projection or archive repair
needs a separate reviewed migration and must not happen during paint.

### Acceptance criteria

**SR-AC3:** Use one synthetic reasoning stream containing formatted prose,
code, a deliberately oversized lexical unit, and formatted text after the
unit. Compare live capture with resumed display through the real service at
both widths. Source bytes, annotations outside fallback, language, and copy
endpoints match; explicit fallback retains one region and its actions. Any
silent plain-text downgrade or changed stored projection fails. Record the
fallback cause and byte bound with the test and PTY evidence.

### Tests (4 cases)

- `test_resume_preserves_formatted_reasoning_around_fallback` — two widths;
  bounded fallback does not remove surrounding formatting.
- `test_contiguous_fallback_notice_does_not_repeat_per_entry` — notice
  scope follows loaded ranges rather than descriptor boundaries.
- `test_replay_does_not_rewrite_old_projection_or_source` — rendering and
  actions leave stored bytes, revisions, and receipts unchanged.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T2 and SPR-T6. This child keeps no second task list.

## Verification evidence

All proposed behavior remains unverified. Earlier passing baselines do not
prove this child. Run the named tests with the canonical test wrapper and
serial owner files; keep existing resource limits and timeouts.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| SR-AC1 | unverified | Not implemented | Seeded resume and bidirectional paging; index holds diagnostic failures | Mounted and PTY acceptance |
| SR-AC2 | unverified | Not implemented | Header coordinates, actions, focus, and reservations | New controls and fallback cases |
| SR-AC3 | unverified | Not implemented | Live-to-resume source and style comparison | Synthetic fallback classification |

PTY checks use Linux, the production Textual dispatch, terminal types recorded
by the harness, both sizes, and default/mono skins. Capture every screen during
resume, paging, collapse, code copy, and resize. Store synthetic fixtures and
sanitized evidence under `specs/session-presentation-verification/rendering/`.

## Rollout and recovery

No archive migration or source rewrite belongs here. Recover by reverting
only the rendering change. Keep existing session data and overrides. Verify
source/copy equality and region reservations before accepting the rollout.

## Open decisions

The observed parser fallback cause remains unverified and blocks SR-3
approval until classified. Control layout and region behavior above are the
recommended contract. Recommend the stated output-history B amendment;
do not edit that owner without authorization.

## Change control

Follow `docs/spec-workflow.md` and the spec template. Behavior changes after
approval return this child to DRAFT and invalidate affected evidence.
Spec approval does not authorize implementation.
