# TUI — Archive-Only Test Migration Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `aa4d718f9fd`
**Concept owners:** `docs/streaming-concept.md`, I-1 "Archive path"; none other, because this spec changes tests only
**Addresses:** ATM-1, ATM-2; completion plan row P3 ("migrate its callers"); OHM "Follow-up" helper clause
**Test file:** the files listed in ATM-1 and ATM-2
**Estimated tests:** 0 new; about 190 existing tests migrated, rewritten, or removed by the rules below
**Parent:** [Archive-only display (spec 6)](spec_archive_only_display.md)
**Depends on:** [PTC](spec_archive_pre_turn_capture.md) accepted, so the baseline in ATM-T1 and every migrated test see the final startup behavior. The parent's "Index and order" owns the order.

Review log: the parent spec, [AOD](spec_archive_only_display.md), owns the review log for all three files.

---

## Summary

Production always selects the archive display, but about 190 tests still
run the non-archive display path. They do so through the OHM test helper
`make_non_archive_app()` or by setting `TranscriptService.enabled = False`
on a stub. This spec moves those tests to the archive path, or removes a
test whose behavior exists only on the non-archive path, before the parent
spec deletes that path. Production code does not change here.

## Scope and owners

In scope: the tests in the ATM-1 and ATM-2 tables, and deletion of
`tests/tui/_non_archive.py`. A test in ATM-1 or ATM-2 that reads a symbol the
parent deletes (`evict_old_turns`, `LiveOutput`) is class K2b here. Out of
scope: every other test change. The parent's "Index and order" names the
AOD sections that own them.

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
| `test_streaming_integration.py` | 28 (recounted 2026-10-17; the draft said 26) | Direct calls and `_legacy_app()` |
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
  ATM-1 and ATM-2 with `scripts/run_tests.sh`. Result: no failure that is
  new against the ATM-T1 baseline; no new skip or xfail. Failure: a new
  failure, skip, or xfail. Verification: run log in
  `specs/aod-verification/`.
- **ATM-AC4.** Precondition: ATM-T2 complete. Action: read
  `specs/aod-verification/test-migration.md`. Result: one row per affected
  test with its class (K1, K2a, K2b, K3), and for K2b the covering archive
  test or the gap. The K3 count is zero, or each K3 row cites a user
  decision. Failure: a missing test, or an undecided K3 row. Verification:
  row count equals the tests in the ATM-1 and ATM-2 tables, recounted at the
  tested revision. Each test appears once.

## Control-failure handover — 2026-10-17

The confirmed response-flow K3 failure has a proposed product owner:
[ACC](spec_archive_code_controls.md). The user requests compact character-icon
copy and collapse controls and a concept record. This is drafting authority;
product implementation and ATM resumption remain pending. Evidence commits
`6cbec21664b` and `c633195590c` retain the stopped trial; nothing is pushed.

After ACC acceptance, ATM-T2 resumes only with implementation authorization.
Reapply the retained adapter using control identity and observable behavior;
do not search labels for the English word `collapse` after icon adoption.
Assert AC-1's icon state, accessible action name, hidden body, restored source,
and complete copy. Preserve the original test reason and classify by the
existing K1/K2a/K2b/K3 procedure.

ATM-T2 also owns `test_streaming_integration.py`, `test_output_panel.py`,
`test_reasoning_panel.py`, and `test_stream_ingress.py`, plus remaining
response-flow rows. Code-source presence alone does not resolve language,
output-label promotion, control, or layout assertions. Stop each new K3 file
and record a separate product finding before changing its requirement.
Delete `_non_archive.py` only after its last caller migrates. ATM-T3 remains
blocked by the user's focused-check constraint; do not claim combined acceptance.
AOD deletion stays blocked by ATM acceptance. No new task list replaces T1–T3.

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ATM-T1 | ATM-AC3 baseline | PTC acceptance | No tracked code or test change. | complete | Run the files in ATM-1 and ATM-2 once; record failures by test ID. | `4654536db92`: 410 passed, 5 failed, 1 xfailed; `aod-verification/baseline.log` and `baseline-results.json`. |
| ATM-T2 | ATM-AC1..AC4 | ATM-T1 | The migration procedure, one file per commit or per related group. | complete | Per file: one run after the change; classification rows added. | All 17 files have focused evidence in `aod-verification/test-migration.md` (2026-10-17, after ACC acceptance). The three K3 findings are fixed and `_non_archive.py` is deleted. `make_live` uses a real store (decided 2026-10-17). ATM-AC4 passes (192 rows, 2026-10-17). |
| ATM-T3 | ATM-AC3 | ATM-T2 | No change. | complete | Final run of those files and `test_invariants.py`; no new failures. | 2026-10-17 at `5cac01cfae3`: 662 passed, 0 skipped, 0 xfailed; `aod-verification/atm-t3-final.log`. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| ATM-AC1 | pass | Working tree after K3 fixes | git grep | ATM-AC1 grep | `aod-verification/atm-ac1-ac2.log`: no match, file deleted. | None. |
| ATM-AC2 | pass | Working tree after `make_live` rebuild | git grep | ATM-AC2 grep | `aod-verification/atm-ac1-ac2.log`: one match, the allowed `test_thinking_label_liveness.py:48`. | None. |
| ATM-AC3 | pass | `5cac01cfae3` | Python 3.11.13; four workers | `scripts/run_tests.sh` on the ATM-1/ATM-2 files, `test_stream_storage_isolation.py`, `test_invariants.py` | `aod-verification/atm-t3-final.log`: 662 passed; baseline had 5 failed and 1 xfailed, now all pass; no skip or xfail. | None. Real-terminal checks stay with AOD-T7. |
| ATM-AC4 | pass | `5cac01cfae3` | Static table review | Per-test classification; row count by file against the tests that reached the helper at `aa4d718f9fd` | `aod-verification/test-migration.md`: 192 unique rows (K1 111, K2a 51, K2b 17, K3 13); 192 tests: 167 in ATM-1 after the streaming recount, 25 in ATM-2. Each K3 row cites a user decision. `test_streaming_integration.py` recount: 28 rows equal the 28 tests that reach the helper. | None. |

## Rollout and recovery

Tests only. No deployment or durable data changes. Rollback: revert the
migration commits; the helper and its callers return.

## Open decisions

MARKDOWN-OFF-1, COPY-FLASH-1, and REASONING-LAG-1 are fixed (2026-10-17). The
`make_live` fixture now uses a real `TranscriptStore` and `ArchiveWriter`
(decided 2026-10-17). No decision remains. See
`aod-verification/test-migration.md`, section "ATM-2 finding for `make_live`".

---

## Test file layout

Not applicable: this spec adds no test file.

---

## Change control

Follows the "Change control" section of `docs/spec-template.md`.

## Resumed control verification — 2026-10-17

The user authorizes archive test adaptation that preserves visible text and
controls. This replaces the prior review stop for test adaptation only.
Production changes remain outside ATM.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| ATM-R1 | ATM-AC3 | ATM-T1 | Check the current response-flow baseline. | complete | Canonical wrapper, response-flow file; 51 passes expected. | 51 passed in 23.59 seconds at `d2872d1dd65`. |
| ATM-R2 | Preserve visible controls | ATM-R1 | Adapt the code-collapse test to the archive entry and its buttons. | blocked | Single-test run; code has a collapse control and retains both lines. Stop if the control is absent. | Source lines pass; collapse control absent. `aod-verification/response-flow-controls.log`; trial restored. Product decision required. |

The full repository suite is excluded by the targeted TUI workflow.

ATM-R2 evidence and recovery: [control finding](aod-verification/test-migration.md#resumed-adaptation-code-controls).
