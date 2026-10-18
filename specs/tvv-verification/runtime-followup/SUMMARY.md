# TVV runtime follow-up

The geometry, mounting-context, and candidate-page fixes run in the current
`dev` worktree. The original upstream context-loss trigger remains unknown.
Overall acceptance remains failed: the approved third scoped run has three
failures. Its exception-logging invariant passes after a comment correction;
two scroll fixture failures remain unclassified against an unchanged baseline.
No fourth scoped run executes.

## Changes and evidence

The controller batches geometry mutation, changed-widget cache invalidation,
layout, and anchor compensation. Archive mounts enter the attached parent's
app context. Anchored candidate pages start at the located source segment.
The exact-content gate applies only when the old row has an exact source map;
source-free, endpoint, and unmappable fallback anchors retain their owners.
Failed location or omitted-source candidates preserve the old view and charges.

The bounded page probe observes revision 121, segments 0–92, and source bytes
10–930, while `print(93)` starts at byte 930. This confirms why forward loading
from the entry start can omit an anchored row. The new locator fixes that path.

| Procedure | Result |
| --- | --- |
| Original anchored-growth baseline | 2 failed; `baseline.log.gz` |
| New removal/range/context baseline | 5 failed; `new-before.log.gz` |
| Geometry before cache invalidation correction | 2 failed; `growth-after.log.gz` |
| Boundary/core selection after correction | 22 passed, no skips; console result and transient log |
| Located-page growth | 2 passed, no skips |
| Extended page/fallback/fault selection | 4 passed, 1 fixture failure; corrected locator fixture passes alone |
| Third scoped run, 662 cases | 643 passed, 3 failed, 16 skipped; `scoped-third.log.gz` |
| Exception invariant after comment correction | 1 passed; `invariant-after.log.gz` |
| Real terminal procedure | Exit 0; anchored-frame, source, rejoin, resize, and cleanup assertions pass; `terminal/` |

All 40 frame-continuity cases pass within the third scoped run, including
the 16 investigation settings. Their passing assertions do not replace a
complete review of every trace or pinned-lag interval. That trace review is
unverified under the user's 25-file read limit.

## Remaining failures

`test_scroll_integration.py::test_flag_clears_after_streaming_then_scroll_return`
and `test_auto_scroll_fires_on_streaming_chunk` time out waiting for follow.
Both log `Archive startup preflight failed`, a redacted `ValueError`, and
output dropped before capture. The stack places the failure before archive
window projection. This suggests fixture startup configuration, but the
unchanged baseline for these two added-scope tests is unverified. Their file
is not opened because the 25-file limit is reached. Do not label them proven
pre-existing failures or silently change their fixtures.

`test_invariants.py::test_ilex_2_no_untagged_swallows` rejects three existing
logging calls that pass `_redacted_traceback()` instead of literal
`exc_info=True`. That helper keeps full stack frames while replacing exception
text. Three `il-ex-1-exempt` comments document the existing traceback behavior.
The invariant passes alone after this comment-only correction. No exception
handler silently discards an error. The scoped result remains 643/3/16;
the focused pass does not rewrite it.

## Environment, commands, and limits

Execution uses Linux, Python 3.11.13, Textual 8.2.8, the project test wrapper,
four workers, and synthetic content. Runtime and test files stay unchanged
during the third scoped run. The only later source edit adds the three
exception comments. Current hashes are in `metadata.json`; they are after-run
hashes, not immutable before-run snapshots.

The third run uses `TVV_TRACE_DIR=/tmp/tvv-runtime-followup/scoped-third`
and `timeout 1200 scripts/run_tests.sh` with these paths:

```text
tests/tui/test_transcript_anchor.py
tests/tui/test_transcript_copy.py
tests/tui/test_transcript_window.py
tests/tui/test_transcript_replay.py
tests/tui/test_transcript_panel_integration.py
tests/tui/test_archive_stream_effects.py
tests/tui/test_transcript_resources.py
tests/tui/test_transcript_frame_continuity.py
tests/tui/test_tool_mount_order.py
tests/tui/test_archive_code_controls.py
tests/tui/test_scroll_integration.py
tests/tui/test_scroll_rejoin_pinned.py
tests/tui/test_invariants.py
```

The focused invariant command is
`scripts/run_tests.sh tests/tui/test_invariants.py::test_ilex_2_no_untagged_swallows`.
The terminal command is
`PYTHONPATH=. timeout 120 venv/bin/python specs/tvv-verification/terminal_probe.py --output /tmp/tvv-runtime-followup/terminal-page-after`.
The completed terminal directory moves here without replacing older evidence.
Other focused logs, diagnostic output, and frame traces remain in
`/tmp/tvv-runtime-followup/`. Retained compressed logs replace home and pytest
user paths. Terminal payloads remain unreviewed for publication under the read
limit and must not be staged without that review.

The full default suite does not run under the project's targeted TUI policy.
No dependencies, concept contracts, deployed service, or durable source data
change. Syntax, document links, criterion rows, task IDs, whitespace, and skill
links pass. Runtime changes remain uncommitted with their earlier TVV
prerequisites. The read limit prevents reading the remaining prerequisite
diffs for an ownership-safe runtime commit. No push runs.

Skill updates record the reusable APIs and cache behavior. Project-memory,
feedback, role, reference, and memory-index updates are skipped: code, the
spec, and the current handover own these facts, and the index targets stay valid.
