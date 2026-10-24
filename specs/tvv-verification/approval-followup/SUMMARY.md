# TVV approval follow-up

The isolated implementation check reports 645 passed and 16 benchmark skips.
The real terminal replay passes. Visual acceptance fails: both 80×24 delay
cases paint blank code frames and end below the live edge. The original
upstream context-loss trigger remains unknown. No runtime edit or review pass
runs in this continuation.

## Revision and procedure

The procedure exports `b87d5f20f8faef813f1ac797de659929bc005fce` through
`git archive` into `/tmp/tvv-isolated-ycm0soxu`. The snapshot shares the
existing virtual environment and contains none of the independent working-tree
edits. No branch switch, push, deployment, or data migration runs.

Linux uses Python 3.11.13 and Textual 8.2.8. The scoped procedure runs once:

```bash
TVV_TRACE_DIR=/tmp/tvv-isolated-evidence/traces timeout 1200 \
  scripts/run_tests.sh \
  tests/tui/test_transcript_anchor.py \
  tests/tui/test_transcript_copy.py \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_replay.py \
  tests/tui/test_transcript_panel_integration.py \
  tests/tui/test_archive_stream_effects.py \
  tests/tui/test_transcript_resources.py \
  tests/tui/test_transcript_frame_continuity.py \
  tests/tui/test_tool_mount_order.py \
  tests/tui/test_archive_code_controls.py \
  tests/tui/test_scroll_integration.py \
  tests/tui/test_scroll_rejoin_pinned.py \
  tests/tui/test_invariants.py
```

The [scoped log](isolated-scoped.log.gz) reports 645 passed, 16 skipped,
zero failed, and 173.44 seconds. The dirty-tree result contains one additional
invariant test outside this commit. The project targeted-TUI policy excludes
the full default suite. No tests change, so new-test, baseline-before-edit,
and between-run single-test checks are skipped.

The terminal procedure copies the existing external `terminal_probe.py` into
the snapshot. [Metadata](metadata.json) records its SHA-256; this harness
is additional verification code, not part of the tested implementation commit.

```bash
PYTHONPATH=. timeout 120 venv/bin/python \
  specs/tvv-verification/terminal_probe.py \
  --output /tmp/tvv-isolated-terminal
```

The child runs `hermes_cli/tui/app.py`, with `TERM=xterm-256color`, effects
disabled, and sizes 80×24 and 100×32. The [result](terminal/result.json)
records 223 paints, exact source retention, anchored-frame continuity, and
final pinned scroll 151 of 151. Readiness, resize, and both cleanup records
are retained in `terminal/`. Home-directory paths in the child log are
redacted before publication. Terminal bytes and frames contain synthetic data.

## Trace review and dispositions

The review reads all 40 prior traces and all 40 isolated traces, including
their source snapshots. Prior evidence contains 2,636 paints; isolated
evidence contains 2,558. All 95 source snapshots in each run report `ok`,
with accepted bytes equal to projected bytes and retained UTF-8 bytes.
This evidence excludes capture loss in these bounded synthetic flows.

[Prior audit](prior-traces/audit.json) records all 43 pinned-lag intervals.
[Isolated audit](isolated-audit.json) records all 47 isolated intervals.
Each interval has its first and last frame, maximum gap, observed duration,
and recovery frame or an explicit missing recovery. Durations end at the last
observed paint; they do not establish behavior after teardown. All trace and
source inputs are retained as gzip files in the matching directories.

| Flow and settings | Disposition |
| --- | --- |
| Turns, both sizes and effect settings | Sources remain exact. Pinned movement accompanies content growth. Passing final frames do not prove that every preview transition is continuous. |
| Overflow, both sizes and effect settings | Every headless run ends anchored after the attempted End input. The scenario never focuses OutputPanel before keyboard input, so successful input delivery is unverified. The focused terminal replay rejoins. Classify as an input-delivery evidence gap, not a proven runtime End defect. |
| Paging, both sizes and effect settings | Intentional collapse explains blank frames during `paging-live`. The `resize-pinned` phase actually remains anchored in every run. The prior 80×24 effects-on trace has additional blank frames 76–77 during anchored resize. Source remains retained; resize compensation needs separate reproduction. |
| Delays, 160×48, both effect settings | Sources remain exact. Pinned lag follows content and layout growth; intervals recover within the recorded trace. These scenarios still lack every-paint source assertions. |
| Delays, 80×24, effects off | Prior frames 41–42 and isolated frame 48 have no code rows during final settlement. The same displayed code revision surrounds the prior blank frames. The isolated final gap is 61 rows. Classify as layout/follow failure, not capture loss. |
| Delays, 80×24, effects on | Prior frame 67 and isolated frame 51 have no code rows during final settlement. The isolated final gap is 61 rows. Source remains exact. Classify as layout/follow failure. |

The eight revision-growth cases retain `print(101)` in every asserted paint.
Boundary, copy, anchored-growth, removal, range/control, fault, retirement,
region, and context-free mount assertions pass in the isolated scope.
Blank frames during the region test's explicit unload are intentional.
Repeated `print(51)` and `print(104)` markers in fallback/fault traces come
from repeated synthetic writes; marker duplication alone is not duplication
of one source row. These cases do not close the broader investigation.

The retained baseline matrix has 16 traces. Its two effects-on timeouts
remain incomplete baseline evidence. The invocation index does not name
the exact `baseline-isolated` invocation; its immutable before-fix provenance
remains unverified. TVV-T1 stays in-progress.

## Owners and required next work

`docs/streaming-concept.md`, I-1, owns archive text and the preview writer.
`docs/concept.md`, UX guarantees 4 and 8, owns focused-block reflow and live-tool
placement. `docs/output-history-b.md`, Owners and behavior, owns source anchors
and reservations. `docs/output-history-c.md`, Contract owners, owns navigation
and failure preservation. `docs/motion-concept.md`, M-3 and M-6, owns frame
scheduling and text visibility. No concept changes run.

`window.py::_geometry_update` at lines 677–695 performs synchronous layout
compensation only for an anchored reader. `_restore_anchor_position` at
lines 712–715 sends pinned panes to the deferred follow owner.
`output_panel.py::scroll_end_if_pinned` at lines 430–451 defers twice.
These paths are concrete leads for the pinned blank/follow failure; traces
do not establish a single complete cause. The proposed repair and named
assertions are recorded in the owning spec before any further runtime edit.

SRJ-2 owns a failed Space resume. These flows use End or controller navigation,
so they do not prove the same cause or transfer ownership to SRJ-2.
The upstream app-context trigger remains unconfirmed.

Skill and memory additions are skipped: no runtime API changes, and this
tracked report owns the findings. Existing memory indexes remain valid.
No exception handlers or dependencies change.
