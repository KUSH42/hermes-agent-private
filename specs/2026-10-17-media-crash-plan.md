# Inline media crash execution plan

The user requests fixes for the 14 image-bar failures and the crash when an
agent posts a YouTube link. Preserve existing working changes.

Owners: `docs/reference_output_panel_mount_order.md`, dynamic media mounts;
`docs/streaming-concept.md`, I-2, exactly-once output. This work changes media
rendering and widget lifecycle, without changing streaming ownership.

Acceptance M1: The 14 image-bar baseline failures pass without disabling
monochrome rendering or image previews.
Acceptance M2: Automatic YouTube preview mounting and removal do not crash;
the preview handles its optional thumbnail and preserves its controls.

| Task | Criteria | Dependencies | Bounded change | State | Verification |
| --- | --- | --- | --- | --- | --- |
| M-T1 | M1, M2 | None | Record baseline and reproduce media lifecycle | complete | 15 baseline failures; 3 new regressions fail before fixes |
| M-T2 | M1 | M-T1 | Supply styles for fallback image strips | complete | Monochrome regression passes |
| M-T3 | M2 | M-T1 | Fix preview lifecycle and thumbnail construction | complete | Both mounted preview regressions pass |
| M-T4 | M1, M2 | M-T2, M-T3 | Verify, update skill, commit | complete | 99 passed; diff and skill-link checks pass |

## Evidence

Baseline command: `scripts/run_tests.sh tests/tui/test_inline_image_bar_lifecycle.py
tests/tui/test_inline_image.py tests/tui/test_inline_media.py
tests/tui/test_media_player_cleanup.py tests/tui/test_media_detection.py`.
Result: 81 passed, 15 failed in the local Python 3.11 virtual environment;
output: `/tmp/hermes-media-baseline.log`. Fourteen failures match the prior
image-bar failures; one additional standalone OSC writer test fails.
The full TUI directory is excluded by repository instructions.

The application log records `NoMatches` for `#media-seekbar` during
`InlineMediaWidget.on_mount`. The user confirms the trigger is an agent link.
No deployment, schema, or dependency change is planned. Revert only this task's
patch for recovery. Live YouTube access and terminal acceptance are unverified.

New regressions: `/tmp/hermes-media-regression-before.log` reports 3 failed;
`/tmp/hermes-media-regression-after.log` reports 3 passed after production fixes.
The checks cover optional thumbnail mounting, retired controls, and monochrome
fallbacks through mounted Textual applications. Network and mpv are mocked.

The additional OSC test expects obsolete stdout writes without an active app.
Its replacement checks the existing serialized Textual driver contract in an
active app; production OSC behavior stays unchanged.

The replacement OSC test passes independently; `/tmp/hermes-media-osc.log`
records the result. `git diff --check` passes after the implementation edits.

Hygiene: the canonical TUI skill records the rendering and lifecycle details.
Project, feedback, user, and reference memory updates are skipped: the source,
tests, and this plan retain the findings without a separate memory record.
Existing best-effort catches in `widgets/inline_media.py` and the optional
thumbnail catch in `widgets/media.py` retain their documented exemptions.

Final verification runs the baseline command plus
`tests/tui/test_media_mount_recovery.py`. Result: 99 passed, zero skipped,
in 3.58 seconds. The appended final session in
`/tmp/hermes-media-regression-after.log` records the result. M1 passes all
image-bar cases. M2 passes mounted lifecycle and thumbnail checks with mocked
network preparation. Live network playback and real terminal acceptance remain
unverified. `~/.agents/bin/agents-links check` passes.
