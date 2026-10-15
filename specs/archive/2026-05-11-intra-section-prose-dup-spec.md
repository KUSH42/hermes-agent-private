# Stream — Intra-Section Prose Dup (Trailing-Emoji-Tolerant) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-11 issue A3
**Test file:** `tests/tui/test_stream_content_dedup.py` (new — no existing file)
**Estimated tests:** 6

---

## Summary

Existing dedup paths:

- **SCP-2** (`_guard_cumulative_prefix`, called from `_write_prose`): collapses cumulative-prefix streams (trailing-delta re-emissions). Uses `_guard_last_plain` as baseline; only armed (`_guard_tracking=True`) when the model emits lines that build progressively. Non-cumulative re-emissions with a changed suffix bypass this guard entirely.
- **NEP-3** (`_write_prose_inline_emojis`, line 1552): strips `:shortcode:` tokens and checks for bare-text re-emissions. Only active when `_emoji_images_enabled` and an emoji registry is populated.
- **`_commit_to_log`**: has **no existing dedup check** — unconditionally commits every prose line it receives.

The audited capture shows a paragraph re-emitted inside the same section where the only difference between the two copies is a trailing emoji grapheme on the first copy (`… as usual 🥛`) absent on the second (`… as usual`). This is not a cumulative-prefix stream (SCP-2 guard not armed), and the emoji is a Unicode grapheme not a `:shortcode:` (NEP-3 doesn't fire). Both copies reach `_commit_to_log` and commit.

This spec adds a trailing-emoji-tolerant comparator inside `_commit_to_log`, gated to fire only when at least one side carries a trailing emoji grapheme, so that such re-emissions are caught at the final commit site. Scope: intra-section, last committed prose entry only.

---

## ISPD-1 — Trailing-emoji-tolerant equality for last-committed prose

### Problem

Owner path: `hermes_cli/tui/response_flow.py`, `_commit_to_log` (line 865 — the writer that pushes to `_log_texts` / `_log_plains`).

Audited capture (IRAN section):

```
the Strait of Hormuz. Gas prices boutta go full 🌊 on us fr. … as usual 🥛
the Strait of Hormuz. Gas prices boutta go full 🌊 on us fr. … as usual
```

Two near-identical lines. Naive equality misses, both commit, user sees duplicate paragraph. The trailing 🥛 is itself suspicious (looks like a model-side hallucinated punctuation glyph or a partial-frame artifact), but regardless of its origin, the *second* copy is a re-emission of the *same content* — that's the bug class.

### Fix

Define a normaliser that strips trailing isolated-emoji-grapheme(s) and trailing whitespace, and use it for the last-line equality check in `_commit_to_log`.

```python
_TRAILING_EMOJI_RE = re.compile(
    r"(?:\s*[\U0001F300-\U0001FAFF☀-➿])+\s*$"
)

def _normalise_trailing_emoji(s: str) -> str:
    return _TRAILING_EMOJI_RE.sub("", s).rstrip()
```

In `_commit_to_log`, after the SECT-2 blank-injection block and before `self._prose_log.write_with_source`. Note: `_commit_to_log` has no existing dup-check — ISPD-1 adds the first one.

The guard `(norm_last != last or norm_incoming != incoming)` ensures the check fires only when at least one side actually carries a trailing emoji grapheme, so exact-match prose pairs that contain no emoji are left to the existing SCP-2 / cumulative-prefix machinery and are not silently dropped here.

```python
if self._log_plains:
    last = self._log_plains[-1]
    incoming = plain
    norm_last = _normalise_trailing_emoji(last)
    norm_incoming = _normalise_trailing_emoji(incoming)
    if (norm_last != last or norm_incoming != incoming) and norm_last == norm_incoming:
        # Same content modulo trailing emoji. Keep the longer of the two
        # (so we don't lose an emoji the user did want).
        if len(incoming) > len(last):
            self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
        # else: drop the shorter re-emission
        _log.debug("ISPD-1: trailing-emoji-tolerant dup; len_last=%d len_new=%d",
                   len(last), len(incoming))
        return
```

### Behavior table

| Last committed | Incoming | Action |
|---|---|---|
| `… as usual 🥛` | `… as usual` | drop incoming (shorter) |
| `… as usual` | `… as usual 🥛` | replace last with incoming (longer) |
| `… as usual 🥛` | `… as usual 🌊` | drop incoming (both normalise to same) |
| `foo` | `bar` | normal path (different content) |
| `foo 🥛` | `foo bar 🥛` | normal path (different content under normalisation) |
| `---` (separator) | `---` | ISPD-1 guard skips — no trailing emoji on either side, so `norm_last == last` and `norm_incoming == incoming`; guard condition is false; falls through to `_prose_log.write_with_source` as normal |
| log empty | any | normal path (nothing to compare) |

### Tests (6)

- `test_drops_shorter_re_emission_with_trailing_emoji_on_last`
- `test_replaces_when_longer_re_emission_brings_back_emoji`
- `test_treats_different_trailing_emojis_as_equivalent`
- `test_does_not_collapse_unrelated_paragraphs`
- `test_does_not_collapse_when_emoji_is_mid_line` — `foo 🥛 bar` vs `foo bar` → must NOT collapse
- `test_audit_regression_iran_strait_hormuz_paragraph` — replay the exact two lines from the audit; second copy dropped

---

## Implementation order

Single issue, no ordering dependency.

---

## Files changed

| File | Change |
|---|---|
| `hermes_cli/tui/response_flow.py` | Add `_TRAILING_EMOJI_RE` constant and `_normalise_trailing_emoji()` at module level; add ISPD-1 guard block in `_commit_to_log` |
| `tests/tui/test_stream_content_dedup.py` | **New file** — `TestISPD1TrailingEmojiTolerance` class (6 tests) |

---

## Test file layout

New file `tests/tui/test_stream_content_dedup.py` (does not currently exist; `test_response_flow_no_duplication.py` and `test_response_flow_emoji_suffix_dedup.py` cover the existing R-B1 and emoji-suffix paths respectively — ISPD-1 gets its own file):

```python
class TestISPD1TrailingEmojiTolerance: ...   # 6 tests
```

All tests use a `_FakeProseLog` exposing `_log_plains` / `_log_texts` and a stub `_apply_write_to_log` recorder.

---

## Interaction with NEP-3

NEP-3 (in `_write_prose_inline_emojis`, lines 1552-1561) handles a complementary but distinct case: the *previous* line had a trailing `:shortcode:` token (custom emoji), and the incoming bare-text line matches the stripped form. ISPD-1 handles Unicode grapheme emoji (e.g. `🥛`) on the *current commit path* in `_commit_to_log`. The two checks do not overlap:

- NEP-3 fires only when `_emoji_images_enabled` and `registry` is populated (image path).
- ISPD-1 fires unconditionally via `_commit_to_log` for Unicode grapheme trailing emoji.

Both are required; neither is redundant.
