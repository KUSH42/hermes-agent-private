# v6 Streaming audit — post-Spec-32

**Date:** 2026-05-15
**Slice:** streaming pipeline
**Branch:** `feat/textual-migration`
**Parent:** `/home/xush/.hermes/audit-v5-2026-05-15/streaming.md` (STR5-1..14, Spec 32 landed)

---

## v5 gate verdict

- **ILGLYPH-1** (tests/tui/test_invariants.py L5788): closes STR5-1's
  observed surface — a full-tree AST sweep at audit time returns no further
  literal `{GLYPH_` constants anywhere in `hermes_cli/tui/`. Inside the
  declared scope (`tool_result_parse.py`) the gate is tight. **Scope hole:**
  the gate only walks `tool_result_parse.py`; a future regression in
  `streaming_microcopy.py`, any `body_renderers/*.py`, or `tool_blocks/`
  would not trip the gate (STR6-12).
- **ILSTREAM-2** (L5841): closes STR5-2 for the four name-prefixed commit
  sites and for raw `_dup_body_ring.append` calls. **Scope holes:**
  (a) the "must call `_commit_with_ring`" rule only fires on methods named
  `_commit_to_log*` — any *new* commit-style method under a different name
  bypasses the rule (STR6-10); (b) ring-mutation check only looks at
  `.append(...)` — `.appendleft`, `.extend`, `.clear` are invisible
  (STR6-11); (c) ring-check half of the contract still applies only when
  `kind == "prose"` (STR6-1) — there is no gate asserting the dual halves
  cover both kinds.

Net: gates close their named bugs but leave four narrow holes. **Tight on
the original surface, has holes at the seams listed in STR6-1, 10, 11, 12.**

---

## Findings

### STR6-1 [HIGH] `_commit_with_ring` skips dedup check for `kind="inline"` but still pollutes the ring
**File:** `response_flow.py:901-934`.

```python
if kind == "prose" and len(plain) >= _DUP_BODY_MIN_LEN and _norm in self._dup_body_ring:
    return False
...
if plain.strip():
    ...
    if len(plain) >= _DUP_BODY_MIN_LEN:
        self._dup_body_ring.append(_norm)   # appended for BOTH kinds
```

The dedup check (L918) is gated on `kind == "prose"`, but the ring append
(L933) runs for both kinds. Consequence: inline-image commits inject
entries into the ring that nobody ever checks against (the inline path
never reads them), and they push genuine prose entries out of the
8-deep deque before prose dedup can match them. STR5-2 closed the
populate/check parity for prose but split it again across kinds.

**Fix sketch:** Either (a) gate the populate on the same condition as the
check (`if kind == "prose" and ...`), or (b) extend the check to cover
inline as well. Document which path the dedup contract owns.

---

### STR6-2 [HIGH] `write_inline` sub-fix A and sub-fix C mutate widget state but return False; engine state never advances → render/engine desync survives STR5-3
**File:** `widgets/prose.py:115-117, 136-153` vs `response_flow.py:1041-1045`.

STR5-3 made `write_inline` return False on dedup-skip so `_commit_with_ring`
skips the engine counter bump. Correct for sub-fix B (silent drop). But
sub-fix A (`_rewrite_inline` at L116) and sub-fix C (`_rewrite_inline` at
L152) **mutate `_inline_lines[N]` or `_inline_lines[N-1]` in place** and
then return False. The widget now has new content at slot N (or N-1);
the engine's `_log_texts[N]` / `_log_plains[N]` are unchanged (no commit
bookkeeping ran). Any subsequent `_apply_write_to_log(N, ...)` or
`_apply_write_to_log(N-1, ...)` will re-render from stale `_log_texts`
and clobber the rewrite that the widget just made.

**Fix sketch:** Distinguish "drop" (return False, do nothing) from
"rewrite" (write happened, but at a non-tail index). Either return an
explicit tri-state (`Drop` / `WroteAt(idx)` / `Wrote`) and have
`_commit_with_ring` patch `_log_texts[idx]` on rewrite; or have
`_rewrite_inline` go through the engine's `_apply_write_to_log` instead
of writing directly.

---

### STR6-3 [MED] AGENT non-reduced-motion microcopy still bypasses `_trim_segments_for_width`
**File:** `streaming_microcopy.py:292-302`.

```python
if cat == ToolCategory.AGENT:
    if reduced_motion:
        ...
        return _microcopy_text(segs_w, elap_w, stall_w)   # STR5-4 fix
    result = _thinking_shimmer(shimmer_phase, state.elapsed_s, colors=colors)
    if stall is not None:
        result.append_text(stall)
    return result   # NOT routed through trim
```

STR5-4 only patched the reduced-motion branch. The default agent-running
shimmer path still ignores `width`, so the original narrow-terminal
overflow STR5-4 documented remains for the common case (motion enabled).

**Fix sketch:** After building the shimmer, measure `cell_len(result.plain)`
against `width - 2`; if it overflows, truncate the trailing elapsed
suffix (`_thinking_shimmer` always appends `{elapsed}s`) or fall back to
the reduced-motion static text. The shimmer-only path is the most-used
streaming microcopy in the codebase.

---

### STR6-4 [MED] `_apply_write_to_log` `il-stream-2-exempt` comment is on a different line than the `.append` call → gate matches only by 2-line lookback
**File:** `response_flow.py:1076-1077`.

```python
# il-stream-2-exempt: STR4-3 ring refresh on rewrite — not a fresh commit
self._dup_body_ring.append(_normalise_trailing_emoji(new_plain))  # il-stream-1-exempt: ...
```

The ILSTREAM-2 gate (test_invariants.py L5911-5917) accepts the exempt
tag on the **immediately preceding line** OR the same line. Today both
match. But the same-line tag here is `il-stream-1-exempt`, not
`il-stream-2-exempt`. The preceding-line tag carries the correct prefix,
so the gate passes — but anyone reformatting/wrapping the comment block
will silently break the gate. Tag duplication on the same line ("comment
salad") obscures which gate each line is exempting.

**Fix sketch:** Move the `il-stream-2-exempt` tag inline on the
`.append(...)` line and drop the preceding-line variant; OR split the
two appends so each carries exactly one tag matching the gate it
satisfies. Mirror the same cleanup at L1069 and L1135/L1162/L1189 to be
consistent.

---

### STR6-5 [MED] `_commit_to_log_inline` ISPD-1 path calls `_apply_write_to_log` which can write_with_source over a prior ImageSpan line — guard only checks **last** entry
**File:** `response_flow.py:1014-1038`.

The ImageSpan guard at L1024-1028 only inspects `self._log_texts[-1]`.
But `_apply_write_to_log(idx, rich_text)` may take the **tail-window
clear+replay** branch (L1091-1098), which re-writes `_log_texts[tail_start:]`
via `write_with_source` regardless of whether earlier entries in the
tail window were originally `write_inline` calls. Any ImageSpan in the
tail-32 (other than the immediate tail) loses its image on replay.
Pre-Spec-32 this was rare because dedup rarely fired; Spec 32's expanded
ring check makes it slightly more likely.

**Fix sketch:** In `_apply_write_to_log`'s tail-replay path, skip the
clear+replay branch when *any* entry in `_log_texts[tail_start:]` has an
ImageSpan; fall through to the in-place rewrite path or emit-as-new for
the scrolled-up case.

---

### STR6-6 [MED] `_commit_with_ring` populates ring with normalised plain but `_emit_rule` populates with `_normalise_trailing_emoji(plain + "\n---")` — composite key doesn't round-trip through `_commit_to_log`'s ring check
**File:** `response_flow.py:995, 2375-2384`.

`_emit_rule` (combined heading+rule branch) calls
`self._commit_to_log(combined, plain + "\n---")` at L2375 — this routes
through `_commit_with_ring` which appends `_normalise_trailing_emoji(plain + "\n---")`
to the ring. Then **immediately afterwards** L2384 appends the same
`combined_key` directly — double append. STR5-14 audit flagged this
maintenance issue and a test covers it but the fix wasn't landed: the
duplicate append still wastes one slot in the 8-deep ring.

**Fix sketch:** Delete the L2384 `_dup_body_ring.append(combined_key)`
since `_commit_with_ring` already appended it. Keep only the heading-key
append at L2381.

---

### STR6-7 [MED] `_render_footnote_section` separator and bodies commit through `_commit_to_log` which gates dedup on `kind=="prose"` — but the separator (`"─" * 40`) is exactly 40 chars and `_DUP_BODY_MIN_LEN` is 40
**File:** `response_flow.py:2097-2099`.

`"─" * 40` is 40 Unicode chars, length matches `_DUP_BODY_MIN_LEN`
threshold (≥40). On the **second** footnote section in a turn, the
separator is now dedup-eligible against the first. Yet on turn-end
(`_dup_body_ring.clear()` at L2060) the ring is wiped, so cross-turn
dup is impossible. The risk surface is "two footnote sections in the
same turn" — rare but possible if a turn renders two separate citation
blocks. Result: the second `─ × 40` separator is silently dropped, and
its footnote bodies appear orphaned (no visible separator above them).

**Fix sketch:** Bypass the ring for the separator with an explicit
`il-stream-2-exempt` write that does the bookkeeping without the
ring populate, OR change the separator to a non-prose `_emit_rule`
call so it goes through the rule path. Document the chosen approach.

---

### STR6-8 [MED] `process_line` STR5-11 entry warning uses `_time.monotonic()` for cooldown but the cooldown counter is module-shared state at `_process_line_warn_at` — multiple `ResponseFlowEngine` instances share none/each its own?
**File:** `response_flow.py:1722-1728`.

`_process_line_warn_at` is initialised on the instance (not module). Good.
But: the cooldown check fires only for unexpected `_state` values; the
first occurrence inside the cooldown window is logged, the second is
suppressed. The cooldown window resets across **panels** because each
panel has its own `ResponseFlowEngine` instance — a stuck-state spike
across many panels can spam the log up to once per panel per 5s. Likely
fine, but the contract isn't documented.

**Fix sketch:** Add a comment explaining the per-instance cooldown is
intentional; or hoist the warn timestamp to the module scope if
suppression is intended to be global.

---

### STR6-9 [MED] `_stall_frozen` clears on chunk arrival (STR5-8) but `_stall_level` instance field is not reset → next `_update_microcopy` tick still sees DEAD level and re-enters the freeze immediately
**File:** `tool_blocks/_streaming.py:333-339, 728-740`.

`append_line` clears `_stall_frozen` and reschedules the timer. Good.
But `self._stall_level` (L248, written at L732) is still `StallLevel.DEAD`
until `_update_microcopy` next runs and recomputes from
`elapsed_since_line`. Between the chunk arrival and the next timer tick
(1/60s), if any code reads `self._stall_level` (e.g., `_maybe_mount_skeleton`
at L397) it still observes DEAD. The window is tiny but the asymmetry is
documented elsewhere as "every set-on-rise must have a clear-on-fall."

**Fix sketch:** In `append_line` after clearing `_stall_frozen`, also
recompute `_stall_level` from `time.monotonic() - now` (= 0) and reset
to `StallLevel.NONE`. Or call `_update_microcopy()` directly to refresh.

---

### STR6-10 [LOW] ILSTREAM-2 first sub-test scopes only methods named `_commit_to_log*` — a future commit-style helper under a different name skips the gate
**File:** `tests/tui/test_invariants.py:5856-5876`.

```python
if not node.name.startswith("_commit_to_log"):
    continue
```

If a contributor adds `_commit_rule_to_log` or `_write_committed_body`,
the gate ignores them. The 5856 sub-test silently passes regardless of
whether the new method routes through `_commit_with_ring`.

**Fix sketch:** Either broaden to any method that writes to
`_prose_log.write_with_source(...)` or `_prose_log.write_inline(...)`,
OR document the naming contract and add a separate gate that any method
calling `write_with_source` on `self._prose_log` must also call
`_commit_with_ring` (with an explicit exempt list for `_apply_write_to_log`).

---

### STR6-11 [LOW] ILSTREAM-2 second sub-test only catches `.append(...)` on `_dup_body_ring` — `.appendleft`, `.extend`, `.clear`, `.popleft` invisible
**File:** `tests/tui/test_invariants.py:5896`.

```python
if func.attr != "append":
    continue
```

A future contributor using `self._dup_body_ring.extend([...])` or
`self._dup_body_ring.appendleft(...)` bypasses the gate. Current code
uses only `.append` and `.clear` and `.remove`, so the hole is latent.

**Fix sketch:** Widen the attr check to `{"append", "appendleft",
"extend", "clear", "popleft", "remove"}` minus a documented allowlist
for `clear()` in `_reset_log_state` and `remove()` in `_apply_write_to_log`.

---

### STR6-12 [LOW] ILGLYPH-1 file scope is hardcoded to `tool_result_parse.py` only
**File:** `tests/tui/test_invariants.py:5796`.

`_TRP_PATH` is a fixed path. A regression in any other tui module
(`streaming_microcopy.py`, `body_renderers/*.py`, `tool_blocks/*.py`)
that introduces `"{GLYPH_X}"` as a bare string literal is invisible to
the gate. The whole-tree sweep at audit time found nothing today, but
the gate name suggests breadth it doesn't have.

**Fix sketch:** Either widen `_TRP_PATH` to walk all `hermes_cli/tui/`
.py files (with an exempt-tag mechanism for the few intentional
documentation literals), or rename the gate to `TestILGLYPH1_ToolResultParse`
so the narrow scope is self-documenting.

---

### STR6-13 [LOW] `_microcopy_text` `_GUTTER` cached but `_GUTTER_STYLE`/`_SEP_STYLE`/`_VALUE_STYLE` re-applied per call as plain strings — Rich style parser runs every append
**File:** `streaming_microcopy.py:88-96, 173-185`.

`_GUTTER_STYLE = "dim"` is a module string; every `t.append(_GUTTER, style=_GUTTER_STYLE)`
forces Rich to parse `"dim"` into a `Style` object inside Text.append.
Hot path during streaming (1-4 candidates × multiple tools). Building a
real `rich.style.Style("dim")` once at module init and reusing the
object would skip the parse. Latent perf, not visible at typical
streaming rates.

**Fix sketch:** At module init, build `_GUTTER_STYLE = Style.parse("dim")`
and pass the `Style` object directly. Same for `_SEP_STYLE`,
`_VALUE_STYLE`, `_ERROR_STYLE`, `_STALL_STYLE`.

---

### STR6-14 [LOW] `_commit_with_ring` ring-populate condition (`plain.strip()`) is asymmetric with check condition (no strip) — whitespace-trimmed long body never enters the ring
**File:** `response_flow.py:918, 929-933`.

Check at L918: `_norm in self._dup_body_ring` — no strip of the
incoming `plain`. Populate at L929: `if plain.strip(): ... append(_norm)`.
A line that is `"x" + " " * 50` (length ≥40, but `plain.strip() == "x"`
which is also length 1 → no, that's 51 chars, strips to "x" which is 1
char) — actually `strip()` truth check; the populate skips only if
strip() returns empty (whitespace-only). The hole: a 40-char string of
pure whitespace can pass the length check but fail the strip check, so
it never enters the ring; if the same whitespace string is then dedup-
checked elsewhere via the populate's contract, the check would never
match. Vanishingly rare.

**Fix sketch:** Align conditions — gate both populate and check on
`plain.strip() and len(plain) >= _DUP_BODY_MIN_LEN`. Document the
asymmetry as intentional otherwise.

---

## Severity tally

- HIGH = 2 (STR6-1, STR6-2)
- MED  = 7 (STR6-3..9)
- LOW  = 5 (STR6-10..14)
- **Total = 14**

## v5 gate verdict

**Tight on the named bugs (STR5-1, STR5-2, STR5-3, STR5-4, STR5-5,
STR5-7, STR5-8, STR5-9, STR5-10, STR5-11, STR5-12 all show landed
production changes), has holes at:**
- STR6-1: dedup check half-extended to inline kind (Spec 32 fixed populate parity, not check parity).
- STR6-2: `write_inline` sub-fixes A/C mutate widget state without engine bookkeeping; STR5-3 only addressed sub-fix B.
- STR6-3: AGENT shimmer (the **default** AGENT path) still bypasses width-trim; STR5-4 fixed only the reduced-motion branch.
- STR6-10, STR6-11, STR6-12: ILGLYPH-1 / ILSTREAM-2 gate scopes are narrower than their names imply; a renamed method, a non-`.append` deque mutation, or a different file all slip through.

Spec 32 hit its targets; the next pass should widen the gates and close
the kind=inline / sub-fix-A,C / AGENT-shimmer triangle.
