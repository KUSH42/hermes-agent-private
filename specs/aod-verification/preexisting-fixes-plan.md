# ATM baseline failure fixes

User authorization: 2026-10-17, "FIX PREEXISTING". This plan owns the
five baseline failures; the ATM spec owns test migration.

Scope: preserve playback cleanup after service teardown and correct two
stale test assumptions. No deployment or durable data changes occur.
Recovery: revert the baseline-fix commit.

| ID | Criterion | Depends on | Change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| BF-1 | Cleanup retains its IO service | Baseline | Keep the service reference across the message loop. | complete | Three failing legacy queue tests pass through teardown. | `baseline.log`, `baseline-results.json` |
| BF-2 | Partial text remains retained without a log commit | Baseline | Count provisional grapheme text; disable pacing in this test. | complete | The partial-line test passes with exact text equality. | `baseline.log` |
| BF-3 | Reduced motion shows static label text | Baseline | Assert absence of the stopped label subscription. | complete | The reduced-motion label test passes. | `baseline.log` |
| BF-4 | No regression in named files | BF-1..BF-3 | No change. | pending | Run five tests by ID, then the 416-test baseline scope once; no failures or new skips. | Pending. |

Baseline: `4654536db92`, Python 3.11.13, canonical wrapper, four workers:
410 passed, 5 failed, 1 xfailed in 191.41 seconds. The full repository
suite is excluded by the project TUI workflow. The existing xfail remains.

Owners: `docs/streaming-concept.md` I-1 archive path;
`docs/motion-concept.md` M-2 and M-3; `StreamPresentationInput` in
`hermes_cli/tui/ansi.py`; `HermesApp.shutdown_services` in
`hermes_cli/tui/app.py`.

## Additional user scope

On 2026-10-17, the user requests "fix xfail". The sole xfail imports a
nonexistent browse-only overlay. Add the minimap binding to the existing
keymap card at both widths, then replace the placeholder with mounted
content assertions. This avoids a second help surface.

| ID | Criterion | Depends on | Change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| BF-5 | Browse minimap keys are discoverable | User request | Add one shared browse row to both keymap layouts; replace xfail with mounted assertions. | complete | Mounted keymap contains the minimap label and both keys at 60 and 100 columns. | `keymap-baseline.log`; focused run pending. |

The first verification returns 414 passed, one failed, one xfailed.
All five original failures are fixed. The remaining failure is
`TestNonArchiveHelper.test_ohm_4_non_archive_helper_skips_capture`;
ATM-1 explicitly requires deletion of that helper-only test (K2b).
Record its deletion in the ATM migration table. No third broad run starts
without user approval under AGENTS.md WR-009.

## Focused verification

`preexisting-focused-results.json`: all five original failures pass.
`keymap-baseline-results.json`: 32 pass; two stale help assertions fail.
`keymap-focused-results.json`: four cases pass (the mounted keymap has
60-column and 100-column cases). `keymap-final-results.json`: 43 pass,
zero skips or xfails. Both stale help assertions now check current primary
bindings and the F1 hint. The changed unknown-command test no longer
swallows exceptions.

Existing catches in `app.py` retain documented best-effort fallbacks;
this change adds or changes no error handler. `widgets/overlays.py`
retains the existing `NoMatches` fallback in keymap content update and
other documented modal/focus fallbacks. No new handler is added.

Skill hygiene: updated `skills/tui-development/SKILL.md`; `agents-links
check` passes. Project, feedback, user, and reference memories are skipped:
the source, tests, and this evidence record contain the durable facts;
this work adds no fact that needs a separate memory owner.

The full repository suite remains unrun under the project TUI rule.
The user selects "Use focused checks only" on 2026-10-17. No third
named-file run runs. BF-4 remains partial; the broad comparison is
unverified. Focused checks pass.
