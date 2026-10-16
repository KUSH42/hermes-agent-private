# Stream effects — Unread config keys and dead glyph tables Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `bbb25f9289c`
**Concept owners:** `docs/motion-concept.md` (DRAFT v0.5): STREAM owner row,
M-5; `specs/2026-10-16-stream-effects-config-spec.md` SEC-1 (parameter
owner); `specs/2026-10-16-stream-effects-rendering-spec.md` SER-2
(substitution alphabet)
**Addresses:** two gaps reported with the stream effects demo
(`22d28584d43`, 2026-10-16): the `color` key is never read, and `nier`
looks the same as `decrypt`
**Test file:** `tests/tui/test_stream_effect_config.py`,
`tests/tui/test_stream_effects.py`
**Estimated tests:** 2 new, 1 changed

---

## Summary

`DEFAULT_CONFIG` documents two `terminal.stream_effect` keys, `color` and
`speed`, that no code reads. Three glyph tables in `stream_effects.py` have
no reader, and two effect docstrings describe glyphs the effects no longer
draw. `nier` and `decrypt` share one alphabet, default step count, and color
ladder, so they look the same. This spec removes the unread keys and
tables, corrects the docstrings, and gives `nier` a distinct alphabet after
a user decision.

## Scope and owners

In scope: `hermes_cli/config.py` (`terminal.stream_effect` block),
`hermes_cli/stream_effects.py` (constants, docstrings, Nier branch), and the
named tests.

SEC-1 makes `normalize_stream_effect_config` drop `color` and `speed`
(`stream-effects-config-spec.md:89`), and its tests pin that drop
(`test_stream_effect_config.py:372`). This spec keeps that behavior.
M-5 lets a skin re-tint; the effect accent comes from the `$accent` CSS
variable (`widgets/renderers.py:660-666`, `widgets/thinking.py:746`).

Option SED-3c changes an `APPROVED` clause of SER-2. That option requires
explicit user approval and returns SER to `DRAFT` for SER-2 under its
change control. Options SED-3a and SED-3b change no other spec.

Exclusions: classic terminal mode (`_build_ansi_line`) keeps its hard-coded
colors. User `config.yaml` files that contain `color` or `speed` keep
working; `_stream_effect_cfg` (`widgets/_stream_effect.py:22-28`) already
ignores both.

---

## SED-1 — Remove the unread `color` and `speed` defaults

### Problem

`config.py:690` documents `"color": ""  # accent override hex (empty = use skin accent)`
and `config.py:695` documents `"speed": 1.0  # terminal mode delay multiplier`.
`_stream_effect_cfg` is the only reader of `terminal.stream_effect`
(`_stream_effect.py:21`), and it copies only `enabled` and schema keys
(line 22). Its consumers (`widgets/renderers.py:586`,
`transcript/presentation.py:83`) receive the normalized result, which has
neither key. A user who sets `color` sees no change and gets no warning.

### Fix

Delete lines 690 and 695 from `DEFAULT_CONFIG`. Change the comment at
lines 691-693 so it no longer implies that other keys exist:
`# Parameter defaults and bounds: STREAM_EFFECT_SCHEMA in hermes_cli/stream_effects.py.`
Keep the next two comment lines unchanged.

The alternative, an accent override, needs a SEC-1 change (the normalizer
would return `color`) and changes in two accent readers. It is listed under
[Open decisions](#open-decisions).

### Acceptance criteria

- **SED-1-AC1.** Precondition: a clean import of `hermes_cli.config`.
  Action: read `DEFAULT_CONFIG["terminal"]["stream_effect"]`. Result: its
  keys equal `{"enabled"} | set(STREAM_EFFECT_SCHEMA)`. Fail: an extra or
  missing key. Verification:
  `test_sed_default_config_lists_only_read_keys`.

### Tests (1)

- `test_sed_default_config_lists_only_read_keys` — a documented key that no
  code reads misleads users who set it.

---

## SED-2 — Delete dead glyph tables and correct docstrings

### Problem

- `_NEO_SYMBOLS` (`stream_effects.py:554`) and `_COSMIC_GHOSTS` (line 639)
  have no reader in `hermes_cli/` or `scripts/`.
  `test_stream_effects.py:722` imports `_COSMIC_GHOSTS` but asserts
  `t.plain in ".*+"`.
- `CosmicFadeEffect`'s docstring (line 643) says "from dim cosmic glyphs".
  The renderer draws `".*+"` (line 211-212), as SER-2 requires one-cell
  ASCII substitutes.
- `NierEffect`'s docstring (line 599) says "through Katakana". The
  renderer uses `_SCRAMBLE_CHARS` (line 200-201). `_NIER_CHARS` (line 595)
  has no reader; SED-3 decides its fate.

### Fix

- Delete `_NEO_SYMBOLS` and `_COSMIC_GHOSTS`.
- Cosmic docstring: `"""Chars materialise from '.*+' ghosts to real text (one-cell ASCII per SER-2)."""`
- Nier docstring: set by the chosen SED-3 option (text in SED-3).
- In `test_l2_cosmic_initial_render_shows_ghost`
  (`test_stream_effects.py:720-727`), import only `CosmicFadeEffect`, and
  change the comment to `# age=0 → frac=0.0 < 0.3 → ghost glyph from ".*+"`.
  The assertion stays.

### Acceptance criteria

- **SED-2-AC1.** Action:
  `git grep -n "_NEO_SYMBOLS\|_COSMIC_GHOSTS" -- hermes_cli scripts tests`.
  Result: no match. `test_l2_cosmic_initial_render_shows_ghost` passes.
  Verification: command output and the bounded run.

### Tests (0 new, 1 changed)

`test_l2_cosmic_initial_render_shows_ghost` changes only its import and
comment, because the import target is deleted.

---

## SED-3 — Give `nier` a distinct appearance

### Problem

`_sample_record` assigns `nier` and `decrypt` the same glyphs
(`stream_effects.py:200-201`), and both default to 24 `scramble_frames`
(schema line 724-725). The two effects differ only by name. The user
approved "Nier's width-safe alphabet" on 2026-10-16 (SER Open decisions).
SER-2 states: "For standalone printable ASCII, select only one-cell ASCII
replacements." The implementation therefore reused the Decrypt alphabet.

Fact checked for option c: Rich `cell_len` returns 1 for half-width
Katakana (`ｱ`, `ｲ`, `ｳ`, `ﾝ`; U+FF66–U+FF9D) and 2 for full-width
`ア` (U+30A2).

### Fix (one option, chosen by the user)

All options keep Nier's step count, color ladder, and SER-2 geometry. The
`tokyo-night` skin selects `nier` (`hermes_cli/skins/tokyo-night/DESIGN.md:5`);
options b and c change its streaming appearance.

- **SED-3a — Keep the shared alphabet.** Delete `_NIER_CHARS`. Nier
  docstring: `"""Chars scramble before revealing; same one-cell ASCII alphabet as decrypt (SER-2)."""`
- **SED-3b — Distinct one-cell ASCII alphabet.** Replace `_NIER_CHARS`
  with `_NIER_CHARS = "01<>[]{}|/\\=+-*:;"`. In the ladder (line 200;
  `self._stage` after the looping spec SEL-1), split the branch:
  `decrypt` keeps `_SCRAMBLE_CHARS`; `nier` uses
  `_NIER_CHARS[(record.seed + age) % len(_NIER_CHARS)]`. Nier docstring:
  `"""Chars scramble through binary and bracket glyphs before revealing."""`
- **SED-3c — Half-width Katakana.** Same branch split as SED-3b with
  `_NIER_CHARS = "".join(chr(c) for c in range(0xFF66, 0xFF9E))`. Amend the
  SER-2 sentence to: "For standalone printable ASCII, select only one-cell
  replacements: ASCII, or for Nier the half-width Katakana block
  U+FF66–U+FF9D." Nier docstring:
  `"""Chars scramble through half-width Katakana before revealing (NieR:Automata style)."""`
  SEA-3's real-terminal matrix checks glyph coverage per terminal.

### Acceptance criteria

- **SED-3-AC1** (options b and c). Precondition:
  `make_stream_effect({"stream_effect": "nier"}, clock=clock)` and the same
  for `decrypt`. Action: register `"abcdef"`, then advance both to 0.1 s and
  render. Result: every substituted Nier cluster is in `_NIER_CHARS`; every
  substituted Decrypt cluster is in `_SCRAMBLE_CHARS`; `cell_len` of both
  renders equals 6. Fail: a Nier glyph from `_SCRAMBLE_CHARS`, or a width
  change. Verification: `test_sed_nier_scrambles_with_its_own_alphabet`.
- **SED-3-AC2** (option a). Action: `git grep -n "_NIER_CHARS" -- hermes_cli scripts tests`.
  Result: no match. Verification: command output.
- **SED-3-AC3** (option c only). Real PTY check of the `nier` pane of
  `scripts/demo_stream_effects.py` in each SEA-3 terminal. Result: each
  scramble glyph occupies one cell with no overlap. Verification: record
  terminal type, size, OS, and font in
  `specs/stream-effects-verification/residue.md`.

### Tests (1, options b and c)

- `test_sed_nier_scrambles_with_its_own_alphabet` — two effect names that
  render the same frames give the user a false choice.

The SER contract tests parametrized on `VALID_EFFECTS` (width, whitespace,
determinism, jitter) also cover the new Nier glyphs.

---

## Implementation order

SED-3 waits for the user's option choice. SED-1 and SED-2 do not.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SED-T0 | Baseline | None | None. | pending | Bounded command on the unchanged tree. | Not run. |
| SED-T1 | SED-1-AC1 | SED-T0 | Two config lines and one comment. | pending | New test passes alone. | Not run. |
| SED-T2 | SED-2-AC1 | SED-T0 | Two constants, Cosmic docstring, changed test. | pending | Grep empty; changed test passes alone. | Not run. |
| SED-T3 | SED-3-AC1 or AC2 | SED-T2, user decision | Nier alphabet, branch, docstring; SER-2 amendment for option c. | blocked | Option test or grep. | Blocked on Open decision 2. |
| SED-T4 | SED-3-AC3 | SED-T3 (option c) | None (verification). | pending | Real PTY check. | Option c only. |

Bounded test command (baseline and final):

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_stream_effect_rendering_contract.py tests/tui/test_invariants.py -q
```

[SEL](2026-10-16-stream-effects-looping-spec.md) also edits the
`terminal.stream_effect` block and the ladder in `_sample_record`. Either
order works; the second change rebases.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SED-1-AC1 | unverified | Not run | Not recorded | `test_sed_default_config_lists_only_read_keys` | No evidence yet. | Implement SED-T1. |
| SED-2-AC1 | unverified | Not run | Not recorded | Grep and bounded run | No evidence yet. | Implement SED-T2. |
| SED-3-AC1 | unverified | Not run | Not recorded | `test_sed_nier_scrambles_with_its_own_alphabet` | No evidence yet. | User decision. |
| SED-3-AC2 | unverified | Not run | Not recorded | Grep | No evidence yet. | User decision. |
| SED-3-AC3 | unverified | Not run | Not recorded | Real PTY demo check | No evidence yet. | Option c only. |

## Rollout and recovery

No durable data changes. Existing user configs with `color` or `speed`
keep loading; both keys stay ignored. Each issue reverts independently.

## Open decisions

1. **`color` key.** Remove the default (SED-1, recommended) or implement an
   accent override. An override needs a SEC-1 amendment so the normalizer
   returns `color`, plus changes in the LiveLine and thinking-label accent
   readers. Skins already set the accent (M-5).
2. **Nier alphabet.** Choose SED-3a, SED-3b, or SED-3c. Recommendation:
   SED-3c. It restores the effect's identity and keeps one-cell width, but
   it reopens SER-2 for review. SED-3b needs no other spec change.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` version of this spec changes required
behavior, set `Status` back to `DRAFT`, name the changed issue IDs, and mark
their evidence unverified. Editorial fixes keep approval.

---

## Test file layout

```python
# tests/tui/test_stream_effect_config.py
def test_sed_default_config_lists_only_read_keys(): ...           # 1 test

# tests/tui/test_stream_effects.py
def test_sed_nier_scrambles_with_its_own_alphabet(): ...          # 1 test (options b, c)
# Total: 2 new tests, 1 changed
```
