# Stream effect configuration evidence

STE-T1 implements the approved SEC specification. The execution plan owns
task state; this report records SEC-1-AC1, SEC-1-AC2, and SEC-2-AC1 evidence.

## Environment and commands

The baseline uses revision `528aacd7c22` on branch `dev`, on 2026-10-16.
Final verification uses `f48d6c70608` plus this task's code and test diff.
The concurrent motion-concept review commit changes no tested runtime file.
Versions: Python 3.11.13 on Linux, pytest 9.0.2, pytest-xdist 3.8.0,
Textual 8.2.8, Rich 14.3.3, and PyYAML 6.0.3.
`scripts/run_tests.sh` supplies four workers, UTC, C.UTF-8, a fixed hash seed,
and a credential-free environment. All fixtures use synthetic config and
temporary skins. No user config changes.

The bounded command is:

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_overlay_anim_audit.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_nameplate_thinking.py -q
```

The invariant command is:

```bash
scripts/run_tests.sh tests/tui/test_invariants.py -q
```

## Fresh baseline

Both commands run before test or code changes. The bounded run reports
183 passed and 11 failed in 3.74 seconds. The invariant run reports
247 passed in 17.35 seconds, with the reader's IL-8 baseline entry present.
Neither run skips a test.

Five failures belong to SEC-2: G1 through G4 fail with the stale reader
import; `TestO4_StreamEffectLogs` fails because its skin never loads.
The six other failures are outside SEC:

- `TestO6_NoSystemCategory::test_init_carousel_exclusion_set_equals_premium_only`
  finds no expected carousel exclusion set.
- `TestTWD_FpsScaling::test_line_mode_uses_4hz`,
  `test_default_mode_uses_cfg_hz`, `test_compact_mode_uses_cfg_hz`, and
  `test_hz_floor_respected` access the absent `ThinkingWidget._timer`.
- `test_T_NTS_17_activate_creates_flash_label_line` expects `flash` and
  receives `cosmic`.

Raw local outputs: `/tmp/ste-t1-baseline.log` and
`/tmp/ste-t1-invariants-baseline.log`. These files are outside version control.

## SEC-2 repair before SEC-1

Only reader imports and synthetic skin resolution change at this stage.
The five repaired tests each pass through a separate single-test wrapper
invocation. Raw local output: `/tmp/ste-t1-sec2-focused.log`.
The post-repair bounded run reports 188 passed and the same six unrelated
failures in 3.39 seconds. All five repaired tests pass before SEC-1 changes
behavior. No test skips. Raw local output: `/tmp/ste-t1-sec2-bounded.log`.

## SEC-1 verification

All four new test functions pass individually. Parameterized functions
cover 11 fields each, for 24 pytest cases across the four functions.
The forwarding test checks config and temporary skin input for every field.
Each field reaches the reader, factory, and consuming direct constructor.
Public and flattened inputs produce the same values and output types.

Observed defaults and inclusive endpoints are:

| Parameter | Default | Endpoints | Output type |
| --- | ---: | --- | --- |
| length | 16 | 0, 256 | int |
| settle_frames | 12 | 0, 120 | int |
| scramble_frames | 24 | 0, 120 | int |
| period | 0.75 | 1/60, 60 | float |
| morph_steps | 20 | 0, 120 | int |
| cascade_ticks | 2 | 0, 120 | int |
| zalgo_marks | 5 | 0, 8 | int |
| fade_frames | 8 | 0, 120 | int |
| gen_min_steps | 3 | 0, 120 | int |
| gen_max_steps | 8 | 0, 120 | int |
| gen_stagger | 1 | 0, 120 | int |

The schema owns these values. This table records observations from the
independent acceptance matrix. Generator endpoint cases supply a compatible
partner. Pair tests also check missing partners, equal zero endpoints,
reversed pairs, and ordering after individual field rejection.

Valid input produces no warning. Booleans, nulls, objects, containers,
non-finite values, out-of-range values, oversized strings, and unsupported
numeric string forms resolve to defaults. Each rejected call produces one
warning that lists all rejected fields. Reversed Generator pairs add their
pair label to that warning. Unknown or non-string names resolve to `none`
and add `effect name`. Repeating normalization is silent and unchanged.
A zero Breathe period resolves to 0.75 and renders without error.

Merge checks pass for strings, mappings, invalid shapes, explicit null
fields, ignored flattened fields, and extension replacement, including
extension null. Config read, skin resolution, and skin read failures each
log one warning with the original exception traceback and retain fallback
values. The existing DESIGN.md tests also pass.

Constructor checks pass for every registered effect, a registered class's
subclass, and an unregistered base subclass. They compare consumed
attributes, preserve the supplied lock, and use constructor identity over a
conflicting input name. AST checks find no full internal parameter string
outside schema coverage. `VALID_EFFECTS` and the config effect-name comment
match `_EFFECT_MAP`; all 11 literal `DEFAULT_CONFIG` values match the schema.

The initial final bounded run reports 212 passed and six failed in 3.43 seconds.
Its failure identities equal the baseline's six unrelated failures listed
above. All five repaired tests and all new SEC cases pass. The final
invariant run reports 247 passed in 16.10 seconds with the reader's IL-8
baseline entry removed. Neither run skips a test. No new failure remains.

SEC-1-AC1, SEC-1-AC2, and SEC-2-AC1 pass within their defined scope.
The bounded command is not fully green because its six unrelated baseline
failures remain unchanged.

A later edge check exposes Python 3.11's integer-string digit limit: 5,000
leading zeros followed by `1` must resolve to 1, not a default. A focused
regression fails before the conversion fix. The normalizer now removes
leading zeros and checks significant-digit length against the field bounds
before converting an integer string. It still rejects oversized values.
The first expanded test helper also uses `int()` on the long string and
fails in ten cases. An early renewed bounded run records those ten fixture
errors alongside the six unrelated failures: 202 passed / 16 failed.
The test now uses explicit expected values. Its focused renewal passes all
11 field cases in 1.48 seconds. No new failure remains in that check.
The renewed invariant check passes all 247 tests in 17.21 seconds. The final
bounded check after the fixture repair reports 212 passed and the same six
baseline failures in 3.77 seconds, with no skip or new failure. These results
supersede the stale expanded-test run. These renewals follow source and
regression-test changes.

Local raw output: `/tmp/ste-t1-sec1-focused.log`,
`/tmp/ste-t1-sec1-focused-final.log`, `/tmp/ste-t1-final.log`, and
`/tmp/ste-t1-invariants-final.log`.
Edge-check outputs: `/tmp/ste-t1-long-integer-regression.log`,
`/tmp/ste-t1-long-integer-fixed.log`,
`/tmp/ste-t1-long-integer-fixed-final.log`,
`/tmp/ste-t1-final-renewed.log`, and
`/tmp/ste-t1-invariants-final-renewed.log`. Final renewal:
`/tmp/ste-t1-final-verified.log`.

## Change checks and hygiene

The TUI skill and relevant module-map and gotcha references now name the
schema, normalization API, and merge owner. `agents-links check` passes
through its canonical executable; local output is
`/tmp/ste-t1-skill-links.log`. Project, feedback, user, and reference memory
writes and index mirroring are skipped: this task adds no lasting fact
outside the source, evidence, and skill. No dependency changes.
No repository Markdown formatter applies to this Python change.

Static checks at `2026-10-16T02:50:58Z` compare failure identities, parse
every staged Python file, and resolve all ten added Markdown link paths.
All checks pass. The refreshed catalog contains 968 unique tracked paths:
84 active, 884 archived, and 194 without a status header. The staged
`git diff --check` passes. Concurrent review edits in the shared plan stay
outside the SEC commit. The diff and commit message add no credentials or
personal data. No unrelated cleanup or archive move applies to this task.

The existing `_get_accent_hex` pass-only exception handler remains at
`stream_effects.py:49`. `config.py` also retains 20 pass-only handlers at
lines 74, 223, 244, 398, 422, 441, 3865, 3919, 3997, 5114, 5138, 5207,
5219, 5224, 5264, 5275, 5280, 5527, 5841, and 5938. These handlers predate
SEC and remain outside its comment-only config edit. SEC follows
`widgets/_stream_effect.py` as the merge owner and leaves the duplicated
extension precedence in `skin_engine.load_design_md_payload` unchanged.

## Limits and recovery

The repository prohibits a whole-TUI suite run. This task uses the approved
SEC commands. Terminal performance, renderer timing, and archive parameter
delivery remain owned by STE-T4, STE-T5, and STE-T8. STE-T5 extends this
report: `test_sea_archive_settings_style_and_pace_before_handoff[immediate-gradient]`
configures `gradient_tail` with `stream_effect_length: 7`, and the archive effect
has `_length == 7` ([archive.md](archive.md)).
SEC adds no dependency, deployment, or durable-data migration. Recovery
reverts the reader and schema together while retaining the repaired tests.
