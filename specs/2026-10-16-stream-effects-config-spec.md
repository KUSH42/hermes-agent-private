# Streaming effects: configuration ownership and coverage

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/motion-concept.md`, M-2 and M-5 (DRAFT)
**Addresses:** audit F8, F9
**Test files:** `tests/tui/test_stream_effect_config.py`,
`tests/tui/test_stream_effects.py`
**Estimated tests:** 8, including four repaired tests

## Summary

Give supported effect parameters one deterministic schema. Restore config
assertions that currently fail during import, then verify forwarding and
invalid-value behavior through real config readers and constructors.

## Scope and owners

`hermes_cli/stream_effects.py` owns effect registration and the proposed
parameter schema. `_stream_effect_cfg` owns config and skin reading only.
Constructors and the factory share the schema's normalization function.
This spec adds no dependency or user-facing configuration key.
The [index](2026-10-16-streaming-text-effects-plan.md) owns execution.

## SEC-1 — Normalize all supported parameters once

The schema covers every parameter consumed by a registered effect. It
preserves effect-specific defaults instead of copying defaults into callers.

### Problem

`hermes_cli/tui/widgets/_stream_effect.py:62–69` forwards only length,
settle, scramble, and optional cascade values. Numeric conversion occurs outside
its load-error handlers. `BreatheEffect` at
`hermes_cli/stream_effects.py:445` also accepts a zero period directly.

### Fix

Define a schema beside `_EFFECT_MAP` and one idempotent function named
`normalize_stream_effect_config`. Each entry declares public key, existing
internal key, supported effects, type, bounds, and default. Move constructor
defaults into that schema. Readers, direct constructors, and the factory
call the same function; none implements a second coercion rule. Its output
uses the `stream_effect` name key and the internal `stream_effect_*` keys
that constructors and the Group G tests read. The `color` and `speed`
config keys have no effect consumer and stay outside the schema.

Use the following proposed bounds. They are acceptance choices, not measured
safe maxima. Defaults match current effect constructors; Nier's default
scramble duration remains distinct from Decrypt's default.

| Public key | Existing internal suffix after `stream_effect_` | Default | Inclusive range |
| --- | --- | ---: | --- |
| `length` | `length` | 16 | Integer 1–256 |
| `settle_frames` | `settle_frames` | 6 | Integer 0–120 |
| `scramble_frames` | `scramble_frames` | Decrypt 14; Nier 12 | Integer 0–120 |
| `period` | `period` | 0.75 seconds | Finite number 1/60–60 seconds |
| `morph_steps` | `morph_steps` | 10 | Integer 0–120 |
| `cascade_ticks` | `cascade_ticks` | 2 | Integer 0–120 |
| `zalgo_marks` | `zalgo_marks` | 5 | Integer 0–8 |
| `fade_frames` | `fade_frames` | 8 | Integer 0–120 |
| `gen_min_steps` | `gen_min_steps` | 3 | Integer 0–120 |
| `gen_max_steps` | `gen_max_steps` | 8 | Integer 0–120 |
| `gen_stagger` | `gen_stagger` | 1 | Integer 0–120 |

For every field, reject booleans, containers, nonfinite numbers, and
out-of-range values. Integer fields accept integers, integral floats such
as `16.0`, and strings that match `[+-]?[0-9]+` after ASCII whitespace is
stripped. `period` accepts finite numbers and numeric strings. A rejected
value uses the selected effect's default; log one warning per normalized
configuration. After per-field validation, if `gen_min_steps >
gen_max_steps`, replace both with their defaults and report that pair.

Normalize existing flattened internal keys for direct constructor callers.
For conflicting public and flattened keys in the same mapping, the public
key wins. Config and skin loaders produce public-key input, not mixed input.
Forward every supplied schema field after normalization, whether or not the
selected effect consumes it; this retains the existing `cascade_ticks`
assertion in `test_skin_override_survives_markdown_body`. Add defaults only
for the common length, settle, and scramble keys, for every effect, and for
fields the selected effect consumes. A field that the selected effect does
not consume uses the first default in the table: Decrypt's 14 for
`scramble_frames`. Keep all four repaired Group G assertions.
Direct constructors supply their registered effect identity to the
normalizer, so an omitted name cannot select another class's defaults.
Preserve all 13 names from `_EFFECT_MAP`; do not maintain another
effect-name list. Replace the five-name comment at `hermes_cli/config.py:686`
with a pointer to `_EFFECT_MAP`. `DEFAULT_CONFIG` keeps its written
defaults; `test_sec_factory_and_direct_constructors_share_schema` compares
them with the schema.

Merge `terminal.stream_effect` first, then the selected skin. In a skin,
a present `x-hermes.stream_effect` replaces top-level `stream_effect`
wholesale, as the current reader does. A string changes only the effect
name. A mapping overrides its specified fields and name; omitted fields
retain config values. A config or skin value that is neither a string nor
a mapping contributes nothing. After merging, a name that is not a key of
`_EFFECT_MAP`, including a non-string name, resolves to `none` with one
warning; the reader returns the resolved name. Invalid specified fields
use schema defaults after merging. An unreadable skin or a skin-name
resolution failure retains the config fallback and logs a traceback.
A config read failure uses defaults and logs a traceback.
Normalization never disables required text delivery or bypasses MotionService.

### Acceptance criteria

SEC-1-AC1: Through `_stream_effect_cfg`, `make_stream_effect`, and direct
constructors, exercise all fields in the table, both endpoints, defaults,
and invalid values. Assert identical normalized values across entry points.
Assert a zero Breathe period resolves to its default, with no render error.
Assert normalized values, not durations; SER-3 owns duration conversion.
Verify with the four new tests
below; record resolved values and warnings in
`stream-effects-verification/config.md`, without user config or secrets.

SEC-1-AC2: Load synthetic config and skin fixtures through the actual
reader. Exercise string, mapping, extension precedence, invalid shape,
unknown name, and unreadable skin. Assert the merge rules above and factory
fallback. Each supported parameter reaches its selected effect. Enumerate
the registry within tests so a new supported parameter without schema
coverage fails. Record the same revision and evidence as SEC-1-AC1.

### Tests (4)

These tests exercise deterministic validation and configuration delivery.

- `test_sec_schema_forwards_every_supported_parameter` — detects dropped fields.
- `test_sec_invalid_parameters_keep_effect_construction_safe` — checks bounds,
  booleans, nonfinite values, zero durations, and Generator ordering.
- `test_sec_skin_merge_preserves_declared_precedence` — checks every merge case.
- `test_sec_factory_and_direct_constructors_share_schema` — prevents default drift.

## SEC-2 — Restore the intended config-reader imports

Four assertions cannot test config behavior until their imports use the
reader's actual owner.

### Problem and fix

The four Group G tests at `tests/tui/test_stream_effects.py:322–440` import
`_stream_effect_cfg` from `hermes_cli.tui.widgets`. The application caller
already imports `hermes_cli.tui.widgets._stream_effect`. Change those tests
to the latter owner. Do not add a compatibility export:
`tests/tui/test_hygiene_iv.py` requires the package to refuse that name.

G3 and G4 also put a temporary file path in `display.skin`.
`_resolve_skin_path` at `hermes_cli/skin_engine.py:695` resolves names only,
so those skins never load. Patch it to return the synthetic file, as
`tests/tui/test_stream_effect_config.py` does. Preserve all assertions.

### Acceptance criteria

SEC-2-AC1: Run the four existing tests through pytest after changing only
their imports and skin-path resolution. Each reaches its config assertions
and passes before SEC-1 changes behavior. Then rerun them after SEC-1. Record both phases in
`stream-effects-verification/config.md`. Classify any assertion failure
separately from the audit's four pre-existing ImportErrors.

### Tests (4 repaired)

Preserve these names so baseline and final results remain comparable.

- `test_g1_stream_effect_cfg_defaults` — verifies fallback defaults.
- `test_g2_stream_effect_cfg_custom_length` — verifies user length delivery.
- `test_g3_skin_stream_effect_string_override` — verifies skin selection.
- `test_g4_skin_stream_effect_dict_override_with_cascade_ticks` — verifies mapping delivery.

## Implementation order

Use [STE-T1](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Repair SEC-2 before relying on config coverage for SEC-1. Use this bounded
baseline and final command; run each changed test alone between passes.

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_se_stream_effects_wire.py -q
```

## Verification evidence

The audit's four import failures are historical baseline evidence only.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEC-1-AC1 | unverified | Not implemented | Synthetic config; record dependency versions | Four new tests through bounded command | `stream-effects-verification/config.md`, not created | Build the schema matrix |
| SEC-1-AC2 | unverified | Not implemented | Temporary synthetic skins | Reader and factory integration | Same planned evidence | Verify registry coverage and precedence |
| SEC-2-AC1 | unverified | Not implemented | Hermetic pytest wrapper | Four Group G tests before and after SEC-1 | Same planned evidence | Replace stale imports, preserve assertions |

## Rollout and recovery

No config migration or file rewrite occurs. Revert reader/schema changes
together if precedence changes unexpectedly. Keep the repaired imports if
the public owner remains unchanged. Existing config-read and skin-resolution
catches currently suppress errors with comments; report them during
implementation and apply the traceback requirement to changed blocks.

## Open decisions

Recommend approval of the proposed bounds and invalid-value fallback rules.
They define behavior across multiple consumers. Recommend an authorized
motion-concept STREAM owner update naming the registry schema. No concept
change or shared-contract approval occurs during drafting.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
SER owns duration conversion; this schema owns parameter values only.
SER-3 converts frame and step counts at its 12-Hz reference and caps finite
completion at two seconds. Values above 24 frames remain valid inputs but
cannot extend completion past that cap. Zero means immediate final text;
zero stagger means simultaneous start.
