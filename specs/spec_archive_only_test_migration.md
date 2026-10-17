# TUI — Archive-Only Test Migration Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `aa4d718f9fd`
**Concept owners:** `docs/streaming-concept.md`, I-1 "Archive path"; none other, because this spec changes tests only
**Addresses:** ATM-1, ATM-2, ATM-3; completion plan row P3 ("migrate its callers"); OHM "Follow-up" helper clause
**Test file:** the files listed in ATM-1, ATM-2, and ATM-3
**Estimated tests:** 0 new; about 190 existing tests migrated, rewritten, or removed by the rules below, plus the ATM-3 stubs
**Parent:** [Archive-only display (spec 6)](spec_archive_only_display.md)
**Depends on:** [PTC](spec_archive_pre_turn_capture.md) accepted, so the baseline in ATM-T1 and every migrated test see the final startup behavior. The parent's "Index and order" owns the order.

Review log: the parent spec, [AOD](spec_archive_only_display.md), owns the review log for all three files.

---

## Summary

Production always selects the archive display, but about 190 tests still
run the non-archive display path. They do so through the OHM test helper
`make_non_archive_app()` or by setting `TranscriptService.enabled = False`
on a stub. Other tests use a `MagicMock` app and reach the same path by
accident. This spec moves those tests to the archive path, or removes a
test whose behavior exists only on the non-archive path, before the parent
spec deletes that path. Production code does not change here.

## Scope and owners

In scope: the files in ATM-1, ATM-2, and ATM-3, and deletion of
`tests/tui/_non_archive.py`. A test in ATM-1 or ATM-2 that reads a symbol the
parent deletes (`evict_old_turns`, `LiveOutput`) is class K2b here. Out of
scope: tests that do not use the helper or an `enabled` stub and that assert
on a symbol the parent deletes (`record_raw_output`, the IO consumer feed,
`evict_old_turns` mocks); these are the parent-owned tests (ATM-3 "Fix"),
and AOD-2 and AOD-3 change them in the same change as the code.

The archive test fixtures already exist; this spec adds no second
definition (`CLAUDE.md` rule 15):

| Fixture | Owner |
| --- | --- |
| `make_app(db, session_id)`, `ready(app)` | `tests/tui/test_transcript_rollout.py:20-40` |
| `make_store(tmp_path)` | `tests/tui/test_transcript_store.py` |
| `ctx`, `settle(ctx)`, `produce(ctx, callback, ...)` | `tests/tui/test_transcript_panel_integration.py:28-60` |

Split reason: the parent outline needs more than 35 tests, the threshold in
`AGENTS.md` "Specs". This migration can land before the deletion and can be
reverted alone, so it is a separate child.

---

## ATM-1 — Tests that use `make_non_archive_app()`

### Problem

These files build their app with `make_non_archive_app()`
(`tests/tui/_non_archive.py:7-15`), which sets `enabled = False` and
`ready = True` on the transcript service. Counts are tests that reach the
helper directly or through a module wrapper, at `aa4d718f9fd`:

| File | Tests reaching the helper | Route |
| --- | --- | --- |
| `test_response_flow.py` | 33 | Direct calls |
| `test_browse_nav_markers.py` | 29 | `_make_app` |
| `test_streaming_integration.py` | 26 | Direct calls and `_legacy_app()` |
| `test_output_panel.py` | 22 | Direct calls |
| `test_mount_order.py` | 12 | `_make_app` |
| `test_message_panel_order_layout.py` | 12 | `_start_app` |
| `test_browse_minimap_lifecycle.py` | 11 | `_make_app` |
| `test_session_resume.py` | 7 | `_make_app` |
| `test_tool_grouping_removed.py` | 5 | `_make_app` |
| `test_browse_minimap.py` | 4 | `_make_app` |
| `test_browse_minimap_render.py` | 2 | Direct calls |
| `test_reasoning_panel.py` | 1 | Direct call |
| `test_output_history_single_mode.py` | 1 | `test_ohm_4_non_archive_helper_skips_capture` |

Tests in `test_output_panel.py` (lines 486-533) and
`test_message_panel_order_layout.py` (lines 338-358) that call
`evict_old_turns` are class K2b: delete them here. Their residency coverage is
`test_transcript_window.py::test_standalone_output_obeys_history_bounds`.
`test_stream_ingress.py::test_live_output_keeps_its_charge_until_the_consumer_finishes`
reads `LiveOutput` and is also K2b: delete it here.

### Fix

Apply the procedure in "Migration procedure" to every test in the table.
Then delete `test_ohm_4_non_archive_helper_skips_capture` (its purpose ends
with the helper) and `tests/tui/_non_archive.py`.

---

## ATM-2 — Stubs that set `enabled = False`

### Problem

These stubs disable archive capture without the helper:

| Location | Tests affected |
| --- | --- |
| `test_stream_ingress.py:39`, `make_live` | 19 callers |
| `test_stream_ingress.py:375`, `test_textual_projection_preserves_tool_arguments_without_duplicate_capture` | 1 |
| `test_frame_scheduler.py:559`, `test_app_status_subscriptions_follow_active_state` | 1 |
| `test_frame_scheduler.py:579`, `test_reduced_motion_preserves_thinking_elapsed_without_engine_frames` | 1 |
| `test_transcript_panel_integration.py:1023-1032`, `test_legacy_html_copy_returns_content_after_archive_fixture_repair` | 1 |
| `test_transcript_capture.py:359-360`, `test_legacy_rollback_preserves_archived_history` | 1 |
| `test_output_history_single_mode.py:34`, asserts `service.enabled is True` | 1 |

### Fix

1. Remove each `enabled` assignment and each `enabled` assertion.
2. `make_live` (`test_stream_ingress.py:39`) builds a bare namespace app
   with no startup. Keep its `ready = True`. If a test needs capture on, also
   set `capture_started = True`; otherwise leave it False.
3. The three `HermesApp(cli=None)` stubs (`test_frame_scheduler.py:559`,
   `:579`, `test_stream_ingress.py:375`) do not skip preflight with
   `ready = True`: `_run_startup` always calls `preflight` (`app.py:1344`),
   and `preflight` returns early only when `enabled` is False
   (`transcript.py:551`). Rebuild each with `make_app(db, session_id)` and
   `await ready(app)` from `test_transcript_rollout.py`, using
   `make_store(tmp_path)` for the store.
4. In `test_output_history_single_mode.py:34`, delete the `enabled`
   assertion line and keep the rest of the test.
5. `test_thinking_label_liveness.py:48` (`svc.app._svc_transcript.enabled =
   True`, added in `709737d0064`) stays until AOD-1: its `MagicMock` service
   needs `enabled is True` while production still reads it. AOD-1 deletes
   that line. ATM-AC2 excludes this file.
6. Apply the "Migration procedure" to each affected test.

---

## ATM-3 — `MagicMock` apps that drive `IOService`

### Problem

At `aa4d718f9fd`, `MagicMock().enabled is True` is False. Tests that build
`app = MagicMock()` and call `IOService` therefore take the queue branches at
`io.py:85`, `io.py:246`, `io.py:303`, and `io.py:361` by accident. AOD-1 deletes
`enabled is True` (rule R1). A mock `_svc_transcript` then passes
`transcript.ready and transcript.capture_started` because both are truthy
mocks. `consume_output` awaits `transcript.next_display()` on a mock, which
raises `TypeError`; the recovery handler does `continue` with no `await`, so
the loop spins. `write_output`, `flush_output`, and `_handle_turn_abort` call
mock ingress and transcript methods instead of the queue.

### Fix

AOD-1 rule R1 flips every branch that tested `enabled is True`, not only the
`IOService` branches: a `MagicMock` `_svc_transcript` passed `history is not
None` but failed `enabled is True`, and now passes both. Example:
`tests/tui/test_r3_vocab.py` calls `svc.open_reasoning("title")` on a
`MagicMock` app, and `tools.py:626` now returns early.

Definitions:
- Candidate files: the output of
  `git grep -lE "IOService" -- tests | xargs grep -l MagicMock`. At
  `aa4d718f9fd` it lists 26 files, among them `test_io_service.py`,
  `test_io_service_queue_overflow.py`, `test_streaming_io_hardening.py`,
  `test_aud4_al_fixes.py`, `test_aud2_st_streaming_tools.py`,
  `test_streaming_exception_sweep.py`, `test_worker_exception_discipline.py`,
  `test_aud_h_services_resource.py`, `test_aud_c_core_services.py`, and
  `test_app_services_v.py`.
- Scratch run: `git worktree add --detach <scratch dir> HEAD`; apply the
  AOD-1 and AOD-2 production edits there; run the AOD targeted set
  ("Implementation order") without `test_archive_only_display.py` and
  without the `mock-io-tests.txt` entry, plus the candidate files; discard
  the checkout. The scratch run classifies nothing and edits no tracked file
  in the main checkout.
- Parent-owned test: a test whose `file::test` ID an AOD-2 or AOD-3 table
  row names, unless the row says "Deleted by ATM". The parent owns the whole
  test, including any stub it needs. A row that names only a line makes no
  test parent-owned.
- ATM-3 test: a test that ATM-1 does not count (it does not reach the
  helper), that ATM-2 does not list, and that is not parent-owned, and that
  either fails in the scratch run with a `MagicMock` `_svc_transcript`
  (assigned, or auto-created by a `MagicMock` app), or sits in a candidate
  file, builds a `MagicMock` app, and calls `consume_output`,
  `write_output`, `flush_output`, or `_handle_turn_abort`, directly or
  through a helper.
- ATM-3 files: the candidate files plus every file that holds an ATM-3 test.

ATM-T1 writes `specs/aod-verification/mock-io-tests.txt`: the candidate
files and every ATM-3 test by ID. ATM-T1 fixes that list; ATM-T2 adds only
run results.

For every ATM-3 test:

1. Set `app._svc_transcript = None`. A `None` transcript takes the same
   branches as the mock did before AOD-1.
2. For the three producer-side methods, also set `app._stream_ingress = None`,
   as the tests already do for the `ingress is None` fallbacks.
3. For `consume_output` harnesses, set `app._anim_clock = None` so
   `dispatch()` runs directly (`io.py:197-204`).
4. Run the file once in the main checkout as the ATM-T2 per-file
   verification, and classify every ATM-3 test in it with the K1-K3 table in
   "Migration procedure". Then, after the file's stub commit, run
   `git worktree add --detach <dir> HEAD`, apply the AOD-1 and AOD-2
   production edits there, run the file, and discard the checkout. Record
   every failure of that run in `mock-io-tests.txt`. A parent-owned test
   failure gets the AOD row that owns it. An ATM-3 test failure stops the
   migration of that file; the user decides before work continues.

A stub that goes into a helper also reaches the parent-owned tests that use
the helper. The stub takes the same branches as before AOD-1 (step 1), so
those tests keep their behavior; ATM-3 makes no other change to them.

These steps do not change the behavior any ATM-3 test asserts.

---

## Migration procedure

Run this procedure per file. The first matching rule wins. Rules K2a and K2b
need a judgment about whether the asserted behavior exists on the archive
path; record that judgment and its evidence in the K2 row.

1. Change the setup only. For ATM-1, replace the helper with the archive
   fixtures in "Scope and owners". If the test streams assistant text,
   start a user turn first, as the `ctx` fixture does with
   `produce(ctx, app.echo_user_message, "Synthetic question")`, and call
   `settle(ctx)` before assertions. Keep the test's terminal size when it
   sets one; then use `make_app` and `ready` instead of `ctx`.
2. Run the file once with `scripts/run_tests.sh <file>`.
3. Classify each test from that run:

| Class | Rule | Outcome |
| --- | --- | --- |
| K1 | The test passes. | Keep. |
| K2a | The test fails because it reads a non-archive symbol, and the asserted text or widget exists on the archive path. | Rewrite only the read: assert the same user-visible text or widget through `app.export_screenshot()`, `HistoricalSegment` text, or the archive store. Keep the test name and docstring reason. |
| K2b | The test fails because it reads a non-archive symbol or exercises a branch that AOD-1 deletes (a `not X.enabled` branch, for example the `not self.enabled` branch of `prepare_session_transition`, `transcript.py:294-304`), and the asserted behavior exists only on the non-archive path. | Delete the test. Record the archive test that covers the same user requirement, or record "no archive coverage" in the K2b row of `specs/aod-verification/test-migration.md`. The parent's AOD-T0 evidence cites that row. |
| K3 | The test fails on a user-visible assertion that reads no non-archive symbol. | Do not delete or weaken it. Stop the migration of that file and record a product finding with the failure output. The user decides before work continues. |

Non-archive symbols for K2: `OutputPanel.live_line` contents, `LiveOutput`,
`OutputPanel.evict_old_turns`,
`LiveLineWidget` buffers, `_output_queue` text items,
`OutputPanel.record_raw_output`, `OutputPanel._turn_raw_output`,
`MessagePanel.record_raw`, `MessagePanel._raw_text`, the state of a
`MessagePanel._response_engine` that IO fed, `TranscriptService.enabled`,
and `make_non_archive_app`.

4. A test that passes before the change and fails after it, outside
   K2a/K2b, is K3. Compare with the baseline run (ATM-T1).
5. Do not add `skip`, `xfail`, or new lint exemptions.

---

## Acceptance criteria

- **ATM-AC1.** Precondition: ATM-T2 complete. Action:
  `git grep -nE "make_non_archive_app|\b_non_archive\b" -- tests/`. Result: no output,
  and `tests/tui/_non_archive.py` does not exist. Failure: any match.
  Verification: command output stored in `specs/aod-verification/`.
- **ATM-AC2.** Precondition: ATM-T2 complete. Action:
  `git grep -nE "(_svc_transcript|transcript|history|service)\.enabled\b" -- tests/`.
  Result: no output except `tests/tui/test_thinking_label_liveness.py`,
  which AOD-1 changes. Failure: any other match. Verification: as AC1.
- **ATM-AC3.** Precondition: ATM-T2 complete. Action: run the files in
  ATM-1 and ATM-2 and the ATM-3 files with `scripts/run_tests.sh`. Result: no failure that is
  new against the ATM-T1 baseline; no new skip or xfail. Failure: a new
  failure, skip, or xfail. Verification: run log in
  `specs/aod-verification/`.
- **ATM-AC4.** Precondition: ATM-T2 complete. Action: read
  `specs/aod-verification/test-migration.md`. Result: one row per affected
  test with its class (K1, K2a, K2b, K3), and for K2b the covering archive
  test or the gap. The K3 count is zero, or each K3 row cites a user
  decision. Failure: a missing test, or an undecided K3 row. Verification:
  row count equals the tests in the ATM-1 and ATM-2 tables plus the ATM-3
  tests in `mock-io-tests.txt`, recounted at the tested revision. Each test
  appears once across these three sources.

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ATM-T1 | ATM-AC3 baseline; ATM-3 discovery | PTC acceptance | ATM-3 scratch run; write `specs/aod-verification/mock-io-tests.txt`. No tracked code or test change. | pending | After the list exists, run the files in ATM-1 and ATM-2 and the ATM-3 files once in the main checkout; record failures by test ID. The list file names every ATM-3 test. | Not run. |
| ATM-T2 | ATM-AC1..AC4 | ATM-T1 | ATM-3 stub changes, then the migration procedure, one file per commit or per related group. | pending | Per file: one run after the change; classification rows added; for ATM-3 files, the stubbed scratch-checkout run (ATM-3 step 4). | Not run. Stop on any K3 or ATM-3 step 4 stop. |
| ATM-T3 | ATM-AC3 | ATM-T2 | No change. | pending | Final run of those files and `test_invariants.py`; no new failures. | Not run. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ATM-AC1 | unverified | Not run | Not recorded | ATM-AC1 grep | No evidence yet. | Run after ATM-T2. |
| ATM-AC2 | unverified | Not run | Not recorded | ATM-AC2 grep | No evidence yet. | Run after ATM-T2. |
| ATM-AC3 | unverified | Not run | Not recorded | ATM-T1, ATM-T3 | No evidence yet. | Run ATM-T1. |
| ATM-AC4 | unverified | Not run | Not recorded | Table review | No evidence yet. | Write during ATM-T2. |

## Rollout and recovery

Tests only. No deployment or durable data changes. Rollback: revert the
migration commits; the helper and its callers return.

## Open decisions

None before approval. A K3 finding during implementation needs a user
decision.

---

## Test file layout

Not applicable: this spec adds no test file.

---

## Change control

Follows the "Change control" section of `docs/spec-template.md`.
