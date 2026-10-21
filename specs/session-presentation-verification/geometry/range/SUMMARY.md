# Range geometry implementation evidence

SPR-T4 passes TG-AC2 through TG-AC4 on 2026-10-21. The
[renewal section](#tg-ac4-renewal-and-owner-and-pty-checks-2026-10-21) owns
the current evidence. A fresh 16-run sample passes the amended TG-AC4 rule:
the candidate median run maximum is **+0.719 ms** over baseline, and the
largest run maximum is **38.850 ms**. The owner selection has two unchanged
baseline failures and two setup-timeout flakes. All four PTY settings pass.
The TG-2 runtime is committed as `2f2de081610`.

Startup, series integration, recovery, clean-checkout checks, real
providers, the separate 33 ms paint gate, the SPR-T3 spacer state, the two
baseline continuity failures, and the extra 100×32 resize remain
unverified or open. Sections below the scope section are historical.

## Scope and owners

The [series plan](../../../2026-10-20-session-presentation-index.md#implementation-order)
owns SPR-T4. The [range contract](../../../2026-10-20-transcript-geometry-range-spec.md)
owns TG-AC2 through TG-AC4. Work starts at `c79cc1a380b` on `dev`.
`docs/output-history-b.md`, Owners and behavior, owns pending-worker charges;
`docs/streaming-concept.md`, I-4, owns virtual-size correctness.
`docs/motion-concept.md`, M-3 and M-9, retains its DRAFT status.
The existing mount-order contract and anchor owner stay unchanged.

`GeometryTable`, `GeometryBlock`, and `GeometrySlot` hold applied estimates.
The window owns descriptor-only preparation, charged inputs, pass-end
corrections, weighted scrollbar mapping, and drag deferral.
`ReasoningRegions.valid_root` gives both callers one existing SR-1 rejection
rule. No source migration, dependency, provider request, or concept changes.

## Functional evidence

The fresh baseline passes 87 tests: 22 hint cases and 65 window cases.
The first launcher fails before pytest because systemd uses another working
directory. The corrected launcher sets `WorkingDirectory` explicitly.

The discovery selection records 336 passed, eight failed, and zero skips.
Two match the earlier continuity baseline. Six are new: two integration
cases, one reasoning-lookup cancellation case, and three query-scaling cases.
All six repairs pass individually before the final selection. The new range
cases also run individually between discovery and verification.

The second nine-target owner selection ends with **341 passed, three
failed, zero errors, and zero skips**. It covers geometry, store, window,
anchor, panel integration, frame continuity, session rendering, query
scaling, and the startup-cycle import check. All 45 geometry cases pass at
that revision, and all 31 query-scaling cases pass with unchanged thresholds.
Source hashes match before and after; every memory-event counter is zero.

One failure remains new: `test_regression_user_scroll_during_history_pass_is_kept`
observes row 22 instead of row 10. It also fails alone at row 12 instead
of row 11. Both diagnostic traces pass and change timing; they do not prove
the original mismatch's cause. Their five traced extent calls belong to
foreground reconciliation, so the trace does not support the suspected
optional-caller fixture conflict.

A passing case also logs an invalid geometry hint key for an unpublished
entry. Two added regressions then fail before repair. The unpublished case
raises `ValueError: Invalid geometry hint key`. The controlled mid-pass
unpin case loses its displayed source, from entry 156 to entry 136.
Both new regressions and the original integration node pass after repair.
The unpublished case also proves that publication later creates the valid
revision-1 slot. A final three-node confirmation passes with matching
current source hashes and zero skips.

The geometry file contains 47 cases: 22 hint cases, 23 planned range
cases, and two implementation regressions. All 47 pass in the approved
third selection. The second selection remains historical evidence. The full repository
and full TUI suites do not run under the project's targeted TUI rule.

The two known baseline failures are:

- `test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]`:
  `assert located_reads` fails. Its cause remains unverified.
- `test_reasoning_region_commit_preserves_children_controls_and_live_tool`:
  `assert child_ids` fails. The test expects children under an entry view;
  the rendering tree uses passive regions. That explanation does not repair it.

### Fresh-process resume

The shared generator warms 100- and 10,000-entry synthetic archives.
A new Python process then uses the real resume path at the same profile.
The task-local preparation guard rejects every body read from preparation.
Mounted views can read bodies; those counts are separate from preparation.
SQL counts and source hashes remain in [verified.json](verified.json).

| Archive | Slots | Exact unmounted warm hits | Equal-logical-row layout matches | Preparation descriptor / hint / root calls |
| --- | --- | --- | --- | --- |
| Warm 100 | 100 | 58 | 38 | 4 / 4 / 13 |
| Warm 10,000 | 10,000 | 103 | 48 | 313 / 313 / 1,250 |
| All hints deleted | 100 | 0 | 48 | 4 / 4 / 13 |

The no-hints case holds a real write, unmounts a measured slot, and proves
that preparation uses the no-hint formula before that write returns.
The 48 layout matches come from mounted measurements after resume.
Source records, selected revisions, segments, and ranges stay equal across
resume and browsing. Empty capture receipts and selection metadata belong
to resume lifecycle and stay outside that source comparison.

The estimate oracle covers prepared, unprepared, mixed, stale, refused,
and held values; partial hints; root and own collapse; and rapid reversals.
Capacity refusal stops before a read. Held blocks retain their values and
charges until marked stale. Region titles and gaps stay outside totals.

## Native terminal and painted rows

All four renewed settings pass at 80×24 and 160×48, with effects off and on.
Native wheel, keyboard, stationary thumb, and moving thumb events cover
185 eligible navigation paints. Every eligible marker stays on its expected
row after accepted movement. The source-byte anchors resolve without the
same-entry header fallback in these cases.

Each setting holds a real hint read and a real body read during input.
A real hint write stays held through the case. Pinned resize, output focus,
and complete final source bytes pass in every setting. Width resize uses
80×24 ↔ 160×48. Source and harness hashes match before and after.

[Native frames](native-frames.jsonl.gz) retain all 1,410 paints and 6,236
ordered events, including cells and source offsets.
[Mounted frames](mounted-frames.jsonl.gz) retain 201 paints and 1,231 events
from the wheel, keyboard, scrollbar, and resize cases before the final two
repairs. That mounted archive is historical and needs renewal. These compressed
JSON Lines records add `case` and `kind` around each original record.
Raw terminal bytes, synthetic homes, XML, and complete logs remain local.
The [PTY probe](pty_probe.py) reproduces the terminal procedure.

An extra 100×32 resize updates app size but leaves the output panel at
80×19 without a pane resize event. App code matches the baseline.
`HermesApp` and Textual 8.2.8 both use `_resize_timer`; causation remains
unverified. SPR-T6 owns this extra resize investigation.

## Timing comparison

Three fresh, uninstrumented THQ-D14 cases pass p95 and shutdown, with zero
skips. The largest gap is **40.792421001242474 ms**, below the raw pre-code
baseline of **43.09423398808576 ms**. The separate 33 ms gate remains open.
The workload, measurement interval, timeout, and thresholds stay unchanged.

| Run | Two cycle p95 values, ms | Largest frame gap, ms |
| --- | --- | --- |
| 1 | 244.382 / 266.553 | 38.611 |
| 2 | 237.338 / 240.368 | 35.641 |
| 3 | 255.657 / 256.379 | 40.792 |

The comparison uses `gap-corrected-1/` through `gap-corrected-3/`.
Each run records matching source hashes and zero memory-limit events.
The [pre-code baseline](../scroll-baseline/SUMMARY.md) owns its three runs.
The unchanged-page scroll jump does not reproduce there.

### Failures and corrections retained

Full geometry passes initially advance pages without navigation. A causal
trace observes only one active pass. `_reconcile_slot_inputs` now retains
the selected page and request, applies totals, and uses existing guarded
restoration. It reads no descriptor page. An input schedules only from its
affected slots. Rapid root and measurement reversals compare the latest
pending value, so earlier matching values cannot discard the reversal.

Cancellation fixtures now isolate their own caller because preparation
shares root lookups. Fixtures settle optional work before whole-ledger
snapshots. Assertions and thresholds stay unchanged. Benchmark cleanup
awaits reconciliation, preparation, and hint writing after measurement,
then retains the zero-ledger assertion. Before that cleanup, a completed
sample fails shutdown with a 49,152-byte root read still running.

The first completed comparison reaches 48.33163501461968 ms and fails.
Instrumented diagnostics identify preparation before the replacement table's
first viewport and redundant `Static.update` layouts. Diagnostics cannot
satisfy timing acceptance. A publication serial now belongs to the pass's
captured table and geometry epoch. A regression first fails when an old
pass marks a replacement table published, then passes after the repair.
Preparation starts only after the foreground task finishes. Unchanged
spacer content causes no `Static.update`; earlier status text still clears.
Intermediate maxima remain failed: 45.77407200122252 ms after the first
serial guard, 43.58579701511189 ms after binding publication, and
43.45743000158109 ms after suppressing unchanged content writes.
[verified.json](verified.json) retains these samples and their test results.

The first passing comparison reaches 42.727208987344056 ms. It and its
PTY results become stale after the final unpin and unpublished-entry fixes.
The current comparison above renews both fixes. Preparation now leaves an
unpublished slot without stored values, so the existing sampled-average
row applies. Foreground collapse comparison skips its absent hint key.
If a full pass starts pinned and the user unpins during a read, the pass
captures the displayed anchor and current user-row counter before applying
pending estimates. Existing restoration handles later movement. The red
and green regressions establish these estimate-path defects; they do not
prove every earlier scroll mismatch had the same cause.
[Diagnostics](diagnostics.json.gz) retain the failing and passing logs,
both traces, and the instrumented cost results. Trace and cost runs cannot
satisfy timing acceptance.

Earlier fixture failures also remain local. Detached tests need an explicit
scrollbar because Textual's lazy property starts a widget. `SessionDB`
needs `Path`. Resize checks wait for delivered paint, and keyboard checks
use rounded paint offsets. PTY code needs per-line source ranges and an
open producer; sealed captures reject revisions with `Capture is not open`.
These corrections change fixtures, not source storage or gate thresholds.

## Approved third owner renewal

The user grants approval on 2026-10-21 under WR-009. The third selection
runs in `run-u14628.service` and records **343 passed, three failed,
zero errors, and zero skips**. The expected result was 344 passed with
only the two baseline failures. The selection therefore fails renewal.
Source hashes match before and after; every memory-event counter is zero.
All nine targets finish, with eight target exits of zero.

The new failure is
`test_investigation_flows_retain_painted_frame_traces[True-size0-delays]`
in `tests/tui/test_transcript_frame_continuity.py:525`. One eligible paint
loses `print(106)` at row 0 while `at_live_edge` is true and `anchor` is
`None`. The assertion is “Eligible source rows must survive every paint”.
This node passes in both earlier owner selections. Its cause stays
unverified; no focused retry or further owner selection runs.

The same failure log records `Canceled history read failed` with
`StaleArchiveRead: Archive generation changed`. A passing frame case also
logs an `AttributeError` for missing `HermesApp._svc_transcript` during
teardown. Neither log establishes the new paint failure's cause. No
`Optional geometry preparation failed` or invalid-hint-key message appears
in this selection. Earlier window and hint error logs include named
synthetic failure-injection tests.

[verified.json](verified.json), `owner_renewal`, retains sanitized commands,
source hashes, per-target counts, failures, and memory events. Raw XML,
logs, and new mounted frames remain local in
`../range-approval-verification/`. The existing compressed mounted archive
stays historical. Next: investigate the new delayed-paint failure before
another renewal. WR-009 requires stopping while the new failure remains.
Runtime changes remain uncommitted.

The approved command below keeps the canonical wrapper, serial files,
resource settings, assertions, and timeouts. Do not reuse its output name.

```bash
systemd-run --user --wait --pipe --collect \
  -p "WorkingDirectory=$PWD" \
  -p CPUQuota=100% -p MemoryMax=2G -p MemorySwapMax=0 \
  nice -n 15 ionice -c 3 "$PWD/venv/bin/python" \
  specs/session-presentation-verification/geometry/run.py \
  range-approval-verification \
  tests/tui/test_transcript_geometry.py \
  tests/tui/test_transcript_store.py \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_anchor.py \
  tests/tui/test_transcript_panel_integration.py \
  tests/tui/test_transcript_frame_continuity.py \
  tests/tui/test_session_rendering.py \
  tests/tui/test_transcript_query_scaling.py \
  tests/tui/test_transcript_resources.py::test_config_policy_import_keeps_cli_startup_free_of_tui_cycles
```

## Saved-frame diagnosis

Read-only inspection on 2026-10-21 identifies one mismatched frame among
141 frames and 1,388 events. The cause remains unverified. The
[diagnostic extract](delayed-paint-diagnosis.json) retains adjacent frames,
ordered events, input hashes, and source checks. No test or application runs.
The window and frame-test hashes match the third selection.

| Frame | Event | Scroll / maximum | Virtual rows | First code row | Missing eligible code |
| --- | --- | --- | --- | --- | --- |
| 137 | 1368 | 117 / 117 | 136 | `print(109)` | None |
| 138 | 1371 | 114 / 114 | 133 | `print(109)` | `print(106)`, `print(107)`, `print(108)` |
| 139 | 1378 | 114 / 114 | 133 | `print(106)` | None |

Frame 138 occurs between `layout-measurement-begin` at event 1370 and
`layout-measurement-end` at event 1372. Reconciliation ends at event 1369.
The capacity notice disappears at frame 138. The mounted view identity,
revision 125, and revealed source bytes stay equal across these frames.
The trace records no tail or pending retirement. The retained source has
all three missing markers; accepted and projected byte counts both equal
1,253. These observations establish a transient composition mismatch and
retained source bytes. They do not establish its cause.

The leading hypothesis concerns capacity-notice removal. In
`window.py::reconcile`, `clear_capacity()` follows the compensated layout
and final paint wait. `TranscriptService.clear_capacity()` hides the
control without a geometry transaction. These calls also exist in `HEAD`.
Textual 8.2.8 builds the layout map before `_size_updated()` clamps scroll
through `_scroll_update()`. A later layout can therefore change the scroll
offset during that layout. The trace does not record the clearing caller,
control geometry, clamp stack, or batch count. It cannot distinguish that
path from compositor invalidation or recorder geometry-read effects.

The [earlier paint-checkpoint report](../../../transcript-paint-checkpoints-verification/SUMMARY.md#failure-investigation-continuation)
records this same node and assertion failing before range geometry. Its
passing retries leave the cause open. This history prevents treating the
third selection's new failure as proof of a new range defect; a common
cause also remains unverified.

The next diagnostic checks the capacity-removal boundary in a controlled
mounted case. Observe the clearing caller, batch count, scroll clamp, and
compositor geometry at the first subsequent paint. Keep the eligible-row
assertion, source-byte checks, resource limits, and timeouts unchanged.
A passing retry alone cannot establish the cause. Obtain WR-009 approval
before any test run; no repair or renewal is claimed here.

The continuation checks pass: retained SHA-256 input and source hashes,
adjacent-frame mismatch counts of zero, three, and zero, 33 local file
links, whitespace, and shared skill links. These checks do not renew runtime
acceptance. Skill and memory writes are skipped because this inspection
establishes no reusable repair or fact outside the recorded evidence.
The test baseline, isolated retry, and final selection do not run under
the WR-009 stop. The existing runtime changes remain uncommitted.

## Controlled capacity-removal diagnostic

The user approves one diagnostic on 2026-10-21, then approves reading four
generated evidence files after the 25-file limit. SPR-T4-CAP1 finishes;
SPR-T4 remains in progress. No runtime repair or second test run follows.

The [observer](capacity_probe.py) loads as a pytest plugin around the existing
`test_investigation_flows_retain_painted_frame_traces[True-size0-delays]`
node. It retains the original assertions, exact source-byte check, 12-second
scenario wait, and 30-second test timeout. It adds no waits, forced layouts,
`widget.region` reads, or rendered-strip reads. Its map snapshots read
the compositor's stored maps. Observation still adds CPU and memory work;
this run cannot establish unchanged timing or explain the earlier failure.

The existing [runner](../run.py) checks one CPU, 2 GiB RAM, zero swap,
Nice=15, and idle I/O before the canonical wrapper starts pytest with one
worker. The systemd preflight passes. The diagnostic service finishes with
exit 0. Python remains 3.11.13; Textual remains 8.2.8. The run starts at
`2026-10-21T09:32:38.272801Z` and ends at
`2026-10-21T09:32:43.192080Z`, on `dd1fa9a83af` plus the existing dirty tree.

```bash
systemd-run --user --wait --pipe --collect \
  --unit=hermes-capacity-removal-diagnostic \
  -p "WorkingDirectory=$PWD" \
  -p CPUQuota=100% -p MemoryMax=2G -p MemorySwapMax=0 \
  nice -n 15 ionice -c 3 "$PWD/venv/bin/python" \
  specs/session-presentation-verification/geometry/range/capacity_probe.py
```

The output directory already exists. Preserve this run rather than reusing
its name. The result is **one passed, zero failures, errors, or skips** in
4.35 seconds. The recorder retains 134 paints and one visible notice
clearing. All memory-event counters are zero. All 18 before/after source
hashes match, including the observer, service, frame test, and Textual owners.

### Observed clearing and layout sequence

The recorded stack identifies `window.py:1719::reconcile` as the clearing
caller. Every boundary in this table has `app._batch_count == 0`.

| Observer sequence | Boundary | Scroll / maximum | Virtual rows | Historical-entry map |
| --- | --- | --- | --- | --- |
| 72 | Visible notice before clearing | 116 / 116 | 135 | Existing geometry |
| 73 | Notice hidden | 116 / 116 | 135 | Existing geometry |
| 74–75 | Full reflow | 116 / 116 | 135 in widget state | New panel map has 132 rows; body remains at y=-110, clip height 14 |
| 76 | Scroll clamp in `_size_updated` → `_scroll_update` | Requested 116, clamped 113 / 113 | 132 | Body remains at y=-110, clip height 14 |
| 77–78 | First subsequent paint, frame 128 | 113 / 113 | 132 | Body remains at y=-110, clip height 14 |
| 79–82 | Next full reflow and paint, frame 129 | 113 / 113 | 132 | Body moves to y=-107, clip height 17 |

The clamp stack passes through `Widget._scroll_update`, the panel's
`_scroll_update`, `Widget._size_updated`, and `Screen._refresh_layout`.
The raw full map stays equal across the first paint. Its visible map stays
absent. This case therefore records stale geometry before and after the
existing recorder reads frame geometry; it records no intervening visible
reflow that corrects the first paint.

### Assertion coverage and causal limits

The unchanged assertion passes because its eligible set follows the stale
body geometry. It checks 14 rows at frame 128, then 17 at frame 129.

| Frame | Event sequence | First painted code | Eligible code count | Missing within the recorded eligible set |
| --- | --- | --- | --- | --- |
| 127 | 1300 | `print(109)` | 14 | None |
| 128 | 1308 | `print(109)` | 14 | None |
| 129 | 1311 | `print(106)` | 17 | None |

The view identity, revision 125, and revealed-source map stay equal across
these frames. Both retained-source counters equal 1,253 bytes. The stored
assistant source equals the opening Python fence plus all 123 expected
`print` lines. Source retention passes; the newly exposed rows appear one
paint later.

This run confirms the local notice-removal mechanism: full reflow uses
the old scroll, `_size_updated` clamps the scroll afterward, and the first
paint retains the old body map. It does not reproduce the historical
assertion's three missing eligible rows. That trace marks `print(106)` through
`print(108)` eligible, while this case's first-paint eligible set omits them.
The reason for that difference, and the complete cause of the historical failure,
remain unverified. A passing retry does not close the prior failure.

The next bounded investigation needs an expected source-row check independent
of the geometry being tested. It must cover the first paint after notice
removal and retain exact source bytes. A repair must route notice removal
through the existing geometry owner, then prove its first-paint behavior.
Neither change runs under this diagnostic-only approval. The baseline,
owner renewal, full suites, timing checks, PTY checks, and recovery checks
do not run. All prior acceptance gates retain their state.

### Retained evidence and checks

The raw evidence stays local in
[`range-capacity-removal-diagnostic`](../range-capacity-removal-diagnostic/).
The following SHA-256 values bind the boundary evidence to this run.

| Artifact | SHA-256 |
| --- | --- |
| [Boundary trace](../range-capacity-removal-diagnostic/capacity-removal.json) | `d36633b6ed27f30f857c06a572692478ee953e060925ab2db861c02e3e391f4f` |
| [Runner record](../range-capacity-removal-diagnostic/command.json) | `c0386ac1219b4ae5efdbbe79655d1941e777c7099ef900c43f7c187a14195e70` |
| [Painted frames](../range-capacity-removal-diagnostic/frames/delays-80-True.jsonl) | `a22a5193ed80ec1f5231ed7e048121751c397b722f4b33e7eacb8ac5a35d1c14` |
| [Retained sources](../range-capacity-removal-diagnostic/frames/delays-80-True.sources.json) | `2135b47ef1ca53e9869cde071c1ee5b6d78fc7276c4d57e5af4780117c3fd86c` |

The observer hash is
`b24819cde25de39b4f5da54dcd25dc8c05fcd2362d64ab256e09aa7d4049f4c1`.
The frame-test hash remains
`1abb459e4f000131a5e719773b32a4147088bdc5802a9bed20ea94d52ff3b27a`.
The window hash remains
`523a62fa9b493a5be547f09ebfe94400d0b66325b5e45661eca7e29c6cd02aca`.

A read-only check of the four retained files verifies the boundary order,
batch counts, stale and corrected maps, unchanged views and revelation,
source-byte equality, result, and before/after hashes. It adds no test run.
Host Ruff and Python syntax checks pass for the observer. Virtual-environment
Ruff is absent; no dependency is installed. The canonical TUI skill records
the reusable diagnostic rule. Memory writes are skipped because this report,
source, and skill history own the facts; no stale memory is identified.
The continuation's four-document check validates 77 local file links.
Whitespace and shared skill links pass. The diagnostic service is inactive.

## Independent source-row check

The continuation prepares SPR-T4-CAP2 without a mounted test or runtime
repair. The earlier failed assertion remains unexplained. All prior
acceptance states and the WR-009 stop remain in force.

The [source-row observer](source_row_probe.py) reads the retained boundary,
frame, and source files. It takes the last source marker from the actual
pre-removal paint, then uses source order and scroll displacement to derive
expected rows. It reads no post-removal body region, clip, or eligible set
to choose those rows. The source must contain consecutive, unwrapped
synthetic code lines. Source identity, revision, follow generation,
navigation, and panel geometry must stay equal. The notice must follow the
code body. A failed premise prevents a passing result.

In frame 127, `print(122)` appears at row 13 with scroll 116. Its document
row is therefore 129. After the scroll clamps to 113, that marker belongs
at row 16. Consecutive source lines put `print(106)` at row 0. These expected
rows do not depend on the stale body map in frame 128.

| Retained frame | Expected source rows | Result |
| --- | --- | --- |
| 128, first paint after removal | `print(106)` through `print(122)`, rows 0–16 | Three absent markers; the other 14 markers sit three rows too high |
| 129 | Same 17 markers and rows | Every marker appears once at its expected row |
| 130 | Same 17 markers and rows | Every marker appears once at its expected row |

The [offline result](source-rows-retained.json) records the expected rows,
actual rows, and SHA-256 hashes of all three inputs. The boundary and frame
hashes match the diagnostic record above. The source has 123 code lines;
accepted and projected byte counters both match its 1,253 retained bytes.
The existing mounted test still owns its complete expected-byte assertion.
This offline check establishes a coverage gap in the passing diagnostic.
It does not identify why the historical failure has a different eligible set.

```bash
PYTHONDONTWRITEBYTECODE=1 venv/bin/python \
  specs/session-presentation-verification/geometry/range/source_row_probe.py \
  specs/session-presentation-verification/geometry/range-capacity-removal-diagnostic \
  --output specs/session-presentation-verification/geometry/range/source-rows-retained.json
```

Exit 1 is the expected result for these retained stale-paint inputs. This
command reads saved evidence; it starts no app, pytest case, provider, or
systemd service. The first draft misreads the trailing scrollbar glyph as
source text. Marker parsing corrects that error before the retained result;
both corrected paints then pass. The check compares marker positions and
duplicates as well as missing markers.

### Prepared mounted check

The existing capacity observer accepts `--source-rows`. That option adds
the independent check after the original scenario returns and its source
dump finishes. It adds no observer work during the scenario. The existing
capacity observer still adds the observation cost recorded above. An
original scenario failure remains the reported failure; the independent
check does not replace it. A passing original scenario with delayed source
rows fails the new check. No visible clearing or an empty expected set
cannot count as passing evidence.

The prepared command targets the same single effects-enabled 80×24 delay
case. It uses a fresh directory, `range-capacity-source-rows`, and the
existing verified runner. One CPU, 2 GiB RAM, zero swap, Nice=15, idle I/O,
one worker, the 12-second scenario wait, and the 30-second test timeout
remain unchanged. The runner hashes both observer files and the existing
owners. The user grants WR-009 approval on 2026-10-21 for this single
diagnostic. SPR-T4-CAP2 remains in progress until execution and evidence
inspection finish. No additional test run or runtime repair is authorized.

```bash
systemd-run --user --wait --pipe --collect \
  --unit=hermes-capacity-source-rows \
  -p "WorkingDirectory=$PWD" \
  -p CPUQuota=100% -p MemoryMax=2G -p MemorySwapMax=0 \
  nice -n 15 ionice -c 3 "$PWD/venv/bin/python" \
  specs/session-presentation-verification/geometry/range/capacity_probe.py \
  --source-rows
```

The expected unchanged-runtime result is a failure at the first paint if
the recorded mechanism recurs. A passing retry alone cannot explain the
earlier failure. No runtime repair, owner renewal, timing run, PTY check,
startup work, or recovery run follows from this prepared command.

Source inspection places `clear_capacity()` after `restore_anchor()` at
`transcript/window.py:1717–1719`. The service hides the notice without a
geometry transaction. In Textual 8.2.8, `Screen._refresh_layout` calls full
reflow before `Widget._size_updated` clamps scroll, then paints before a
visible reflow corrects the map. This ordering agrees with the saved trace.
The bounded repair candidate routes clearing through
`TranscriptWindowController._geometry_update`, which already batches full
layout, guarded follow or anchor restoration, and visible reflow. This is
a proposed repair; no runtime file changes in this continuation.
The owner contracts remain [output-history B](../../../../docs/output-history-b.md#owners-and-behavior),
[output mount order](../../../../docs/reference_output_panel_mount_order.md),
and [TVF-AC1/TVF-AC2](../../../2026-10-18-tvv-pinned-follow-spec.md#acceptance-criteria).

Host Ruff, syntax parsing, relative links, whitespace, and shared skill-link
checks verify the prepared artifacts. No baseline, isolated pytest run,
final owner selection, or full suite runs under the existing stop. Skill
notes record the independent source-row method and scrollbar parsing.
Project, feedback, user, and reference memory writes are skipped: source,
specs, evidence, and skill history own these facts. No stale memory is
identified. No dependency, concept, archive, or remote service changes.

### Approved mounted source-row result, 2026-10-21

SPR-T4-CAP2 is complete as a diagnostic. TG-AC4 and the prior acceptance
gates retain their open states. The prepared command runs once at revision
`dc5a676c1736ee47b99fa43190549d7643a25803`, with the existing runtime
changes uncommitted. No runtime owner changes during this continuation.

The run starts at `2026-10-21T09:52:29.233335Z` and ends at
`2026-10-21T09:52:34.021633Z`. The verified runner records one CPU,
2 GiB RAM, zero swap, Nice=15, idle I/O, and one serial worker. The
12-second scenario wait and 30-second test timeout stay unchanged.
Result: **zero passed, one failed, zero errors, and zero skips** in
4.275 seconds. The test fails with
`Expected source rows must survive the first paint`.

The original scenario finishes without an assertion failure, including its
complete source-byte check. The independent post-scenario check then fails.
One visible clearing occurs among 110 recorded paints. Its pre-removal
anchor is `print(122)` in frame 103, at scroll 116. Notice clearing occurs
outside a batch. Full reflow precedes a scroll clamp from 116 to 113.

| Painted frame | Independent expected source rows | Observed result |
| --- | --- | --- |
| 104, first paint after clearing | `print(106)` through `print(122)`, rows 0–16 | `print(106)` through `print(108)` are absent; the other 14 markers appear three rows too high |
| 105 | Same 17 markers and rows | All markers appear once at the expected row |
| 106 | Same 17 markers and rows | All markers appear once at the expected row |

The original check has 14 eligible markers in frame 104 and 17 in frames
105 and 106. It reports no missing eligible markers. The independent check
expects 17 rows throughout. These results confirm the coverage gap in a
mounted run. They do not explain the historical assertion's different
eligible set or establish that a proposed repair passes.

The [sanitized result](source-rows-mounted.json) owns timestamps, source and
input hashes, limits, counts, and exact row mismatches. All 19 source hashes
match before and after. All memory-event counters are zero. Raw command,
XML, logs, boundary maps, and frames remain local in
`../range-capacity-source-rows/`. The systemd service exits with status 1;
no diagnostic process remains.

The WR-009 stop remains active after this approved single run. No baseline,
second diagnostic, final owner selection, full suite, timing run, PTY run,
startup work, or runtime repair follows. The next proposed change remains
notice clearing through the controller's existing geometry transaction.
That repair and its verification need separate authorization.

Skill notes record separate reporting for the original scenario and the
independent check. Project, feedback, user, and reference memory writes are
skipped because tracked evidence and skill history own the facts. No stale
memory is identified. Ruff, syntax, all 60 relative paths across the three
reports, anchors within those reports, whitespace, and skill links pass.
All three raw input hashes match the sanitized record. These checks do not
renew runtime acceptance. Memory indexes contain no matching stale entry.

## Capacity-removal repair continuation, 2026-10-21

The current continuation authorizes the bounded repair and targeted checks
tracked by SPR-T4-CAP3 in the [series index](../../../2026-10-20-session-presentation-index.md#capacity-removal-repair-continuation-2026-10-21).
The independent unchanged-runtime node fails before runtime edits. Its first
paint omits `print(106)` through `print(108)` and places 14 later markers
three rows too high. The next two paints pass all 17 expected source rows.
The original scenario, including complete source bytes, passes before the
independent check fails. Raw evidence is in `../range-capacity-repair-red/`.
The runner verifies one CPU, 2 GiB RAM, zero swap, Nice=15, idle I/O, one
worker, matching source hashes, and zero memory events.

The observer's new `--output` argument selects a fresh evidence directory.
It preserves the scenario, assertions, scheduling, and 30-second timeout.
The three-file baseline finishes with 169 passed, two failed, zero errors,
and zero skips. The failures are
`test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]`
and `test_reasoning_region_commit_preserves_children_controls_and_live_tool`.
Both match the continuity baseline recorded before this repair. The window
file passes 65 tests; the geometry file passes all 47 tests. Source hashes
match within the run, and all memory-event counters stay zero. Raw evidence
is in `../range-capacity-repair-baseline/`.

The runtime repair wraps the reconcile-end `clear_capacity()` call in
`TranscriptWindowController._geometry_update(self.panel)`. The existing
transaction batches notice removal, full layout, guarded follow or anchor
restoration, and visible reflow before paint. It adds no new geometry owner,
follow rule, timer, timeout, dependency, or stored-data change.

The isolated source-row regression then passes: all 17 expected markers
appear once at the correct row in frames 127, 128, and 129. Frame 127 is
the first paint after notice removal. The original scenario also passes,
including its exact source-byte assertion. Source hashes match within the
run, and memory events stay zero. Raw evidence is in
`../range-capacity-repair-focused/`. Notice clearing moves from batch count
zero to one. Before repair, a scroll clamp leads directly to paint. After
repair, `reflow_visible` corrects the body map between the clamp and paint.

The final three-file selection finishes with **169 passed, two unchanged
failures, zero errors, and zero skips**. All 65 window and 47 geometry cases
pass; the continuity file has 57 passed and the two baseline failures named
above. The failed node IDs match exactly. Source hashes match within every
run. Only `transcript/window.py` changes among baseline and final owner
sources; its final hash also matches the isolated passing run. Every memory
event counter stays zero. All test processes exit after verification.

The [sanitized four-run record](capacity-repair.json) owns timestamps,
environment, limits, per-file counts, failure IDs, source hashes, independent
row results, and checked raw-input hashes. Raw final evidence remains local
in `../range-capacity-repair-final/`. SPR-T4-CAP3 is complete as a bounded
repair; the broader nine-target renewal remains unrun.

The independent-node checks use fresh output directories. Run the command
before the runtime edit with
`range-capacity-repair-red`, then after the edit with
`range-capacity-repair-focused`:

```bash
systemd-run --user --wait --pipe --collect \
  -p "WorkingDirectory=$PWD" \
  -p CPUQuota=100% -p MemoryMax=2G -p MemorySwapMax=0 \
  nice -n 15 ionice -c 3 "$PWD/venv/bin/python" \
  specs/session-presentation-verification/geometry/range/capacity_probe.py \
  --source-rows --output range-capacity-repair-focused
```

The owner checks also use fresh output directories.
The unchanged-runtime run uses `range-capacity-repair-baseline`; the final
run uses `range-capacity-repair-final`:

```bash
systemd-run --user --wait --pipe --collect \
  -p "WorkingDirectory=$PWD" \
  -p CPUQuota=100% -p MemoryMax=2G -p MemorySwapMax=0 \
  nice -n 15 ionice -c 3 "$PWD/venv/bin/python" \
  specs/session-presentation-verification/geometry/run.py \
  range-capacity-repair-final \
  tests/tui/test_transcript_frame_continuity.py \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_geometry.py
```

The whole repository suite is excluded under the project's targeted TUI
rule. The broader nine-target owner selection, PTY matrix, timing gates,
startup, clean-checkout behavior, real providers, and recovery do not run.
The controller edit makes earlier range PTY and timing evidence stale for
this candidate. The historical renewal failure's different eligible set
remains unexplained. The independent regression proves the specific
notice-removal defect and its repair without resolving that historical set.
SPR-T4 and the series retain partial acceptance.

Ruff, syntax, relative report links, whitespace, and shared skill links pass.
The canonical TUI skill and output-history reference record the reusable
transaction and observer details. Project, feedback, user, and reference
memory writes are skipped because source, specifications, evidence, and
skill history own the new facts. No concept or error-handling block changes.
Existing cancellation handling remains unchanged; `_replace_request` and
cached fallback cancellation branches already log tracebacks at debug level.

The repair commit includes only notice-removal compensation, its observer
output option, sanitized evidence, tracking updates, and the new skill notes.
The inherited range runtime, tests, runner changes, and earlier skill notes
stay outside that commit. A snapshot comparison verifies that the only new
runtime change wraps `clear_capacity()`. Clean-checkout verification remains
unrun. Revert this repair's commit to remove that bounded change; keep
archive data and inherited range changes. Recovery is untested. No push,
provider request, deployment, dependency change, or data migration occurs.

## Range renewal after capacity repair, 2026-10-21

The user requests continuation from the handover and series index.
SPR-T4-RENEW1 finishes with **344 passed, two unchanged baseline failures,
zero errors, and zero skips**. The previously failing effects-enabled
80×24 delayed-paint node passes. All nine targets finish; source hashes
match before and after, match the candidate, and memory events stay zero.
The [renewal record](renewal.json) owns per-file counts, failure names,
commands, environment, hashes, and the baseline snapshot manifest. Raw
owner evidence stays in `../range-capacity-renewal-20261021/`.

The two failures remain `test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]`
and `test_reasoning_region_commit_preserves_children_controls_and_live_tool`.
Passing frame cases also log the previously recorded stale-read and missing
`HermesApp._svc_transcript` teardown messages. Their causes stay unverified.
No optional-preparation failure or invalid-hint-key message appears.
No test changes in this continuation, so an added-test isolated run does not
apply. The whole repository and whole TUI suites remain excluded.

TG-AC3 requires both pre-code checks again because the committed notice
repair changes another runtime path. A separate source snapshot at
`999c9875c606a3b3dcdbf15be87e72e43e822cb3` supplies committed `geometry.py`,
`regions.py`, and `window.py`. Other source and test files link to the
candidate. Those three runtime modules are the complete runtime difference
between this baseline and the candidate. The snapshot retains the notice
repair and excludes TG-2. A fresh import check verifies those module paths,
their hashes, the absent slot table and preparation worker, and present
notice compensation. No branch, checkout, or production edit occurs.

The existing bounded timing runner is copied into the snapshot. Its only
change sets `REPO = ROOT` for that location. Its commands, environment,
assertions, timeouts, and resource checks stay unchanged. The candidate
uses the original runner. Both phases use the same benchmark test and
fixtures; the inherited benchmark cleanup runs after measurement.

The first scroll-baseline launcher omits the probe's required
`SPR_SCROLL_OUT`. All four cases fail with `KeyError: 'SPR_SCROLL_OUT'`
before saving observations. The corrected launcher sets a fresh output
directory and passes all four cases with zero errors or skips. It changes
no source or assertion. Raw attempts stay in `renewal-baseline-scroll/`
and `renewal-baseline-scroll-corrected/`.

The corrected observations contain ten unchanged-page passes with equal
scroll offsets and virtual heights. All twelve passes retain equal source
anchors. The full-app 160×48 case changes pages in two passes; those passes
stay outside unchanged-page evidence. One passing case logs a
`WidgetError` while moving the bottom spacer; its cause remains unverified.
The unchanged-page jump does not reproduce. Baseline source hashes match
before and after; memory events stay zero.

Three baseline gap cases and three candidate gap cases finish serially
in fresh Python processes. All six pass p95 checks with zero failures,
errors, or skips. Each uses two CPUs, 6 GiB RAM, zero swap, Nice=15,
idle I/O, and the existing 600-second benchmark timeout. Every source hash
matches within its phase; memory events stay zero. A live check confirms
that the candidate runner and pytest process share the constrained cgroup.

The [full traces](renewal-traces.json.gz) retain scroll observations, timing
samples, and accounting records. Their decoded payload matches the saved
records. The [six-run record](renewal-gap-batch.json) retains raw-precision metrics,
commands, source hashes, and resource evidence. The paired runtime differs
only in `geometry.py`, `regions.py`, and `window.py`; both phases use the
same benchmark test and shared fixture hashes. The baseline driver changes
only its repository-root path. The old 43.09423398808576 ms baseline stays
historical because TG-AC3 requires the renewed baseline after notice repair.

| Phase | Run | Cycle p95 values, ms | Largest paint gap, ms |
| --- | --- | --- | --- |
| Baseline | 1 | 253.449 / 208.667 | 36.120 |
| Baseline | 2 | 232.336 / 241.391 | 39.470 |
| Baseline | 3 | 227.821 / 237.235 | 39.628 |
| Candidate | 1 | 247.422 / 228.678 | 34.857 |
| Candidate | 2 | 263.059 / 255.779 | 39.249 |
| Candidate | 3 | 253.262 / 251.195 | 39.844 |

The aggregate check fails: 39.8439799901098 ms exceeds
39.62841199245304 ms by 0.2155679976567626 ms. The cause stays unverified.
No timeout, workload, assertion, or acceptance rule changes. The independent
33 ms paint gate also stays open. This result does not renew TG-AC4.

WR-009 stops further runtime checks after this failed final gate. The
four-setting PTY renewal does not run. SPR-T4-RENEW2 is blocked; SPR-T4 and
its runtime remain incomplete and uncommitted. This continuation commits
only evidence, tracking updates, and its new skill notes. Startup, recovery,
providers, clean-checkout behavior, and all other series exclusions retain
their open states. A new authorized diagnostic must identify the gap's cause
before another renewal; this continuation runs no extra timing or owner
selection.

Ruff 0.15.4 passes the three runtime owners, geometry tests, and geometry
runner. The venv has no Ruff executable; the existing executable on PATH
supplies this check. No dependency is installed or changed. No production
or test source changes in this continuation. The canonical skill records
`SPR_SCROLL_OUT` and snapshot import checks. Memory writes are skipped:
source, specifications, evidence, and skill history own the new facts.
No stale matching memory entry is found. Seven Markdown files pass 120
local file-link checks; the new report anchor, JSON records, whitespace, and
shared skill links pass. No concept or error-handling block changes. Existing cancellation handling retains its earlier scope.

## Gap attribution continuation, 2026-10-21

SPR-T4-GAP1 records two passing instrumented cases. The earlier failed
TG-AC4 comparison remains the acceptance result. These traces identify work
inside new paint intervals; they cannot explain the historical
0.2155679976567626 ms excess or renew acceptance.

The user requests continuation from the series index and handover. The
index owns SPR-T4-GAP1 and SPR-T4-GAP2. No production or test source changes.
No branch switch, provider request, concept amendment, or dependency change
occurs. The baseline retains the committed notice repair and excludes TG-2.
A fresh import check verifies its three runtime module paths and the absence
of the slot table and preparation worker. Both source sets match the failed
renewal's recorded hashes.

The [probe](gap_probe.py) observes the benchmark's installed paint callback.
It reads the callback's `measuring`, `last`, and `frame_gaps` closure cells;
it changes none of them. Recorded gap maxima, p99 values, and dropped-frame
counts exactly match the benchmark for both cycles of both runs. Each case
completes all 200 movements, with zero failures, errors, or skips. Both use
the same probe and benchmark bytes. Ruff and import checks pass before the
first run; no probe edits occur between runs.

Synchronous spans record wall time and event-loop thread CPU time.
Asynchronous pass spans include waits and other tasks, so they do not prove
an event-loop block. Collection callbacks from worker threads are excluded.
Interval coverage uses the union of clipped synchronous spans; nested
collection and layout times must not be added. Spans shorter than 0.25 ms
stay in aggregate statistics; collection spans retain every duration.

| Diagnostic | Cycle p95 values, ms | Cycle maximum gaps, ms | Layout calls | Generation-2 collections |
| --- | --- | --- | --- | --- |
| Candidate | 250.206 / 240.578 | 34.548 / 39.461 | 4,370 | 401 |
| Baseline without TG-2 | 240.801 / 223.234 | 34.640 / 36.638 | 3,804 | 363 |

The candidate's largest interval occurs at movement 198. Its
39.46060701855458 ms gap overlaps a 20.723 ms layout, including a
12.531 ms generation-2 collection, and a 3.371 ms layout. The synchronous
union covers 25.904 ms; 13.556 ms remains outside the timed units. These
numbers do not identify all work or waits in that interval.

The baseline's largest interval occurs at movement 103. Its
36.63798898924142 ms gap overlaps a 23.831 ms paint, including a
14.072 ms generation-2 collection. The synchronous union covers 23.952 ms;
12.686 ms remains outside the timed units. In each run, 15 of the 20 largest
intervals overlap generation-2 collection. Candidate slot-input application
stays below 0.200 ms in both foreground and correction passes. No recorded
slot-input span reaches the 0.25 ms trace threshold. These observations do
not exclude indirect allocation or scheduling costs from TG-2.

The candidate performs 566 more layouts and 38 more generation-2
collections in this pair. The different traces do not establish the cause
of those differences. Instrumentation changes allocation and execution
time; one pair cannot estimate its overhead. Do not compare these diagnostic
maxima against the uninstrumented acceptance baseline.

The [sanitized record](gap-attribution.json) owns exact measurements,
commands, effective limits, hashes, and checked results. The
[trace archive](gap-attribution-traces.json.gz) retains both probe records,
benchmark samples, sanitized runner records, and raw-input hashes. Raw XML,
logs, and uncompressed traces remain in `gap-attribution-candidate/` and
`gap-attribution-baseline/`.

Each run uses the existing bounded timing runner and canonical test wrapper:
the candidate uses `specs/transcript-paint-checkpoints-verification/run.py`;
the baseline uses the existing snapshot's `comparison_run.py`. Launch with
`systemd-run --user --wait --pipe --collect`, `CPUQuota=200%`,
`MemoryMax=6G`, `MemorySwapMax=0`, `nice -n 15`, and `ionice -c 3`.
Set `PYTEST_PLUGINS=gap_probe`, the probe directory and selected source root
in `PYTHONPATH`, and `SPR_GAP_PROBE_OUT` to a fresh output directory's
`probe.json`. Pass that fresh directory and the unchanged node
`tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash-timing]`
to the runner. The runner verifies effective limits before pytest starts.
Live checks confirm both services and their Nice=15 test processes.
Files execute serially with one worker and the existing 600-second timeout.
Source hashes stay equal within each run; memory events and CPU throttling
stay zero. Both services exit successfully.

The next bounded investigation belongs with the shared paint pipeline:
THQ-D14/THQ-D16 in the [query-scaling spec](../../../2026-10-18-transcript-query-scaling-spec.md)
and M-9 in `docs/motion-concept.md`. Record callback boundaries, frame
deadlines, and batch depth around collection and layout before proposing a
shared runtime change. Preserve TG-AC4's existing comparison. These results
do not support a specific slot-table repair or a change to collection policy.
PTY renewal, startup, integration, recovery, and all earlier exclusions stay
unverified. No further mounted check or acceptance retry follows this pair.
Full-suite and added-test checks do not apply to this diagnostic-only work.

The archive equals both raw probe records; input and probe hashes pass.
Sanitized records pass the path and email scan. Seven added local links,
Ruff 0.15.4, whitespace, and shared skill links pass. The canonical TUI skill
and output-history reference record callback observation and span-accounting
rules. Project, feedback, user, and reference memory writes are skipped:
the report and skill own the new facts and reusable pattern. No matching
stale memory entry appears. No error-handling block changes; inherited
runtime catches remain outside this continuation. Recovery consists of
reverting this evidence commit; no runtime rollback or rollout applies.

## Environment, recovery, and hygiene

This section records the earlier pre-renewal checks. The range-renewal
section above owns the current result and stopping point.

Owner checks verify one CPU, 2 GiB RAM, zero swap, Nice=15, idle I/O, one
worker, and serial files before pytest. The 30-second timeout stays fixed.
Timing and PTY checks verify two CPUs and 6 GiB RAM, with the same swap and
priority rules. The benchmark keeps its existing 600-second case timeout.
The environment uses Python 3.11.13 and Textual 8.2.8. Resource limits do
not establish desktop responsiveness or production readiness.

Revert the range implementation's eventual commit to return to SPR-T3
estimates. The slot table is memory only; persisted hints remain disposable
SPR-T3 cache data.
No remote rollout or durable source migration runs. Recovery stays untested.

Ruff passes on changed runtime, the range tests, and evidence helpers.
Narrow fatal-error checks pass on the other changed test files. Their ten
pre-existing F401/F841 findings stay unchanged. The two existing `CancelledError` pass blocks in `window.py` log
tracebacks and retain their comments. New catches log, re-raise, or explain
why cancellation is expected. Whitespace and shared skill links pass.
The canonical TUI skill records the APIs and fixture rules. Project,
feedback, user, and reference memory writes are skipped: source, specs,
evidence, and skill history own all new facts. No stale memory is identified.

Earlier document checks validate 164 local links across eight Markdown
files. The third selection renews current source hashes. Current focused,
timing, PTY, and compressed-evidence hashes retain their recorded results.
The second selection's hashes remain historical. This continuation adds
verification evidence only; skill and memory additions are skipped because
no new implementation rule or lasting cause is established.
The current six-document check validates 131 local file links. Whitespace
and shared skill links pass. The test service is inactive. No additional
test runs follow the failed renewal under WR-009.

## Paint-pipeline continuation, 2026-10-21

Both instrumented cases pass all 400 movements, with zero failures, errors,
or skips. The original TG-AC4 comparison remains failed. Historical gap
causation, PTY renewal, startup, integration, recovery, and earlier excluded
acceptance remain unverified. These traces support no runtime repair.

The user requests continuation from the handover and series index at
`07894b26cb1`. The index owns SPR-T4-PIPE1 and SPR-T4-PIPE2. Shared ownership
stays with `docs/motion-concept.md`, M-9, THQ-D14/THQ-D16 in the
[query-scaling spec](../../../2026-10-18-transcript-query-scaling-spec.md),
and the existing [timer plan](../../../2026-10-20-transcript-timer-paint-plan.md).
No concept, runtime, test, collection-policy, or dependency change occurs.

### Method and verified boundaries

The [existing probe](gap_probe.py) enables pipeline observation only with
`SPR_GAP_PIPELINE=1`. It wraps `asyncio.Handle._run`, `Timer._tick`, timer
pause/resume, batch entry/exit, and the screen update callback. It records
monotonic deadlines, event-loop thread CPU time, callback resume/suspend
points, and existing dirty flags. It reads no widget geometry. The observer
saves the app while Textual's context is active, then reads that saved app
outside each callback's context. Original callbacks, deadlines, and return
values remain unchanged. Wrappers add execution and allocation costs.

The candidate and baseline use identical probe and benchmark bytes. The
baseline snapshot retains the notice-removal repair and excludes TG-2.
Its three runtime imports resolve to snapshot paths and match the recorded
baseline hashes; the slot preparation method is absent. Both source sets
match the failed renewal. The probe also records the benchmark's own paint
timestamps. Max, p99, and dropped-frame aggregates match exactly for both
cycles of both cases. Every paint has one recorded containing callback.

Each run uses its earlier runner and the canonical test wrapper. Set
`PYTEST_PLUGINS=gap_probe`, `SPR_GAP_PIPELINE=1`, the probe directory and
selected source root in `PYTHONPATH`, and `SPR_GAP_PROBE_OUT` to the fresh
output directory's `probe.json`. Pass that output directory and
`tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash-timing]`
to the runner. The candidate runner remains
`specs/transcript-paint-checkpoints-verification/run.py`; the snapshot uses
`comparison_run.py`. The [sanitized record](pipeline.json) and
[trace archive](pipeline-traces.json.gz) retain expanded pytest commands,
source hashes, resource evidence, benchmark samples, and raw-input hashes.

Both transient services verify `CPUQuota=200%`, `MemoryMax=6G`,
`MemorySwapMax=0`, Nice=15, idle I/O, and one serial worker before pytest.
The benchmark keeps its existing 600-second timeout and assertions. Live
checks confirm each active service and Nice=15 test process. Both services
exit successfully; memory events and CPU throttling stay zero. The available
host memory before launch is 13,249 MiB; used host swap is 7,404 MiB, and the
host exposes 28 logical CPUs. Zero cgroup swap prevents these processes
from adding swap use. These checks do not prove desktop responsiveness.
The Hermes background-terminal tool is unavailable; the command tool tracks
each waiting `systemd-run --wait --pipe` process. No shell backgrounding runs.

### Results and causal limits

The observer records the following instrumented measurements. Each cycle
contains 100 movements. Nested collection, layout, batch, and callback
spans overlap and must not be added.

| Run | Cycle p95, ms | Cycle maximum gaps, ms | Callback records | Maximum outer batch, ms |
| --- | --- | --- | --- | --- |
| Candidate | 375.479 / 515.795 | 172.675 / 344.215 | 251,311 | 338.236 |
| Baseline | 356.998 / 496.012 | 176.535 / 328.835 | 245,060 | 332.958 |

Candidate movement 199 has the largest 344.2148519679904 ms gap. Callback
spans cover 344.143 ms, with 0.072 ms outside them. A 334.568 ms generation-2
collection overlaps a 337.930 ms layout and a 338.236 ms outer batch. The
longest callback resumes from `_paint_checkpoint` and suspends in
`restore_anchor`. Its 341.920 ms duration and 341.763 ms thread CPU time
record active work rather than a comparable wait. One screen timer update
inside the gap runs with zero batch depth and no dirty flags.

Baseline movement 192 has the largest 328.83491698885337 ms gap. Callback
spans cover 328.821 ms, with 0.014 ms outside them. Generation-2 collection
occupies 315.293 ms. The longest callback takes 321.741 ms wall time and
321.694 ms thread CPU time. Its screen timer update is called within
reconciliation, not from a separate timer-task callback. Generation-2
collection overlaps all twenty largest gaps in each run.

The raw candidate trace is 259 MiB as displayed by `ls -lh`; the baseline
trace is 252 MiB. These runs retain a large new observer graph. Compared
with the lighter probe's 39.461/36.638 ms maxima, this pair's maxima are
344.215/328.835 ms. Inference: retained callback dictionaries and frame
chains increase later collection costs. Different processes and host state
prevent this pair from isolating the exact observer overhead. These traces
cannot identify the cause of the historical 0.2155679976567626 ms excess,
establish a production batch violation, or justify a collection-policy fix.
Timer deadlines can also predate a paused timer's resume; deadline lateness
alone cannot establish event-loop blocking.

The next bounded check must replace retained per-callback object graphs
with bounded scalar storage before another mounted run. Keep benchmark
timestamp equality and callback coverage checks. Record buffer capacity,
overflow, and selected-window retention; reject missing coverage. Preserve
timer behavior, collection policy, runtime owners, assertions, and thresholds.
No acceptance retry or runtime repair follows this diagnostic pair.

### Evidence and hygiene

The compressed archive keeps all original work spans and paints, plus
pipeline events intersecting each run's twenty largest intervals. It does
not contain every callback event. Full raw probes remain local in
`pipeline-candidate/` and `pipeline-baseline/`, alongside XML, logs, and
benchmark output. Their recorded hashes preserve that boundary. The archive
round-trip, raw-input hashes, source hashes, result counts, resource records,
paint aggregates, and callback coverage pass validation.

The full repository suite and full TUI suite do not run: this work changes
only diagnostic instrumentation and documents, and project rules require
targeted TUI checks. No functional test is added or changed, so a separate
new-test run does not apply. Ruff, compilation, whitespace, privacy, and
shared skill links pass. All 119 local links pass across five Markdown files.
New skill notes record callback context and observer-retention limits.
Project, feedback, user, and reference memory writes are skipped because
tracked source, evidence, and skill history own the new facts. No stale
memory is identified. No deployment, archive migration, or recovery action
runs; runtime and durable data are unchanged. The evidence commit excludes
all inherited runtime, test, and skill edits. No push or branch switch occurs.

## Bounded observer continuation, 2026-10-21

Both bounded diagnostic cases pass: 400 movements total, zero failures,
errors, or skips. All buffers retain complete evidence without overflow.
The historical TG-AC4 comparison remains failed. Historical causation, PTY
renewal, startup, integration, recovery, and earlier exclusions stay
unverified. These instrumented results do not renew acceptance.

The user requests continuation from the handover and series index at
`a2b8a6b25c4`. SPR-T4-SCALAR1 through SPR-T4-SCALAR3 in the
[series index](../../../2026-10-20-session-presentation-index.md)
own this diagnostic. `docs/motion-concept.md`, M-9, and THQ-D14/THQ-D16
retain the shared paint-pipeline boundary. Runtime, benchmark assertions,
timer behavior, collection policy, and dependencies stay unchanged.

### Method and retention checks

The [scalar buffer](scalar_trace.py) owns row schemas and fixed capacities
for pipeline events, work spans, and paints. Numeric slots occupy untracked
bytearrays. Bounded label tables store strings. Each buffer reports retained
rows, bytes, labels, and overflow. Lost rows or labels reject completeness.
The observer expands dictionaries only after measurement and callback
teardown. Coroutine leaf, line, and depth replace retained frame chains;
full-stack attribution is outside this trace's evidence.

The [offline check](verify_scalar_trace.py) preserves nested values, nulls,
booleans, and exact double-precision timestamps. Appending 20,000 rows does
not create a retained object graph per row. Row overflow, label-table
overflow, and excessive label length reject completeness. This check runs
before either mounted case. Ruff and Python compilation also pass.

Each process reserves 165.5 MiB of scalar storage before measurement.
The observed row counts are:

| Buffer | Capacity | Candidate retained | Baseline retained | Dropped rows or labels |
| --- | --- | --- | --- | --- |
| Pipeline | 524,288 | 293,623 | 282,838 | 0 / 0 |
| Work spans | 65,536 | 64,732 | 59,619 | 0 / 0 |
| Paints | 65,536 | 6,464 | 5,950 | 0 / 0 |

The candidate work-span buffer has 804 free rows at teardown. This
capacity proves completeness for these cases only. Larger workloads need
a separate capacity decision before running. Scalar retention removes the
growing observer graph; packing, snapshots, wrappers, and coroutine walks
still add execution and allocation costs.

### Commands and resource boundaries

The candidate uses `specs/transcript-paint-checkpoints-verification/run.py`.
The unchanged snapshot uses its existing `comparison_run.py`. Pass a fresh
absolute output directory and the unchanged node
`tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash-timing]`
to each runner. Set `PYTEST_PLUGINS=gap_probe`, `SPR_GAP_PIPELINE=1`,
`PYTHONPATH=<probe-directory>:<selected-source-root>`, and
`SPR_GAP_PROBE_OUT=<fresh-output>/probe.json`. Both runners use the
canonical wrapper, serial execution, and the existing 600-second timeout.
The [sanitized record](scalar.json) retains expanded pytest commands,
source hashes, resource evidence, timings, and raw-input hashes.

Launch with `systemd-run --user --wait --pipe --collect`, an absolute
runner path, the selected source directory as `WorkingDirectory`,
`CPUQuota=200%`, `MemoryMax=6G`, and `MemorySwapMax=0`; run the child through
`nice -n 15 ionice -c 3`. Each runner verifies effective limits before pytest.
Live checks confirm active services and Nice=15 test processes. Memory
events and CPU throttling stay zero; both services exit successfully.
The initial candidate launcher uses a relative runner path from the home
directory. Python exits 2 before pytest. The corrected launcher sets the
working directory and uses an absolute runner path; no test retry occurs.

Before launch, the host exposes 28 logical CPUs, 13,400 MiB available RAM,
and 7,401 MiB used swap. Zero cgroup swap prevents these processes from
adding swap use. These checks do not prove desktop responsiveness.
The Hermes background-terminal tool is unavailable. The command tool
tracks waiting services; no shell backgrounding occurs.

Candidate and baseline runtime hashes match the failed renewal. Snapshot
imports resolve to its three separate runtime files; slot preparation is
absent there. Both cases use identical probe and benchmark bytes. Before
and after source hashes match within each run.

### Measurements and causal limits

The [validator](scalar_analyze.py) checks exact benchmark max, p99, and
dropped-frame aggregates. Every paint has a containing callback. The
[archive](scalar-traces.json.gz) retains pipeline events intersecting each
run's twenty largest intervals, plus all work spans and paints. Selected
windows retain their endpoint callbacks. Full raw traces remain local in
`scalar-candidate/` and `scalar-baseline/`; raw hashes preserve that boundary.

| Run | Cycle p95, ms | Cycle maximum gaps, ms | Maximum outer batch, ms | Top twenty with generation-2 collection |
| --- | --- | --- | --- | --- |
| Candidate | 277.839 / 270.962 | 45.102 / 45.675 | 30.529 | 11 |
| Baseline | 281.585 / 274.239 | 36.093 / 33.987 | 31.102 | 15 |

No observed outer batch exceeds the benchmark's frame period. This checks
the observed diagnostic spans only; it does not close M-9 acceptance.
The prior dictionary observer's largest gaps are 344.215 and 328.835 ms.
The bounded pair has much smaller gaps, which supports the observer-retention
concern. Different processes, host state, and observer execution costs
prevent a controlled estimate of that overhead.

Candidate movement 198 has the largest 45.674768975004554 ms gap.
Callbacks cover 43.211 ms, with 2.464 ms outside them. Layout spans cover
28.161 ms. Two reconciliation layouts contribute 16.418 and 10.476 ms;
generation-2 collection contributes zero. Smaller collections still occur.
The two longest overlapping callbacks take 30.626 and 21.629 ms in full;
these durations extend outside the gap and must not be added. No recorded
timer-update boundary starts inside this interval.

Baseline movement 9 has the largest 36.09256795607507 ms gap. Callback
coverage is 33.856 ms; generation-2 collection overlaps 17.369 ms, and layout
overlaps 22.200 ms. Nested spans overlap and must not be added.

The candidate trace identifies consecutive reconciliation layouts as a
remaining diagnostic target under THQ-D14/THQ-D16. It does not establish
why a timer update does not occur within that interval, exclude indirect
TG-2 costs, or explain the historical 0.2155679976567626 ms acceptance
excess. The next bounded analysis must relate retained callback, batch,
and deadline boundaries to those two layouts before proposing a runtime
change. Missing timer identity limits causal claims about pause/resume
events; labels alone do not identify individual timers. No further mounted
run or runtime repair follows this pair.

### Verification and hygiene

Result counts, benchmark equality, source and raw hashes, resource records,
buffer completeness, full-trace paint coverage, selected-window coverage,
and archive round-trip checks pass. The failed TG-AC4 comparison remains
the acceptance result; the diagnostic tasks do not close SPR-T4.

Full repository and full TUI suites do not run because this task changes
diagnostic instrumentation only. The project requires targeted TUI checks.
No functional test changes, so a separate added-test run does not apply.
The standalone offline check verifies the new buffer logic. No baseline
runtime suite is required for unchanged production code; the prior pipeline
pair remains historical evidence. Ruff, compilation, all 127 local links
across five Markdown files, whitespace, privacy checks, and shared skill
links pass. The initial link checker rejects a valid directory link;
the corrected checker accepts existing file and directory targets.

The canonical TUI skill records scalar retention, overflow, and attribution
limits. Project, feedback, user, and reference memory writes are skipped:
tracked code, evidence, and skill history own these facts. No stale memory
is identified. Deployment, data migration, and recovery are outside this
diagnostic; runtime and durable data stay unchanged. The commit excludes
inherited runtime, test, and skill edits. No branch switch or push occurs.

## Retained-boundary analysis, 2026-10-21

The offline analysis passes archive, raw-window, and interval-accounting
checks. Both candidate layouts occupy one callback without a yield. Its
span contains the next nominal timer deadline. Actual timer readiness,
layout call sites, and historical TG-AC4 causation remain unverified.
The failed comparison remains the acceptance result; no runtime repair or
mounted run follows this analysis.

SPR-T4-BOUND1 and SPR-T4-BOUND2 in the
[series index](../../../2026-10-20-session-presentation-index.md)
own this continuation from `06b6e7e4382`. Motion M-9 rule 4 in
`docs/motion-concept.md` and THQ-D14/THQ-D16 own the work and paint
boundaries. No shared contract, assertion, threshold, timer, collection
policy, dependency, or runtime file changes.

### Method and checks

The [offline analyzer](boundary_analyze.py) requires the retained local
`scalar-candidate/probe.json` and `scalar-baseline/probe.json` files. A clean
checkout lacks those raw inputs. Run it from the repository:

```bash
nice -n 15 ionice -c 3 python3 specs/session-presentation-verification/geometry/range/boundary_analyze.py
```

The [result](boundary.json) records the analyzer and input hashes. The
analyzer verifies the scalar archive hash against `scalar.json`, then
verifies each full raw probe against its archived hash. It compares every
retained pipeline event intersecting each largest gap with the full raw
events. Paints, work spans, retention counts, and probe, benchmark, and
window hashes also match. Before/after runtime hashes match in the archived
commands. These are recorded-run checks, not current runtime acceptance.

The analyzer clips work at the two compositor-entry timestamps. It counts
nested intervals once, in this order: generation-2 collection, layout,
other callback time, then time outside callbacks. Each partition sums to
its gap. Callback intervals do not overlap. The results agree with the
independent aggregates in `scalar.json`. All scalar buffers report zero
overflow. Full raw files remain local; `boundary.json` retains the selected
boundaries and input hashes without duplicating those files.

### Candidate and baseline boundaries

Candidate cycle 1, movement 198, has a 45.674768975004554 ms gap. Callback
462210 begins 14.177 ms after the previous compositor entry, runs for
30.625883024185896 ms, and ends 0.872 ms before the next entry. Its thread
CPU time is 30.373 ms. Both reconciliation layouts occupy this callback:
16.418 ms, then 10.475 ms. They cannot admit another event-loop callback
between them. The probe does not distinguish full layout from visible-only
layout, or identify the two call sites.

One outer batch opens and closes within callback 462210, lasting 30.171 ms.
A second opens 0.033 ms after that batch closes and lasts 27.413 ms. Both
remain below the recorded benchmark frame period, but their short release
does not yield the event loop. Callback 462217 records the endpoint paint
while batch depth remains one. No `_on_timer_update` begins inside the gap.
The next recorded update begins 28.365 ms after the endpoint paint.

The preceding update has a containing timer tick with deadline
66033.8333096588 ms, interval 16.666666666666668 ms, and `skip=False`.
Adding one interval gives 66050.49997632547 ms. This nominal deadline lies
0.689 ms after callback 462210 starts, during its outer batch. This is an
arithmetic inference. Missing timer identity and sleep/ready state prevent
proof that this timer is active and ready at that instant. Pause/resume
labels alone cannot supply that proof.

The local Textual 8.2.8 `Screen._on_timer_update` pauses its timer and
services drawing only at batch depth zero. `Screen._refresh_layout` can
queue `_compositor_refresh` with `call_later` while a batch is open.
The candidate endpoint is consistent with that queued path; the saved
coroutine leaf does not prove its caller. The benchmark records compositor
entry, so the endpoint callback's full duration lies partly beyond this
gap and must not be added to it.

Baseline cycle 0, movement 9, has a 36.09256795607507 ms gap. Its next
timer-driven update begins 15.902 ms after the preceding compositor entry,
with batch depth zero. Generation-2 collection contributes 17.369 ms inside
that update's layout. No outer batch intersects this baseline interval.

The mutually exclusive partitions are:

| Contribution, ms | Candidate | Baseline |
| --- | --- | --- |
| Generation-2 collection | 0.000 | 17.369 |
| Layout excluding generation-2 collection | 28.161 | 4.831 |
| Callback time excluding both rows above | 15.050 | 11.656 |
| Time outside callbacks | 2.464 | 2.237 |
| Total measured gap | 45.675 | 36.093 |

### Limits and next bounded action

The callback prevents timer delivery during its execution. The trace does
not establish timer readiness, the reason this layout pair is required,
or a safe point for another paint. The prior TG-AC4 excess remains
unexplained; different instrumented runs cannot establish its cause.
These observations support further attribution under THQ-D14/THQ-D16,
not a runtime change or an acceptance result.

Before another mounted diagnostic, extend the bounded observer with the
screen-update timer's identity and numeric `_run` sleep/active/deadline
state. Record the owning layout call site and its `scroll` argument, plus
the endpoint compositor caller. Retain scalar buffers and overflow checks;
do not retain timer objects or frame chains. Verify those fields offline
before a fresh candidate/baseline pair. Preserve all existing clock,
batch, geometry, and benchmark owners. No new pair runs in this analysis.

### Verification and hygiene

The offline analyzer, Ruff, and compilation pass. No production code or
functional test changes, so baseline/final runtime suites and an isolated
changed-test run do not apply. Full repository and full TUI suites, PTY,
providers, startup, integration, recovery, and acceptance renewal do not
run. All 132 local links across five Markdown files, privacy, whitespace,
and shared skill links pass. The canonical TUI skill and its output-history
reference record callback boundaries and nominal-deadline limits. Project,
feedback, user, and reference memory writes are skipped: the tracked source,
evidence, and skill notes own these facts; no stale memory is identified.
Deployment and durable data remain unchanged. The commit includes the
analyzer, its result, tracking documents, and new skill notes only. Inherited
runtime, test, and skill changes remain outside the commit. No branch
switch, push, or task process remains.

## Timer-state continuation, 2026-10-21

This diagnostic extends the scalar observer with screen-timer state and
layout and paint callers. TG-AC4 remains failed; instrumented results do
not renew acceptance. Motion M-9 and THQ-D14/THQ-D16 retain ownership.
SPR-T4-TIMER1 through SPR-T4-TIMER3 in the
[series index](../../../2026-10-20-session-presentation-index.md)
own the continuation from `20fa5e73dcb`.

### Method and offline guards

The [timer sampler](timer_state.py) copies timer identity, active state,
task completion, future completion, `_run` line, count, wait time, nominal
deadline, and the actual sleep handle deadline. The observer retains no
timer objects or frame chains in its buffers. `_run.next_timer` is stored
in milliseconds relative to the probe origin; `wait_time` stays in seconds.
A pending sleep and a completed future awaiting task resumption are
separate states. A deadline that passes while a callback runs does not
prove that the future completed or that the timer can deliver a paint.

The [offline check](verify_timer_state.py) uses the installed Textual
8.2.8 `Timer._run` with a controlled sleep future. Sleeping, ready, paused,
and completed states pass before mounting. Timer and caller fields
round-trip through the shared scalar schema; retention and overflow
rejection also pass. The sampler preserves both deadlines because Textual
subtracts 0.5 ms before awaiting `asyncio.sleep` on this host.

The first candidate and baseline pair passes 400 movements, with zero
failures, errors, or skips. However, the nearest Hermes caller is the
`_HermesScreen._refresh_layout` forwarding method. That field does not
identify the window caller. A new offline guard fails on that selection,
then passes after the sampler skips the forwarding method. A second guard
checks queued-call dispatch through `textual.message_pump`. The corrected
pair repeats only because these fields are incomplete; no test flake or
acceptance retry occurs. The [first result](timer.json) and
[first trace archive](timer-traces.json.gz) retain the initial pair.
Its observer-source snapshots and full raw files remain local.

The corrected schema reserves 379 MiB of scalar storage. Pipeline capacity
stays 524,288 rows. Work-span capacity increases from 65,536 to 131,072 rows
because the preceding scalar run leaves only 804 free slots. Paint
capacity stays 65,536 rows. Every buffer and bounded string table must
report zero overflow. Dictionary expansion and JSON writing occur after
measurement and observer teardown; their memory cost remains outside the
scalar reservation.

### Commands and environment

Use the same candidate runner, comparison snapshot, test node, plugin,
and launcher described in the bounded observer section. Replace each
output directory with `timer-final-candidate` or `timer-final-baseline`.
Keep `PYTEST_PLUGINS=gap_probe`, `SPR_GAP_PIPELINE=1`,
`PYTHONPATH=<probe-directory>:<selected-source-root>`, and
`SPR_GAP_PROBE_OUT=<fresh-output>/probe.json`. The canonical wrapper runs
one worker serially with the unchanged 600-second timeout. No benchmark
assertion or performance threshold changes.

Each service verifies two CPUs, 6 GiB RAM, zero swap, Nice=15, and idle I/O
before pytest. Live service reads confirm those limits. The host has 28
logical CPUs and 12,677 MiB available RAM before the first launch; host
swap use is 7,392 MiB. Zero cgroup swap prevents added test-process swap.
These limits do not prove desktop responsiveness. The command tool tracks
waiting services because the Hermes background-terminal tool is unavailable.
No shell backgrounding occurs.

The baseline's imported geometry, regions, and window modules resolve to
its three separate runtime files. Runtime source hashes match the failed
renewal snapshots. The candidate and baseline use identical observer and
benchmark bytes within each pair. Before/after runtime hashes must match.
Run the [result analyzer](timer_analyze.py) after the corrected pair:

```bash
nice -n 15 ionice -c 3 venv/bin/python specs/session-presentation-verification/geometry/range/timer_analyze.py timer-final
```

The analyzer requires the retained local raw inputs. A clean checkout
cannot repeat it without those files. It verifies test counts, effective
limits, source hashes, benchmark max/p99/dropped-frame equality, paint
callback coverage, timer identity, caller fields, and zero buffer overflow.
The compressed archive retains whole callbacks intersecting the twenty
largest gaps, all work spans, and all paints. Archive round-trip and raw
input hashes preserve the evidence boundary. Callback partitions reuse
`boundary_analyze.interval_partition` so nested work counts once.

### Corrected results and causal limits

Both corrected cases pass: 400 movements, zero failures, errors, or skips.
The earlier pair also passes 400 movements. Every recorded paint has a
containing callback, caller, and one identified screen timer. Max, p99,
and dropped-frame aggregates exactly match the benchmark. Runtime hashes
match before and after each run; memory events and CPU throttling stay
zero. The [corrected result](timer-final.json) records exact values and
hashes. The [corrected archive](timer-final-traces.json.gz) retains selected
callbacks, work spans, and paints.

| Measurement | Candidate | Baseline |
| --- | --- | --- |
| p95, cycles 0 / 1, ms | 312.859 / 306.776 | 290.093 / 273.469 |
| Largest gap, cycles 0 / 1, ms | 33.191 / 38.386 | 32.919 / 43.000 |
| Retained pipeline rows | 300,095 | 289,572 |
| Retained work spans | 67,810 | 62,765 |
| Retained paints | 6,738 | 6,249 |
| Dropped rows or labels | 0 | 0 |

The candidate's largest gap occurs at movement 155 in cycle 1. Callback
363305 lasts 23.787016 ms. The screen timer starts active with a pending
sleep future. Its actual sleep deadline lies 0.826172 ms after callback
entry. At 1.610028 ms, the full layout pauses that same timer. The future
still reports pending at callback exit. The two layout callers are
`window.py:851` (`scroll=False`, 17.111118 ms) and `window.py:860`
(`scroll=True`, 4.197193 ms), both in `_geometry_update`. No screen tick
or timer update runs inside that callback. The endpoint paint runs through
`textual.message_pump:on_callback`, with batch depth one.

This distinguishes a due sleep from a completed future awaiting task
resumption. A separate retained candidate interval at movement 152 starts
with `waiter_done=True`; its endpoint comes directly from layout during
`_on_timer_update`. Another paint path calls `_on_timer_update` directly
from the window's `_paint_pending`. These samples distinguish queued,
timer-task, and direct update paths without inferring them from deadlines.

The baseline's largest gap occurs at movement 162 in cycle 1. Callback
369514 lasts 27.269081 ms. Its sleep deadline is already due by 0.053211 ms
at entry, but its future remains pending. The full layout pauses the timer
0.628664 ms after entry. Both layouts come from the baseline's
`_geometry_update`, at lines 831 and 840. The endpoint also uses queued
callback dispatch with batch depth one. Thus this observed path exists in
both runtime snapshots; it does not isolate a TG-2 regression.

The exclusive partitions for the largest intervals are:

| Contribution, ms | Candidate | Baseline |
| --- | --- | --- |
| Generation-2 collection | 0.000 | 11.722 |
| Layout excluding generation-2 collection | 23.240 | 15.590 |
| Callback time excluding both rows above | 12.120 | 12.803 |
| Time outside callbacks | 3.026 | 2.885 |
| Total gap | 38.386 | 43.000 |

The window source confirms that full layout precedes anchor compensation
and the scroll layout in one geometry transaction. The capacity-removal
repair depends on that compensation before paint. These observations do
not establish a safe yield inside the pair. Samples do not retain every
future transition, and the observer changes execution and allocation cost.
They cannot explain the historical TG-AC4 excess or renew its comparison.
The corrected candidate being below this instrumented baseline changes no
acceptance result.

The next bounded action is an offline owner review of the retained
`_geometry_update` call sites and queued publication under THQ-D14/THQ-D16.
Identify a safe scheduling change that preserves source compensation before
paint and verify its fit with the existing paint-checkpoint requirements.
Further mounted tracing is not required to identify this observed path.
No runtime repair, concept amendment, or new acceptance run follows here.

### Verification and hygiene

The offline timer and caller guards, scalar-retention checks, Ruff, and
compilation pass. The first forwarding-only caller guard fails before its
repair; its corrected isolated check passes before the second pair.
Baseline/final runtime suites and a changed functional test do not apply:
this continuation changes diagnostic tooling only. Full repository and
full TUI suites, acceptance renewal, PTY, providers, startup, integration,
and recovery do not run. Earlier acceptance gates retain their state.

All 142 local links across five Markdown files, archive and raw hashes,
observer provenance, exact timer/caller claims, privacy, whitespace, and
shared skill links pass. All four services exit; no task process remains.
The canonical TUI skill and output-history reference record reusable
readiness and caller-selection details. Project, feedback, user, and
reference memory writes are skipped because tracked source, evidence, and
skill notes own the facts; no stale memory is identified. No dependency or
error-handling policy changes. The changed diagnostic files contain no
unexplained silent catches. Deployment and durable data remain unchanged.
The commit includes diagnostic code, sanitized evidence, tracking, and new
skill notes only. Inherited runtime, test, runner, and skill edits remain
outside the commit. No branch switch or push occurs.

## Geometry publication boundary assessment, 2026-10-21

The offline assessment identifies a missing checkpoint around reasoning
publication. It recommends two uses of the existing checkpoint, with no
yield inside either layout pair. The recommendation has controlled
scheduling evidence; mounted viewport safety and latency remain unverified.
TG-AC4 remains failed. No runtime source or functional test changes here.

### Source and retained evidence

[The checker](publication_check.py) verifies the retained archive against
all ten raw-input hashes and matches the current window to the candidate
trace. [The result](publication.json) records source hashes, Textual 8.2.8
source hashes, source locations, retained callbacks, and controlled outcomes.
The retained candidate and baseline are diagnostic snapshots, not renewed
acceptance runs.

Both largest gaps resume `ReasoningRegions._stage`, complete the full and
scroll layouts in `_geometry_update`, then suspend in `_read`. Each callback
starts at batch depth zero and ends at depth one. The candidate callback
is 363305, cycle 1, movement 155; baseline is 369514, cycle 1, movement 162.
Each snapshot records 400 queued compositor calls at batch depth one.

Current `regions.py:326` publishes the prepared regions in one compensated
transaction. Focus restoration and `retire_pending` follow. Current
`window.py:1389` awaits reasoning reconciliation, then opens a paint slice
at line 1399 without a checkpoint. Empty retirement can complete without
yielding. This source path explains how the observed batch transition can
occur. The trace does not retain every intermediate coroutine frame, so
it does not prove every dynamic caller or the historical TG-AC4 excess.

Textual `Screen._refresh_layout` queues `_compositor_refresh` with
`call_later` when a batch is open. `MessagePump.on_callback` invokes that
callback without a batch check. `_compositor_refresh` reads the compositor's
current map; the queued callback does not capture the intermediate full
layout. Therefore queued dispatch at depth one alone proves neither unsafe
geometry nor a timer callback. A released batch alone also proves no paint.

### Bounded repair recommendation

The existing contracts permit checkpoints at stable publication boundaries.
[TPC-1 and TPC-2](../../../2026-10-20-transcript-paint-checkpoints-spec.md)
own compensation and validation. [THQ-D14/THQ-D16](../../../2026-10-18-transcript-query-scaling-spec.md#implementation-order)
retain the final indivisible transaction and gap diagnosis.
[Motion M-3 and M-9](../../../../docs/motion-concept.md#invariants) retain
the frame owner and accepted blocking limit. History
[B](../../../../docs/output-history-b.md#owners-and-behavior) and
[C](../../../../docs/output-history-c.md#contract-owners) retain source
anchors, charges, and latest-request ownership.

Apply this order in the next bounded runtime task:

1. In `ReasoningRegions.reconcile`, after hidden staging and before the
   existing replacement-pin and target-publication checks, validate `valid`
   and await `window._paint_checkpoint()`. Stop if either check fails.
   Keep the replacement-pin checks after this new yield. Preserve target
   source validation and the uninterrupted commit-to-geometry sequence.
2. In `TranscriptWindowController.reconcile`, after reasoning reconciliation
   returns successfully, validate `valid` and await `_paint_checkpoint()`
   before `_begin_paint_slice`. Stop if either check fails. This boundary
   follows compensation and any retirement yields; it services current
   pending work before the next slice owns a batch.
3. Preserve both layout pairs, follow-generation checks, temporary source
   anchors, target ownership, focus, and retirement charges. Reuse
   `_paint_checkpoint`; add no screen-update call site or timer.

The pre-publication checkpoint paints the retained viewport while staged
regions remain hidden. The post-publication checkpoint paints compensated
geometry. Pending layout can still require the existing geometry path;
this recommendation does not guarantee a paint or reduce a layout's cost.
Do not suppress Textual callbacks or change the global compositor owner.
Do not yield between full layout and source compensation.

The next task needs controlled mounted regressions named
`test_reasoning_publication_services_paint_before_next_slice` and
`test_reasoning_prepublication_checkpoint_rejects_stale_request`.
The first must observe compositor entry before the next slice and unchanged
source row or valid pinned live edge. The second must invalidate the request
at the new yield and observe no old-request publication or lost charge.
Use reading, pinned, and requested-target cases; keep existing source-row
and capacity-removal assertions. Prove the ordering regression fails before
repair. Then renew relevant owner checks and uninstrumented gap evidence
under WR-009. A passing controlled model alone cannot close these gates.

### Verification and exclusions

Run the offline procedure with:

```bash
nice -n 15 ionice -c 3 venv/bin/python specs/session-presentation-verification/geometry/range/publication_check.py
ruff check specs/session-presentation-verification/geometry/range/publication_check.py
```

The checker uses installed Textual layout and callback methods with a
controlled compositor. Two queued callbacks both read the compensated map
at batch depth one. The proposed pre/post checkpoints additionally paint
the retained and compensated maps at depth zero before the next slice.
No controlled paint reads the uncompensated map. Seven guards pass:
layout, layout-widget, scroll, recomposition, outer-batch, invalid-before,
and invalid-after-yield. Source checks confirm the synchronous geometry
transaction and missing caller checkpoint.

The first two checker attempts fail on fixture construction: a class
docstring has no method name, and the screen stub lacks `screen`. Both
fixture errors are corrected. Final offline checks and Ruff pass.
Runtime baseline/final suites and single functional tests do not apply:
only diagnostic tooling and records change. No mounted app, provider,
PTY, startup, integration, recovery, deployment, or durable-data operation
runs. Historical acceptance and all earlier exclusions retain their state.
The controlled compositor does not verify real source-row geometry,
retirement races, native delivery, or paint latency.

SPR-T4-PUB2 records the recommendation and evidence. All 153 local links
across the report, handover, index, and two skill files pass. Ruff,
compilation, whitespace, and shared skill links pass. The canonical TUI
skill records queued publication and the controlled checker. Project,
feedback, user, and reference memory writes are skipped because source,
tracked contracts, and evidence contain these facts; no stale memory is
identified. No dependency or exception handler changes. No task service
starts. The commit includes only this checker, its sanitized result, these
records, and the new skill notes. Inherited runtime, test, runner, and older
skill changes remain outside the commit. No branch switch or push occurs.

## Mounted publication safety blocker, 2026-10-21

The mounted checkpoint candidate fails reading-source safety and is removed.
Both runtime files equal their inherited bytes. TG-AC4 remains failed.
Timing, PTY, startup, integration, recovery, real providers, clean-checkout
verification, and earlier exclusions remain unverified. A passing checkpoint
ordering check does not prove source-row safety.

### Scope and procedure

SPR-T4-PUBFIX1 follows the offline publication recommendation above.
[TPC-1/TPC-2](../../../2026-10-20-transcript-paint-checkpoints-spec.md)
own paint service and source compensation. Motion M-9 and THQ-D14 retain
their frame and final-transaction contracts. No concept changes occur.

The source revision is `ed6a8a811eb`, with the inherited TG-2 working edits.
The existing geometry runner executes five owner files serially: session
rendering, transcript window, geometry, frame continuity, and invariants.
The unit verifies one CPU, 2 GiB RAM, zero swap, Nice=15, idle I/O, and one
test worker before starting. Functional tests retain their 30-second timeout.
The host reports 28 logical CPUs, 11 GiB available RAM, and 7.4 GiB swap in
use before the run. The cgroup prevents test swap use; this does not prove
desktop responsiveness.

The baseline records **455 passed, four failed, and one skipped**. Two frame
failures match the earlier baseline. Two invariants reject the inherited
`window.py:1999` optional-preparation catch because it lacks their exemption
tag. Its comment explains the retry behavior; this task leaves it unchanged.
The Ruff invariant skips because the service PATH lacks the installed Ruff
executable. Standalone Ruff passes; no package is installed.

[The explicit diagnostic](publication_regression.py) observes actual compositor
entry after hidden staging, before commit, and after reasoning reconciliation,
before the next slice. It checks reading, pinned follow, and cold requested
targets at 80×24 and 160×48. Three further cases change request identity,
interaction pins, or cancellation with `call_soon` at the checkpoint yield.
Old reservations must remain charged; discarded staged charges must release.

The initial nine cases fail before repair. The candidate adds only the two
existing checkpoint calls, as [the saved patch](publication-candidate.patch)
records. Seven individual cases pass. Reading cases fail and trigger bounded
fixture and trace checks; the [sanitized record](publication-mounted.json)
preserves every attempt and its source hashes. The initial reading fixture
permits competing optional correction passes. The final fixture isolates
one reconciliation caller, uses 20 reasoning fragments that fit its selected
page, matches source text without gutter glyphs, and asserts unchanged page
IDs. Pinned and target fixtures retain 300 fragments. Source-only cases
check actual published frames independently of checkpoint ordering.

The identical final eleven-case diagnostic runs once per runtime snapshot:

| Snapshot | Passed | Failed | Errors | Skips |
| --- | --- | --- | --- | --- |
| Inherited runtime | 0 | 11 | 0 | 0 |
| Two-call checkpoint candidate | 7 | 4 | 0 | 0 |

All four candidate failures are the two reading sizes under ordering-plus-row
and source-only checks. Pinned follow, requested-target publication, request
invalidation, late pins, and cancellation pass. The eight observation files
per snapshot retain phase, scroll bounds, source rows, and compositor calls.
Source hashes remain equal within every run; the final snapshots differ only
in `regions.py` and `window.py`. Both final runs have zero memory events.

### Observed source-row fault

Both snapshots publish the same displaced rows in the source-only cases:

| Terminal | Expected source row | Published source row | Published scroll / maximum |
| --- | --- | --- | --- |
| 80×24 | 1 | 7 | 12 / 12 |
| 160×48 | 7 | 10 | 0 / 0 |

The candidate services the added paint boundaries, but the first published
reading frames already have reduced scroll bounds. Later final reconciliation
restores the original row. The inherited runtime also paints those displaced
rows during retirement. Thus the source-only result does not depend on a
missing post-reconciliation checkpoint. The exact cause of the temporary
extent reduction, and a shared cause with the two baseline frame failures,
remain unverified. These results do not justify another timing observer.

Next: relate staged and retained body heights, spacer bounds, source-anchor
resolution, and the first full/scroll layouts across region commit and
retirement. Identify the first change that makes the captured source row
unreachable. Preserve both geometry transactions and the final THQ-D14 block.
If a repair needs a changed transaction contract, update its owning spec
before implementation. Restore source-row safety before latency renewal.

### Reproduction and retained state

Run the explicit diagnostic through the existing resource-limited launcher:

```bash
systemd-run --user --unit=hermes-publication-reproduction \
  --property=CPUQuota=100% --property=MemoryMax=2G \
  --property=MemorySwapMax=0 --property=Nice=15 \
  --property=IOSchedulingClass=idle \
  --working-directory="$PWD" "$PWD/venv/bin/python" \
  specs/session-presentation-verification/geometry/run.py \
  range-publication-reproduction \
  specs/session-presentation-verification/geometry/range/publication_regression.py
```

Use a new unit and output directory for each run. The inherited runtime is
expected to fail all eleven diagnostic cases. `reading-source-size0` and
`reading-source-size1` isolate the source-row fault; other cases establish
the missing scheduling boundary. The diagnostic filename does not match
default test discovery. No skip or xfail hides these results.

The candidate patch is evidence and remains unapplied. Byte equality against
the saved inherited files verifies its removal. No final owner selection or
latency gate follows failed reading safety. The retained runtime equals the
owner baseline; the retained changes affect diagnostic tooling and records.
The whole repository and TUI directory suites remain excluded under the
targeted TUI rule. No PTY, provider, deployment, or durable-data check runs.

The canonical TUI skill records the new probe method and the safety blocker.
Project, feedback, user, and reference memory writes are skipped because
tracked source, contracts, evidence, and skill notes own these facts. No
lasting user correction or stale memory is identified. No dependency or
error-handling block changes. The commit includes only the explicit probe,
candidate patch, sanitized evidence, tracking, and new skill notes. All
inherited runtime, tests, runner, and earlier skill edits stay outside it.

Ruff, source compilation, 162 local file links, the new report anchor,
privacy scans, whitespace, and shared skill links pass. The first compilation
check uses an incorrect relative source path; the corrected check passes.
All ten task services exit. The evidence records all run results, including
the baseline Ruff skip and every failed diagnostic. No final runtime-suite
pass, source-row acceptance, latency renewal, or production readiness is
claimed.

## Reading extent repair, 2026-10-21

The bounded repair passes both permanent source-row regressions and all eleven
publication diagnostics. Final owner verification records 458 passed, four
unchanged failures, zero errors, and zero skips. TG-AC4 retains its failed
timing result. PTY renewal, startup, integration, recovery, real
providers, and clean-checkout checks remain unverified.

### Cause and bounded change

SPR-T4-EXTENT1 follows the removed publication candidate. The explicit
source-only cases run at 80×24 and 160×48. The new
[extent probe](extent_probe.py) records cached compositor geometry before and
after region replacement, full layout, source restoration, and scroll layout.
It adds no layout calls, waits, or runtime changes. The first diagnostic fails
because the probe accesses an incorrect anchor field. Removing that unused
field permits both known source-row failures to reproduce. The first attempt
provides no causal evidence.

Both corrected cases retain 22 entries and 24 equal source segments. The old
region measures 45 rows; the replacement's first full layout measures 26.
The maximum scroll offset falls from 31 to 12 at 80×24 and from seven to zero
at 160×48. The first published marker moves from row one to seven and from
row seven to ten, respectively. The final transaction restores 45 rows and
the original source positions.

`TranscriptWindowController._order_children` owns paragraph spacing as well
as sibling order. Its final-pass call adds 19 paragraph gaps. Staged regions
previously reached publication without that call. The repair calls the same
helper after all staged children mount, while the region remains hidden.
It duplicates no spacing rules and adds no layout to either transaction.

The repair also restores the two existing `_paint_checkpoint` calls from the
removed candidate: after hidden staging and before commit, then after
reasoning reconciliation and before the next slice. Existing request and
pin checks follow the first checkpoint. TPC-1/TPC-2 and THQ-D14 retain their
full-layout, compensation, scroll-layout, and final-transaction contracts.
Motion M-9 retains its frame owner. No concept amendment is required.

### Verification and limits

The unchanged-runtime five-file owner baseline records **455 passed, five
failed, zero errors, and zero skips**. Two frame-continuity failures and two
exception invariants match the handover. The additional geometry-ledger
release failure leaves 786,432 bytes reserved during shutdown; its one
isolated unchanged-runtime rerun passes. No baseline failure is changed.
Ruff is available on the service PATH, so its invariant does not skip.

The new permanent regression,
`test_reasoning_replacement_keeps_reading_source_at_each_paint`, fails at both
sizes before repair and passes at both sizes after repair. It observes every
compositor call across replacement and requires the marked source row to
remain fixed on the unchanged selected page. The separate eleven-case
publication diagnostic passes reading, source-only, pinned, requested-target,
request invalidation, late interaction pin, and cancellation checks.
The diagnostic also checks exact source bytes and reservation ownership.

The final six-file owner selection records **458 passed, four unchanged
failures, zero errors, and zero skips**. Both frame-continuity failures and
both exception invariants retain their baseline assertions. All 47 geometry
cases pass; the separate ledger failure does not repeat. No new failure
appears. All six logs contain zero optional-preparation errors. The frame
file logs four git-poll teardown errors both before and after repair, each
reporting a missing `_svc_transcript` attribute. Those errors remain outside
this repair; no shared cause with the frame failures is established.

The [sanitized record](extent.json) owns commands, hashes, limits, results,
and exclusions. The [trace archive](extent-traces.tar.gz) contains two
corrected extent traces and eight passing publication traces. Member hashes
match the raw observations. Source hashes match before and after each
completed run; memory events remain zero. The corrected diagnostic retains
expected failures rather than treating diagnosis as passed acceptance.

All checks use the existing geometry runner and `scripts/run_tests.sh`.
Systemd enforces one CPU, 2 GiB RAM, zero swap, Nice=15, and idle I/O before
serial execution. The 30-second per-test timeout remains unchanged.
The host reports 28 logical CPUs and 12,070 MiB available RAM before final
verification, with 8,340 MiB swap already in use. Test limits prevent added
test swap pressure; no desktop responsiveness claim follows.

Raw evidence directories use the `range-extent-` prefix. The whole repository
and whole TUI suites remain excluded under the targeted TUI workflow. No
timing or PTY acceptance is renewed by these source-row checks. Earlier
scheduling evidence is stale for the changed runtime. No dependency,
database, provider, deployment, concept, branch, or remote change occurs.

### Hygiene and commit boundary

The canonical TUI skill records early paragraph-spacing ownership and both
publication boundaries. Project, feedback, user, and reference memory writes
are skipped: source, contracts, and tracked evidence contain the new facts.
No lasting user correction or stale memory is identified. No dependency or
error-handling block changes. The inherited optional-preparation catch keeps
its retry comment and continues to fail the two exemption-tag invariants.

The repair commit includes only this continuation's runtime hunks, permanent
regression, probe, evidence, tracking, and skill changes. Inherited geometry,
tests, runner, and earlier skill changes remain outside it. Verification uses
the combined working tree; clean-checkout acceptance remains unverified.
No branch switch or push occurs. Rollout and durable-data recovery do not
apply because no deployment or stored-data change occurs.

Final checks pass Ruff, whitespace, 170 local file links, the new report
anchor, skill links, archive and raw hashes, trace privacy, and source-row
consistency. All six task services exit. Memory-event counters remain zero.
No additional test run follows the final owner selection.

Next: refresh the comparison snapshot to retain both committed notice and
publication repairs while excluding TG-2. Renew the affected baseline and
candidate evidence under the existing owners before any PTY renewal.

## Renewal after publication repair, 2026-10-21

SPR-T4-POST1 verifies the refreshed comparison snapshot. The four-case
baseline scroll reproduction passes. All six fresh-process timing cases
pass navigation latency, but their maximum-gap comparison fails TG-AC4.
SPR-T4-POST3 is blocked; owner and PTY renewal do not run.

### Comparison and scroll baseline

The comparison uses committed runtime at `11379ac4493` for `geometry.py`,
`regions.py`, and `window.py`. It retains notice-removal compensation, staged
paragraph ordering, and both publication checkpoints. It excludes inherited
TG-2 changes. Other runtime files, tests, and fixtures link to the candidate.
The fresh import check confirms the three snapshot module paths, their
hashes, the committed repairs, and the absent slot worker and table.

Snapshot preparation first omits the untracked venv link. A later check uses
an incorrect receiver in its notice-compensation assertion. Both preparation
errors are corrected before pytest starts; neither supplies runtime evidence.
The comparison runner changes only `REPO = ROOT`. Its assertions, environment,
resource checks, commands, and benchmark timeout remain unchanged.

The baseline scroll reproduction passes four cases, with zero failures,
errors, or skips. All twelve reconciliation passes retain equal source
anchors. Ten unchanged-page passes retain equal scroll offsets and virtual
heights. The full-app 160×48 case changes pages twice; those two passes stay
outside unchanged-page evidence. The earlier jump does not reproduce.
Source hashes match before and after; memory-event counters remain zero.

Raw evidence uses the `post-publication-` prefix in this directory. The
snapshot and import manifest stay under
`.handoff/spr-post-publication-20261021/`. Timing uses two CPUs, 6 GiB RAM,
zero swap, Nice=15, idle I/O, and serial execution. The canonical test wrapper
keeps the benchmark's 600-second timeout. No test, assertion, workload,
threshold, runtime source, dependency, concept, or stored-data change occurs.

### Paired timing result

The [sanitized record](post-publication.json) owns exact commands, source
hashes, resource checks, test counts, raw-input hashes, and exclusions.
The [trace archive](post-publication-traces.json.gz) retains all four scroll
observations, all 1,200 timing samples, and resource accounting. Its decoded
content matches the raw observations and selected benchmark fields.

| Phase | Run | Cycle p95 values, ms | Largest paint gap, ms |
| --- | --- | --- | --- |
| Baseline | 1 | 203.120 / 205.094 | 26.745 |
| Baseline | 2 | 254.066 / 220.197 | 33.450 |
| Baseline | 3 | 240.975 / 223.592 | 35.770 |
| Candidate | 1 | 246.796 / 231.564 | 35.176 |
| Candidate | 2 | 239.520 / 225.935 | 36.301 |
| Candidate | 3 | 220.990 / 243.602 | 39.161 |

Each case passes two cycles of 100 movements, with zero failures, errors,
or skips. The aggregate gate fails: the candidate maximum is
39.160752028692514 ms, above the baseline's 35.770157002843916 ms by
3.3905950258485973 ms. Source and shared-fixture hashes match before and
after; memory-event counters remain zero. The cause remains unverified.
These measurements contain no causal tracing and prove no performance gain
or statistical effect. The separate 33 ms paint gate remains open.

WR-009 stops runtime checks after the completed six-case comparison. No
owner selection, PTY run, extra benchmark, or runtime repair follows.
TG-AC3's pre-code checks renew; full source-row and terminal renewal remain
partial. TG-AC2 keeps its historical synthetic evidence; its owner renewal
remains unrun on this candidate. Startup, integration, real providers,
clean-checkout checks, historical fallback causes, the SPR-T3 spacer state,
recovery, and the extra 100×32 resize retain their open states.

### Hygiene and next action

The evidence commit includes this report, the index, the handover, the range
criterion table, and the two sanitized artifacts. Inherited runtime, tests,
runner, and skill changes remain outside it. No branch switch or push occurs.
No deployment or durable-data change requires rollout or recovery checks.
The whole repository and whole TUI suites remain excluded under the targeted
TUI workflow. No test changes, so an added-test isolated run does not apply.

Skill and memory writes are skipped: existing snapshot notes cover the
procedure, and tracked owners contain the new measurements. No new API,
lasting correction, or stale matching memory is identified. Error-handling
blocks and dependencies remain unchanged; earlier invariant and teardown
failures retain their recorded scope.

Final checks pass all 146 local links across the four changed Markdown files,
Ruff on the local collector, whitespace, privacy, archive and raw-input hashes,
and shared skill links. All task services exit. The batch service exits with
status 1 because the final maximum comparison fails; its six pytest services
exit successfully. No extra test follows that failed gate.

Next: attribute the candidate's excess on the repaired publication path
before another acceptance renewal. Use the existing bounded diagnostic
owners; do not change the workload, maximum comparison, or paint threshold.
The historical failed comparisons remain evidence. More uninstrumented
repetitions cannot identify the cause. SPR-T4 stays in progress.

## Interleaved gap diagnostic, 2026-10-21

SPR-T4-MIX1 tests whether the post-publication TG-AC4 excess is a real shift
or run-order noise. The user selects this WR-009 diagnostic on 2026-10-21.
It cannot renew TG-AC4, whose protocol is three baseline then three
candidate runs. It does not identify a cause.

### Method

Sixteen fresh-process runs use the existing gap target, runners, snapshot,
and limits: eight baseline and eight candidate cases in `BCCB` order four
times. This order cancels linear drift between phases. Each run uses two
CPUs, 6 GiB RAM, zero swap, Nice=15, idle I/O, and the 600-second timeout.
The baseline is the post-publication snapshot at `11379ac4493`, TG-2 absent.
The candidate is the current tree; all six module hashes match the
[post-publication record](post-publication.json) before the first run.
No runtime, test, workload, assertion, or threshold changes. The
[sanitized record](interleaved.json) owns per-run values, hashes, resources,
and the analysis. Raw directories use the local `interleaved-` prefix.

### Result

All sixteen runs pass p95 checks with zero failures, errors, or skips.
Source hashes match before and after each run. Memory events, CPU
throttling, and dropped frames stay zero. One-sided p-values below come
from exact permutation tests over the sixteen run values.

| Measure | Baseline | Candidate | Difference | p |
| --- | --- | --- | --- | --- |
| Run maximum gap, mean ms | 32.489 | 34.601 | +2.111 | 0.052 |
| Run maximum gap, median ms | 32.118 | 34.896 | +2.778 | 0.058 |
| Largest of eight runs, ms | 38.348 | 36.658 | −1.690 | — |
| Cycle p99 gap, mean ms | 21.025 | 21.150 | +0.126 | — |
| CPU time per run, mean s | 55.59 | 61.63 | +10.9% | 0.0002 |

Facts: the candidate uses more CPU in every BCCB block. Its run maxima
are about 2–3 ms higher at the edge of the 0.05 significance level. The p99
gap does not change. With the literal largest-value rule, this sample
passes: the baseline's 38.348 ms exceeds the candidate's 36.658 ms.

Inference: the TG-2 changes add CPU work that lengthens the largest gaps
by a small amount. The literal TG-AC4 rule cannot detect that shift
reliably. If both phases had the same gap distribution, the candidate's
largest value would still exceed the baseline's in about half of all
comparisons. The 0.216 ms capacity-repair excess has a mean difference of
−0.19 ms (p = 0.55); that excess was noise.

Unknown: which TG-2 path uses the extra CPU. CPU time covers the whole
pytest process, including setup outside measured movements.

### Next action

Two decisions belong to the user. First, TG-AC4 needs a rule that can
separate a regression from run noise, such as interleaved runs compared
by median with an absolute ceiling. Changing the approved range spec
requires its review rules. Second, attribute the CPU difference with a
deterministic CPU profile of both phases instead of more gap tracing. CPU
totals vary less than gap maxima. TG-AC4 stays failed; owner and PTY
renewal, startup, integration, and recovery retain their open states.

## TG-AC4 renewal and owner and PTY checks, 2026-10-21

SPR-T4-MIX3 renews TG-AC4 under the amended rule, then renews the
nine-target owner selection and the four-setting native PTY matrix. All
three gates pass. The [sanitized record](mix3.json) owns per-run values,
per-file counts, hashes, resources, and the analysis. Raw directories use
the local `mix3-` and `native-mix3` prefixes and
`../range-mix3-*-20261021/`.

### Gap sample

Sixteen fresh-process runs use the MIX1 runner with a new output prefix:
eight baseline and eight candidate cases in `BCCB` order four times. The
baseline is the post-publication snapshot at `11379ac4493`, TG-2 absent.
The candidate is the working tree at `1e11258475d` plus the inherited TG-2
edits. Module hashes match the MIX1 sample before the first run. Each run
uses two CPUs, 6 GiB RAM, zero swap, Nice=15, idle I/O, and the
600-second timeout. No runtime, test, workload, or threshold changes.

All sixteen runs pass p95 checks with zero failures, errors, or skips.
Source hashes match before and after each run. Memory events, CPU
throttling, and dropped frames stay zero.

| Measure | Baseline | Candidate | Rule | Result |
| --- | --- | --- | --- | --- |
| Median run maximum, ms | 32.898 | 33.617 | Candidate ≤ baseline + 3 | +0.719, pass |
| Largest run maximum, ms | 37.898 | 38.850 | Every run ≤ 43.094 | pass |
| Cycle p99 gap, median ms | 20.860 | 20.889 | — | — |
| CPU time per run, mean s | 55.17 | 60.46 | — | +9.6% |

Exact one-sided permutation tests give p = 0.24 for the mean and the
median run-maximum differences. This sample does not repeat MIX1's
+2 ms shift at that significance level. The CPU cost persists; SPR-T4-MIX4
owns its attribution.

### Owner selection

The nine-target selection runs serially at one CPU and 2 GiB RAM with
`geometry/run.py`. It records **342 passed, four failed, zero errors, and
zero skips** across 346 cases. Source hashes match before and after;
memory events stay zero.

Two failures match the earlier baseline:
`test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]`
and `test_reasoning_region_commit_preserves_children_controls_and_live_tool`.
Two failures are new:
`test_tpc_checkpoint_cannot_restore_invalid_reader_intent[follow-before]`
and `test_tpc_requested_target_cannot_paint_before_anchor_restore[reading-size0]`.
Both fail in fixture setup at `settle`, where
`service.writer.drain(time.monotonic() + 5)` returns false before any
behavior assertion. Each passes two isolated reruns under the same limits.
They are recorded as setup-timeout flakes; the drain delay's cause is
unverified.

### Native PTY matrix

The [PTY probe](pty_probe.py) runs at two CPUs and 6 GiB RAM. The first
launch used one CPU and 2 GiB; the probe's limit guard rejected it before
any case started. In the corrected launch, 80×24 with effects off and on
and 160×48 with effects off pass. The 160×48 effects-on case fails in setup:
the probe's `writer.drain` five-second wait returns false before the wheel
phase. That case passes two isolated reruns.

The four passing settings cover 203 navigation paints; every paint is
eligible and keeps its expected row. Each setting passes the pinned resize,
the late hint read, and the late body page, with focus on `OutputPanel`.
Source hashes match before and after. The
[frame archive](native-mix3-frames.jsonl.gz) holds 7,950 paint and event
records from the four passing settings, in the `case`/`kind`/`record`
form of the earlier archive.

### Commit boundary and limits

After these checks, the flagged catch in `_prepare_slot_blocks` gains an inline
`il-ex-1-exempt` tag; this is the only change. `tests/tui/test_invariants.py` then
passes 248 cases with zero skips, Ruff on PATH included. Ruff F841, F821,
and F811 checks pass on the three runtime owners and geometry tests.
The evidence above used the untagged `window.py` bytes
(`c0f563a2…`); the committed file differs only by that comment. Commit
`2f2de081610` contains the TG-2 runtime, its tests, the runner change,
and the TG-2 skill notes.

The whole repository and whole TUI suites, startup, series integration,
recovery, clean-checkout checks, real providers, and the separate 33 ms
paint gate stay outside this check. The two baseline continuity failures,
the setup drain delay, and the extra 100×32 resize keep unverified causes.
