# Streaming — CSDP-2 Trailing Emoji Dedup Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** A3, A4 from `2026-05-11-screenshot-audit-report.md`
**Test file:** `tests/tui/test_cross_section_dup_prefix.py` (extend, new class `TestCSDP2TrailingEmojiDedup`)
**Estimated tests:** ~6 test functions (3 in CSDP-2.A + 2 in CSDP-2.B + 1 parametrised ILEMO-2), ~11 pytest invocations (parametrised test runs 6 cases)

---

## Summary

CSDP cross-section dedup (project memory `project_csdp_cross_section_dedup.md`) maintains a ring of recently-committed body lines (`_dup_body_ring`, `deque[str]`, maxlen=8) in `hermes_cli/tui/response_flow.py`. The ring is appended and checked in two separate code paths:

1. **`_guard_cumulative_prefix`** — for prose that flows through `_write_prose`. `_strip_stray_role_glyph_prefix` is applied to `plain` before this method is called (in `_write_prose` at line 1050). All ring operations in this path therefore see the post-strip plain.
2. **`_write_prose_inline_emojis`** — the emoji-image path (line 1704) also appends to `_dup_body_ring` with the raw `plain` (no strip, no normalisation). This path must also be updated.

The minimum line length gate (`_DUP_BODY_MIN_LEN = 40`) is applied to the raw `plain` before normalisation in all paths.

The current ring comparison is an exact string membership check (`plain in self._dup_body_ring`). Lines that differ only in trailing emoji glyphs hash to different keys:

```
THE HOT GOSS — MONDAY MAY 11, 2026 🚨   ← added to ring (post-strip of leading glyph)
THE HOT GOSS — MONDAY MAY 11, 2026      ← not in ring → slips through (audit A3)
```

A second issue (audit A4): when a heading+rule pair is committed via `_emit_rule`, the combined call goes through `_commit_to_log` directly — bypassing `_guard_cumulative_prefix` and the ring entirely. This means:
1. The first heading+rule commit does **not** add the heading to the ring.
2. A duplicate heading+rule pair also bypasses the ring — the duplicate heading commits and its grouped rule is rendered as an orphan `____` separator.

This spec fixes both issues in `response_flow.py`:

- **CSDP-2.A**: Normalize trailing emoji at all ring-append and ring-check sites (`_guard_cumulative_prefix` and `_write_prose_inline_emojis`). Also add the normalised heading key to the ring inside `_emit_rule` after a successful combined commit.
- **CSDP-2.B**: Check the ring at the top of `_emit_rule` for heading duplicates before committing the combined heading+rule. If the heading key is already in the ring, suppress the entire combined commit.

All code changes stay within `response_flow.py`. No new module is introduced. The existing `_normalise_trailing_emoji` function (line 234) is reused as-is; no new regex is written.

**Known limitation (out of scope)**: If a heading+rule pair commits via `_emit_rule` (Part 2 adds a pre-strip key to the ring) and a subsequent prose duplicate of the same heading arrives via `_write_prose` (post-strip key), the ring keys may diverge because `_emit_rule` never calls `_strip_stray_role_glyph_prefix`. The audit case (A3/A4) involves two heading+rule pairs going through `_emit_rule`→`_emit_rule`, where both stashes carry the same pre-strip plain — this path works correctly. Cross-path dedup (emit_rule→write_prose) is deferred.

---

## CSDP-2.A — Ring normalises trailing emoji at all four append sites

### Problem

In `response_flow.py`, three sites in `_guard_cumulative_prefix` (lines ~996, 1015–1020, 1040–1045) and one site in `_write_prose_inline_emojis` (line 1704) add raw `plain` to the ring and check for membership. Lines with and without trailing emoji never match.

`_normalise_trailing_emoji` already exists at line 234 (ISPD-1) and covers the emoji Unicode ranges in the audit screenshots.

Additionally, headings committed via `_emit_rule` (heading+rule combined path, line 2105) bypass `_guard_cumulative_prefix` entirely. The ring never sees those headings, so duplicate heading+rule pairs always slip through.

### Fix

**Part 1 — `_guard_cumulative_prefix` ring operations** (three branches):

The function has five ring operations across three branches. Replace bare `plain` with `_normalise_trailing_emoji(plain)` at every ring append and membership check site. Compute `_norm` once at the top of each branch that uses it. The min-length check remains on raw `plain`.

Branch mapping:
- Branch 1 (`last is None` — first call this turn): one append, no check. Change `self._dup_body_ring.append(plain)` → `self._dup_body_ring.append(_normalise_trailing_emoji(plain))`.
- Branch 3 (`plain == last`): when `_guard_tracking is True`, the function returns `None` before reaching the ring (line ~1013 short-circuit). The ring is intentionally NOT updated in this path — an idempotent re-emit of a cumulative string while tracking is an artifact, not a new section line, and adding it to the ring would cause false-positive dedup on subsequent independent lines. The ring check and conditional append are only reachable when `_guard_tracking is False`. Change both sites (check + append) — do not touch the early-return guard at line 1013.

  Explicit Branch 3 delta:
  ```python
  # before
  if len(plain) >= _DUP_BODY_MIN_LEN and plain in self._dup_body_ring:
      return None
  self._guard_last_plain = plain       # must remain raw — do NOT normalise
  if len(plain) >= _DUP_BODY_MIN_LEN:
      self._dup_body_ring.append(plain)

  # after
  _norm = _normalise_trailing_emoji(plain)
  if len(plain) >= _DUP_BODY_MIN_LEN and _norm in self._dup_body_ring:
      return None
  self._guard_last_plain = plain       # raw: used for exact-match fast-path (plain == last);
                                       # normalising would merge distinct trailing-emoji variants
  if len(plain) >= _DUP_BODY_MIN_LEN:
      self._dup_body_ring.append(_norm)
  ```
- Branch 5 (non-prefix — exit tracking): the check executes first (suppress if already in ring → return None), then the conditional append (add if new and long enough). Change both sites in order.
- Branch 2 (forward extension) and Branch 4 (backward slide): no ring operations — no change.

**Part 2 — `_write_prose_inline_emojis` ring append** (line 1704):

The ring append at line 1704 is inside the `else` branch (the new-line path). The `if` branch (emoji-decoration of the most-recently committed line via `_apply_write_to_log`) does not append to the ring — this is an existing pre-spec gap and is intentionally left unchanged (that path's plain already matches the prior committed line, making ring dedup for it irrelevant). No test verifies the `if` branch leaves the ring unchanged — this is a known intentional gap documented here.

```python
# current (else branch only)
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(plain)

# after fix
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(_normalise_trailing_emoji(plain))
```

**Part 3 — `_emit_rule` ring update**: After a successful combined heading+rule commit, add the normalised heading key to the ring so the next duplicate heading+rule pair is catchable.

`_strip_stray_role_glyph_prefix` is NOT called inside `_emit_rule` for this key computation — the plain comes from `_pending_heading`, which is stashed before that strip runs. This means the ring key may carry a leading role-glyph. This is intentional; cross-path dedup (emit_rule→write_prose) is deferred (see Known Limitation).

```python
# in _emit_rule, after self._commit_to_log(combined, plain + "\n---")
heading_key = _normalise_trailing_emoji(plain)  # plain is pre-strip; see Known Limitation
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(heading_key)
```

`_normalise_trailing_emoji` is unchanged — reused, not refactored. ISPD-1's 6 existing tests must remain green.

### Behavior table

Keys after `_normalise_trailing_emoji` (post `_strip_stray_role_glyph_prefix` for lines entering via `_write_prose`; pre-strip for `_emit_rule` path — see known limitation in Summary):

| Input plain                                        | Normalised ring key                              |
|----------------------------------------------------|--------------------------------------------------|
| `"THE HOT GOSS — MONDAY MAY 11, 2026 🚨"`          | `"THE HOT GOSS — MONDAY MAY 11, 2026"`          |
| `"THE HOT GOSS — MONDAY MAY 11, 2026 🚨🚨"`        | `"THE HOT GOSS — MONDAY MAY 11, 2026"`          |
| `"THE HOT GOSS — MONDAY MAY 11, 2026"`             | `"THE HOT GOSS — MONDAY MAY 11, 2026"`          |
| `"plain text no emoji"`                            | `"plain text no emoji"`                          |
| `"text with 🚨 middle emoji"`                      | `"text with 🚨 middle emoji"` (middle preserved) |
| `"🚨"` (raw len = 1)                               | Not added to ring; `len(plain) < 40` so gate skips the append |

The min-length gate (`len(plain) >= 40`) is evaluated on the raw `plain`, before normalisation, at every ring site.

### Tests (3) — `TestCSDP2TrailingEmojiDedup` in `test_cross_section_dup_prefix.py`

- `test_dedup_ring_catches_emoji_suffix_variant` — using a `ResponseFlowEngine` minimal instance (same `_make_engine()` pattern as `test_stream_content_dedup.py`): call `_guard_cumulative_prefix` with a line ≥40 chars ending in `🚨` (adds normalised key to ring), then call it again with the same line without trailing `🚨`; assert the second call returns `None` (suppressed).
- `test_emit_rule_adds_heading_to_ring` — patch `eng._commit_to_log` with `unittest.mock.patch.object`; after `_emit_rule` commits a heading+rule pair, assert `mock_commit.call_count == 1` (verifies commit fired, not an early return) AND assert `_normalise_trailing_emoji(heading_plain)` is present in `eng._dup_body_ring`.
- `test_inline_emoji_path_adds_normalised_key` — set up a `ResponseFlowEngine` instance with: `eng._emoji_images_enabled = True`; `eng._emoji_registry` = a mock whose `.get(name)` returns a non-`None` entry for at least one emoji token in the test string; `eng._prose_log` has a `write_inline` method (use spec= or add it to the panel stub); `_has_image_support` is a regular method (not a property) — mock with `unittest.mock.patch.object(eng, "_has_image_support", return_value=True)`. Set `eng._last_prose_idx = None` so `prev_plain` does not start with the test `plain` — this forces the **else** (new-line) branch of `_write_prose_inline_emojis`, not the `_apply_write_to_log` branch. Call `_write_prose_inline_emojis(rich_text, plain)` with a ≥40-char plain ending in a registered emoji glyph. Assert that the ring key present in `eng._dup_body_ring` is the normalised form (trailing emoji stripped), not the raw plain.

  Test import: add `_normalise_trailing_emoji` to the import from `hermes_cli.tui.response_flow` in the test file.

---

## CSDP-2.B — `_emit_rule` drops combined heading+rule when heading is a dedup match

### Problem

`_emit_rule` (line 2094) checks `_pending_heading` and combines heading+rule into one `_commit_to_log` call. The ring is never checked here — every heading+rule pair commits unconditionally. A duplicate heading (already in ring from Part 3 of CSDP-2.A) will commit again, and its following `---` rule will also render, producing the orphan `____` separator (audit A4).

The `_pending_heading` field is `tuple[Text, str] | None` (initialised at line 818). There is no separate pending-rule stash — the rule object is created locally in `_emit_rule` at call time and is simply not committed when the heading is suppressed.

### Fix

In `_emit_rule`, check the ring **before** calling `_sync_prose_log()`. `_sync_prose_log` has side effects (flushes buffered content); `_make_rule` is a pure function (reads log width, constructs Text) but must be called after `_sync_prose_log` so it sees the synced log. The cleanest restructuring:
1. Perform the ring check with early-return at the top.
2. Then call `_sync_prose_log()` and `rule = _make_rule(...)` once (not duplicated per-branch).
3. Then branch on `_pending_heading` for commit.

`_sync_prose_log` only switches the active log widget — it does not read or mutate `_pending_heading`. The second `rt, plain = self._pending_heading` unpack inside the combined-heading if-block is therefore safe. `heading_key = _normalise_trailing_emoji(plain)` appears in both the early-return guard block and the combined-heading commit block — these are in non-overlapping code paths (early-return exits before commit block) so there is no double computation at runtime. Factoring into a shared local before `_sync_prose_log` is not viable because the guard must precede the side-effectful sync.

Short headings (`len(plain) < _DUP_BODY_MIN_LEN`) are intentionally excluded from the ring check — consistent with the min-length gate in `_guard_cumulative_prefix`. Short heading+rule pairs always commit, regardless of ring state.

The combined heading+rule commit (if branch) intentionally omits `_dup_trace` — consistent with the current `_emit_rule` code which also omits it from the combined path. The `_dup_trace("hr", "---")` call is only appropriate for standalone `---` rules (the else branch), not for the combined `heading\n---` payload.

```python
def _emit_rule(self) -> None:
    # CSDP-2.B: ring check before _sync_prose_log (_sync_prose_log has side effects; _make_rule is pure)
    if self._pending_heading is not None:
        rt, plain = self._pending_heading
        heading_key = _normalise_trailing_emoji(plain)  # plain is pre-strip; see Known Limitation
        if len(plain) >= _DUP_BODY_MIN_LEN and heading_key in self._dup_body_ring:
            self._pending_heading = None
            _log.debug("CSDP-2.B: suppressed duplicate heading+rule; key=%r", heading_key[:60])
            return
    # Sync and make rule once, after the early-return guard.
    self._sync_prose_log()
    rule = _make_rule(self._prose_log)
    if self._pending_heading is not None:
        rt, plain = self._pending_heading
        heading_key = _normalise_trailing_emoji(plain)
        self._pending_heading = None
        combined = rt.copy()
        combined.append("\n")
        combined.append_text(rule)
        self._commit_to_log(combined, plain + "\n---")
        # CSDP-2.A Part 3: add heading to ring so future duplicates are caught
        if len(plain) >= _DUP_BODY_MIN_LEN:
            self._dup_body_ring.append(heading_key)
    else:
        self._dup_trace("hr", "---")
        self._commit_to_log(rule, "---")
```

### Tests (2) — `TestCSDP2TrailingEmojiDedup` in `test_cross_section_dup_prefix.py`

- `test_dedup_suppressed_heading_drops_rule` — using a `ResponseFlowEngine` minimal instance with `unittest.mock.patch.object(eng, "_commit_to_log")` as `mock_commit`: (1) set `eng._pending_heading = (rt1, heading_plain)` with `len(heading_plain) >= 40`; (2) seed `eng._dup_body_ring` with `_normalise_trailing_emoji(heading_plain)` via `eng._dup_body_ring.append(...)`; (3) call `eng._emit_rule()`; assert `mock_commit.call_count == 0` and `eng._pending_heading is None`.
- `test_dedup_unsuppressed_heading_still_groups_rule` — regression: set `eng._pending_heading = (rt1, heading_plain)` with `len(heading_plain) >= 40` (same as the suppressed test) but leave the ring empty (no seed); call `eng._emit_rule()`; assert `mock_commit.call_count == 1` and `mock_commit.call_args == call(ANY, heading_plain + "\n---")` (using `unittest.mock.call` and `ANY` for the rich_text arg). The `plain` assertion (`heading_plain + "\n---"`) holds regardless of rule width — the rule `Text` object is captured by `ANY`, and `plain` is the second positional arg. Note: `eng._section_rule_pending_blank` defaults to `False` in `_make_engine()`; no extra setup needed to prevent the blank-injection branch from firing an extra `_commit_to_log` call.

---

## Implementation order

1. **CSDP-2.A Parts 1+2** (`_guard_cumulative_prefix` + `_write_prose_inline_emojis` ring sites) — must land in the same commit. Landing Part 1 alone produces a mixed-key ring state (normalised keys from `_guard_cumulative_prefix`, unnormalised post-strip keys from `_write_prose_inline_emojis`), causing dedup false-negatives until Part 2 lands.
2. **CSDP-2.A Part 3** (`_emit_rule` ring update) — can land after Parts 1+2 in a follow-on commit. The regression window (heading+rule duplicates still slip through between commits) is acceptable — prose-path duplicates (the more common case) are fixed by Parts 1+2. Part 3 is a prerequisite for CSDP-2.B.
3. **CSDP-2.B** (`_emit_rule` suppression guard) — depends on Part 3; can land in the same commit as Part 3.

---

## Invariant additions

Add `ILEMO-2` to `TestCSDP2TrailingEmojiDedup` in `tests/tui/test_cross_section_dup_prefix.py` (not `test_invariants.py` — this is a property test of a pure function, not an engine structural invariant):

> For any pair of strings that differ only in trailing emoji glyphs, `_normalise_trailing_emoji` must produce equal values.

Parametrised over 6 pairs:

| Line A                                     | Line B                                          |
|--------------------------------------------|-------------------------------------------------|
| `"THE HOT GOSS — MONDAY MAY 11, 2026 🚨"`  | `"THE HOT GOSS — MONDAY MAY 11, 2026"`         |
| `"THE HOT GOSS — MONDAY MAY 11, 2026 🚨🚨"` | `"THE HOT GOSS — MONDAY MAY 11, 2026"`         |
| `"BREAKING NEWS 🔥"`                        | `"BREAKING NEWS"`                               |
| `"BREAKING NEWS 🔥🔥🔥"`                     | `"BREAKING NEWS"`                               |
| `"line ends with space 🚨 "`               | `"line ends with space"` (`\s*` inside the repeating group consumes whitespace before each emoji; `\s*$` after the `+` quantifier consumes trailing whitespace after the last match; regex = `r"(?:\s*[\U0001F300-\U0001FAFF☀-➿])+\s*$"`) |
| `"news 🔥 update 🚨"`                       | `"news 🔥 update"` (mid-emoji preserved, trailing stripped) |

Assertion per pair: `_normalise_trailing_emoji(a) == _normalise_trailing_emoji(b)`.

---

## Out of scope

- Cross-path dedup (heading+rule via `_emit_rule` followed by prose duplicate via `_write_prose`) — key mismatch due to pre-strip vs post-strip plain; deferred as a separate concern.
- Skin/colour changes to heading rendering.
- Reworking `_pending_heading` to be dedup-aware before stash.
- Emoji-shortcode (`:rotating_light:`) handling — ESF / SCLB cover that path; this spec is literal emoji glyphs only.
- Expanding `_normalise_trailing_emoji` emoji range — inherited as-is from ISPD-1.
