# Resize tracing and current visual acceptance

Current visual checks pass. The original upstream anchored-resize trigger and
its causal before/after repair proof remain unverified under TVR-AC3. Historical
baseline attribution and the upstream context-loss trigger remain unknown.
This report does not replace those historical findings with current success.

## Current result

The baseline selections report 669 passed and 16 benchmark skips. Final
integration reports the same totals in 211.14 seconds. All 16 flow/settings
cases retain every paint, ordered causal events, and accepted/projected source
snapshots. All eight resize-state observations and four real terminal settings
pass. The 16 skipped resource benchmarks require `HERMES_HISTORY_BENCHMARK=1`;
this task does not run them or the full TUI directory.

[The machine-readable report](results.json) records zero unexplained blanks,
zero mapped-anchor movement, zero required source-row failures, zero source
retention differences, zero completed pinned geometry failures, and zero
terminal cell failures. All before/after source hashes match within each run.
The terminal settings cover 80×24 and 160×48 with effects disabled and enabled.
They record 478, 582, 426, and 480 paints respectively.

## Causal trace and dispositions

`FrameRecorder` records resize request and delivery, density layout, source
anchor capture, reconciliation, page selection, geometry scope, source-map
resolution, compensation, replacement, admission, eviction, user scroll,
collapse/expansion, and completed paint. One monotonic sequence links every
paint to its causal events. UTC timestamps use RFC 3339 with `Z`.

Each mapped resize marker retains its source ID, byte offset, entry/revision,
row, width, and user-scroll counter. Painted frames retain spacer/control
regions, view/host identities, reveal state, ledger totals, and source ranges.
The recorder preserves original methods and adds no runtime timer or await.

The report lists 14 transient pinned lag intervals with exact frames, source
phases, geometry references, gaps, recovery frames, and measured duration.
The largest gap is 120 rows during explicit navigation. The longest measured
interval is 0.15943094600152108 seconds. No completed valid pinned geometry
batch retains a gap. These instrumented timings are not performance targets.

Initial blank intervals precede the first visible code row. Later blank
intervals occur during recorded code collapse and live navigation. The
classification requires a preceding collapse and no intervening visible code.
Delay cases retain every eligible source row through recovery and finalization.
All four flows preserve exact accepted/projected source byte counts.

The 160-column pinned resize can paint the smaller screen before
`OutputPanel.on_resize` runs. The trace classifies the clipped old viewport as
resize-delivery follow lag. Completed geometry then follows the new maximum.
This does not identify the original reported anchored-resize trigger.

## Fixture and terminal corrections

An effects paint can arrive before resize delivery. `expect_resize` therefore
requires the target app size and matching delivered pane size before it
signals `resize_painted`. Every-paint sampling remains active during that wait.
The overflow fixture focuses OutputPanel before PageUp and End, then checks
mapped anchored growth and actual pinned rejoin.

The first terminal comparison finds cropped 80-column captures despite correct
later child geometry. The parent uses a fixed 0.3-second wait after restoring
the original size. The corrected parent instead waits for the restored-size
paint receipt and requires `print(107)` in the actual tmux screen. All four
renewed terminal settings pass. The anchored marker stays inside the pane and
retains the same row in actual terminal cells before and after resize.

Earlier recorder failures and cropped terminal captures remain in the
`diagnostic-*` directories. They are diagnostic harness failures, not accepted
runtime evidence. A negative control removes the final terminal marker and
makes the report exit 1; [its result](negative-control.json) preserves that
expected failure. Unmodified current evidence produces exit 0.

## Reproduction and attribution

Each run retains its pre-execution manifest, exact invocation, environment,
installed dependency versions, executable/module aliases, Git base revision,
worktree patch, and before/after Python source hashes. Integration uses base
`e53e999cce44aa213fc5a531ab90756770116efd`; final terminal runs use base
`7b5b0ea9d8dcda63bc4d54d0a6deaa458428ba59`. Concurrent documentation commits
advance the branch during execution; each manifest retains its actual base.
Verified production runtime and recorder hashes match the current files. The full base archive
remains in the raw `/tmp/tvv-visual-*` run. The recorded Git revision plus
`worktree.patch.gz` reconstructs the same tracked source without that duplicate
archive. No external editable dependency needs a separate source snapshot.

`manifest.original.json.gz` preserves the pre-execution metadata. The published
`manifest.json` adds Git reconstruction and raw-run pointers. Environment
hashes refer to the unchanged published environment files. Logs replace home
and pytest temporary-directory paths with aliases; XML aliases are escaped.
Raw synthetic traces and terminal bytes are retained with gzip compression.
[The inventory](inventory.json) records each retained artifact's SHA-256.

`integration/` contains all frame cases from the 14-file integration selection.
`baseline/` and `baseline-controls/` contain its before-edit selections.
`terminal-80-off/`, `terminal-80-on/`, `terminal-160-off/`, and
`terminal-160-on/` contain final terminal evidence. Each terminal run retains
readiness, actual screen captures, bytes, child result, and cleanup receipts.
The child closes its synthetic database; the parent removes its tmux session.

The final terminal harness changes after integration. Final terminal runs
verify that version independently. The production runtime and frame recorder
remain unchanged after integration. Unrelated archive-display removal edits
remain in the tested worktree and retained patch; this task does not commit
them. The isolated single-case debug runs lack a pre-execution manifest and
are not acceptance evidence. The final integration supersedes those runs.

Run the report from the repository root:

```bash
venv/bin/python specs/tvv-verification/visual_acceptance_report.py \
  --integration specs/tvv-verification/remaining/visual-acceptance/integration \
  --terminal specs/tvv-verification/remaining/visual-acceptance/terminal-80-off \
  specs/tvv-verification/remaining/visual-acceptance/terminal-80-on \
  specs/tvv-verification/remaining/visual-acceptance/terminal-160-off \
  specs/tvv-verification/remaining/visual-acceptance/terminal-160-on \
  --output /tmp/tvv-visual-rechecked.json
```

The command must exit 0 and report `current_visual_passed: true`. Exact test
and terminal invocations are in each run's manifest. `run_snapshot.py` retains
the manifest/snapshot helper used for these runs. The report rejects incomplete
setting matrices, missing source data, changed hashes, marker failures, and
terminal cell failures.

## Scope and remaining uncertainty

TVR-T2 is complete. TVF's bounded repair meets its acceptance criteria. Current
TVV-3 visual checks pass. TVR-T3 and parent TVV-T5 retain only TVR-AC3's original
causal gate; a current non-reproduction cannot prove that historical cause.
The report does not approve production readiness, benchmark performance, or
shared-concept changes. No production runtime, dependency, durable application
data, or deployment changes occur in this tracing task.

Skill guidance and `agents-links check` are updated. Project, feedback, user,
and reference memory writes are skipped because this task adds no lasting
fact absent from the code, skill, spec, and history. Existing exception paths
remain unchanged; the new tracing code propagates failures.
