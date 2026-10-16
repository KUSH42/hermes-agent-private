# Stream effects — Looping variants of finite effects Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `bbb25f9289c`
**Concept owners:** `docs/motion-concept.md` (DRAFT v0.5): STREAM and CHROME
owner rows, M-2, M-6, M-8, "How to specify a new motion"
**Addresses:** thinking label static after about 1 s with `cosmic`,
`glow_settle`, or `nier` (report on fix `4f905ed8fc3`, 2026-10-16)
**Test file:** `tests/tui/test_stream_effect_loops.py` (new)
**Estimated tests:** 7 new, 3 changed

---

## Summary

The eight finite stream effects play one reveal per arrival and then settle.
On the thinking label, the text changes once per second (the elapsed
counter), and `_LabelLine._feed_effect` settles a non-fresh finite effect on
each change. Three of the five default label effects therefore move for less
than 1 s and then stay static. This spec adds one looping variant per finite
effect, `<name>_loop`. A looping variant sweeps a bounded band of the base
effect's stages across the text and never settles. The thinking label's
default effect pool changes to effects that move continuously.

## Scope and owners

In scope: `hermes_cli/stream_effects.py` (registry, schema, renderer),
`hermes_cli/tui/widgets/thinking.py` (whitelist and default pool),
`hermes_cli/config.py` (`terminal.stream_effect` defaults and comment), and
`docs/skins/example-skin/DESIGN.md` (effect list comment).

Motion frame, per `docs/motion-concept.md` "How to specify a new motion":

1. LAYER: STREAM owns the renderers; CHROME (`widgets/thinking.py`) consumes
   them. Not BLOCK.
2. TRIGGER: unchanged. LiveLine uses token arrival; the thinking label uses
   the `thinking` phase signal (activate to deactivate).
3. TIER and 4. Channel: unchanged. The thinking label queries
   `Channel.SHIMMER` / `Tier.EXPRESSIVE` (`thinking.py:1179`). LiveLine keeps
   its existing gate.
5. Policy and clock: unchanged. Both owners subscribe through
   `frame_interval` under `FRAME_POLICY` while `needs_frame_tui()` is True
   (M-3, M-8).
6. Skins can select a loop name through `stream_effect` and set the two new
   parameters. Skins cannot change trigger or tier (M-5).
7. Reduced motion: owners show canonical text and release the subscription,
   as for `breathe` and `shimmer` today (SER-3 in
   `specs/2026-10-16-stream-effects-rendering-spec.md`).
8. Targeted tests: listed in [Implementation order](#implementation-order).

M-6 holds: a band decorates at most `loop_window` clusters, a bounded window
from the SEC-1 schema. M-8 holds: band position is a function of elapsed
monotonic time; `render_tui` reads no clock and draws no random value.

`_EFFECT_MAP` remains the owner of effect names
(`docs/motion-concept.md` STREAM row). No concept amendment is required.
This spec supersedes the default effect pool from
`specs/archive/2026-05-02-thinking-widget-gradient-randomization-spec.md`.

Exclusions: classic terminal mode (`on_token`) keeps the base effect's plain
output. The thinking label keeps reading schema defaults, not
`terminal.stream_effect` parameters (current behavior for every parameter).
Zalgo appearance stays a SEA-3 real-terminal decision.

---

## SEL-1 — Register one looping variant per finite effect

### Problem

`_FINITE_EFFECTS` (`stream_effects.py:71`) lists eight effects whose clusters
settle within `STREAM_EFFECT_POLICY.max_duration_s` (2.0 s). Only `breathe`
and `shimmer` (`_CONTINUOUS_EFFECTS`, line 72) move without new input. No
effect reuses a finite effect's glyph ladder continuously.

### Fix

Derive the loop names from the finite set, so the finite set stays the one
owner of base names:

```python
_LOOP_EFFECTS: dict[str, str] = {f"{base}_loop": base for base in sorted(_FINITE_EFFECTS)}
```

After the `_EFFECT_MAP` literal and before `VALID_EFFECTS`, register one
subclass per loop name. `StreamEffectRenderer.__init__` finds the effect
name by class identity in the MRO (`stream_effects.py:102-106`), so each name
needs its own class:

```python
for _name, _base in _LOOP_EFFECTS.items():
    _EFFECT_MAP[_name] = type(
        f"{_EFFECT_MAP[_base].__name__}Loop", (_EFFECT_MAP[_base],),
        {"__doc__": f"{_base} stages swept across the text as a band; never settles."})
```

In `StreamEffectRenderer.__init__`, add `self._stage = _LOOP_EFFECTS.get(effect, effect)`
and `self._loop_clusters: list[_EffectCluster] = []`. `self._stage` is the
base name for a loop kind and equals `self._kind` otherwise. Replace each
read of `self._kind` that selects a glyph ladder, step parameter, or record
color with `self._stage`: `_steps()` (line 184-187), the ladder branches in
`_sample_record` (lines 200-214), and the `glitch_morph` check in
`_render_records` (line 313). Non-loop effects keep identical behavior.

Add two schema rows (SEC-1 owns values; this spec adds rows):

| Public key | Internal key | Effects | Type | Bounds | Default |
| --- | --- | --- | --- | --- | --- |
| `loop_speed` | `stream_effect_loop_speed` | `tuple(_LOOP_EFFECTS)` | float | 1–240 cells/s | 14.4 |
| `loop_window` | `stream_effect_loop_window` | `tuple(_LOOP_EFFECTS)` | int | 1–64 clusters | 8 |

The defaults match `shimmer`: `_SHIMMER_ADVANCE_PER_TICK` (1.2) times
`nominal_hz` (12) is 14.4 cells/s, and its window is 8.

In `normalize_stream_effect_config` (line 761), a loop name also receives the
defaults of its base effect's parameters:

```python
base = _LOOP_EFFECTS.get(name, name)
...
if field.always_default or name in field.effects or base in field.effects:
```

Add `loop_speed: 14.4` and `loop_window: 8` to `DEFAULT_CONFIG`
`terminal.stream_effect` (`config.py:685-706`).
`test_sec_factory_and_direct_constructors_share_schema` compares each schema
key there with its default, so the literal copy stays checked.

### Acceptance criteria

- **SEL-1-AC1.** Precondition: a clean import. Action:
  `make_stream_effect({"stream_effect": name})` for each key of
  `_LOOP_EFFECTS`. Result: the instance is a subclass of
  `_EFFECT_MAP[base]`, `_kind == name`, `_stage == base`, and the normalized
  config holds the base step parameter and both loop parameters with schema
  defaults. `VALID_EFFECTS` has 21 names. Fail: any mismatch. Verification:
  `test_sel_loop_names_register_for_every_finite_effect`.
- **SEL-1-AC2.** Precondition: none. Action:
  `normalize_stream_effect_config` with `loop_speed` values `0`, `241`,
  `"14.4"` and `loop_window` values `0`, `65`, `8`. Result: out-of-range
  values produce one SEC warning naming the key and use the default; valid
  values pass. Fail: any other result. Verification:
  `test_sel_loop_parameters_follow_schema_bounds`.

### Tests (2)

- `test_sel_loop_names_register_for_every_finite_effect` — a loop name that
  maps to no class, or to the wrong ladder, breaks config and skin selection.
- `test_sel_loop_parameters_follow_schema_bounds` — an unbounded speed or
  window breaks M-6 and the frame budget.

---

## SEL-2 — Sweep the base stages as a band driven by elapsed time

### Problem

A finite record ages from arrival time (`_sample_record`, lines 189-214) and
is removed at `age == steps` (line 223). Nothing restarts it, so the effect
is static once every record settles.

### Fix

**Registration.** In `register_token_tui` (line 147), a loop kind collects
the same non-whitespace grapheme clusters as the finite path (lines 158-160).
For each cluster it appends
`_EffectCluster(start, end, cluster, arrival=0.0, steps=self._steps(), delay=0, seed=random.randrange(2**31))`
to `self._loop_clusters`, keeps the last `STREAM_EFFECT_POLICY.active_clusters`
entries, and returns. It creates no arrival records. Registration may draw
random seeds; `render_tui` must not (M-8).

**Stage helper.** Split `_sample_record` into time sampling and a new
`_stage_record(record, age)`. `_stage_record` holds the current body from
`record.age = min(record.steps, age)` through the ladder branches, keyed by
`self._stage`. `_sample_record` computes `age` from elapsed time as today and
calls `_stage_record`. Finite behavior does not change.

**Advance.** At the start of `advance_tui(now)`, a loop kind runs this
branch and returns; the finite and continuous code below it does not run:

```python
if self._kind in _LOOP_EFFECTS:
    before = [(r.start, r.age, r.glyph) for r in self._records]
    self._records = []
    steps, window = self._steps(), self._loop_window
    if steps and self._loop_clusters:
        span = max(len(self._loop_clusters), 20) + window
        head = (max(0.0, now - self._origin) * self._loop_speed) % span
        for ordinal in range(max(0, math.ceil(head - window)),
                             min(len(self._loop_clusters), math.ceil(head))):
            age = int((head - ordinal) / window * steps)
            if age < steps:
                record = self._loop_clusters[ordinal]
                self._stage_record(record, age)
                self._records.append(record)
    self._sample = now
    return before != [(r.start, r.age, r.glyph) for r in self._records]
```

`self._loop_speed` and `self._loop_window` are read from the normalized
config in `__init__` when `self._kind in _LOOP_EFFECTS`.

The cluster nearest the head has age 0 (full scramble, brightest color).
Clusters further behind the head resolve. A cluster `window` or more behind
the head, or ahead of it, renders as source. The `20` floor matches
`shimmer` (line 229) and gives short labels a pause between passes.

**Other methods.**

| Method | Loop-kind behavior |
| --- | --- |
| `render_tui` | Uses `_render_records` when `self._records` is non-empty, else plain source with `text_hex`. The guard at line 272 becomes `if self._records and (kind not in _CONTINUOUS_EFFECTS or kind in _LOOP_EFFECTS)`. |
| `continuous_tui` | True. |
| `needs_frame_tui` | `bool(self._loop_clusters) and self._steps() > 0`. |
| `settle_tui` | Returns without change. SER-3 keeps a continuous effect's sampled appearance and frame demand. |
| `clear_tui` | Also clears `self._loop_clusters`. `preserve_phase` keeps `_origin`, so a label text change does not restart the band. |
| `drop_prefix_tui` | Shifts and filters `self._loop_clusters` with the rule used for `self._records` (line 264-265). |
| `tick_tui` | Unchanged; calls `advance_tui(self._clock())`. |

Loop kinds stay out of `_CONTINUOUS_EFFECTS`. The continuous-effect contract
test asserts `rendered.plain == styled.plain`
(`test_stream_effect_rendering_contract.py:246`), and a band substitutes
glyphs.

**Behavior table** (`decrypt_loop`, `loop_speed` 10, `loop_window` 4,
`scramble_frames` 24, 30 non-space clusters, `now - _origin` = 0.55 s):

| Ordinal | `head - ordinal` | Age | Rendered |
| --- | --- | --- | --- |
| 0–1 | 5.5, 4.5 | 24 or more | source |
| 2 | 3.5 | 21 | ladder glyph, near text color |
| 3 | 2.5 | 15 | ladder glyph |
| 4 | 1.5 | 9 | ladder glyph |
| 5 | 0.5 | 3 | ladder glyph, near accent |
| 6–29 | 0 or less | none | source |

### Acceptance criteria

- **SEL-2-AC1.** Precondition: the behavior-table fixture. Action:
  `advance_tui(0.55)` then `render_tui`. Result: records exist for ordinals
  2–5 with ages 21, 15, 9, 3; all other clusters render as source. Fail: any
  other ordinal or age. Verification:
  `test_sel_band_position_follows_elapsed_time`.
- **SEL-2-AC2.** Precondition: each loop name; the label
  `"Thinking… · 12s"`. Action: `advance_tui` and `render_tui` every 1/30 s
  from 0 to 6 s through the public API. Result: each 1-s window has at least
  2 distinct `(plain, spans)` snapshots, except `glow_settle_loop`, whose
  plain text never changes and whose spans change.
  `needs_frame_tui()` stays True. Fail: one window with a single
  snapshot. Verification: `test_sel_band_never_settles`.
- **SEL-2-AC3.** Precondition: 8192 styled characters (the fixture of
  `test_ser_continuous_effects_bound_spans_and_retire`). Action: advance to
  0.1, 1, 5, and 60 s, then render. Result: at most `loop_window` records; at
  most `loop_window` extra spans; `cell_len` and whitespace equal the source.
  After `clear_tui()`, `needs_frame_tui()` is False. Fail: any bound
  exceeded. Verification: `test_sel_band_bounds_decoration_to_window`.
- **SEL-2-AC4.** Precondition: `decrypt_loop` with `scramble_frames` 0.
  Action: register text and advance to 1 s. Result: `needs_frame_tui()` is
  False and the render equals the source. Verification:
  `test_sel_zero_steps_requests_no_frames`.
- **SEL-2-AC5.** The existing contract tests parametrized on
  `VALID_EFFECTS` pass for all 21 names: same-sample determinism,
  whitespace and cluster width, fragmented feeds, wrap geometry, and jitter
  (`test_stream_effect_rendering_contract.py:46-152`). Verification: the
  bounded run in [Implementation order](#implementation-order).

### Tests (4)

- `test_sel_band_position_follows_elapsed_time` — pins the band formula, so
  a frame-count drift (M-8) or an off-by-one window fails.
- `test_sel_band_never_settles` — the defect was a label that stops moving
  after about 1 s.
- `test_sel_band_bounds_decoration_to_window` — M-6 requires a bounded
  decorated window and unchanged geometry.
- `test_sel_zero_steps_requests_no_frames` — a band with no stages must not
  hold a 30-Hz subscription.

Changed test: `test_ser_scramble_preserves_whitespace_and_cluster_width`
line 75 becomes `assert not effect.needs_frame_tui() or effect.continuous_tui`.
Loop kinds request frames by design.

---

## SEL-3 — Default the thinking label to continuously moving effects

### Problem

`_DEFAULT_EFFECT_POOL` (`thinking.py:83`) is
`breathe, cosmic, glow_settle, nier, shimmer`. Real-entry checks on fix
`4f905ed8fc3` showed `cosmic`, `glow_settle`, and `nier` static after about
1 s on each turn. The `long_wait_effect` default uses the same pool
(line 501).

### Fix

Import `_LOOP_EFFECTS` from `hermes_cli.stream_effects` at module level in
`thinking.py`, then:

```python
_WHITELIST_EFFECT: frozenset[str] = frozenset({
    "breathe", "glow_settle", "cosmic", "nier", "flash", "shimmer",
}) | frozenset(_LOOP_EFFECTS)
# Continuous motion only; zalgo_loop waits for the SEA-3 terminal decision.
_DEFAULT_EFFECT_POOL: list[str] = sorted({"breathe", "shimmer", *_LOOP_EFFECTS} - {"zalgo_loop"})
```

The default pool has 9 names. Explicit `tui.thinking.effect` and
`long_wait_effect` values keep working; a configured finite name still plays
one reveal.

`thinking.py` imports `hermes_cli.stream_effects` lazily today
(lines 404, 1100, 1134). Check with
`python -X importtime -c "import hermes_cli.tui.widgets.thinking"` that the
module-level import adds no module other than `hermes_cli.stream_effects`.
If it adds others, report them before merging, because the startup latency
work (`specs/2026-10-16-startup-launch-latency-spec.md`) measures import
cost.

### Acceptance criteria

- **SEL-3-AC1.** Precondition: `_bare_label_line` fixture
  (`test_thinking_widget_v2.py:842-853`) for each default pool member.
  Action: `tick_label` every 1/12 s from 0 to 4 s; the label text is
  `"Thinking… · {n}s"` with `n` the whole second. Result: from 1 s to 4 s,
  each 1-s window has at least 2 distinct rendered `Text` values (plain and
  spans). Fail: one static window. Verification:
  `test_sel_thinking_default_pool_keeps_moving`.
- **SEL-3-AC2.** Precondition: the real `hermes` entry in tmux from
  `~/.hermes/tui-e2e-harness/` with `fake_server.py` (3 s delay, then about
  13.5 s of reasoning). Config: `tui.thinking.effect: [nier_loop]`,
  `long_wait_effect: [cosmic_loop]`. Action: submit one prompt and sample
  `tmux capture-pane -e -p` of the label row every 50 ms until the first
  content chunk. Result: every 1-s window from 0.5 s to the first content
  chunk has at least 2 distinct label captures. Fail: one static window.
  Verification: real PTY; record terminal type, size, and OS. Evidence goes
  to `specs/stream-effects-verification/looping.md`.
- **SEL-3-AC3.** Precondition: a mounted LiveLine and the motion-policy
  fixture of `test_ser_consumers_follow_frame_demand_and_motion_policy`.
  Action: add `"nier_loop"` to its parameter list. Result: reduced motion and
  hidden ownership show canonical text and release the subscription; resume
  uses elapsed time. Verification: that test.

### Tests (1)

- `test_sel_thinking_default_pool_keeps_moving` — every default label effect
  must keep moving while the elapsed counter changes the text.

Changed tests:

- `test_label_effect_settles_on_the_label_text`
  (`test_thinking_widget_v2.py:856`) parametrizes over
  `sorted(_WHITELIST_EFFECT - set(_LOOP_EFFECTS))`. Loop effects never
  settle by design; SEL-3-AC1 covers them.
- `test_ser_consumers_follow_frame_demand_and_motion_policy` adds
  `"nier_loop"` (SEL-3-AC3).

---

## SEL-4 — Remove copied effect-name lists

### Problem

Two comments copy the `_EFFECT_MAP` name list: `config.py:686-688` and
`docs/skins/example-skin/DESIGN.md:21-22`. With 21 names both copies become
stale; the `DESIGN.md` copy already lacks `generator`. This conflicts with
one definition per fact (engineering rule 15). `DESIGN.md:20` also names the
key `display.terminal.stream_effect`; the key is `terminal.stream_effect`
(`config.py:685`).

### Fix

Replace each list with a citation. In `config.py`, keep the first comment
line `# Effect names (owner: _EFFECT_MAP in hermes_cli/stream_effects.py)`
and delete the two list lines. In `DESIGN.md`, change `display.terminal.stream_effect`
on line 20 to `terminal.stream_effect`, and replace lines 21-22 with
`#   see _EFFECT_MAP in hermes_cli/stream_effects.py; "<name>_loop" variants never settle`.

### Acceptance criteria

- **SEL-4-AC1.** Action:
  `grep -n "glow_settle | decrypt\|display.terminal" hermes_cli/config.py docs/skins/example-skin/DESIGN.md`.
  Result: no match. Verification: command output in the evidence table.

### Tests (0)

Comment-only change; the grep is the check.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEL-T0 | Baseline | None | None. | pending | Run the bounded command below on the unchanged tree. Expected: the 5 known failures from [TLL-3](2026-10-16-thinking-label-liveness-spec.md#tll-3--restore-the-targeted-thinking-test-baseline) only. | Not run. |
| SEL-T1 | SEL-1-AC1, SEL-1-AC2 | SEL-T0 | Registry, schema rows, normalize rule, `DEFAULT_CONFIG` keys, `_stage`. | pending | Single-test runs of the two SEL-1 tests pass. | Not run. |
| SEL-T2 | SEL-2-AC1 to AC5 | SEL-T1 | `_stage_record` split, loop branches, changed line 75. | pending | Four SEL-2 tests pass alone; bounded run shows no new failure. | Not run. |
| SEL-T3 | SEL-3-AC1, SEL-3-AC3 | SEL-T2 | Whitelist, default pool, module import, changed tests. | pending | SEL-3 tests pass alone; `-X importtime` check recorded. | Not run. |
| SEL-T4 | SEL-4-AC1 | SEL-T1 | Two comment edits. | pending | Grep returns no match. | Not run. |
| SEL-T5 | SEL-3-AC2 | SEL-T3 | None (verification). | pending | Real PTY capture meets the threshold. | Not run. |

Bounded test command (baseline and final):

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_stream_effect_rendering_contract.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_thinking_widget_activate.py tests/tui/test_stream_effect_loops.py tests/tui/test_invariants.py -q
```

Before `test_stream_effect_loops.py` exists, omit it from the baseline and
record the omission. Also run `ruff check --select=F841,F821,F811 hermes_cli/tui/`;
the count must not exceed the baseline.

[SED](2026-10-16-stream-effects-residue-spec.md) also edits the
`terminal.stream_effect` block of `config.py`. Either order works; the second
change rebases its comment edit.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEL-1-AC1 | unverified | Not run | Not recorded | `test_sel_loop_names_register_for_every_finite_effect` | No evidence yet. | Implement SEL-T1. |
| SEL-1-AC2 | unverified | Not run | Not recorded | `test_sel_loop_parameters_follow_schema_bounds` | No evidence yet. | Implement SEL-T1. |
| SEL-2-AC1 | unverified | Not run | Not recorded | `test_sel_band_position_follows_elapsed_time` | No evidence yet. | Implement SEL-T2. |
| SEL-2-AC2 | unverified | Not run | Not recorded | `test_sel_band_never_settles` | No evidence yet. | Implement SEL-T2. |
| SEL-2-AC3 | unverified | Not run | Not recorded | `test_sel_band_bounds_decoration_to_window` | No evidence yet. | Implement SEL-T2. |
| SEL-2-AC4 | unverified | Not run | Not recorded | `test_sel_zero_steps_requests_no_frames` | No evidence yet. | Implement SEL-T2. |
| SEL-2-AC5 | unverified | Not run | Not recorded | Bounded command | No evidence yet. | Implement SEL-T2. |
| SEL-3-AC1 | unverified | Not run | Not recorded | `test_sel_thinking_default_pool_keeps_moving` | No evidence yet. | Implement SEL-T3. |
| SEL-3-AC2 | unverified | Not run | Not recorded | tmux harness capture | No evidence yet. | Run SEL-T5. |
| SEL-3-AC3 | unverified | Not run | Not recorded | Extended motion-policy test | No evidence yet. | Implement SEL-T3. |
| SEL-4-AC1 | unverified | Not run | Not recorded | Grep | No evidence yet. | Implement SEL-T4. |

## Rollout and recovery

No durable data changes. A user config or skin that names a loop effect
falls back to `none` with the SEC warning if the change is reverted. Revert
SEL-1 through SEL-3 together; SEL-4 is independent.

## Open decisions

1. **Loop form.** This spec uses a moving band (sweep). The alternative
   replays the full reveal of every cluster every few seconds. The sweep keeps
   all but `loop_window` clusters readable at each instant, which matches
   M-6 and the "instrument panel" design voice. A replay hides the whole
   label for up to 2 s per cycle. Recommendation: sweep. Approval requires
   the user's choice.
2. **Default pool.** This spec puts all loop variants except `zalgo_loop` in
   the default pool, next to `breathe` and `shimmer`. The narrower choice is
   `[breathe, shimmer]` only. Recommendation: the 9-name pool.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` version of this spec changes required
behavior, set `Status` back to `DRAFT`, name the changed issue IDs, and mark
their evidence unverified. Editorial fixes keep approval.

---

## Test file layout

```python
# tests/tui/test_stream_effect_loops.py

class TestSel1Registry: ...      # 2 tests
class TestSel2Band: ...          # 4 tests
class TestSel3ThinkingPool: ...  # 1 test
# Total: 7 tests
```

Use the injected `clock=` argument of `make_stream_effect` for time. Use the
`_bare_label_line` pattern for label tests; no mounted app is needed except
for SEL-3-AC3, which reuses the existing mounted test.
