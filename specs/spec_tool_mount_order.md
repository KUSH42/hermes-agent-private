# TUI — Tool Mount Order Spec

**Status:** IMPLEMENTED
**Implementation:** complete 2026-10-15 at `84f64d00fc5`
**Acceptance:** passed for the scoped ORD gates: 608 targeted cases pass, no failures or skips. The synthetic-provider tmux check passes in 69 captures with a visible header. File execution beyond approval and a real model request are outside this evidence.
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** ORD-2, ORD-3, ORD-5, ORD-6 (a tool panel appears above prose written before it; the reorder pass moves panels); ORD-1 and ORD-4 withdrawn
**Test file:** `tests/tui/test_tool_mount_order.py`
**Estimated tests:** 29 ORD definitions; implemented 35 definitions / 47 parameter cases, including the SLI integration gate and five defensive regressions.
**Related specs:** `spec_tool_group_adjacency.md` (remove grouping, GRP), `spec_tool_generation_pairing.md` (GPR), `spec_output_history_single_mode.md` (OHM), `spec_tool_blocked_slot_identity.md` (SLI).

Review log: pass 1 (2026-10-15) found 5 HIGH, 8 MEDIUM, 4 LOW; all applied.
Pass 2 (2026-10-15) found 3 HIGH, 0 MEDIUM, 0 LOW; all applied; none rejected.
Pass 3 (2026-10-15) found 1 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
The corrected ORD-6 algorithm passes a 60-order standalone simulation.
Pass 4 (2026-10-15) found 1 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
Pass 5 (2026-10-15) found 2 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
Pass 6 (2026-10-15) found 2 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
Pass 7 (2026-10-15) found 1 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
Pass 8 (2026-10-15) found 2 HIGH, 1 MEDIUM, 0 LOW; applied; none rejected.
Pass 9 (2026-10-15) found 2 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
Pass 10 (2026-10-15) found 1 HIGH, 0 MEDIUM, 0 LOW; applied; none rejected.
Initial 10-pass allowance exhausted; the user stopped continuation after pass 12.
Pass 11 (2026-10-15) found 2 HIGH, 1 MEDIUM, 0 LOW; none rejected.
The dependency and documentation fixes applied; the raw-retention insertion
failed and was corrected during pass 12.
The pass checked OHM, GRP, GPR, SLI, and the cited concept contracts.
Pass 12 (2026-10-15) confirmed the missing raw-retention fix before the
reviewer reached a usage limit. After continuation, the reviewer checked the
saved fix and reported 0 HIGH, 0 MEDIUM, 0 LOW; APPROVED.
Pass 12 checked OHM, GRP, GPR, SLI, the cited concept contracts, and relevant
implementation owners. No production code or tests changed; acceptance is
unverified. No pass 13 ran.

Implementation evidence (2026-10-15): `hermes-agent/docs/reports/2026-10-15-tool-mount-order.md`
and `ord-verification/SUMMARY.md`. Baseline: 555 targeted cases plus 6 store cases
pass. First verification: 606 passed, one intermittent ownership failure. Two
isolated retries pass. A synchronized regression reproduces the unchanged
`track_message` iteration race; the capture lock fixes it. The user authorizes
another verification run: 608 passed, the same pre-existing RuntimeWarning,
zero failures and skips. The fresh-write acceptance test also requires explicit
panel association before mount. No spec behavior changes.

---

## Summary

A tool panel can appear above assistant text that the model wrote before the
tool call, and archive views then move around it. After
`spec_output_history_single_mode.md`, the archive display is the only
production display. It archives assistant text and paints it later through
`HistoryWindowController`. A panel opened at argument generation has no order
key, so a prose view that paints later lands below it. The stream preview
(`tail`) never moves after its first mount. The reorder pass can also move a
live tool panel. This spec stamps each order-boundary event with its position
at admission time, places archive views around live tool panels, and never
moves a live tool panel.

### Ordering rule (the target behavior)

Inside one `MessagePanel`, prose admitted before an order-boundary event
appears above the widget that event mounts; prose admitted after appears
below. A live tool panel never moves after mount
(`docs/concept.md` UX guarantee 8, Placement stability, `docs/concept.md:243`).

An **order-boundary event** is an ingress event that must close the open
assistant source and record its admission position. The set is owned by
`MOUNTING_KINDS` (ORD-2).

### Concept-doc citations

- `docs/concept.md` UX guarantee 8 (Placement stability), v3.11: a placed tool
  block keeps its parent and sibling order; prose admitted before its mounting
  event renders above it, prose admitted after renders below. ORD-3, ORD-5,
  and ORD-6 implement it.
- `docs/streaming-concept.md:19` — "each paragraph appears once, in order".
- `docs/reference_output_panel_mount_order.md` — owns the dynamic mount order
  and states that each message shell holds its archive views "in `entry_seq`
  order". It does not cover live panels that have no entry yet.
- `docs/concept.md` §"PHASE transition model" rule 5 ("Widgets resolve
  once") is unchanged: no fix in this spec re-binds a widget.
- Drift to flag: the AGENTS.md concept table lists
  `docs/project_output_pane_spec.md`, which marks itself superseded by
  `docs/reference_output_panel_mount_order.md`
  (`docs/project_output_pane_spec.md:3`).

---

## ORD-1 — Withdrawn

ORD-1 fixed the non-archive (`legacy`) display path.
`spec_output_history_single_mode.md` (OHM-1) removes the `legacy` setting, so
the path no longer runs in production. The `MOUNTING_KINDS` constant moves to
ORD-2.

---

## ORD-2 — An order-boundary event does not close the open prose source

### Problem

`StreamIngress._capture` (`services/stream_ingress.py:451-486`) writes
assistant text into one open source (`TranscriptService.write_assistant`,
`services/transcript.py:1044-1061`). Only a `flush` event closes it
(`flush_assistant`, `transcript.py:1526-1539`). `tool_start`
(`transcript.py:1106-1126`) reserves a tool entry but leaves the assistant
source open. If a producer sends a tool start without a preceding `flush`,
text written after the tool appends to the prose entry reserved before the
tool, and renders above the tool.

The CLI sends `flush` before generation (`cli.py:12553-12555`,
`_on_tool_gen_start`), but `_on_tool_start` (`cli.py:12707`) does not. The
order therefore depends on producer discipline.

`_insert` tracks planned assistant source slots: a `flush` event discards the
planned key (`stream_ingress.py:268-269`). A seal without that discard makes
the next `assistant` event reserve zero source slots
(`stream_ingress.py:272-273`) although it needs a new source.

### Fix

0. Add a module constant in `services/stream_ingress.py`, next to
   `STREAM_CALLBACKS`. It is the owner of the order-boundary set:

   ```python
   # Order-boundary events: they close the open assistant source and record their
   # admission position (ORD-2, ORD-3). open_reasoning mounts nothing in the archive
   # display, but its archive entry must still follow the sealed prose.
   MOUNTING_KINDS = frozenset(('open_tool_generation', 'start_tool_call', 'open_reasoning'))
   ```

   A `start_tool_call` whose kwargs carry `parent_id` (a nested call,
   `stream_ingress.py:468`) is not an order boundary: it renders inside a
   `SubAgentPanel` and must not seal the parent's prose. Define the helper:

   ```python
   def _is_order_boundary(event) -> bool:
       return event.kind in MOUNTING_KINDS and not event.payload[1].get('parent_id')
   ```

1. Change `_capture(self, event)` to return the anchor id. At its top:

   ```python
   anchor = None
   if _is_order_boundary(event):
       history.flush_assistant()           # seal first; finish() may reserve a last prose entry
       history.order_gap += 1              # ORD-5: sources opened after this boundary use the new gap
       anchor = history._last_entry_id     # ORD-3: read after the seal, before the tool's own entry
       if kind == 'open_tool_generation':
           return anchor                   # generation has no archive entry
   ```

   Every other return path returns `anchor`. `flush_assistant()` returns at
   once when no source is open (`transcript.py:1527-1528`). The order is fixed:
   seal, then read the anchor, then the kind's own branch.
2. In `_insert`, extend the discard at line 268:

   ```python
   if event.kind == 'flush' or _is_order_boundary(event):
       self.planned_sources.discard((*source_key[:3], 'assistant'))
   ```

### Acceptance criteria

- Fixture: a real `TranscriptService` with an in-memory store (as in
  `tests/tui/test_transcript_capture.py:20-30`). Action: admit
  `assistant("A")`, `start_tool_call(...)` without `flush`, then
  `assistant("B")` through `StreamIngress._run`. Result:
  `history._assistant_source is None` after the start, and the prose entry
  holding "B" has a larger `entry_seq` than the tool entry. Failure: "B" in
  the first prose entry. Verification: unit test.

### Tests (4)

- `test_regression_ord_2_start_seals_open_assistant_source` — the acceptance
  fixture. Why: prose after a tool must never join the entry above it.
- `test_ord_2_generation_seals_open_assistant_source` — after
  `open_tool_generation`, `_assistant_source is None` and no tool entry
  exists. Why: generation is the first visible moment of the tool.
- `test_ord_2_nested_start_does_not_seal_parent_prose` — a `start_tool_call`
  with `parent_id` leaves `_assistant_source` open. Why: subagent children
  render inside their parent panel.
- `test_ord_2_boundary_releases_planned_assistant_slot` — after a boundary
  event, the next `assistant` event is inserted with `source_slots == 1`.
  Why: a new source without reserved headroom breaks the resident ledger.

---

## ORD-3 — A generation panel has no order key

### Problem

`HistoryWindowController._entry_order` (`transcript/window.py:215-221`) keys a
live child only by the `_history_entries` that are in `_page_descriptors`.
`TranscriptService.bind_widget` (`services/transcript.py:1351-1363`) sets
`_history_entries` only after `start_tool_call` (`stream_ingress.py:721-725`).
A panel opened by `open_tool_generation` has no key for the whole argument
stream, which can last seconds for `write_file`.

`_mount_ordered` (`window.py:288-299`) skips unkeyed children. A prose view
that paints after the panel mounted falls to the `else` branch and mounts
before `tail` or `_response_block`, which is below the panel.
`_mount_nonprose_block` mounts the panel before `_response_block`
(`message_panel.py:604-612`), because the archive display never writes
`_prose_blocks` logs, so `_has_any_prose_content()` is always False there.

When `start_tool_call` binds the entry, `_order_children`
(`window.py:223-234`, called at `window.py:983-984`) restores key order. It
walks keys in reverse and moves whichever child is out of place
(`window.py:229-234`). With `[panel(5), view(4)]` it moves the view above
the panel, so the prose jumps. With `[view(6), panel(5), view(7)]` it moves
the panel (ORD-6).

### Fix

1. `TranscriptService`: add `self._last_entry_id: str | None = None` in
   `__init__`. In `reserve_entry` (`transcript.py:753-771`), set it to the new
   id when `parent is None`. Do not reset it on session transitions: a stale id
   from an earlier session is never in `_page_descriptors`, so step 5 returns
   `None` for it.
2. `stream_ingress.py`: add `order_after: str | None = None` to `_Pending`.
   Add `self.mount_order_after = None` and `self.mount_order_sequence = None`
   to `StreamIngress.__init__`. `_Pending` also carries `order_sequence`.
   Its default boundary ordinal is `event.sequence`, the existing admission
   counter. ORD-3 step 7 preserves the generation ordinal on matching starts.
3. In `_run`, replace the call `self._capture(event)` at line 545 with
   `item.order_after = self._capture(event)` (ORD-2 step 1 returns the
   anchor).
4. In `_project_one`, set `self.mount_order_after = item.order_after`
   immediately before `event.callback(*args, **kw)` (line 717), and reset it
   to `None` in the existing `finally` block (line 729). Expose
   `mount_order_sequence = item.order_sequence` alongside the anchor and
   reset both in `finally`.
5. `MessagePanel._mount_nonprose_block`: as the first statement after the
   `is_attached` check, stamp the block:

   ```python
   ingress = getattr(self.app, "_stream_ingress", None)
   if ingress is not None and ingress.applying:
       block._mount_order_after = ingress.mount_order_after
       block._mount_order_sequence = ingress.mount_order_sequence
   ```

6. `_entry_order(child)`: a live tool shell's mounting position takes
   priority over its bound archive entry. Recognize both `ToolPanel` and
   `SubAgentPanel`; a delegate shell is also a live tool. When the shell has
   `_mount_order_after`, first return cached `_mount_order_key` if present.
   Otherwise, if `_mount_order_after is None`, cache
   `display_order_key(0, mount_sequence=shell._mount_order_sequence)`.
   For a non-null anchor, resolve it in `_page_descriptors` and cache
   `display_order_key(anchor.entry_seq, mount_sequence=shell._mount_order_sequence)`
   on the shell. `display_order_key` is owned by `transcript/store.py` (step 8). Do not overwrite this cache on
   binding, reconciliation, or paging. A stamped shell whose anchor is
   missing returns `None`; it must not fall back to the later tool entry.
   Retry resolution on subsequent reconciliations. A cached key survives
   anchor eviction. For an unstamped shell, preserve the existing entry-key
   logic, converting the minimum bound `entry_seq` with `display_order_key`
   to the compatibility tuple. Archive views use their resolved descriptor
   display keys. Do not mix integer and tuple keys in `_order_children`.

   The display tuple places a panel after its anchor entry and before the
   next archive entry. The admission ordinal distinguishes panels with the
   same anchor. Preserve the ordinal for the shell's lifetime. `_mount_nonprose_block` writes the stamp only once per
   shell; binding an adopted generation must never stamp it again.

7. Persist the same mounting anchor with the tool entry. Ingress owns
   `generation_mounts`, keyed by the generation event's `preview_key`, with
   values `(anchor_id, boundary_ordinal, ledger_charge)`. `_capture(open_tool_generation)`
   stores its anchor and `event.sequence` ordinal. Reserve one metadata slot and the encoded key/value
   bytes before inserting; release the charge when removing the record.
   On `new_response=True`, release and clear previous generation records
   before recording the new one. Turn end, turn rebind, and ingress close
   release and clear remaining records. Use the existing capacity-failure
   path if reservation fails; do not keep an uncharged mapping.

   For top-level starts, ingress applies the shared pure
   `services/tools.py::select_generation_candidate` decision from GPR-3.
   Its candidates mirror admitted generation state and name FIFO order.
   Include exact-index and no-index fallbacks, GENERATED state, repaired
   names, retry exclusion, and widget-signature compatibility. Process
   cancellation, same-index replacement, `new_response`, and turn cleanup
   in admission order before selecting. Release and remove the selector
   decision's `selected` or `discard` record as applicable. Send both
   identities to projection: discard only the exact still-GENERATED rejected
   view through GPR-1 before constructing a fresh shell. Nested starts do not
   consume this map. Store the chosen identity `(preview_key, generation_event_sequence)`
   in `_Pending.selected_generation` and consume that record's charge.

   If selected, use that generation's anchor and ordinal. Otherwise use the
   start's post-seal anchor and `event.sequence`. Send `selected_generation`
   through projection to the service. A production ingress start must use
   that decision without an independent fallback search. The service adopts
   only the GENERATED view with the exact generation identity and compatible
   signature. A no-selection decision opens a fresh shell. If a selected
   identity is unexpectedly absent or no longer GENERATED at projection,
   log the traceback and latch the existing projection failure; do not guess
   another view or mount a shell with mismatched durable order. Explicit
   cancellation/replacement events prevent that case by invalidating the
   candidate during admission. Calls outside ingress keep the shared
   selector's legacy-compatible fallback behavior.

   `_Pending.order_after` and `order_sequence` carry the chosen boundary.
   Pass them to `TranscriptService.tool_start` as keyword-only
   `mount_order_after=...` (Ellipsis distinguishes omission from explicit
   null) and `mount_order_sequence=None`. For a supplied top-level boundary,
   persist both values before the first `project`. Nested starts omit these
   metadata fields and keep integer-entry compatibility ordering.

   Identify a retry before dispatch and pass `is_retry` in the start kwargs
   from the CLI (GPR-2 owns its saved retry decision). The rendering service
   accepts that keyword without changing its own existing retry state
   logic. `_capture` uses the flag to skip generation-map consumption.

   `_bound_metadata` must preserve `mount_order_after` and
   `mount_order_sequence` before optional
   fields in its bounded metadata. If the required field cannot fit, enter
   the existing capacity-failure path; never silently omit the order anchor.
8. `transcript/store.py::display_order_key(entry_seq, *, mount_sequence=None)`
   owns the comparison tuple. Return `(entry_seq, 0, 0)` when no mounting
   ordinal exists, and `(entry_seq, 1, mount_sequence)` otherwise. Live and
   archive placement import this function; do not copy the tuple rule.

   `TranscriptStore.mount_order_key(descriptor)` owns durable resolution.
   Descriptors without `mount_order_after` use the compatibility tuple from
   their own `entry_seq`. This covers old archives and nested tool entries.
   Descriptors with the anchor field must also have an integer
   `mount_order_sequence`. Resolve a non-null anchor with `lookup_entry` in
   the same session, even when outside the loaded page. Pass the anchor's
   raw integer `entry_seq` and the stored ordinal to `display_order_key`.
   Explicit `mount_order_after=None` uses anchor sequence 0. Missing ordinal,
   missing non-null anchor, or an anchor from another turn is invalid archive
   data: raise `ValueError`; the controller logs the traceback and shows its
   existing unavailable-history state. Do not follow anchor chains.

   Before mounting or ordering any HistoricalEntry, the controller obtains
   this comparison tuple through its existing `_read` worker/ledger path and caches it
   as `descriptor["_mount_order_key"]` only for that descriptor's resident
   lifetime. The anchor lookup is transient, bounded to one descriptor, and
   charged within the read workspace. `_entry_order` and `_mount_ordered`
   use this resolved key for archive placement inside MessagePanel. Reconcile
   sorts sibling views by resolved keys before mounting. OutputPanel turn
   paging and cursor comparisons continue to use integer `entry_seq`; the
   new key changes only placement within a message. Never perform a database
   lookup synchronously inside `_entry_order` on the UI thread.

9. For `_mount_ordered` inside a MessagePanel, choose the mount target from
   keyed siblings before using the tail fallback. With the resolved view
   key, find the keyed sibling with the smallest larger key and mount before
   that sibling. If none exists, find the keyed sibling with the largest
   key less than or equal to the view key and mount after it. Break equal-key
   predecessor ties by taking the last sibling in DOM order. Use the attached
   tail or `_response_block` fallback only when no keyed sibling exists.
   Never mount later prose before a tail retained in an earlier gap. This
   rule must hold immediately after the mount, before `_order_children` and
   before any reconcile yield. OutputPanel shell placement stays unchanged.

Assumption (state in the PR): the writer assigns `entry_seq` in
`reserve_entry` submission order. `ArchiveWriter` runs one FIFO thread
(`services/transcript.py:45-168`). If a test shows otherwise, stop and report.

### Behavior table

| Child | `_history_entries` entry in `_page_descriptors` | `_mount_order_after` in `_page_descriptors` | Key |
|---|---|---|---|
| stamped live tool shell | any | yes, or cached | lifetime mounting key |
| stamped live tool shell | any | missing and uncached | `None`; retry anchor resolution, no entry fallback |
| unstamped live tool shell | yes | no stamp | compatibility tuple of min bound entry_seq |
| archive view | descriptor present | any | `descriptor["_mount_order_key"]`, resolved by `TranscriptStore.mount_order_key` |
| spacer `Static` | no | no stamp | `None` |

### Acceptance criteria

- Fixture: `run_test` app on the archive display; prose entry `A` (seq 4)
  paints after a generation panel stamped `_mount_order_after=A` mounted.
  Action: `_mount_ordered` for `A`'s view through `reconcile()`. Result:
  `A`'s view is before the panel in `MessagePanel.children`, and no
  `move_child` call has the panel as first argument (spy on
  `MessagePanel.move_child`). Failure: either condition false. Verification:
  Pilot test.
- Real terminal: `~/.hermes/tui-e2e-harness/`, fake server streams two
  paragraphs and then a `write_file` call with 20 KB of arguments. Capture the
  tmux pane every 100 ms during argument streaming. Pass: no capture shows the
  paragraphs below the tool header. Record terminal type, size, OS, and the
  capture directory in the PR; store the captures under
  `~/.hermes/tui-e2e-harness/evidence/ord-3/`.

### Tests (13)

- `test_regression_ord_3_late_prose_view_mounts_above_generation_panel` — the
  first acceptance fixture. Why: this is the reported symptom.
- `test_ord_3_generation_event_stamped_with_preceding_entry` — after `_run`
  admits `assistant`, `flush`, `open_tool_generation`, the item's
  `order_after` equals the prose entry id. Why: the key must come from
  admission order, not from paint timing.
- `test_ord_3_start_stamp_reads_after_seal` — `assistant` text without
  `flush`, then `start_tool_call`; `order_after` equals the last prose entry
  that the seal produced and differs from the tool's own entry. Why: reading
  before the seal names the next-to-last paragraph.
- `test_ord_3_unknown_anchor_keeps_existing_placement` — anchor not in
  `_page_descriptors` gives key `None`. Why: paged-out history must not
  produce a wrong key.
- `test_ord_3_binding_preserves_generation_order_boundary` — admit A,
  generation P, B, then start P. Reconcile before and after binding, then
  evict the anchor descriptor. Assert `[A, P, B]` and no panel movement
  throughout; the cached mounting key stays unchanged. Parameterize P as
  ToolPanel and SubAgentPanel. Why: binding must not change admission order.
- `test_ord_3_archive_reload_preserves_generation_order_boundary` — admit
  A, generation P, B, start P; settle, unload, and reload the turn. Assert
  `[A, P, B]` after reload, including when A's descriptor is outside the loaded
  page and only the stored anchor resolves its sequence. Why: replacement
  preserves the original mounting position.
- `test_ord_3_generation_anchor_metadata_stays_bounded_and_survives_fallback`
  — exercise metadata fallback and generation-map turnover; the required
  anchor remains present and all map charges release on turn end and close.
  Why: durable order must not bypass resident limits or disappear on fallback.
- `test_ord_3_nested_archive_reload_keeps_delegate_before_child` — preceding
  prose, delegate entry, nested tool with `parent_id`; unload and reload.
  Assert the child descriptor has no `mount_order_after` field and renders
  after the delegate in integer entry order. Why: top-level generation keys
  must not pull nested calls ahead of their parent.
- `test_ord_3_later_prose_mounts_after_panel_before_reorder` — A is outside
  the loaded page, its held tail precedes P, P has a cached key, and B's view
  has a larger key. Assert B follows P immediately after `_mount_ordered`,
  before `_order_children`. Why: a reconcile yield must not expose wrong order.
- `test_ord_3_equal_anchors_preserve_generation_order_on_reload` — admit A,
  generation P1, generation P2, start P2, start P1. Assert `[A, P1, P2]`
  live and after both forward and backward reload. Include a historical
  descriptor without mounting metadata to check compatibility ordering.
  Assert no live panel moves. Why: execution order must not break mount ties.
- `test_ord_3_incompatible_repair_uses_fresh_start_boundary` — A, generic
  generation `Write_File`, B, start `write_file`; compatibility discards the
  generation. Assert `[A, B, fresh P]` immediately, after reconciliation,
  and after reload. Why: a fresh shell uses its own mounting event.
- `test_ord_3_null_anchor_live_and_reload_keys_match` — a first boundary with
  no preceding entry uses anchor sequence 0 and its admission ordinal both
  live and after reload. Why: explicit null is distinct from an unknown id.
- `test_ord_3_no_index_fallback_has_one_live_and_durable_adoption_decision`
  — A, generation P, B, compatible start without an index. Assert P is
  adopted and `[A, P, B]` survives reload. Parameterize cancellation,
  replacement, and retry exclusion to assert a fresh shell uses the start
  boundary. Why: capture and projection must select the same generation.

---

## ORD-4 — Withdrawn

ORD-4 gave the `ToolGroup` container an order key.
`spec_tool_group_adjacency.md` (GRP-3) deletes grouping, so every top-level
tool panel stays a direct child of `MessagePanel` and is keyed by ORD-3.

---

## ORD-5 — The stream preview never moves

### Problem

`_paint_tail` (`transcript/window.py:370-410`) mounts `tail` once, before
`_response_block` (line 400), and never moves it while attached. A tool panel
mounted later goes before `_response_block`, which is after the tail. While
`_tail_held` has lines (archived text not yet painted as views), the tail
stays attached. `_paint_tail` joins held chunks and open-source text into the
same widget (`window.py:376-377`), so text from a later open source paints
above the tool panel.

### Fix

Use admission gaps to separate preview chunks across repeated boundaries.
`TranscriptService.order_gap` owns the gap number. Initialize it to 0;
reset it when `begin_turn` binds a new turn after draining the prior turn.
ORD-2 increments it after sealing and before the boundary's own branch.
A gap number belongs to one turn and is not an archive order key.

1. When creating an assistant or reasoning source, record the current
   `order_gap` in its source record. `_publish_tail` appends that number to
   the snapshot tuple at `services/transcript.py:669-670`. Keep the existing
   blank-line `gap` boolean distinct from `order_gap`.
2. `HistoryWindowController.set_live_tail` carries `order_gap` into each
   `_tail_sources` value and appends it at index 4 of each `_tail_held` chunk.
   Keep receipt and ready at indices 2 and 3. Update every tuple unpacking;
   `_release_painted_tail_for_view` and the ready-marking loop retain the
   existing receipt/readiness indices. Hidden chunks remain in the existing charged storage until
   their archive views paint; do not copy them into another backlog.

   Also append source identity and raw byte interval to each held chunk at
   indices 5, 6, and 7. Derive intervals from the previous unprojected source
   offset, iterating `taken.splitlines(keepends=True)` and advancing by each
   raw line's UTF-8 byte length, including blank lines. Synthetic display
   newlines are not source bytes. Store a non-empty line's exact raw interval;
   blank lines only update the existing display-gap flag.

   Replace count/newest release with `_release_painted_tail_for_view(view)`.
   At every site that admits, updates, or reveals rendered archive segments,
   match their `preview_consumed_ranges` against held chunks with the same
   source id. These intervals are defined below; selection `source_ranges`
   must not drive preview release because they omit formatting bytes.
   Release only ready chunks whose complete raw interval is covered by the
   union of rendered ranges. Merge overlapping intervals before testing
   coverage; adjacency counts as continuous coverage. Partial coverage stays
   pending until further rendered segments cover the interval. Keep coverage
   metadata bounded and charged with held chunks; do not retain view objects
   or source text copies. Collapsed, unavailable, or unrendered segments must
   not release preview content. Replace the count/newest call at
   `window.py:920-923` and every other `_release_painted_tail` call. Receipt
   readiness alone must not release text. Repainting an existing view must
   run the same coverage check, so a late receipt can release its held text.

   `transcript/policy.py::PREVIEW_CONSUMED_RANGES` owns the continuation key
   `"preview_consumed_ranges"`. ArchiveParser owns raw consumption, without
   parsing Markdown a second time. In `ArchiveParser.project`, preserve the
   raw `start`/`end` before `map_source` narrows selection ranges. If the
   block buffer retains the current pending line, use `line_start` as the
   consumed end, as the existing fallback branch does. Maintain a per-source
   `_preview_consumed_offset`, initialized to 0: newly consumed intervals
   begin there and end at this consumed end. Advance it only for a successful
   projection; rewrites of already consumed text add no new intervals.

   On `replace=True`, preserve the entry's earlier consumed intervals even
   when no new source bytes are consumed. `TranscriptService.project` owns
   a bounded per-entry interval union: combine prior intervals with newly
   consumed intervals, merge overlaps, and redistribute that union across
   the replacement segments. The current revision must retain coverage
   previously carried by overwritten continuations, including when segment
   count shrinks or grows. Retained interval metadata is charged within the
   capture cache and descriptor bounds; release it with the entry's capture
   cache ownership. If the bound cannot hold it, use the existing capacity
   failure. Do not keep prior segment text or unbounded revision history.

   Pass that interval into `TranscriptService.project`. Its segmentation
   assigns disjoint consumed intervals in segment order. Use source-map
   boundaries to split at visible segment ends; the first segment includes
   leading formatting, and the last includes trailing formatting and line
   terminators. The intervals' union must equal the parser's raw consumption
   interval, without overlap. An empty projection with consumed syntax
   attaches its interval to the entry's visible structural segment/header;
   release it only when that entry renders. Plain-text fallback uses exact
   byte boundaries. Do not copy a whole interval onto every split segment.
   Persist the intervals in each segment's continuation, and retain them in
   metadata fallback. Count their encoded size within the existing descriptor
   bound; if required intervals cannot fit, use the capacity-failure path.
   Selection/copy `source_ranges` and `SOURCE_BYTE_MAP` remain unchanged.

   `ArchiveParser.capture_nonprose` must project a buffered numbered-code
   block once, rather than projecting each numbered line with the same raw
   end. Track the earliest raw start when the numbered-code buffer first
   retains a line. While that buffer or its emitted block awaits successful
   projection, clamp `_advance_projection` to that start. Keep the raw bytes
   in the existing `_pending_source`; `_advance_projection` must not advance
   `_map_cursor` beyond that retained start. Retention uses the existing
   lexical byte bound and bounded plain-text fallback, without a second
   source copy. Release the retained start only after successful block
   projection, or after the fallback consumes the retained bytes.
   Join the existing code lines in their current display order, use
   `map_source=True`, and pass the block's exact consumed raw boundary.
   Exclude following prose still retained by the grammar. The parser must
   retain the emitted block's raw boundary until this callback; do not infer
   that boundary from the whole current source offset. `TranscriptService.project`
   then splits that single projection and distributes disjoint consumption
   intervals across its segments. If source mapping fails, use the existing
   bounded plain-text fallback with exact raw byte boundaries. A first code
   segment must never claim consumption of unrendered later code or prose.
3. `_Pending` also holds `order_gap`, read after `_capture`. Immediately
   before callback projection, ingress exposes this value alongside
   `mount_order_after`; reset both in `finally`. `_mount_nonprose_block`
   stamps the mounted shell's `_mount_order_gap` once. Nested child starts
   neither increment the gap nor stamp a top-level shell.
4. In `_paint_tail`, choose the smallest gap with non-empty held text.
   If no held text exists, choose the smallest gap with non-empty open text.
   Paint only held and open chunks from that gap. Preserve their existing
   within-gap order and blank-line handling. Text from later gaps waits for
   its own archive views or a later tail paint.
5. Place the tail before the first attached live tool shell in its turn host
   whose `_mount_order_gap` is greater than the chosen gap. If no such shell
   exists, place it before `_response_block`. On first mount use that target;
   on subsequent paints move only the tail when its position differs.
   Never move a live tool shell. When all held text in the selected gap is
   released, `_release_painted_tail_for_view` invokes `_paint_tail` and selects the
   next non-empty gap. Boundary callbacks request a tail repaint after
   mounting their shell, so an already visible tail gets its correct target.

### Behavior table

| Available text | Selected gap | Preview target |
|---|---|---|
| held A before P1; open B after P1 | A gap | before P1; B waits |
| held A before P1; held B between P1/P2; open C after P2 | A gap | before P1; B and C wait |
| A painted; held B between P1/P2; open C after P2 | B gap | before P2; C waits |
| all held text painted; open C after P2 | C gap | before response block |
| no text | none | existing empty-tail teardown |

### Acceptance criteria

- Fixture: Pilot archive app; A, P1, B, P2, C admitted in that order,
  with archive painting delayed. Action: paint the tail, then paint and
  release A's held chunks, then B's. Result: tail shows A above P1, then B
  between P1/P2, then C below P2. No live panel moves. Failure: any text
  appears in the wrong gap. Verification: Pilot test.

### Tests (8)

- `test_regression_ord_5_new_text_never_paints_above_later_tool` — held A,
  P1, open B; only A paints above P1. Why: prose after P1 belongs below it.
- `test_ord_5_tail_moves_below_tool_after_held_lines_paint` — release A;
  tail shows B below P1. Why: the preview advances after older views paint.
- `test_ord_5_tail_unchanged_when_nothing_mounted_below` — held and open
  text in one gap; no tail move. Why: the common path keeps its placement.
- `test_ord_5_repeated_boundaries_keep_preview_in_its_gap` — the acceptance
  fixture. Include a boundary mounted before the tail's first paint.
  Why: batching paints must not combine text from different admission gaps.
- `test_ord_5_backward_paint_releases_only_matching_preview_ranges` — held
  A and B span P; read a backward page. After A's view mounts, its preview
  is gone and B remains pending. Then paint B and release only B. Also
  exercise partial segment coverage followed by completion. Assert neither
  paragraph appears twice. Why: direction cannot identify the painted source.
- `test_ord_5_formatted_raw_preview_releases_after_consumed_segments_render`
  — parameterize `"A\n"`, `"**A**\n"`, and formatted prose long enough
  to exceed the configured segment payload bound and split across segments.
  Assert consumed intervals include delimiters/newline, selection ranges
  stay unchanged, partial coverage retains the preview, and complete coverage
  releases it once. Why: formatting bytes must not keep a duplicate preview.
- `test_ord_5_rewrite_before_first_paint_preserves_consumed_coverage` —
  project an entry, replace it before its first paint, and change segment
  count. Assert the replacement retains earlier and new consumed intervals,
  rendering releases covered held chunks exactly once, and interval charges
  return to baseline on teardown. Why: rewriting must not erase release data.
- `test_ord_5_buffered_numbered_code_releases_only_rendered_lines` — at
  least two numbered code lines followed by prose, with `segment_rows=1`.
  Admit each numbered line in a separate `accept` call before the flush.
  Assert retained raw bytes, exact source mappings, and the consumed interval
  union for every numbered line. Render the first segment; later code preview
  lines remain pending. Render
  subsequent segments; release only their covered intervals. Following prose
  remains pending until its own view renders. Why: buffered code must not
  release unrendered content through a shared default raw end.

---

## ORD-6 — The reorder pass moves live tool panels

### Problem

`HistoryWindowController._order_children` (`transcript/window.py:223-234`)
sorts keyed children and moves whichever child is out of place. With
`[view(6), panel(5), view(7)]` it calls `move_child(panel, before=view6)`
(`window.py:229-233`): the live tool panel jumps. The pass runs after every
reconcile (`window.py:983-984`). This breaks UX guarantee 8.

### Fix

Scope: `ToolPanel` and `SubAgentPanel` children are fixed in place. Other keyed children
(`HistoricalEntry` views, and live `MessagePanel`, `UserMessagePanel`, and
`BashOutputBlock` shells when the parent is the OutputPanel) keep today's
behavior: the comment at `window.py:981-982` relies on moving live shells.
`HistoricalSegment` has no `descriptor` (`transcript/replay.py:77-79`) and is
never keyed, so it is unaffected.

Replace the first loop of `_order_children` (lines 227-234) with:

```python
from ..tool_panel import ToolPanel
from ..sub_agent_panel import SubAgentPanel

fixed_types = (ToolPanel, SubAgentPanel)
ordered = sorted(((key, child) for child in parent.children
                  if (key := self._entry_order(child)) is not None), key=lambda item: item[0])
fixed = [child for child in parent.children
         if isinstance(child, fixed_types) and self._entry_order(child) is not None]
movable = [(key, child) for key, child in ordered if not isinstance(child, fixed_types)]
self._warn_fixed_out_of_order(fixed)

# Desired order: fixed panels keep their DOM order; each movable child goes
# into the gap before the first fixed panel with a larger key.
desired, index = [], 0
for panel in fixed:
    panel_key = self._entry_order(panel)
    while index < len(movable) and movable[index][0] < panel_key:
        desired.append(movable[index][1]); index += 1
    desired.append(panel)
desired.extend(child for _, child in movable[index:])

following = None
for child in reversed(desired):
    if not isinstance(child, fixed_types):
        # Compare only keyed siblings; spacers are not ordering anchors.
        keyed = [node for node in parent.children if node in desired]
        position = keyed.index(child)
        if following is None:
            if position != len(keyed) - 1:
                parent.move_child(child, after=keyed[-1])
        elif position + 1 >= len(keyed) or keyed[position + 1] is not following:
            parent.move_child(child, before=following)
    following = child
```

Live panels are never the first argument of `move_child`. Unkeyed children
(spacers) are never moved directly; archive views may cross them. The second loop (paragraph-gap classes,
`window.py:236-267`) is unchanged.

`_warn_fixed_out_of_order(fixed)`: for each adjacent pair `(a, b)` in `fixed`
with `key(a) > key(b)`, log once per pair
(`self._order_warned: set[tuple[int, int]]` of `(id(a), id(b))`, created in
`__init__`):

```python
_log.warning("live tool panels out of admission order: %s before %s",
             self._order_label(a), self._order_label(b))
```

`_order_label(panel)` returns `entry=<id>` for the first key of
`_history_entries`, else `anchor=<_mount_order_after>`. With ORD-3 keys from
admission order the case must not occur; the warning makes a regression
visible.

### Acceptance criteria

- Fixture: Pilot app on the archive display; `MessagePanel` children
  `[view(6), panel(5), view(7)]` built through the window controller. Action:
  `reconcile()`. Result: order `[panel(5), view(6), view(7)]`, and a spy on
  `move_child` never receives the panel as first argument. Failure: either
  condition false. Verification: Pilot test.

### Tests (4)

- `test_regression_ord_6_reorder_never_moves_live_panel` — the acceptance
  fixture. Why: a placed tool must not jump. Fails before the fix: the
  current loop moves the panel before `view(6)`. Also cover `[view(6),
  panel(5)]`, expecting `[panel(5), view(6)]`; assert no panel moves.
- `test_ord_6_views_ordered_inside_gaps` — `[P5, v2, v1, P9, v8]` gives
  `[v1, v2, P5, v8, P9]` with only views moved. Why: views take the gap their
  key gives them, in key order.
- `test_ord_6_live_pair_out_of_order_warns_once` — `[P7, P6]`; two
  `_order_children` calls; no move; exactly one WARNING. Why: the conflict
  must be visible and must not flood the log.
- `test_ord_6_live_shells_still_reordered_at_output_panel` — OutputPanel
  children with a live `MessagePanel` shell out of key order are reordered as
  today. Why: the scope is tool panels only.

---

## Implementation order

Apply these steps only after an explicit implementation request and approval
of each affected spec. The wider order is OHM, GRP, GPR, SLI, ORD, then the
separate non-archive deletion spec. Follow each dependency's own internal
implementation order and acceptance gates.

1. Complete `spec_output_history_single_mode.md` (OHM-1..4), including the
   test route, fixture migration, and documentation. OHM removes both the
   `legacy` and `paged` settings.
2. Complete `spec_tool_group_adjacency.md` (GRP-1..3), including its approved
   concept-v3.11 prerequisite. Until grouping is removed, `_maybe_start_group`
   can reparent a stamped panel into a `ToolGroup`, which has no ORD key.
3. Complete `spec_tool_generation_pairing.md` (GPR-1..5). GPR-3 owns
   `generation_widget_signature` and `select_generation_candidate`; GPR-2
   owns the saved retry decision. ORD-3 requires those contracts.
4. Complete SLI's standalone implementation and verification under
   `spec_tool_blocked_slot_identity.md`. SLI acceptance remains partial until
   its ORD integration gate passes. ORD-3 must follow SLI-3's generation-only
   cancellation predicate: remove only the matching index/original-name
   record within its session/capture/turn and release its metadata charge
   once, before selecting for a later start. Do not seal prose or write a
   terminal entry for that cancellation.
5. Implement ORD-2, then ORD-3. Verify GPR selection parity and SLI's
   `test_sli_3_ord_survivor_retains_own_anchor_after_block_and_reload` with
   ORD's pairing/reload tests before recording integration acceptance.
6. Implement ORD-5 after ORD-3; preview placement uses ORD-3's projection
   context and shell stamps. Then implement ORD-6 using those order keys.
7. Update `docs/reference_output_panel_mount_order.md`: replace the sentence
   that requires each message shell's archive views to use `entry_seq` order.
   State that views inside a MessagePanel use resolved display keys owned by
   `TranscriptStore.mount_order_key` and `display_order_key`. Add an "Order of
   prose and live widgets" section that states the Summary's ordering rule
   and cites `MOUNTING_KINDS` and `_Pending.order_after` as owners. Preserve
   integer `entry_seq` ordering for OutputPanel paging and cursor comparisons.

Targeted test runs: `test_tool_mount_order.py`, `test_stream_ingress.py`,
`test_transcript_window.py`, `test_transcript_live.py`,
`test_transcript_capture.py`, `test_transcript_panel_integration.py` (calls
`_order_children` at lines 887, 894, 945), `test_mount_order.py`,
`test_tool_call_state_machine.py`, `test_invariants.py`.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

---

## Test file layout

```python
# tests/tui/test_tool_mount_order.py

class TestOrderBoundarySeal: ...         # ORD-2, 4 tests
class TestGenerationOrderKey: ...        # ORD-3, 13 tests
class TestTailPlacement: ...             # ORD-5, 8 tests
class TestLivePanelsNeverMove: ...       # ORD-6, 4 tests
# Total: 29 tests
```

Unit tests use `types.SimpleNamespace` stubs for the app, ingress items, and
history where no DOM is needed. Use `run_test` for ORD-3 acceptance, ORD-5,
and ORD-6.
