# Transcript controls and reasoning repair

The archive now provides collapsible reasoning and omits internal prose
headings. Live terminal appearance remains unverified.

## Changes

HistoricalEntry uses the reasoning channel even when ArchiveParser records
`projection_kind=prose`. Its toggle hides and restores the retained body.
Projected widget counts include the toggle and omit unused prose headings.

Page controls use loaded entry and segment boundaries. The bottom spacer and
later-output control follow mounted messages. Empty spacer ranges cannot
trigger automatic pagination, which previously replaced loaded output during
scrolling.

The output ordering owner is `docs/reference_output_panel_mount_order.md`.
The streaming owner is `docs/streaming-concept.md`. No concept clause changes.

## Verification

The baseline passes 30 tests. Final verification passes 34 tests with no skips:

```bash
scripts/run_tests.sh tests/tui/test_transcript_window.py tests/tui/test_transcript_replay.py tests/tui/test_transcript_live.py
```

The four new regression tests verify empty-range scrolling, later-control
placement, reasoning toggles, and omitted prose headings. Individual test
runs pass. The first toggle test failed because Textual suppresses repeated
button clicks during its active effect. A 0.4-second pilot settle verifies
both clicks. The final verification includes that corrected test.

`git diff --check` passes. The repository suite is skipped because the project
requires targeted TUI verification. No dependency changes occur. Skill notes
record reusable findings; memory updates are skipped because the findings
are recorded in code, tests, and skill notes. Restart the terminal to check
live behavior.
