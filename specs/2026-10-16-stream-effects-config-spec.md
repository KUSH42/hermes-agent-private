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
`tests/tui/test_stream_effects.py`, `tests/tui/test_overlay_anim_audit.py`,
`tests/tui/test_invariants.py`
**Estimated tests:** 9, including five repaired tests

## Summary

Give supported effect parameters one deterministic schema. Restore config
assertions that currently fail during import or never load their skin, then
verify forwarding and invalid-value behavior through real config readers
and constructors.

## Scope and owners

`hermes_cli/stream_effects.py` owns effect registration and the proposed
parameter schema. `_stream_effect_cfg` owns config and skin reading only.
Constructors and the factory share the schema's normalization function.
The reader's output is the only source of configured effect parameters.
LiveLine and SEA's archive controller build their effects from it.
Thinking-label callers pass only an effect name and get schema defaults.
This spec adds no dependency. It adds `DEFAULT_CONFIG` entries for table
keys, as AGENTS.md "Adding Configuration" requires; "Rollout and recovery"
lists its visible changes.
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

Define a schema beside `_EFFECT_MAP` and one idempotent function,
`normalize_stream_effect_config(cfg: Mapping, effect: str | None = None) -> dict`.
Each entry declares public key, internal key, consuming effects, type,
bounds, and default. The internal key is `stream_effect_` plus the public
key; the schema stores it as one full string literal. Move constructor
defaults into the schema. The reader, the factory, and
`StreamEffectRenderer.__init__` call this function; none implements a
second coercion rule. Each default matches its constructor at
`7ef51079450`. Each field's first default matches `DEFAULT_CONFIG`, by user
decision on 2026-10-16. Nier's 12 is not in `DEFAULT_CONFIG`; see "Open
decisions".

| Public key | Consumed by | Default | Inclusive range |
| --- | --- | ---: | --- |
| `length` | `gradient_tail` | 16 | Integer 0–256 |
| `settle_frames` | `glow_settle` | 12 | Integer 0–120 |
| `scramble_frames` | `decrypt`, `nier` | Decrypt 24; Nier 12 | Integer 0–120 |
| `period` | `breathe` | 0.75 seconds | Finite number 1/60–60 seconds |
| `morph_steps` | `glitch_morph` | 10 | Integer 0–120 |
| `cascade_ticks` | `cascade` | 2 | Integer 0–120 |
| `zalgo_marks` | `zalgo` | 5 | Integer 0–8 |
| `fade_frames` | `cosmic` | 8 | Integer 0–120 |
| `gen_min_steps` | `generator` | 3 | Integer 0–120 |
| `gen_max_steps` | `generator` | 8 | Integer 0–120 |
| `gen_stagger` | `generator` | 1 | Integer 0–120 |

The ranges are proposed acceptance choices, not measured safe maxima.
`length` 0 keeps GradientTail's current no-tail behavior. SER-1's
active-state bound limits active records independently of this range.

The function applies these rules:

- **Input forms.** It accepts public keys with `enabled` as the name key,
  and flattened keys with `stream_effect` as the name key. For one table
  field in both forms, the public value, including `None`, is the only
  candidate; the flattened value is ignored without a warning. The name
  rule alone resolves the name keys.
- **Name.** The effect name is the first value of `effect`, `enabled`,
  and `stream_effect` that is not `None`; else `none`. A name that is not
  a key of `_EFFECT_MAP`, including a non-string name, resolves to `none`.
- **Output.** It returns `stream_effect` and internal keys from the table
  only. It drops other keys, such as `color`, `speed`, and misspellings.
- **Field set.** It forwards every supplied table field, whether or not the
  selected effect consumes it; this keeps the `cascade_ticks` assertion in
  `test_skin_override_survives_markdown_body`. It adds defaults for
  `length`, `settle_frames`, and `scramble_frames` for every effect, and
  for each field the selected effect consumes. A field that the selected
  effect does not consume uses the first default in the table.
- **Types.** Each field rejects every value outside its accepted forms and
  range. Integer fields accept integers, integral floats such as `16.0`,
  and strings that fully match `[+-]?[0-9]+` after ASCII whitespace is
  stripped. `period` accepts finite integers and floats, and strings that
  fully match `[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)` after the same strip.
  Booleans are rejected. Integer fields output `int`; `period` outputs
  `float`. A rejected field takes the default that the field-set rule
  gives. The function does not raise for any key or value in `cfg`.
- **Generator pair.** After per-field checks, compare `gen_min_steps` with
  `gen_max_steps`, using the schema default for a missing key. If the
  minimum is greater, each supplied key of the pair takes its default.
- **Warnings.** Each call logs at most one warning through a new
  module-level `_log` in `stream_effects.py`. The warning lists every
  rejected field, a replaced Generator pair, and an unresolved name. Valid
  input logs nothing, so normalizing output again is silent.

The factory normalizes its input, selects the class from the output name,
and passes the output to the constructor. Only
`StreamEffectRenderer.__init__` normalizes during construction. As
`effect`, it passes the `_EFFECT_MAP` key of the first class in
`type(self).__mro__` that is a value of `_EFFECT_MAP`, or `None` if no
class is. It stores the output; subclasses read their fields from that
output. One construction therefore logs at most one warning, and
`NierEffect({"stream_effect": "decrypt"})` uses Nier defaults.

`VALID_EFFECTS` becomes `list(_EFFECT_MAP)`, defined after the map; the
current lists have equal names and order. At `9c57253af8f`, by user
request on 2026-10-16, the `DEFAULT_CONFIG` comment above `enabled` lists
all 13 names in `_EFFECT_MAP` order and names `_EFFECT_MAP` as owner.
`test_sec_factory_and_direct_constructors_share_schema` asserts that this
comment's names equal `list(_EFFECT_MAP)`.

`DEFAULT_CONFIG` keeps literal defaults, because `hermes_cli/config.py`
serves non-TUI callers and `stream_effects.py` imports
`hermes_cli.tui.animation`. Add the seven table keys that it lacks, with
the first table default. `test_sec_factory_and_direct_constructors_share_schema`
compares each table key in `DEFAULT_CONFIG` with the first table default.
`enabled`, `color`, and `speed` are outside that comparison.

### Reader merge and errors

`_stream_effect_cfg` merges `terminal.stream_effect` first, then the
selected skin, and returns the normalizer's output for the merged mapping.
From each config or skin mapping, the reader takes only `enabled` and the
table's public keys. In a skin, an `x-hermes` mapping that has a
`stream_effect` key, even with a null value, replaces top-level
`stream_effect` wholesale, as the current reader does.
`skin_engine.load_design_md_payload` at `hermes_cli/skin_engine.py:1241–1246`
repeats this precedence rule. SEC follows the reader as owner, reports that
copy, and leaves it unchanged. A string changes only the effect name. A
mapping overrides its specified keys, including keys with a `None` value;
omitted keys retain config values. A config or skin value that is neither
a string nor a mapping contributes nothing.

A config read failure uses defaults. A skin-name resolution failure or an
unreadable skin retains the config fallback. Each of the three handlers
logs a warning with its traceback. The first two handlers currently swallow
silently; in the same commit, remove the `_stream_effect.py` entry from
`_IL8_SPECIFICITY_BASELINE` in `tests/tui/test_invariants.py`. That gate
requires an exact count and forbids zero entries.

### Acceptance criteria

SEC-1-AC1: Through `_stream_effect_cfg`, `make_stream_effect`, and direct
constructors, exercise every table field, both endpoints, defaults, invalid
values, both input forms and their conflict, dropped keys, constructor
identity, and the warning limit. Assert identical normalized values across
entry points; for a constructor, compare only its consumed fields through
the effect's attributes. Assert a zero Breathe period resolves to its
default, with no render error. Assert values, not durations. Collect every
full string constant in `stream_effects.py` that starts with
`stream_effect_`, and assert each is a schema internal key, so a new
constructor parameter without schema coverage fails.

SEC-1-AC2: Load synthetic config and skin fixtures through the actual
reader. Exercise string, mapping, extension precedence, invalid shape,
unknown and non-string names, unreadable skin, skin-name resolution
failure, and config read failure. Assert the merge rules, factory fallback,
and a logged traceback for each failure. Assert that Nier selected by
config or by skin, without `scramble_frames`, resolves to 12. Each
supported parameter reaches its selected effect. The invariant gate passes
at baseline with the IL-8 baseline entry present, and after the change
with the entry removed.

Record resolved values and warnings for both criteria in
`stream-effects-verification/config.md`, without user config or secrets.

### Tests (4)

Add these tests to `tests/tui/test_stream_effect_config.py`.

- `test_sec_schema_forwards_every_supported_parameter` — detects dropped fields.
- `test_sec_invalid_parameters_keep_effect_construction_safe` — checks bounds,
  types, zero values, Generator ordering, and the warning limit.
- `test_sec_skin_merge_preserves_declared_precedence` — checks every merge
  and failure case.
- `test_sec_factory_and_direct_constructors_share_schema` — prevents default
  drift, uncovered constructor keys, and a stale config effect-name comment.

## SEC-2 — Restore the intended config-reader tests

Five existing tests cannot test config behavior until they import the
reader's actual owner and load their skin.

### Problem and fix

The four Group G tests at `tests/tui/test_stream_effects.py:322–436` import
`_stream_effect_cfg` from `hermes_cli.tui.widgets`. The application caller
already imports `hermes_cli.tui.widgets._stream_effect`. Change those tests
to the latter owner. Do not add a compatibility export:
`tests/tui/test_hygiene_iv.py` requires the package to refuse that name.

G3, G4, and `TestO4_StreamEffectLogs` in
`tests/tui/test_overlay_anim_audit.py` put a file path in `display.skin`.
`_resolve_skin_path` at `hermes_cli/skin_engine.py:695` resolves names only,
so those skins never load. At `f02bd1e69f9`, `TestO4` fails with
"1 failed". Patch `_resolve_skin_path` to return the synthetic file, as
`tests/tui/test_stream_effect_config.py` does. Preserve all assertions.

### Acceptance criteria

SEC-2-AC1: Run the bounded command, which includes the five tests, after
changing only their imports and skin-path resolution. Each reaches its config
assertions and passes before SEC-1 changes behavior. Then rerun them after
SEC-1. Record both phases in `stream-effects-verification/config.md`.
Classify any assertion failure separately from the audit's four
pre-existing ImportErrors and the pre-existing `TestO4` failure.

### Tests (5 repaired)

Preserve these names so baseline and final results remain comparable.

- `test_g1_stream_effect_cfg_defaults` — verifies fallback defaults.
- `test_g2_stream_effect_cfg_custom_length` — verifies user length delivery.
- `test_g3_skin_stream_effect_string_override` — verifies skin selection.
- `test_g4_skin_stream_effect_dict_override_with_cascade_ticks` — verifies mapping delivery.
- `TestO4_StreamEffectLogs::test_stream_effect_skin_load_failures_logged` —
  verifies that a skin load failure is logged.

## Implementation order

Use [STE-T1](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Repair SEC-2 before relying on config coverage for SEC-1. Use these two
bounded commands for the baseline and the final run; run each changed test
alone between them. The first command includes the factory callers in the
thinking-label tests.

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_overlay_anim_audit.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_nameplate_thinking.py -q
scripts/run_tests.sh tests/tui/test_invariants.py -q
```

## Verification evidence

The audit's four import failures are historical baseline evidence only.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEC-1-AC1 | unverified | Not implemented | Synthetic config; record dependency versions | Four new tests through bounded command | `stream-effects-verification/config.md`, not created | Build the schema matrix |
| SEC-1-AC2 | unverified | Not implemented | Temporary synthetic skins | Reader and factory integration; invariant gate before and after | Same planned evidence | Verify precedence, failure logging, and the IL-8 baseline |
| SEC-2-AC1 | unverified | Not implemented | Hermetic pytest wrapper | Five repaired tests before and after SEC-1 | Same planned evidence | Replace stale imports and skin paths, preserve assertions |

## Rollout and recovery

SEC adds no config version bump. No command reports the seven new
`DEFAULT_CONFIG` keys as missing, because `load_config` starts from a copy
of `DEFAULT_CONFIG`. A `save_config` call on a loaded config, such as the
version-bump branch of `migrate_config`, can write them into config.yaml.
A revert leaves written keys in place.
The pre-SEC reader ignores them, except `cascade_ticks`, whose written
default equals Cascade's default. These changes are visible:

- Table fields other than length, settle, scramble, and cascade now reach
  their effect from config and skins. The reader drops them today,
  including a `period` saved in config.yaml.
- An invalid value now takes its default with one warning. Today the
  reader applies `int()` to length, settle, scramble, and cascade. For
  these four fields, an out-of-range value such as `length: 1000` applies,
  `16.5` becomes 16, `true` becomes 1, and a non-numeric string raises
  during reading.
- Nier selected by config or skin, such as the bundled
  `hermes_cli/skins/tokyo-night/DESIGN.md`, changes from 24 scramble frames
  to 12 when neither the raw config nor the skin sets `scramble_frames`.
  The reader supplies Decrypt's 24 to every effect today.

Revert reader and schema changes together if a SEC-1-AC2 precedence
assertion fails. Keep the repaired tests while
`hermes_cli.tui.widgets._stream_effect` owns the reader.

`_get_accent_hex` at `hermes_cli/stream_effects.py:59–60` has an
`except Exception: pass`. SEC reports it and leaves it unchanged.

## Open decisions

Recommend approval of the proposed bounds and invalid-value fallback rules.
They define behavior across multiple consumers. Recommend an authorized
motion-concept STREAM owner update naming the registry schema. The STREAM
row at `docs/motion-concept.md:75` lists five effect names and cites
config line 695; the entry starts at line 685. Its line 104 lists `flash`
among effects bounded by `length` or a frame field, but `FlashEffect` reads
no field. No concept change or shared-contract approval occurs during
drafting. Recommend approval of the seven new `DEFAULT_CONFIG` entries.
Confirm Nier's `scramble_frames` default of 12: the 2026-10-16 decision
named Decrypt, and `7ef51079450` left Nier unchanged.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
This schema owns parameter values only. SER-3 and its `STREAM_EFFECT_POLICY`
own how counts and periods become time, including caps. SEC changes no
effect's response to an accepted value, including zero.
