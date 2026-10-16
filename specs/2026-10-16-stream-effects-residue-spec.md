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
`hermes_cli/stream_effects.py` (constants, docstrings, Nier branch), and the
named tests.

SEC-1 makes `normalize_stream_effect_config` drop `color` and `speed`
(`stream-effects-config-spec.md:89`), and its tests pin that drop
(`test_stream_effect_config.py:372`). This spec keeps that behavior.
M-5 lets a skin re-tint; the effect accent comes from the `$accent` CSS
variable (`widgets/renderers.py:660-666`, `widgets/thinking.py:746`).

The non-ASCII sets in SED-3 change an `APPROVED` clause of SER-2. They
require explicit user approval of the amendment, which
returns SER to `DRAFT` for SER-2 under its change control. The rest of this
spec changes no other spec.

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

The user chose removal on 2026-10-16. The rejected alternative, an accent
override, needed a SEC-1 change (the normalizer would return `color`) and
changes in two accent readers; skins already set the accent (M-5).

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
  has no reader; SED-3 replaces it.

### Fix

- Delete `_NEO_SYMBOLS` and `_COSMIC_GHOSTS`.
- Cosmic docstring: `"""Chars materialise from '.*+' ghosts to real text (one-cell ASCII per SER-2)."""`
- Nier docstring: SED-3 sets it.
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

## SED-3 — Give scramble effects a list of character sets

### Problem

`_sample_record` assigns `nier` and `decrypt` the same glyphs
(`stream_effects.py:200-201`), and both default to 24 `scramble_frames`
(schema line 724-725). The two effects differ only by name. The user
approved "Nier's width-safe alphabet" on 2026-10-16 (SER Open decisions).
SER-2 states: "For standalone printable ASCII, select only one-cell ASCII
replacements." The implementation therefore reused the Decrypt alphabet,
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
every scramble effect. Each value is a tuple of sets; each set is a tuple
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

Replace the `decrypt`/`nier` branch of the ladder (line 200-201; it reads
`self._stage` after the looping spec SEL-1) with:

```python
if self._kind in _SCRAMBLE_CHARSETS:
    charsets = _SCRAMBLE_CHARSETS[self._kind]
    chars = charsets[record.seed % len(charsets)]
    record.glyph = chars[(record.seed + age) % len(chars)]
```

Each cluster keeps one set for its whole reveal, chosen by its seed. One
frame therefore mixes all sets, and a single cluster does not switch
script every step. Sets are equally likely regardless of their size.
`decrypt` has one set and renders exactly as today, because
`record.seed % 1` is 0. `decrypt_loop` and `nier_loop` from SEL use the
same table through `self._stage`.

Adding a script is one set constant plus one table entry. The table is a
code constant; config and skins cannot set it (M-5 lets skins select an
effect, not define glyphs).

Nier docstring:
`"""Chars scramble through Latin, Cyrillic, Arabic, and half-width Katakana glyphs before revealing."""`

**Right-to-left glyphs (inference, unverified).** Rich and the effect place
each Arabic glyph in its own cell. A terminal that applies the Unicode
bidirectional algorithm, such as GNOME Terminal (VTE), can reverse the
visual order of adjacent Arabic glyphs and the spaces between them. The
line width stays the same and left-to-right text does not move, so only the
order of random glyphs changes. SED-3-AC4 checks this in a real terminal.
If the check fails, remove `_ARABIC` from the `nier` entry.

**SER-2 amendment (needs user approval).** Non-ASCII sets conflict with
SER-2's "one-cell ASCII replacements". Amend that sentence to: "For
standalone printable ASCII, select only replacements from the effect's
`_SCRAMBLE_CHARSETS` entry; every glyph there has `cell_len` 1 and East
Asian Width `Na`, `N`, or `H`." Under SER change control, this returns SER
to `DRAFT` for SER-2. Without that approval, the `nier` entry holds
`_LATIN` only.

The `tokyo-night` skin selects `nier` (`hermes_cli/skins/tokyo-night/DESIGN.md:5`);
its streaming appearance changes.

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
  for `decrypt` produce glyphs from `_SCRAMBLE_CHARS` only. Fail: any
  other result. Verification:
  `test_sed_nier_mixes_its_charsets_in_one_frame`.
- **SED-3-AC3.** `git grep -n "_NIER_CHARS" -- hermes_cli scripts tests`
  returns no match. Verification: command output.
- **SED-3-AC4.** Real PTY check of the `nier` pane of
  `scripts/demo_stream_effects.py` in each SEA-3 terminal, including one
  terminal with bidirectional support (GNOME Terminal) and one without
  (xterm or kitty). Result: each scramble glyph occupies one cell, no glyph
  is missing its font (no replacement box), and text to the right of the
  scramble window does not move between frames. Fail: any of these.
  Verification: record terminal type, size, OS, and font in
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
| SED-T1 | SED-1-AC1 | SED-T0 | Two config lines and one comment. | pending | New test passes alone. | Not run. |
| SED-T2 | SED-2-AC1 | SED-T0 | Two constants, Cosmic docstring, changed test. | pending | Grep empty; changed test passes alone. | Not run. |
| SED-T3 | SED-3-AC1 to AC3 | SED-T2; SER-2 amendment approval for non-ASCII sets | `_SCRAMBLE_CHARSETS`, ladder branch, Nier docstring, SER-2 sentence. | blocked | Two SED-3 tests pass alone; grep empty. | Blocked on Open decision 1; the table with `_LATIN` only can proceed without it. |
| SED-T4 | SED-3-AC4 | SED-T3 with non-ASCII sets | None (verification). | pending | Real PTY check in a bidirectional and a plain terminal. | Not run; needed only with non-ASCII sets. |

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
| SED-3-AC1 | unverified | Not run | Not recorded | `test_sed_every_scramble_glyph_is_one_cell` | No evidence yet. | Implement SED-T3. |
| SED-3-AC2 | unverified | Not run | Not recorded | `test_sed_nier_mixes_its_charsets_in_one_frame` | No evidence yet. | Implement SED-T3. |
| SED-3-AC3 | unverified | Not run | Not recorded | Grep | No evidence yet. | Implement SED-T3. |
| SED-3-AC4 | unverified | Not run | Not recorded | Real PTY demo check | No evidence yet. | Run SED-T4. |

## Rollout and recovery

No durable data changes. Existing user configs with `color` or `speed`
keep loading; both keys stay ignored. Each issue reverts independently.

## Open decisions

User decisions on 2026-10-16: remove the `color` and `speed` defaults
(SED-1); give scramble effects a list of character sets (SED-3).

1. **SER-2 amendment.** Approve the SER-2 sentence change in SED-3, which
   allows the Cyrillic, Arabic, and half-width Katakana sets and returns SER
   to `DRAFT` for SER-2. Without approval, `nier` uses `_LATIN` only.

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
