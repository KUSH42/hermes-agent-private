# SER rendering verification

STE-T4 and STE-T6 have passing headless checks. Terminal appearance and
SEA-3 combined acceptance remain unverified (STE-T8).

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
| SER-1-AC1 | passed, headless | Three new functions (51 cases) pass; see "STE-T6 compaction" below. |
| SER-1-AC2 | passed against `5a098579d6c` | 34 of 34 targets pass against the spec's source revision. Against STE-T5 `a4a2f3412de`, 8 unstyled settled ratio targets fail at parity; see below. |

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

## STE-T6 compaction

The change in `hermes_cli/stream_effects.py` does three things:

- `register_token_tui` creates records only for the last 256 non-space
  clusters (`STREAM_EFFECT_POLICY.active_clusters`). A larger arrival
  settles its prefix at once. Source text is never truncated.
- `_append_source` merges a source style run that continues the previous
  span. 8,192 one-character tokens in 7-character color runs keep 1,171
  spans instead of 8,192.
- `_render_records` builds one string and one span list. It no longer
  slices `Text` per record. Each slice called `Text.divide` over every span,
  so the old cost grew with records times spans.

### Tests

The bounded baseline (STE-T5 renderer, same command as above) reports 472
passed and 4 failed. The final run reports 523 passed and 4 failed, with
zero skips. The 4 failure IDs are the `TestTWD_FpsScaling` baseline IDs.
The 51 added cases come from these three functions:

- `test_ser_settled_effects_release_character_and_token_metadata`: 8
  finite effects, sizes 80/1,024/8,192, both token shapes, plus fragmented
  SGR and an OSC 8 link with ST terminators.
- `test_ser_active_tail_bounds_large_arrivals_without_text_loss`
- `test_ser_continuous_effects_bound_spans_and_retire`: Shimmer adds at
  most 19 effect spans (17-cell window plus 2); Breathe adds at most 1.

With the STE-T5 renderer restored, 35 of the 51 cases fail, and all three
functions have failing cases. `test_ser_pending_generator_survives_unchanged_advance`
and the mounted consumer test from STE-T4 still pass.

### Paired benchmark

Command: `venv/bin/python specs/stream-effects-verification/rendering_probe.py --base <rev> --out <file>`,
then `rendering_verdict.py <file>`. Both runs used the same host (Linux,
28 cores), Python 3.11.13, 5 warm-up and 30 samples, GC disabled while
timed, and alternate before/after order. The probe loads the baseline
module from `git show`. The pre-SER-3 baseline takes plain tokens, its
own nominal ticks to settle, and the current schema defaults; it has no
styled-input API, so its styled cells are marked not applicable. Raw
samples: `rendering-samples-5a098579d6c.json` and
`rendering-samples-a4a2f3412de.json`.

Against `5a098579d6c` (the spec's source revision): 34 pass, 0 fail.
Settled 8,192-character fragmented medians, before to after:
GlowSettle 7.47 to 0.0078 ms; Zalgo 4.57 to 0.0087 ms; Cascade 3.67 to
0.0075 ms; Decrypt 0.71 to 0.0066 ms. Every fresh 80-character P95 stays
within baseline plus 0.5 ms; the largest is GlowSettle one-token, 0.024 ms
against 0.0038 ms.

Against `a4a2f3412de` (STE-T5): the 26 fresh targets pass. The 8 unstyled
settled ratio targets fail at parity (about 0.008 ms both sides), because
STE-T4 already removed settled records. The measured STE-T6 gains are in
styled and fresh cases: a fresh styled 8,192-character fragmented render
falls from about 40 s to 0.13 ms; a settled styled render from 0.042 to
0.015 ms; retained memory from 1.17 MB to 176 KB.

Baseline conflict: the spec's AC2 text names the old tick-driven renderer
as the baseline. The plan checkpoint says the pre-change baseline must use
the STE-T5 commit. This record treats the spec as the acceptance owner and
reports both results. The user can decide whether the STE-T5 parity result
needs a spec change.

Not measured: real-terminal frame time (STE-T8). The single fresh sample
for 1,024 and 8,192 characters is diagnostic only.
