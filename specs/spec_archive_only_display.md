# TUI — Archive-Only Display Spec (spec 6)

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `aa4d718f9fd`
**Concept owners:** `docs/streaming-concept.md`, I-1 "Archive path" and "Stream preview"; `docs/concept.md` (v3.12), UX guarantee 8 "Placement stability", exception (a)
**Addresses:** AOD-1..AOD-4; completion plan row P3; [OHM](spec_output_history_single_mode.md) "Follow-up"
**Test file:** `tests/tui/test_archive_only_display.py`; gate in `tests/tui/test_invariants.py`
**Estimated tests:** 3 new; existing-test changes listed in AOD-1, AOD-2, AOD-3, and the child migration spec

Review log (all three files; fresh reviewer each pass, 2026-10-17):

| Pass | HIGH | MEDIUM | LOW | Result |
| --- | --- | --- | --- | --- |
| 1 | 3 | 8 | 6 | All applied (`0ac5f2ec230`). |
| 2 | 3 | 10 | 8 | All applied (`1d6763757c3`); findings centre on tests that use `IOService` with mock apps (ATM-3) and PTC-1 latch handling. |
| 3 | 4 | 9 | 10 | All applied (`09dae3944b9`). The loop paused here and resumed on 2026-10-17; pass 3 found more issues than pass 1, so later passes cover the last fix diff plus shared contracts. |
| 4 | 1 | 9 | 6 | 15 applied (`6374cade4c0`); 1 LOW rejected: the AOD-1 "Problem" line count already assigns `output_panel.py:635` to AOD-3. |
| 5 | 1 | 3 | 2 | All applied (`f20163f0a53`); ATM-3 "Fix" rewritten around four defined terms. |
| 6 | 1 | 4 | 1 | All applied (`9261654c2dc`); ATM-3 stubbed the AOD-2 and AOD-3 table tests. |
| 7 | 2 | 4 | 2 | All applied, and 1 out-of-scope line fix (`io.py:197-204`). The ATM-3 and AOD-2/AOD-3 boundary is restructured: a test that an AOD row names by ID is parent-owned, and ATM-3 touches it only through shared helpers (`0f798ae0107`). |
| 8 | 2 | 6 | 2 | Recorded (`bddd5f00086`), then all applied after the user accepted D1 on 2026-10-17: ATM-3 moved into AOD-1 "Test changes"; the scratch checkout, the parent-owned definition, and `mock-io-tests.txt` are deleted (`4f55f2713c1`). |
| 9 | 1 | 5 | 4 | All applied. Scope: the pass-8 fix diff plus shared contracts. HIGH: the AOD-2 consumer rewrites lacked `_io_dropped_chunks_this_turn = 0` and, for the WRK test, a `NoMatches` `query_one`. AOD-T3 and AOD-T4 now end with a targeted run, and AOD-T5 compares against AOD-T4. The user stopped the loop here, then authorized up to five further passes on 2026-10-17; pass 10 checks these fixes. |
| 10 | 1 | 0 | 1 | Both applied. Scope: the pass-9 fix diff plus shared contracts. HIGH: the sweep fixture does not assign its returned panel to `app._output_panel`; the test now requires that assignment. LOW: reference-run task and evidence links now match AOD-T3 and AOD-T4. Reviewed 1,115 lines; 1,116 after fixes. `git diff --check` passes on `dev`; runtime checks skipped (spec-only). Both fixes are verified by pass 11. |
| 11 | 0 | 0 | 0 | Scope: pass-10 fix diff at `c2ab106ef4b` plus shared contracts; fresh reviewer confirms the panel assignment and reference-run mappings. All three specs APPROVED; implementation not started and acceptance unverified. Reviewed 1,116 lines; 1,117 after this row. Static checks on `dev`: 21 criteria match evidence rows, eight local links resolve, and `git diff --check` passes. Runtime checks skipped (spec-only). |

---

## Summary

The output-history setting is gone (OHM), and production always uses the
archive display. The non-archive display path remains in production code,
reachable only from tests: the `TranscriptService.enabled` flag and its
branches, the live output route from ingress to the IO consumer, and
`OutputPanel.evict_old_turns`. This spec deletes that path, so one display
path remains. It keeps `ArchiveParser(ResponseFlowEngine)` and the ORD
ordering and resource checks unchanged.

## Index and order

This spec is an index for three changes. Each child owns its own criteria.

| Order | Spec | Scope | Depends on |
| --- | --- | --- | --- |
| 1 | [Archive pre-turn capture](spec_archive_pre_turn_capture.md) (PTC) | Startup and early output becomes archived `status` entries; logged drop before capture | Completion plan row 4 prerequisite: pairing/boundaries and ORD archive gates pass (met, per the plan) |
| 2 | [Archive-only test migration](spec_archive_only_test_migration.md) (ATM) | The tests in the ATM-1 and ATM-2 tables move off `make_non_archive_app()` and `enabled = False` stubs, or are deleted as K2b. | PTC accepted, so migrated tests see the final startup behavior |
| 3 | This spec, AOD-1..AOD-4 | Production deletion, documents, and every other test change: the test lines in AOD-1 "Fix", AOD-1 "Test changes", AOD-2 "Fix", and AOD-3 "Fix" | PTC and ATM |

ATM lands before the deletion as its own change and reverts alone. Plan
row 4 states this order.

Split reason: PTC changes durable behavior and needs independent rollback;
ATM exceeds the 35-test threshold in `AGENTS.md` "Specs". The review-pass
limit applies across the three files.

## Scope and owners

In scope: the production sites in AOD-1, the route in AOD-2, the method in
AOD-3, and the documents in AOD-4.

Out of scope, with owners:

- Plan row P4 items (`_adj_anchors`, static preview branches,
  `mount_tool_block(parent_id)`) belong to the tool display cleanup spec.
- The `ingress is None` fallbacks in `IOService` (`_put_or_drop`,
  `_send_flush`, and the queue branch of `_handle_turn_abort`) run only in
  tests, because `HermesApp.__init__` always creates `_stream_ingress`
  (`app.py:633`). The `enabled` reads at `io.py:246`, `303`, and `361` belong
  to AOD-1, and AOD-1 "Test changes" covers the mock-app tests. The fallbacks
  themselves stay. Follow-up AOD-FU-1 records them.
- `OutputPanel.flush_live`, `LiveLineWidget`, and the per-panel
  `MessagePanel._response_engine` stay. AOD-2 removes their IO feed; other
  callers remain (`app.py:1832`, `transcript.py:1533`,
  `output_panel.py:670-698`). Follow-up AOD-FU-2 records the reachability
  question.

Concept owners: `docs/streaming-concept.md` I-1 "Archive path" already
describes the surviving path; the I-1 allowlist does not change.
`docs/concept.md` UX guarantee 8 exception (a) owns unloading of settled
views; AOD-3 moves the remaining turn-end call to that owner. Recommended
concept correction (not made here; needs user approval): I-1 "Archive path"
begins "In `windowed` output history", but OHM removed the modes; the
clause can say "In the archive display".

---

## AOD-1 — Remove `TranscriptService.enabled` and its branches

### Problem

`TranscriptService.__init__` sets `self.enabled = True`
(`hermes_cli/tui/services/transcript.py:187-188`), and no production code
sets it to False. The comment there names this follow-up. Every branch that
runs when `enabled` is False is reachable only from tests. The production
reads at `aa4d718f9fd` (78 lines; AOD-2 deletes lines 158 and 830 and AOD-3 deletes line 635 of `output_panel.py`, so AOD-1 edits 75):

| File | Lines |
| --- | --- |
| `hermes_cli/tui/services/transcript.py` | 188, 197, 288, 294, 360, 464, 535, 551, 714, 1051, 1057, 1063, 1068, 1081, 1228, 1235, 1309, 1567, 1628, 1657 |
| `hermes_cli/tui/services/tools.py` | 610, 626, 641, 884, 972, 995, 1107, 1498, 1728, 1762, 1781, 2012, 2015, 2053, 2336 |
| `hermes_cli/tui/services/io.py` | 85, 158, 243, 246, 303, 361 |
| `hermes_cli/tui/services/stream_ingress.py` | 302, 663, 739, 915, 941 |
| `hermes_cli/tui/widgets/output_panel.py` | 549, 576, 608, 635 |
| `hermes_cli/tui/app.py` | 1051, 1369, 1631, 2162 |
| `hermes_cli/tui/services/browse.py` | 200, 295, 472, 508 |
| `hermes_cli/tui/widgets/message_panel.py` | 424, 775 (line 830 goes with `MessagePanel.record_raw`, which AOD-2 deletes) |
| `cli.py` | 7329, 7351, 7379 |
| `hermes_cli/tui/services/bash_service.py` | 46, 109 |
| `hermes_cli/tui/widgets/bash_output_block.py` | 111, 130 |
| `hermes_cli/tui/widgets/overlays.py` | 785, 852 |
| `hermes_cli/tui/services/context_menu.py` | 218, 236 |
| `hermes_cli/tui/tool_panel/_core.py` | 643 |
| `hermes_cli/tui/services/sessions.py` | 75 |
| `hermes_cli/tui/services/commands.py` | 800 |
| `hermes_cli/tui/transcript/live.py` | 86 |
| `hermes_cli/tui/transcript/copy.py` | 100 |
| `hermes_cli/tui/browse_minimap.py` | 124 |

Source of the list: the OHM "Follow-up" grep, plus
`getattr(getattr(..., "_svc_transcript", None), "enabled", False)` reads
and `self.enabled` reads inside `transcript.py`. The OHM grep also matches
`linger_enabled` in `hermes_cli/gateway.py` and `hermes_cli/doctor.py`;
those are unrelated and stay.

### Fix

Apply the first matching rule to each line. `X` is the transcript service
expression on that line. Line numbers hold at `aa4d718f9fd`; if a line
differs on the implementation branch, the quoted pattern governs.
Indentation in snippets is illustrative; match the surrounding block.

| Rule | Form | Replacement |
| --- | --- | --- |
| R1 | `X.enabled is True` or `X.enabled` as one conjunct of `and` | Delete the conjunct. Keep every other conjunct, including `X is not None`. |
| R2 | `not X.enabled` or `X.enabled is not True` as one disjunct of `or` | Delete the disjunct. If it was the whole condition, delete the branch and its body. |
| R3 | `A if X.enabled else B` | `A`. |
| R4 | `getattr(getattr(app, "_svc_transcript", None), "enabled", False)` | `getattr(app, "_svc_transcript", None) is not None`. |
| R5 | `if X.enabled:` or `if X.enabled is True:` as the whole condition | Replace the `if` with its body, unindented, and delete the `else` branch with its body. If the body ends in `return`, `raise`, or `continue`, also delete the code after the `if` in the same block, because it ran only when `enabled` was False (for example `sessions.py:75`). |

Lines that need a specific result:

| Line | Result |
| --- | --- |
| `transcript.py:187-188` | Delete the comment and the attribute. |
| `transcript.py:197` | `self.ready = False` |
| `transcript.py:288` | `return (not self.ready or self.failed or ...)`, with the existing terms unchanged. |
| `transcript.py:714` | `if self.closed:` |
| `transcript.py:1051` | `if not ingress.drain(deadline):` |
| `transcript.py:1063` | `self.capture_started = True` |
| `transcript.py:1068-1070` | Delete the `if not self.enabled:` block. |
| `io.py:243` | `if ingress is not None and transcript.capture_started:` |
| `io.py` PTC-2 insertion | `if ingress is not None and transcript is not None:` |
| `stream_ingress.py:739-742` | Delete the `if not history.enabled:` block in `_record_gap`. |
| `tools.py:884` | `if history is None:` |
| `app.py:1051` | `self._run_startup()` without a condition. |
| `cli.py:7329` | `if getattr(_hermes_app, '_svc_transcript', None) is not None:` (R4 with the trailing `is True` removed; the classic CLI keeps its console recap because `_hermes_app` is `None` there). |
| `cli.py:7351` | `if service is None:` (the deleted `and` clause is always False in production). |
| `tests/tui/test_thinking_label_liveness.py:48` (line at `09dae3944b9`; the file postdates `aa4d718f9fd`) | Delete the `svc.app._svc_transcript.enabled = True` line (ATM keeps it until this task). |
| `transcript/live.py:86`, `transcript/copy.py:100` | `if service is None:` where the line has a `None` test; otherwise delete the branch (R2). |

`io.py:158` belongs to AOD-2.

### Test changes in the AOD-1 commit

Rule R1 flips every branch that tested `enabled is True`. A `MagicMock`
`_svc_transcript`, assigned or auto-created by a `MagicMock` app, failed
`enabled is True` before AOD-1 and passes every remaining term after it.
Examples: `consume_output` awaits `transcript.next_display()` on a mock, and
the recovery `continue` spins with no `await` (`io.py:85`, `210-221`);
`write_output`, `flush_output`, and `_handle_turn_abort` call mock
transcript methods instead of the queue (`io.py:246`, `303`, `361`);
`tests/tui/test_r3_vocab.py` calls `svc.open_reasoning("title")` on a
`MagicMock` app, and `tools.py:626` now returns early.

Candidate files: the output of
`git grep -lE "IOService" -- tests | xargs grep -l MagicMock`. At
`aa4d718f9fd` it lists 26 files. The targeted set includes them.

Reference run: the AOD-T4 targeted run. A changed test is a test whose body
gets a stub line, or that calls a helper that gets one.

AOD-T5 procedure:

1. Apply the AOD-1 production edits and the line results above.
2. Run the targeted set. A test that hits the 30-second `pytest-timeout`
   limit (`scripts/run_tests.sh`) counts as a failure.
3. For each failure that is new against the reference run:
   - If the test builds a `MagicMock` app or assigns a `MagicMock`
     `_svc_transcript`, set `app._svc_transcript = None`. At the
     `enabled is True` sites, a `None` transcript takes the branches that
     the mock took before AOD-1. At a truthy `enabled` read (for example
     `app.py:1631`), it does not; step 4 then shows a different result. If
     the test calls `write_output`, `flush_output`, or `_handle_turn_abort`,
     also set `app._stream_ingress = None`, as the tests of the
     `ingress is None` fallbacks already do. Make no other change.
   - Put a stub in the test body, or in a shared helper when every test
     that calls the helper is in the targeted set.
   - Any other new failure stops AOD-T5. Record a finding; the user decides
     before work continues.
4. Rerun every file that holds a changed test. Each changed test must have
   its reference-run result. If it does not, stop AOD-T5 as in step 3.
5. Write `specs/aod-verification/aod-1-test-changes.md`: one row per changed
   test with its `file::Class::test` ID, the first error line before the
   change (or "passed"), the stub lines added to its body or helper, and
   the result after the change.
6. Run the targeted set again. This run is the AOD-1-AC2 run.

### Acceptance criteria

- **AOD-1-AC1.** Precondition: AOD-1 applied. Action: run
  `test_no_transcript_enabled_flag`. Result: it finds no read or write of
  `enabled` on a transcript service in `hermes_cli/tui/` or `cli.py`.
  Failure: any match. Verification: single-test run; output in
  `specs/aod-verification/`.
- **AOD-1-AC2.** Precondition: AOD-1 applied. Action: the AOD-T5 step 6
  run. Result: no failure that is new against the AOD-T4 targeted run.
  Failure: a new failure. Verification: run log in
  `specs/aod-verification/`.
- **AOD-1-AC3.** Precondition: AOD-1 applied. Action:
  `git grep -nE "(_svc_transcript|transcript|history|service)\.enabled\b" -- tests/`.
  Result: no output. Failure: any match. Verification: output in
  `specs/aod-verification/`.
- **AOD-1-AC4.** Precondition: AOD-T5 complete. Action: read
  `specs/aod-verification/aod-1-test-changes.md`. Result: each changed test
  has its AOD-T4 result, and the AOD-1 commit changes no test line except
  the step 3 stub lines and the line results above.
  Failure: a missing row, a different result, or another test diff line.
  Verification: the file and `git show` of the AOD-1 commit.

### Tests (1)

- `test_no_transcript_enabled_flag` in `tests/tui/test_invariants.py` —
  scans production files for the OHM grep pattern and the R4 `getattr`
  form, excluding `linger_enabled`, and scans
  `hermes_cli/tui/services/transcript.py` for `self\.enabled\b`; asserts
  zero matches. Why: a second
  display path must not return through a new flag read.

---

## AOD-2 — Remove the live output route

### Problem

Ingress releases `assistant`, `flush`, and `turn-end` events during capture
(`stream_ingress.py:663`, `679-681`). Only events admitted without capture
reach the live route: `_project_one` stores them in `live_output` and
calls `IOService.apply_stream_output` (`stream_ingress.py:903-906`), which
queues a `LiveOutput` (`io.py:230-233`). The consumer then feeds the text
to `live_line`, `record_raw_output`, and the panel engine
(`io.py:162-179`). After PTC, capture is on whenever preflight succeeded,
so this route runs only in tests or before a successful preflight. In that
period PTC-2 already drops text with a log.

### Fix

In `hermes_cli/tui/services/stream_ingress.py`:

1. Delete the `LiveOutput` dataclass (lines 86-89, with its decorator).
2. Delete `self.live_output = {}` (line 172).
3. Delete the queue-full check in `_project_one` and its `candidate` local
   (lines 891-893).
4. Delete the `elif event.kind in ('assistant', 'flush'):` branch (lines
   903-906). These events carry no callback (`event()` default at line
   215), so they fall through and the `finally` block releases them.
5. In the `finally` block, replace lines 952-953 with
   `self._release(item)`.
6. Delete `consumed` (lines 971-974).
7. In shutdown (lines 1039-1041), use `stale = tuple(self.projection)` and
   delete `self.live_output.clear()`.

In `hermes_cli/tui/services/io.py`:

8. Delete `apply_stream_output` (lines 230-233).
9. In the consumer, delete the `LiveOutput` unwrap (lines 92-95), the
   `delivery` variable (line 79), and its `finally` release (lines
   223-226).
10. Replace lines 158-179 with:

    ```python
                            controller = getattr(panel, "history_window", None)
                            if controller is not None:
                                controller.schedule()
    ```

11. In the recovery handler (lines 210-221), delete the engine flush
    (lines 212-221) and keep `logger.exception(...)` and `continue`. Change
    its message to `"consume_output: chunk dispatch failed"`. The
    consumer no longer feeds an engine, so no engine state needs recovery.

12. After steps 1-11, delete `OutputPanel.record_raw_output`
    (`output_panel.py:230-233`) and `MessagePanel.record_raw`
    (`message_panel.py:826-832`). The only callers were `io.py:163` and
    `io.py:168` at `aa4d718f9fd`. Run `grep -rnE "\brecord_raw(_output)?\b" hermes_cli/ cli.py`
    first; delete only if it finds no caller. Record the output in the
    evidence. Production never wrote `MessagePanel._raw_text`, because
    `record_raw` returned early when `enabled` was True, so no behavior
    changes.

`OutputPanel._turn_raw_output` (assigned at `output_panel.py:97` and `:228`),
`OutputPanel.reset_turn_capture` (called at `app.py:1711`), and
`MessagePanel._raw_text` stay. Nothing writes them after step 12; follow-up
AOD-FU-3 records them.

Tests of the deleted consumer feed, changed in the same commit. After steps
8-12 the consumer's per-chunk work is `controller.schedule()` only. Each row
that says "Keep the name" keeps the mock-`IOService` harness
(`IOService.__new__` or `object.__new__(IOService)` on a `MagicMock` app),
asserts on `panel.history_window.schedule`, and sets in the test body each
of these that the test does not already set:

- `app._unmounting = False` and `app.is_mounted = True`; otherwise
  `consume_output` returns at `io.py:74-75`, because `MagicMock` attributes
  are truthy;
- `app._io_dropped_chunks_this_turn = 0`; otherwise the first-chunk check at
  `io.py:131` compares a `MagicMock` with `0` and raises `TypeError`;
- `app._anim_clock = None`, so `dispatch()` runs directly (`io.py:197-204`);
- `app._svc_transcript = None`, so AOD-1 does not change the test.

AOD-T1 records each test's baseline result first. A rewritten test must pass
at AOD-T3, also when it failed at baseline.

| Test | Change |
| --- | --- |
| `test_streaming_exception_sweep.py::TestH1IOServiceConsumeLoop::test_io_consume_continues_after_feed_error` | Set `panel.history_window.schedule.side_effect = [None, RuntimeError("boom"), None]` and drop the `engine.feed` mock. Set `app._output_panel = panel` in the test body: the fixture returns `panel` but does not assign it to the attribute read by the consumer (`io.py:157`). Assert `logger.exception` is called once and `schedule.call_count == 3`. Keep the name. |
| `test_streaming_exception_sweep.py::TestH1IOServiceConsumeLoop::test_io_consume_warns_on_engine_feed_exception`, `test_streaming_exception_sweep.py::TestH1IOServiceConsumeLoop::test_io_consume_does_not_reraise` | Delete. They assert the `engine.feed` warning format (`chunk_len=`, `head=`) that step 10 deletes. |
| `test_worker_exception_discipline.py::TestConsumeOutput::test_consume_output_continues_after_dispatch_exception` (lines 46-80) | Replace the `record_raw_output.side_effect` with `history_window.schedule.side_effect = [ValueError("boom"), None]`. Set `app.query_one = MagicMock(side_effect=NoMatches("no DOM"))`, because `io.py:141-149` catches only `NoMatches` on the first chunk of a turn. Assert `schedule.call_count >= 2`. Keep the name. |
| `test_aud_c_core_services.py:340` | Delete the `panel.record_raw_output = MagicMock()` stub line only. |
| `test_aud_h_services_resource.py:446` | Delete the comment line that names `record_raw_output`. |
| `test_aud_h_services_resource.py::test_yield_batching_does_not_drop_chunks` (about lines 535-590) | Replace `panel.live_line.feed` recording with `panel.history_window.schedule` recording. Assert 7 `schedule` calls for 7 chunks. Keep the name. |
| `test_aud4_st_fixes.py::test_m_st4_8_consume_output_has_recovery` (line 101) | Delete. It asserts `engine.flush` in the consumer source, which step 11 deletes. |
| `test_stream_ingress.py::test_live_output_keeps_its_charge_until_the_consumer_finishes` (line 323) | Deleted by ATM (K2b). Confirm that it is absent. |
| `test_typewriter.py::test_consume_output_uses_feed` (line 330) | Delete. It asserts `live_line.feed` through `write_output`, which no archive path does. |
| `test_integration.py::test_streaming_pipeline_ordering` (line 75) | Delete. It asserts `MessagePanel._raw_text` filled from the queue, which no production path does. Archive ordering coverage: PTC-1-AC2. |

Completeness rule: AOD-T1 writes `specs/aod-verification/feed-tests.txt` with
the output of
`git grep -nE "record_raw(_output)?\b|live_line\.feed|LiveOutput\b|apply_stream_output|engine\.(feed|flush)|\.consumed\(" -- tests/`
and marks each hit as covered by a row above or as unrelated, with a reason.
Source-inspection tests of `consume_output` (`inspect.getsource`) that name
only `on_streaming_start`, `on_streaming_end`, `status_compaction_progress`,
`agent_running`, `STREAMING`, or `REASONING` keep passing and need no change.
An unmarked hit blocks AOD-T3. Add its row to this table first: delete the
test if its subject is the deleted feed, and rewrite it on `schedule`
otherwise.

### Behavior table

| Event | Capture | Before | After |
| --- | --- | --- | --- |
| `assistant` | On | Released at admission | Unchanged |
| `assistant` | Off | Queued as `LiveOutput`; consumer feeds `live_line` | Released at projection; no display |
| `flush` | Off | `LiveOutput(None)`; consumer runs `flush_live` | Released at projection |
| Tool events | Either | Projected to callbacks | Unchanged |

### Acceptance criteria

- **AOD-2-AC1.** Precondition: an ingress whose transcript has
  `capture_started False`. Action: submit one `assistant` and one `flush`
  event and drain projection. Result: `_output_queue` stays empty and the
  ingress `payload_bytes` returns to its value before the submit. Failure:
  a queued item or retained bytes. Verification:
  `test_aod_2_uncaptured_stream_events_release_without_display`.
- **AOD-2-AC2.** Precondition: AOD-2 applied. Action:
  `git grep -nE "\blive_output\b|apply_stream_output|\bLiveOutput\b|\.consumed\(" -- hermes_cli/ cli.py tests/`.
  Result: no output. Failure: any match. Verification: output in
  `specs/aod-verification/`.
- **AOD-2-AC3.** Precondition: AOD-2 applied. Action: the targeted set in
  "Implementation order", plus the order-3 command in
  `specs/order-3-verification/SUMMARY.md` (the line that starts
  `scripts/run_tests.sh tests/cli/test_streaming_fixes.py`). Result: no
  failure that is new against the AOD-T1 baseline, apart from the tests that
  the AOD-2 table deletes and the two tests AOD-T2 adds for AOD-1 and AOD-3,
  which pass at AOD-T5 and AOD-T4. Failure: any other new failure.
  Verification: run logs in `specs/aod-verification/`.

### Tests (1)

- `test_aod_2_uncaptured_stream_events_release_without_display` — asserts
  AC1. Why: deleting the route must not leak ingress reservations or queue
  text that nobody reads.

---

## AOD-3 — Remove `OutputPanel.evict_old_turns`

### Problem

`evict_old_turns` (`hermes_cli/tui/widgets/output_panel.py:615-646`) calls
`history_window.schedule()` and returns when a window exists. The eviction
loop below runs only without a window: in tests, or before the archive
reader attaches. The archive window owns residency (`docs/concept.md` UX
guarantee 8, exception (a)). The only production caller is the turn-end
handler (`app.py:1735`).

### Fix

1. Delete `_MAX_TURNS`, `_EVICTION_THRESHOLD`, and `evict_old_turns`
   (`output_panel.py:615-646`).
2. Replace `output.evict_old_turns()` and its comment at
   `app.py:1733-1735` with:

   ```python
                   window = output.history_window
                   if window is not None:
                       window.schedule()
   ```

3. Change the `lifecycle_hooks.py:22` comment and
   `skills/tui-development/references/patterns.md:1348` to name
   `flush_live` only.
4. In `tests/tui/test_tdb_ei_fixes.py`, delete the `evict_old_turns` mention
   in the module docstring (line 10).

Tests of the deleted method, changed in the same commit:

| Test | Change |
| --- | --- |
| `test_output_panel.py::test_evict_old_turns_no_eviction_under_threshold`, `::test_evict_old_turns_removes_beyond_threshold` | Deleted by ATM (K2b). Confirm that they are absent. Residency coverage: `test_transcript_window.py::test_standalone_output_obeys_history_bounds`. |
| `test_message_panel_order_layout.py:338-358` | Deleted by ATM (K2b). Confirm that it is absent. |
| `test_tdb_ei_fixes.py::test_evict_old_turns_calls_engine_teardown` | Delete. `transcript.py:1533-1535` keeps engine teardown on unload. |
| `test_war_cascade.py::test_war3_evict_deferred` | Delete. It asserts a deferred call that production does not make (`app.py:1735` calls directly); record its baseline result. |
| `test_war_cascade.py` line 119 | Delete the `output.evict_old_turns = MagicMock()` line. Line 165 sits inside `test_war3_evict_deferred`, which the row above deletes. |

### Acceptance criteria

- **AOD-3-AC1.** Precondition: a mounted archive app with an attached
  history window. Action: set `agent_running` True, then False. Result:
  `history_window.schedule`, replaced by a Mock after mount, has a call count
  that rises by exactly one across the `agent_running` True to False
  transition, after `await pilot.pause()` before and after, with the IO
  consumer idle and `TranscriptService._apply_display_notification`
  (`transcript.py:637-642`, which also calls `schedule()` on a writer commit)
  stubbed to a no-op; if another caller raises the count, the test stubs
  that caller by name and records it in the evidence;
  `OutputPanel` has no `evict_old_turns` attribute. Failure:
  either is false. Verification:
  `test_aod_3_turn_end_schedules_history_window`.
- **AOD-3-AC2.** Action: `git grep -nE "evict_old_turns|_EVICTION_THRESHOLD" -- hermes_cli/ cli.py tests/ skills/`.
  Result: matches only in `skills/tui-development/references/changelog.md`,
  `entrypoint-history.md`, and a dated `## Changelog` entry in
  `skills/tui-development/SKILL.md`, which record history, and the required
  absence assertion in `test_archive_only_display.py` (user-approved scan
  exception, 2026-10-19). No match in `tests/tui/test_tdb_ei_fixes.py`.
  Failure: any other match. Verification: output in `specs/aod-verification/`.

### Tests (1)

- `test_aod_3_turn_end_schedules_history_window` — asserts AC1. Why: the
  archive window is the only residency owner; the turn end must still ask
  it to reconcile.

---

## AOD-4 — Documents and owners

### Fix

1. In `specs/spec_output_history_single_mode.md`, "Follow-up": add one
   line that names this spec as the owner. This is an editorial pointer;
   OHM approval and evidence stay.
2. In `skills/tui-development/references/output-history.md:228`, delete the
   `LiveOutput` sentence; add a dated `## Changelog` entry in
   `skills/tui-development/SKILL.md` that names the removed route.
3. Update the completion plan row P3 and the handover "Drafting state" at
   each lifecycle transition, per the handover maintenance rule.

### Acceptance criteria

- **AOD-4-AC1.** Action: `git grep -nE "make_non_archive_app|\bLiveOutput\b|apply_stream_output" -- docs/ skills/ AGENTS.md specs/spec_output_history_single_mode.md`.
  Result: matches only in history records (`changelog.md`,
  `entrypoint-history.md`, and the new dated `## Changelog` entry in
  `skills/tui-development/SKILL.md`) and in the OHM sections that describe its
  own implemented steps and its "Follow-up" (`spec_output_history_single_mode.md`
  lines 253, 318, and 325-335 at HEAD). Failure: a match that describes current behavior.
  Verification: output in `specs/aod-verification/`.

---

## Follow-ups (not in this spec)

| ID | Item and evidence | Disposition |
| --- | --- | --- |
| AOD-FU-1 | `IOService` fallbacks for `ingress is None` (`io.py:258-290`, `311-344`, `368-377`) run only in tests; production always creates `_stream_ingress` (`app.py:633`). Tests that use them: `test_io_service.py`, `test_io_service_queue_overflow.py`, `test_streaming_io_hardening.py`, `test_aud4_al_fixes.py`, `test_aud2_st_streaming_tools.py:906-911`, and the invariant `test_call_soon_threadsafe_put_banned` text. | Needs a user request. |
| AOD-FU-2 | After AOD-2, nothing in IO feeds `MessagePanel._response_engine`, `LiveLineWidget`, or the `flush_live` partial-buffer commit (`output_panel.py:670-698`). Other callers remain (`app.py:1832`, `transcript.py:1533`). Reachability on the archive path is not established. | Investigate before any deletion; candidate for the tool display cleanup spec or a new spec. |
| AOD-FU-3 | After AOD-2 step 12, nothing writes `OutputPanel._turn_raw_output` (assigned at `output_panel.py:97`, reset at `:228` by `reset_turn_capture`, called at `app.py:1711`) or `MessagePanel._raw_text` (`raw_response_text`, `message_panel.py:834`). Callers of `reset_turn_capture` and `raw_response_text` remain. | Needs a user request; delete with their callers. |
| AOD-FU-4 | After AOD-1, `StreamIngress.wait_projection` (`stream_ingress.py:990`) has no production caller; `transcript.py:303` and `:1051` were the callers. Tests still call it (`test_output_panel.py:140`, `test_transcript_panel_integration.py:32`). | Needs a user request; delete with its test callers. |

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| AOD-T0 | PTC, ATM | None | Implement and accept the two child specs in index order. | complete | Child spec evidence tables. | PTC accepted. ATM accepted: AC1..AC4 pass (662 tests, 192 classified rows, 2026-10-17). See `aod-verification/test-migration.md`. |
| AOD-T1 | Baseline for AOD-2-AC3 | AOD-T0 | No production or test change; write `specs/aod-verification/feed-tests.txt` (AOD-2 completeness rule). | complete | Targeted set below, once; record failures by test ID. | 2026-10-17 at `56a7f7e57e8`: 79 files; 1756 passed, 140 failed, 7 errors, 16 skipped (`aod-t1-baseline.log/.xml`, `aod-t1-baseline-results.json`). A rerun of the 48 failing files: 133 of 147 fail again, 4 more fail (flaky or order-dependent). Baseline failure set = union, 151 IDs in `aod-t1-known-failures.json`. File lists: `aod-targeted.txt`; `feed-tests.txt` has 106 hits; `test_archive_only_display.py` does not exist yet. |
| AOD-T2 | AOD-1-AC1, AOD-2-AC1, AOD-3-AC1 | AOD-T1 | Add `test_aod_2_...`, `test_aod_3_...`, `test_no_transcript_enabled_flag`; confirm each fails before its fix. | complete | Single-test runs; expected failures. | Renewal: both removal regressions fail at `370b5d19463^`; historical `aod-t3t4.xml` records the failing flag gate. `renewal-20261019/pre-removal-regressions.log` retains the renewed failures. |
| AOD-T3 | AOD-2-AC1..AC3 | AOD-T2 | AOD-2 steps 1-12 and its test table. | complete | `test_aod_2_...` and the rewritten table tests pass; AC2 grep empty; targeted set has no new failure against AOD-T1 (AOD-2-AC3). | `370b5d19463`; historical comparison and renewed focused/static results are in `renewal-20261019/SUMMARY.md`. Corrected-tree comparison remains AOD-T5-owned. |
| AOD-T4 | AOD-3-AC1..AC2 | AOD-T3 | AOD-3 steps 1-4 and its test table. | complete | `test_aod_3_...` passes; AC2 grep as stated; targeted set has no new failure against the AOD-T3 run, apart from the tests the AOD-3 table deletes. | `370b5d19463`; historical comparison and renewed focused/static results are in `renewal-20261019/SUMMARY.md`. Corrected-tree comparison remains AOD-T5-owned. |
| AOD-T5 | AOD-1-AC1..AC4 | AOD-T4 | AOD-1 rules, line results, and "Test changes", in one commit. | complete | `test_no_transcript_enabled_flag` passes; step 6 run has no new failure against the AOD-T4 run. | `65e237df36c` commits AOD-1 source and permitted stubs; `9f7d6a0fc80` commits the invariant. All 82 files have results, no new failure or missing reference identity. See `aod-verification/profile-20261019/SUMMARY.md` for incremental scope and retained failures/skips. |
| AOD-T6 | AOD-4-AC1 | AOD-T5 | AOD-4 documents. | complete | AC1 grep. | OHM owner pointer and skill route corrected; `profile-20261019/document-scan.txt` has only permitted history and OHM matches. |
| AOD-T7 | Plan row P3 | AOD-T6 | No change. | complete | Real PTY: rerun PTC-1-AC5 and the ORD tmux procedure at the final revision. | `profile-20261019/ptc/live-result.json` passes; ORD has 67 header captures and zero violations. All 32 source/test hashes match the tested tree and source commit. |

AOD-2 precedes AOD-1 because AOD-2 deletes `io.py:158` and the
non-capture projection branch; AOD-1 then removes the remaining reads.

Targeted set (per `.claude/CLAUDE.md` "Testing"): `test_stream_ingress.py`,
`test_io_service.py`, `test_io_service_queue_overflow.py`,
`test_streaming_exception_sweep.py`, `test_worker_exception_discipline.py`,
`test_aud_c_core_services.py`, `test_war_cascade.py`, `test_tdb_ei_fixes.py`,
`test_output_panel.py`, `test_message_panel_order_layout.py`,
`test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`,
`test_tool_mount_order.py`, `test_integration.py`, `test_aud4_st_fixes.py`,
`test_aud_h_services_resource.py`, `test_r3_vocab.py`, `test_streaming_perf.py`,
`test_stream_flush_cadence.py`, `test_streaming_response.py`,
`test_typewriter.py`, `test_app_services_iv.py`, `test_app_services_v.py`,
`test_services_wiring.py`, the `test_transcript_*.py` files, the files in ATM-1
and ATM-2, the AOD-1 candidate files,
`test_thinking_label_liveness.py`,
`test_archive_pre_turn_capture.py`, `test_archive_only_display.py`, and
`test_invariants.py`. Also run `ruff check --select=F841,F821,F811 hermes_cli/tui/`
and `vulture hermes_cli/tui/ --min-confidence 80`; record new hits.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| AOD-1-AC1 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `profile-20261019/comparison.json`: `test_no_transcript_enabled_flag` passes. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-1-AC2 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `profile-20261019/comparison.json`: all 82 files have results; no new failure or missing reference identity. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-1-AC3 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `profile-20261019/static-checks.json`: transcript-enabled test scan is empty. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-1-AC4 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `65e237df36c`; `profile-20261019/changed-tests-check.json`: 50 mapped nodes pass. `test-diff-check.json`: 44 permitted additions and the approved thinking-label deletion. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-2-AC1 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `profile-20261019/comparison.json`: uncaptured-stream regression passes; retained renewal focused evidence agrees. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-2-AC2 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `renewal-20261019/aod2-route.txt`: empty route scan. Runtime hashes match the accepted source. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-2-AC3 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `renewal-20261019/historical-comparison.json` retains the T1 comparison; `profile-20261019/comparison.json` completes corrected-tree comparison without a new failure. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-3-AC1 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `profile-20261019/comparison.json`: turn-end residency regression passes. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-3-AC2 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `renewal-20261019/aod3-residency.txt` and `capacity-20261019/static-checks.json`: only permitted historical records and absence assertion. Runtime hashes match. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |
| AOD-4-AC1 | passed | `65e237df36c`; 32 tested source/test hashes match committed blobs | Linux; Python 3.11.13; repository venv | Retained renewal checks plus approved serial continuation, document scan, and terminal renewal | `profile-20261019/document-scan.txt`: only permitted history and OHM follow-up matches. | See `profile-20261019/SUMMARY.md` for incremental scope, retained failures/skips, and unverified checks. |

## Rollout and recovery

No durable data or schema changes; PTC owns the only durable effect. The
deletion removes a path that production never selects. Rollback: revert the
AOD commits in reverse task order; the child specs roll back on their own.

## Open decisions

None before approval. D1 (owner of the mock-`IOService` test changes) is
closed: on 2026-10-17 the user accepted the recommendation, and AOD-1 "Test
changes" owns them. ATM K3 findings and AOD-T5 stops, if any, need user
decisions during implementation.

---

## Change control

Follows the "Change control" section of `docs/spec-template.md`.

---

## Test file layout

```python
# tests/tui/test_archive_only_display.py

class TestLiveRouteRemoved: ...     # AOD-2, 1 test
class TestTurnEndResidency: ...     # AOD-3, 1 test
# tests/tui/test_invariants.py: test_no_transcript_enabled_flag (AOD-1)
# Total: 3 tests
```

## Execution renewal and handover — 2026-10-19

AOD remains APPROVED with partial implementation and acceptance. PTC and
ATM are implemented and accepted. `370b5d19463` already contains AOD-2,
AOD-3, and their regressions. Renewed pre-removal checks fail as expected;
the pending source passes all three focused acceptance regressions. The
historical T3/T4 comparison adds only the expected red flag invariant.

The source base is `65ba1e23ba0`. Eighteen production and ten test files
remain uncommitted. This session changes eight test files, adding 44
permitted transcript-null stub lines for 50 parameterized nodes. All 50
nodes pass focused checks. No production file changes during this session.

AOD-T5 is blocked on approval for a third AOD targeted selection. The user
instead requests: "handover for next agent unless there's a good reason
not to". The completed 82-file discovery predates the last two stubs and
is not corrected-tree acceptance. It records 1,867 passed, 113 failed,
15 errors, and 16 opt-in benchmark skips. Eight integration setup timeouts
pass in isolation. The spacing failure reproduces on HEAD and pending
source. Corrected consumer files have 42 passes, five reference failures,
and no added failure. No spacing or paging fix occurs.

The user approves the AOD-3-AC2 absence-assertion exception and authorizes
diagnosis and continuation after the spacing finding on 2026-10-19. Those
decisions do not approve the third AOD selection. The earlier reference
and pending discovery runs remain interrupted evidence.

[`renewal-20261019/SUMMARY.md`](aod-verification/renewal-20261019/SUMMARY.md)
owns exact commands, node comparisons, watchdog details, terminal results,
and the resume procedure. `handover-source-manifest.json` records the
pending source and test hashes. All runtime hashes match the renewed PTC
and ORD checks. AOD-T7 still requires reconciliation against the accepted
AOD-T5 tree. AOD-4 documents remain pending.

The canonical handover, completion plan, TUI skill, and memory pointers
record the handover. No third AOD selection, fourth THQ combined selection,
AOD source commit, THQ-D2 renewal, THS implementation, or push occurs.

## Third selection checkpoint — 2026-10-19

The user approves the third selection with low priority and CPU/memory
limits. It stops at a new circular-import collection error after 16 of 82
file invocations: 361 passed, 17 reference failures, and one collection
error. The remaining 66 files and 18 uncollected nodes remain unverified.
All 28 source/test hashes match the handover. AOD-T5 step 3 requires the
user to decide before further runtime work. No source commit occurs.
[The third-selection summary](aod-verification/serial-20261019/SUMMARY.md)
owns commands, limits, failure details, and the next decision. Earlier
statements that the third run lacks approval are historical. AOD-T6 and
AOD-T7 remain pending; THQ-D2 does not resume and THS stays unstarted.


### Approved continuation — 2026-10-19

The user says “approve and continue” for diagnosis of the import failure
and continuation of the remaining 66 files. AOD-T5 resumes at file 17
under the existing resource limits. The runner stops for another new
failure or an infrastructure failure. File 16 remains a collection error;
its 18 nodes do not count as verified. No production repair or import
preload occurs.

Import probes reproduce the cycle on the unchanged HEAD modules:
`widgets.prose` first fails; `widgets.renderers` first succeeds. The
compatibility re-export in `renderers.py:1369` imports the partially
initialized `prose.py`. Earlier combined collection supplies a successful
import order. This finding remains outside the AOD deletion scope.

Continuation evidence lives in
`aod-verification/continuation-20261019/`. AOD-T6 and AOD-T7 remain pending
until AOD-T5 has sufficient acceptance evidence.


### Import repair execution — 2026-10-19

The user clarifies: “oh i meant for u to fix the import error”. The
continuation controller pauses while its current file service finishes.
The repair is a separate prerequisite to AOD-T5 acceptance.

| Task ID | Owning criterion | Depends on | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| AOD-IMP1 | Fresh-file collection and compatible class imports | None | Defer the two prose compatibility exports in `widgets/renderers.py`, using the package's PEP 562 lazy-export convention. | complete | Fresh processes import prose first and renderers first, with identical exported classes; unknown names raise `AttributeError`. |
| AOD-IMP2 | AOD-IMP1 verification | AOD-IMP1 | Add fresh-process import regressions and run file 16; resume remaining files. | complete | Regression fails before repair and passes after; file 16 collects all 18 existing tests; preserve reference failures. |

`docs/streaming-concept.md` I-1 owns the prose write boundary. The repair
changes import initialization only and adds no prose writer. Full repository
and whole-directory TUI suites remain excluded under project policy.
Existing terminal evidence predates this production repair and needs
reconciliation before AOD-T7 can pass.


Import repair checkpoint: the fresh-process baseline has one failure
(prose first) and one pass. The corrected single regression passes. The
final bounded run has 20 passes: both import orders and all 18 tests in
file 16. Evidence: `import-baseline.xml`, `import-single.xml`, and
`import-final.xml` in the continuation directory. No test is skipped in
these runs. The continuation resumes; its file-18 worker started before
the repair, so that invocation does not establish post-repair coverage.

The full repository and whole-directory TUI commands do not run because
project policy requires targeted TUI files. Existing best-effort catches
in `widgets/renderers.py` remain unchanged; the repair adds no catch.
The canonical TUI skill records the import rule. Link checks pass. Memory
updates are skipped: the repair, cause, and verification have tracked
owners, with no new external constraint or lasting user preference.


Continuation checkpoint: file 27 (`test_invariants.py`) passes. File 32
stops on the same-content spacing node. Its assertion matches the
retained `renewal-20261019/spacing-reference.xml` HEAD reproduction. The
existing approval for diagnosis and continuation after that finding
applies. `supplemental-reference.json` records that single reference gap;
it does not excuse another failure. Continue from file 33 without
rerunning files 17–32.


### Spacing repair execution — 2026-10-19

The user says “fix spacing”. The continuation controller pauses after
starting file 33. The recorded file-32 baseline fails the same-content
spacing assertion; its other ten tests pass.

| Task ID | Owning criterion | Depends on | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| AOD-SP1 | Consecutive same-type blocks have no inserted spacer | None | Keep the bootstrap spacer immediately before the empty response block when another same-type block arrives. Preserve different-type gaps and mount acknowledgements. | complete | Parameterized mounted regression covers empty and populated prose, with two same-type blocks adjacent. Different-type test retains its gap. |
| AOD-SP2 | AOD-SP1 verification | AOD-SP1 | Run the regression alone, then its file once; resume from file 34. | complete | No new failure against the recorded file-32 baseline. Record all retained failures, skips, and production source phases. |

`docs/concept.md` “Multi-block rhythm” owns CSS spacing between real tool
blocks; this repair changes only the extra inserted bootstrap spacer.
“Independent tool blocks” owns direct children and admission order. The
repair keeps both blocks as direct children in their original order.
`docs/streaming-concept.md` I-1 keeps prose writes in the existing owner.
The populated-prose test uses the existing `write_with_source` API to
record text even when the archive placeholder has no layout width.


Spacing checkpoint: the expanded regression baseline has one failure
(empty prose) and one pass (populated prose). The corrected empty-prose
case passes alone. The full layout file is the final verification run;
its XML retains the complete result. The repair adds no exception handler.
Existing best-effort exception handlers in `message_panel.py` remain
unchanged. No concept change or dependency change occurs.


Spacing final: `spacing-final.xml` records 12 passed, zero failed, zero
skipped. The original regression becomes two parameterized cases; the
comparison records the superseded reference identity. File 32 uses this
post-repair result. The controller resumes at file 34 after retaining the
already-finished file-33 invocation. `repair-source.json` records both
repair hashes and which files precede each change. AOD-T7 terminal
evidence predates the spacing repair; its old source match is stale.


### Continuation stop — 2026-10-19

Both requested repairs pass their final checks. The combined evidence
reaches 35/82 files: 924 passed, 28 failed, four errors, one skipped.
`test_output_panel.py::test_queue_backpressure_does_not_crash` adds a
real-app `CapacityError` during parser completion at teardown. The
reference passes this node. AOD-T5 stops before file 36 under step 3;
47 files remain unverified. The user decision for this new failure is
pending. No capacity repair or rerun occurs. The continuation
[summary](aod-verification/continuation-20261019/SUMMARY.md) owns the
comparison, source phases, limits, repair checks, and skipped checks.

### Approved capacity repair and continuation — 2026-10-19

The user grants approval to fix the teardown capacity failure and continue
the remaining 47 files. This resolves the previous AOD-T5 step 3 decision.
The existing selection, test timeouts, and reference results stay in force.

| Task ID | Owner | Depends on | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| AOD-C1 | AOD-T5 stopped capacity finding | None | Diagnose and repair parser capacity failure during shutdown. | complete | Preserve baseline failure; deterministic regression passes; admitted raw output survives; writer closes and releases owned reservations. |
| AOD-C2 | AOD-1-AC2 | AOD-C1 | Resume files 36–82 serially under the existing resource limits. | complete | Compare each result with AOD-T4; stop for other new failures under step 3. |

Evidence: `aod-verification/capacity-20261019/`. Full repository and whole
TUI-directory runs are excluded by project policy. Existing earlier
verification does not establish coverage after this repair. No deployment
or durable format changes apply. Reverting the isolated repair restores
the previous shutdown behavior without changing archived data.

AOD-C1 checkpoint: the unchanged affected files have 30 passes and the
reported teardown capacity failure (`capacity-20261019/baseline.xml`). The
first new fixture did not force entry allocation; its corrected version
reproduces the metadata failure (`regression-corrected.xml`). The repaired
regression passes (`regression-after.xml`): raw source and recovery ranges
remain, the capture is interrupted, the writer stops, and workspace/cache
reservations release. Production catches only shutdown `CapacityError` for
this recovery; other unexpected projection failures still propagate.

AOD-C1 verification: `capacity-20261019/final.xml` records 34 passed,
zero failures, and zero skips. It covers both affected files, the existing
deadline shutdown regression, and the exception-handling invariant. The
canonical TUI skill records the fixture and shutdown rule; `agents-links
check` and `git diff --check` pass. AOD-C2 starts at file 36 with the prior
reference, watchdog, and resource ceilings.

Repair checkpoint: `1b60bea25c1` commits AOD-C1 source, regression, canonical
skill update, and repair evidence. The earlier AOD edits stay uncommitted.
No source changes follow the 34 passing checks. AOD-C2 remains in progress.

AOD-C2 stop: files 36–73 finish. The aggregate records 1,715 passed,
79 failed, four errors, and 17 skipped; every expected reference identity
through file 73 is present. The new failure is
`test_transcript_sessions.py::test_failed_resume_preserves_current_reading_state`.
Its reference passes. Importing the CLI raises `SystemExit: 1` after
`FileNotFoundError: Profile 'aod_watchdog' does not exist`. The likely cause
is the CLI reading pytest's `-p aod_watchdog` option as a profile override.
No isolated rerun or new repair follows the stop. Files 74–82 are unverified.

The proposed next action needs the user's AOD-T5 step 3 decision: load the
watchdog through `PYTEST_PLUGINS=aod_watchdog`, remove its `-p` argument,
rerun file 73, then resume files 74–82. This changes the verification
invocation only; it preserves both watchdog and test timeouts. The cause
and proposed correction remain unverified. AOD-T6 and AOD-T7 stay pending;
THQ-D2 stays paused and THS stays unstarted. Nothing is pushed.

All 32 recorded source/test hashes remain unchanged after the repair.
`capacity-20261019/changed-tests-check.json` records all 50 mapped stub
nodes passing. Five repair XML files receive an evidence-only correction:
hostname redaction now uses `host`, because raw angle brackets made their
XML attributes invalid. XML parsing passes; the recorded test results stay
unchanged. See the capacity [summary](aod-verification/capacity-20261019/SUMMARY.md).

### Approved watchdog loading correction — 2026-10-19

The user approves loading the watchdog through `PYTEST_PLUGINS`, rerunning
file 73, and continuing files 74–82. The correction changes only the
verification invocation. The 30-second test timeout, 45-second watchdog,
reference comparison, and resource limits remain. Original failure
evidence stays in `capacity-20261019/`; corrected evidence goes to
`profile-20261019/`. AOD-C2 is in progress. Success requires no new failure
or missing reference identity. Another new failure stops under step 3.
AOD-T6 and AOD-T7 follow only after this gate passes.

Watchdog correction checkpoint: file 73 passes with environment plugin
loading. Files 74–82 finish. `profile-20261019/comparison.json` records
1,893 passes, 99 reference failures, four reference errors, and 17 skips.
No new failure or missing reference identity remains. Four retained
watchdog results belong to the earlier selection; this run adds none.
All 32 recorded source/test hashes match. AOD-C2 is complete. This remains
incremental evidence across repairs, not one fresh run of all 82 files.
AOD-T6 updates the OHM pointer and removes the obsolete skill route.
AOD-T7 terminal renewal is in progress.

Completion checkpoint — 2026-10-19: AOD-T5, AOD-T6, and AOD-T7 are
complete. The user-approved harness correction removes the file-73
profile failure. All 50 mapped stub nodes pass; the source commit adds
only the 44 permitted stub lines and deletes the approved thinking-label
flag assignment. The invariant has its separate AOD-T2 commit. PTC and
ORD terminal checks pass against identical committed runtime hashes.
The [completion report](aod-verification/profile-20261019/SUMMARY.md) owns
commands, counts, baseline failures, skips, and incremental evidence limits.
No full suite or real-provider check runs. THQ-D2 stays paused and THS
stays unstarted. Nothing is pushed.
