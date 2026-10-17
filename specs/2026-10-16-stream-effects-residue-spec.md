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
**Estimated tests:** 3 new, 1 changed

---

## Summary

`DEFAULT_CONFIG` documents two `terminal.stream_effect` keys, `color` and
`speed`, that no code reads. Three glyph tables in `stream_effects.py` have
no reader, and two effect docstrings describe glyphs the effects no longer
draw. `nier` and `decrypt` share one alphabet, default step count, and color
ladder, so they look the same. This spec removes the unread keys and
tables, corrects the docstrings, and gives each scramble effect a list of
character sets, so `nier` mixes Latin, Cyrillic, Arabic, and half-width
Katakana glyphs.

## Scope and owners

In scope: `hermes_cli/config.py` (`terminal.stream_effect` block),
`hermes_cli/stream_effects.py` (constants, docstrings, Nier branch),
`scripts/demo_stream_effects.py` (exported YAML), and the named tests.

SEC-1 makes `normalize_stream_effect_config` drop `color` and `speed`
(`stream-effects-config-spec.md:89`), and its tests pin that drop
(`test_stream_effect_config.py:372`). This spec keeps that behavior.
M-5 lets a skin re-tint; the effect accent comes from the `$accent` CSS
variable (`widgets/renderers.py:660-666`, `widgets/thinking.py:746`).

The non-ASCII sets in SED-3 needed a SER-2 amendment. The user approved it
on 2026-10-16, and SER-2 now cites SED-3's table; SER returned to `DRAFT`
for SER-2 under its change control. This spec changes no other spec.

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

Delete lines 690 and 695 from `DEFAULT_CONFIG`.

The demo exports `speed` in its YAML (`scripts/demo_stream_effects.py:276`).
Remove `f"    speed: {self.speed:g}"` from that list. The demo keeps its
`speed` control, which scales its own arrivals (line 382). Change its hint
(line 219) to `"demo-only arrival multiplier; not a config key"`.

The user chose removal on 2026-10-16. The rejected alternative, an accent
override, needed a SEC-1 change (the normalizer would return `color`) and
changes in two accent readers; skins already set the accent (M-5).

### Acceptance criteria

- **SED-1-AC1.** Precondition: a clean import of `hermes_cli.config`.
  Action: read `DEFAULT_CONFIG["terminal"]["stream_effect"]`. Result: its
  keys equal `{"enabled"} | set(STREAM_EFFECT_SCHEMA)`. Fail: an extra or
  missing key. Verification:
  `test_sed_default_config_lists_only_read_keys`.
- **SED-1-AC2.** Precondition: SED-T1 applied. Action:
  `grep -n "speed:" scripts/demo_stream_effects.py`. Result: no match.
  Fail: any match. Verification: command output.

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
  The renderer draws `".*+"` (line 211-212). `cosmic` has no
  `_SCRAMBLE_CHARSETS` entry, so SER-2 limits it to one-cell ASCII.
- `NierEffect`'s docstring (line 599) says "through Katakana". The
  renderer uses `_SCRAMBLE_CHARS` (line 200-201). `_NIER_CHARS` (line 595)
  has no reader; SED-3 replaces it.

### Fix

- Delete `_NEO_SYMBOLS` and `_COSMIC_GHOSTS`.
- Cosmic docstring: `"""Chars materialise from '.*+' ghosts to real text."""`
- Nier docstring: SED-3 sets it.
- In `test_l2_cosmic_initial_render_shows_ghost`
  (`test_stream_effects.py:720-727`), import only `CosmicFadeEffect`, and
  change the comment to `# age=0 → frac=0.0 < 0.3 → ghost glyph from ".*+"`.
  The assertion stays.

### Acceptance criteria

- **SED-2-AC1.** Precondition: SED-T2 applied. Action:
  `git grep -n "_NEO_SYMBOLS\|_COSMIC_GHOSTS" -- hermes_cli scripts tests`.
  Result: no match, and `test_l2_cosmic_initial_render_shows_ghost` passes.
  Fail: any match or a test failure. Verification: command output and the
  bounded run.

### Tests (0 new, 1 changed)

`test_l2_cosmic_initial_render_shows_ghost` changes only its import and
comment, because the import target is deleted.

---

## SED-3 — Give scramble effects a list of character sets

### Problem

`_sample_record` assigns `nier` and `decrypt` the same glyphs
(`stream_effects.py:200-201`), and both default to 24 `scramble_frames`
(schema line 724-725). The two effects differ only by name. The user
approved "Nier's width-safe alphabet" on 2026-10-16 (SER Open decisions).
Before its 2026-10-16 amendment, SER-2 allowed only one-cell ASCII
replacements. The implementation therefore reused the Decrypt alphabet,
and `_NIER_CHARS` (full-width Katakana, two cells each, line 595) has no
reader.

User decision 2026-10-16: an effect declares a two-dimensional table, a
list of character sets such as Latin, Cyrillic, Arabic, and Japanese, and
uses all of them together.

Checked facts (Rich `cell_len`, Python `unicodedata`, 2026-10-16):

| Set | Code points | Count | `cell_len` | East Asian Width | Bidi class |
| --- | --- | --- | --- | --- | --- |
| Latin | `A`–`Z`, `a`–`z` | 52 | 1 | `Na` | `L` |
| Cyrillic | U+0400, U+0402–U+040F, U+0450, U+0452–U+045F | 30 | 1 | `N` | `L` |
| Arabic | U+0621–U+064A without U+0640 | 41 | 1 | `N` | `AL` (right-to-left) |
| Japanese (half-width Katakana) | U+FF66–U+FF9D | 56 | 1 | `H` | `L` |

Excluded on purpose:

- Basic Cyrillic `А`–`я`, `Ё`, `ё` (66 letters) have East Asian Width `A`
  (ambiguous). A terminal set to draw ambiguous characters wide, common in
  CJK locales, draws them two cells wide and breaks line geometry.
- U+0640 ARABIC TATWEEL is a joining stroke (category `Lm`), not a letter.
- Full-width Katakana (`ア`, U+30A2) has `cell_len` 2.

### Fix

Replace `_NIER_CHARS` with one table that owns the substitute sets of
`decrypt` and `nier`. Each value is a tuple of sets; each set is a tuple
of single characters. Keep `_SCRAMBLE_CHARS`; `glitch_morph` reads it
(line 204).

```python
# Substitute character sets. Every glyph must pass
# test_sed_every_scramble_glyph_is_one_cell (SER-2 geometry).
_LATIN = tuple("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
# Only Cyrillic letters with fixed width N; А–я are East Asian Width A.
_CYRILLIC = tuple(chr(c) for c in (0x0400, *range(0x0402, 0x0410), 0x0450, *range(0x0452, 0x0460)))
_ARABIC = tuple(chr(c) for c in range(0x0621, 0x064B) if c != 0x0640)  # no tatweel
_KATAKANA_HALFWIDTH = tuple(chr(c) for c in range(0xFF66, 0xFF9E))

_SCRAMBLE_CHARSETS: dict[str, tuple[tuple[str, ...], ...]] = {
    "decrypt": (tuple(_SCRAMBLE_CHARS),),
    "nier": (_LATIN, _CYRILLIC, _ARABIC, _KATAKANA_HALFWIDTH),
}
```

Replace the `decrypt`/`nier` branch of the ladder (line 200-201) with the
code below. `stage` is the base effect name: `self._stage` if SEL-1
(`2026-10-16-stream-effects-looping-spec.md`) is merged, else `self._kind`.
With `self._stage`, `decrypt_loop` and `nier_loop` use the same table.

```python
if stage in _SCRAMBLE_CHARSETS:
    charsets = _SCRAMBLE_CHARSETS[stage]
    chars = charsets[record.seed % len(charsets)]
    record.glyph = chars[(record.seed // len(charsets) + age) % len(chars)]
```

Each cluster keeps one set for its whole reveal, chosen by its seed. One
frame therefore mixes all sets, and a single cluster does not switch
script every step. Sets are equally likely regardless of their size. The
glyph index uses `record.seed // len(charsets)`, so it does not share the
low seed bits with the set index, and every glyph of a set is reachable at
each age. `decrypt` has one set and renders exactly as today, because
`record.seed % 1` is 0 and `record.seed // 1` is `record.seed`.

Adding a script is one set constant plus one table entry. The table is a
code constant; config and skins cannot set it (M-5 lets skins select an
effect, not define glyphs).

Nier docstring:
`"""Chars scramble through Latin, Cyrillic, Arabic, and half-width Katakana glyphs before revealing."""`

**Right-to-left glyphs (inference, unverified).** Rich and the effect place
each Arabic glyph in its own cell. A terminal that applies the Unicode
bidirectional algorithm (UAX #9), such as GNOME Terminal (VTE), can reverse
the visual order of adjacent Arabic glyphs and the spaces between them. The
line width stays the same. For finite `nier`, the source text after the
scramble window is not yet revealed, so only random glyphs reorder. In the
`nier_loop` band, revealed source text follows the scrambled glyphs; under
UAX #9 rules W2 and N1, digits after an Arabic glyph join the right-to-left
run and can move (`ا 2024` can display as `2024 ا`). SED-3-AC4 checks both
effects. If either check fails, remove `_ARABIC` from the `nier` entry,
which both effects read.

**SER-2 amendment (approved 2026-10-16).** SER-2 allowed only one-cell
ASCII replacements. Its sentence now allows the replacements in the effect's
`_SCRAMBLE_CHARSETS` entry
(`2026-10-16-stream-effects-rendering-spec.md`, SER-2 Fix).

Two surfaces change appearance: the `tokyo-night` skin selects `nier`
(`hermes_cli/skins/tokyo-night/DESIGN.md:5`), and thinking labels can pick
`nier` from `_WHITELIST_EFFECT` and `_DEFAULT_EFFECT_POOL`
(`hermes_cli/tui/widgets/thinking.py:73-83`).

### Acceptance criteria

- **SED-3-AC1.** Precondition: none. Action: iterate every glyph of every
  set in `_SCRAMBLE_CHARSETS`. Result: each glyph is one character with
  `cell_len` 1, East Asian Width `Na`, `N`, or `H`, a general category that
  starts with `L`, `N`, `P`, or `S`, and `unicodedata.combining` 0. Fail:
  any glyph breaks a rule. Verification:
  `test_sed_every_scramble_glyph_is_one_cell`.
- **SED-3-AC2.** Precondition: `random.seed(7)`;
  `make_stream_effect({"stream_effect": "nier"}, clock=clock)`. Action:
  register 64 ASCII letters, advance to 0.1 s, and render. Result: every
  substituted cluster belongs to a Nier set; glyphs from all four Nier sets
  occur in the one render; `cell_len` of the render is 64. The same steps
  for `decrypt` produce glyphs from `_SCRAMBLE_CHARS` only. If SEL-1 is
  merged, the same steps for `nier_loop` substitute at least one cluster,
  and every substituted cluster belongs to a Nier set. Fail: any other
  result. Verification: `test_sed_nier_mixes_its_charsets_in_one_frame`.
- **SED-3-AC3.** Precondition: SED-T3 applied. Action:
  `git grep -n "_NIER_CHARS" -- hermes_cli scripts tests`. Result: no
  match. Fail: any match. Verification: command output.
- **SED-3-AC4.** Precondition: SED-T3 applied. Action: in GNOME Terminal
  (VTE, bidirectional support) and in xterm (no bidirectional support), run
  `scripts/demo_stream_effects.py` with `nier`, then with `nier_loop` if
  SEL is merged, on a corpus with digits after words. Also show a thinking
  label with `tui.thinking.effect: [nier]`. Result: each scramble glyph
  occupies one cell, no glyph shows a replacement box, and source text does
  not move between frames. Fail: any of these. Verification: screenshots of
  the emulator window (a PTY capture cannot show font or bidirectional
  display), with terminal, size, OS, and font, in
  `specs/stream-effects-verification/residue.md`.

### Tests (2)

- `test_sed_every_scramble_glyph_is_one_cell` — a wide, ambiguous, or
  combining glyph in any set breaks line geometry (SER-2); this test is the
  gate for every new script.
- `test_sed_nier_mixes_its_charsets_in_one_frame` — two effect names that
  render the same frames give the user a false choice, and a set that never
  appears is dead configuration.

The SER contract tests parametrized on `VALID_EFFECTS` (width, whitespace,
determinism, jitter) also cover the new Nier glyphs.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SED-T0 | Baseline | None | None. | pending | Bounded command on the unchanged tree. | Not run. |
| SED-T1 | SED-1-AC1, SED-1-AC2 | SED-T0 | Two config lines; demo YAML line and hint. | pending | New test passes alone; grep empty. | Not run. |
| SED-T2 | SED-2-AC1 | SED-T0 | Two constants, Cosmic docstring, changed test. | pending | Grep empty; changed test passes alone. | Not run. |
| SED-T3 | SED-3-AC1 to AC3 | SED-T2 | `_SCRAMBLE_CHARSETS`, ladder branch, Nier docstring. | pending | Two SED-3 tests pass alone; grep empty; SER-2 contract tests pass. Record the Nier result in the SER-2-AC1 row of the rendering spec and in `stream-effects-verification/rendering.md`. | Not run. SER-2 sentence amended 2026-10-16. |
| SED-T4 | SED-3-AC4 | SED-T3 | None (verification). | pending | Real PTY check in a bidirectional and a plain terminal. | Not run. |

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
| SED-1-AC2 | unverified | Not run | Not recorded | Grep | No evidence yet. | Implement SED-T1. |
| SED-2-AC1 | unverified | Not run | Not recorded | Grep and bounded run | No evidence yet. | Implement SED-T2. |
| SED-3-AC1 | unverified | Not run | Not recorded | `test_sed_every_scramble_glyph_is_one_cell` | No evidence yet. | Implement SED-T3. |
| SED-3-AC2 | unverified | Not run | Not recorded | `test_sed_nier_mixes_its_charsets_in_one_frame` | No evidence yet. | Implement SED-T3. |
| SED-3-AC3 | unverified | Not run | Not recorded | Grep | No evidence yet. | Implement SED-T3. |
| SED-3-AC4 | unverified | Not run | Not recorded | Real PTY demo check | No evidence yet. | Run SED-T4. |

## Rollout and recovery

No durable data changes. Existing user configs with `color` or `speed`
keep loading; both keys stay ignored. Each issue reverts independently.

## Open decisions

None. User decisions on 2026-10-16: remove the `color` and `speed`
defaults (SED-1); give scramble effects a list of character sets (SED-3);
approve the SER-2 amendment that allows the non-ASCII sets.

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
def test_sed_every_scramble_glyph_is_one_cell(): ...              # 1 test
def test_sed_nier_mixes_its_charsets_in_one_frame(): ...          # 1 test
# Total: 3 new tests, 1 changed
```
