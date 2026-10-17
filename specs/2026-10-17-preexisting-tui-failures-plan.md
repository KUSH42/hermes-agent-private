# Pre-existing TUI failure repairs

This plan repairs the 20 failures recorded by slash-confirmation verification.
No undefined behavior gap is found. Existing implemented specs own the behavior.

## Owners and success criteria

- P1: `docs/composer-concept.md`, “Ctrl+C and interrupt”, owns key behavior.
  Interrupt tests must use successful archive preflight and count key actions.
- P2: `archive/spec_tui_wire_unknown_slash_ux.md`, WIRE-UNK-A, owns the single
  caller-side warning. `archive/spec_tui_wire_1a_status_info_slashes.md` owns
  `/profile` and `/fork`; action specs own other consumed commands. Tests
  must follow the current dispatcher and leave unknown warnings to the caller.
- P3: `overlays/_modal_mixin.py` owns `_modal_registered`; the bypass-constructor
  test fixture must initialize its registered state before dismissal.
- P4: Repository exception rules own intentional timeout polling and absent
  composer handling. Add precise justification tags without changing behavior. Remove the duplicate
  local `encoded_size` import; the module import owns that binding.

## Execution

| Task | Owner | Depends on | Change | State | Verification | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| PF-T1 | P1–P4 | None | Record current targeted baseline | complete | Same seven files as slash verification | [20 failed, 408 passed](preexisting-tui-verification/baseline-summary.txt) |
| PF-T2 | P1, P2, P3 | PF-T1 | Repair obsolete fixtures and expectations | complete | Nine focused checks passed; alias check passed after correcting `/sb` | Final run below |
| PF-T3 | P4 | PF-T1 | Explain intentional exception paths | complete | Three failed invariant tests pass | Final run below |
| PF-T4 | P1–P4 | PF-T2, PF-T3 | Verify and commit task files | complete | 428 pass, no skips; diff and lint checks pass | [Final summary](preexisting-tui-verification/final-summary.txt) |

## Verification limits

The project excludes the whole TUI suite. Run the seven files recorded in
`slash-confirm-verification/SUMMARY.md`. No runtime behavior change, deployment,
or durable-data migration is planned. Existing runtime edits remain outside
this commit; stage only the task annotation and duplicate-import hunks in `services/transcript.py`.
If investigation finds undefined behavior, draft a spec before production edits.

## Results — 2026-10-17

P1–P4 pass the final seven-file run: 428 passed, no skips, two warnings.
The baseline reproduces all 20 recorded failures, with 408 passed and two
warnings. Both runs use `scripts/run_tests.sh` with Python 3.11.13 on Linux,
four workers, base `586d3ae241f`, and the existing unrelated runtime edits.
The final run adds only this plan's repairs to that tree.

The exact targets under `tests/tui/` are `test_slash_confirm.py`,
`test_slash_command_overlays.py`, `test_slash_command_dispatch.py`,
`test_interrupt.py`, `test_interrupt_overlay.py`,
`test_interrupt_overlay_focus_restore.py`, and `test_invariants.py`.
Focused node checks run between baseline and final. Nine of ten pass first;
the alias check then passes alone after `/sb` is correctly kept as forwarding.
The focused logs remain temporary. Durable summaries record baseline and final.

`ruff check --select=F841,F821,F811` passes on both changed production files
and all three changed test files. `git diff --check` and skill-link checks pass.
The TUI skill changelog records the archive fixture and moved warning owner.
Memory and feedback writes are skipped: no lasting fact remains absent from
source, this record, and history. Existing intentional exception handlers remain;
this task annotates the two handlers rejected by the policy checks.

No new spec is needed: WIRE-UNK-A explicitly removes the old warning, and
WIRE-1A names `/profile` and `/fork` as consumed aliases. Current model switching
forwards to the CLI under `services/commands.py`; the obsolete test patches a
removed app method. The direct-dispatch tests now follow those owners.

The full suite is not run because project rules require targeted TUI checks.
No live-terminal check is repeated: production behavior does not change.
Existing unrelated runtime edits remain uncommitted. No dependencies change.
