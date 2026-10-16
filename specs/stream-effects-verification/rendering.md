# SER rendering verification

STE-T4 has passing headless checks. Terminal appearance remains unverified.
STE-T6 performance and SEA-3 combined acceptance remain open.

## Environment and revisions

The implementation starts at `99d80d78f1d` on `dev`. Concurrent read-file
work commits during verification; the renderer files remain separate.
The host uses Linux, Python 3.11.13, and Textual 8.2.8. The repository
virtual environment and hermetic `scripts/run_tests.sh` run every check.

## Commands and results

The bounded baseline uses the command below without the then-absent
contract file. It reports 394 passed, four failed, and zero skipped.
The four failures are the `TestTWD_FpsScaling` cases in
`test_thinking_widget_anim.py`; their detached stubs lack `_timer`.

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_stream_effect_rendering_contract.py tests/tui/test_invariants.py -q
```

The bounded final run reports 468 passed, eight failed, and zero skipped.
Four failure IDs match the baseline. The four added failures are corrected:
`test_label_effect_settles_on_the_label_text[cosmic]`,
`test_label_effect_settles_on_the_label_text[nier]`,
`test_label_effect_follows_text_change_without_replaying_reveal`, and
`test_long_wait_choice_picked_once_on_transition`.
The first two share one parametrized function. Its six cases pass alone;
the other two tests each pass alone. The label tests now inject elapsed
time. The detached transition stub no longer starts a label timer.
No third bounded run follows those corrections.

All 66 existing renderer tests also pass individually. The wiring failures
found during individual migration pass their focused corrections. New
contract functions run separately through the runner's `::test_name` syntax.

## Criterion evidence

| Criterion | Result | Evidence |
| --- | --- | --- |
| SER-2-AC1 | partial | All 13 effects pass repeated paints, exact whitespace, Unicode clusters, fragmented SGR/OSC controls, source reconstruction, and 20/80-cell wrap checks. Real terminal Zalgo/Nier appearance remains SEA-3. |
| SER-3-AC1 | passed | All 13 effects match at equal elapsed time across regular and jittered schedules. Cascade and Generator start after idle time. Generator retains pending stagger after an unchanged advance. Finite effects finish within the two-second policy. |
| SER-3-AC2 | passed, headless | Five effects pass mounted LiveLine/label checks and real ThinkingWidget timer checks. Input-only effects create no label decoration timer. Continuous labels retain demand across changes. Reduced motion, hidden thinking ownership, flush, and removal release the tested handles. Compatibility ticks at fixed time do not advance state. |
| SER-1-AC1 | unverified | STE-T6 owns metadata and style compaction. |
| SER-1-AC2 | unverified | STE-T6 owns paired timing and allocation samples. |

The fragmented-input test first finds premature OSC-prefix recognition.
The correction holds OSC controls through BEL or ST. Its 13 cases pass.
The input ledger test forces refusal with 64 bytes available and proves
all adapter charges release. The adapter also bounds a provisional suffix
through `TranscriptPolicy.descriptor_metadata_bytes`.

Static checks pass for whitespace and skill links. Ruff finds one existing
unused `n` assignment in ThinkingWidget; the change leaves it intact.
Skill notes are updated. Memory writes are skipped because the source,
specs, and evidence contain these facts. No push runs.

## Limits and recovery

The default suite includes the prohibited whole TUI suite and does not run.
The prior SET/SEN nine baseline failures are not reclassified by this
smaller set. No production-readiness or terminal-performance claim follows.
Classic terminal methods keep their behavior. Existing silent catches in
`stream_effects.py` and `widgets/renderers.py` remain outside this change;
new fallback paths log tracebacks. Revert the renderer and both consumer
adapters together. Source capture and durable storage formats do not change.
