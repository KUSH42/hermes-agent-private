# TUI Spec 32 — Streaming V: dual-direction chokepoint + f-string literal gate

**Date:** 2026-05-15
**Status:** IMPLEMENTED (2026-05-15)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-15-tui-deep-audit-v5.md` (streaming slice STR5-1..14; cross-slice theme 1)
**Slice findings:** `/home/xush/.hermes/audit-v5-2026-05-15/streaming.md`
**Severity:** HIGH (STR5-1..3); MED (STR5-4..10); LOW (STR5-11..14)
**Test file:** `tests/tui/test_streaming_v.py`
**Estimated tests:** ~32 + 2 new invariant classes (ILSTREAM-2, ILGLYPH-1 — both already counted in STR5-1/STR5-2 per-item totals)

---

## Summary

Spec 26 added `_record_committed_prose` to populate `_dup_body_ring` from every commit site, closing STR4-2. It did not add the **ring-check** half: dedup still lives only in `_guard_cumulative_prefix`, on the prose path. Footnote/math/HR/code-fence commits feed the ring; nobody reads them back. The contract is half-fixed.

A second class of bug landed unflagged: `tool_result_parse.py` has **eight literal `"{GLYPH_ERR}"` strings** missing the `f` prefix (STR5-1). Every tool error / timeout summary renders the six-character literal `{GLYPH_ERR}` to the user, not the glyph. No test caught it because existing assertions check "primary non-empty" or "primary contains `error`," not "primary doesn't contain the substring `{GLYPH_`".

This spec:
1. Lands a single owner for both halves of the dedup contract — a chokepoint that populates AND checks the ring on every commit (STR5-2, STR5-3).
2. Adds **ILSTREAM-2** asserting both operations happen at every commit site (no caller can re-introduce the divergence by adding a fifth bypass path).
3. Adds **ILGLYPH-1**, an AST gate that walks `tool_result_parse.py` and asserts every string literal containing `"{GLYPH_"` is an f-string node, not a regular `Str`/`Constant` node.
4. Sweeps the tail flagged by STR5-4..14 — microcopy width, state recovery raw, `_EMOJI_RE` digit overreach, stall lifecycle symmetry.

---

## STR5-1 [HIGH] `tool_result_parse.py` — 8 literal `"{GLYPH_ERR}"` missing `f` prefix

### Problem

`hermes_cli/tui/tool_result_parse.py` lines 312, 436, 521, 653, 755, 825, 920, 1107 contain string literals like:

```python
summary = "{GLYPH_ERR} command failed"  # no f-prefix
```

User sees the literal `{GLYPH_ERR}` in error / timeout summaries.

### Fix

Add `f` prefix at all eight sites. Single audit pass. Replace `"{GLYPH_ERR}"` with `f"{GLYPH_ERR}"` everywhere it appears as a format placeholder, leave alone where it is intentional doc text.

### Tests (4)

- `test_str5_1_no_literal_glyph_in_summary` — fixture-driven; for each parser entry point, assert summary plain text does not contain `"{GLYPH_"`.
- `test_str5_1_glyph_err_renders_glyph` — assert summary first char is the `GLYPH_ERR` rune.
- ILGLYPH-1 invariant (see below) — AST gate.

### Invariant gate — ILGLYPH-1

`tests/tui/test_invariants.py::TestILGLYPH1`. Parse `tool_result_parse.py`; walk all AST nodes. For every string literal node (`ast.Constant` with `str` value) whose value contains the substring `{GLYPH_`, the gate fails — these must be f-strings (`ast.JoinedStr`). `JoinedStr` nodes are accepted; plain `Constant` nodes containing `{GLYPH_` → fail.

---

## STR5-2 [HIGH] `_commit_to_log` populates dup ring but never checks it

### Problem

Spec 26 added `_record_committed_prose(plain)` after each commit (populates `_dup_body_ring`). The check half (`if plain in _dup_body_ring: return`) still lives only in `_guard_cumulative_prefix`, reachable only from `_write_prose`. Footnote, math, HR, and code-fence-fallback commits feed the ring without anyone reading.

### Fix

Move both halves into a single chokepoint helper. `_commit_to_log` uses `write_with_source`; `_commit_to_log_inline` uses `write_inline` (different write path, same ring logic). The helper accepts an optional `write_fn` to abstract the difference:

```python
def _commit_with_ring(
    self,
    rich_text: "Text",
    plain: str,
    *,
    kind: str,
    write_fn: "Callable[[Text, str], bool | None] | None" = None,
) -> bool:
    """Commit a line; return False if the ring rejects it as dup.
    Single source of truth for ring populate + check. Every commit site
    routes through here.
    write_fn: if provided, called instead of write_with_source; return False
    from write_fn to abort counter advancement (used by write_inline dup guard).
    """
    if kind == "prose" and plain in self._dup_body_ring:
        return False
    if write_fn is not None:
        result = write_fn(rich_text, plain)
        if result is False:
            return False
    else:
        self._prose_log.write_with_source(rich_text, plain)
    self._log_texts.append(rich_text)
    self._log_plains.append(plain)
    self._logical_index += 1
    if plain.strip():
        self._dup_body_ring.append(plain)
        if kind == "prose":
            self._last_prose_idx = self._logical_index - 1
    return True
```

`_commit_to_log(rich_text, plain)` becomes:
```python
return self._commit_with_ring(rich_text, plain, kind="prose")
```

`_commit_to_log_inline(spans, rich_text, plain)` becomes:
```python
return self._commit_with_ring(
    rich_text, plain, kind="inline",
    write_fn=lambda _rt, _p: self._prose_log.write_inline(spans),
)
```

`_record_committed_prose` deleted. The `write_fn` lambda closes over `spans` so `write_inline`'s existing signature (`line: list`) is unchanged.

### Tests (6)

- `test_str5_2_footnote_commit_checks_ring` — emit duplicate footnote twice; second is dropped.
- `test_str5_2_math_commit_checks_ring` — same for math.
- `test_str5_2_hr_commit_checks_ring` — same for HR.
- `test_str5_2_code_fence_fallback_checks_ring` — same for code-fence-fallback.
- `test_str5_2_blank_commit_skips_check` — blank lines bypass ring entirely.
- ILSTREAM-2 invariant (see below).

### Invariant gate — ILSTREAM-2

AST walk of `response_flow.py`. For every method whose name matches `_commit_to_log*`, assert the body calls `self._commit_with_ring(`. Direct writes to `_dup_body_ring` outside this helper are exempted only via a comment of the form `# il-stream-2-exempt: <reason>` on the line immediately preceding the exempt write.

---

## STR5-3 [HIGH] `InlineProseLog.write_inline` silently drops duplicate; caller bumps counters

### Problem

`hermes_cli/tui/inline_prose.py:write_inline` early-returns when the new chunk equals the previous plain (dedup safety net). But the caller in `_commit_to_log_inline` unconditionally:

```python
self._log_texts.append(rich_text)
self._log_plains.append(plain)
self._logical_index += 1
```

— so engine counters advance past a line that was never rendered. Subsequent `_log_plains[prev_idx]` reads target stale rows.

### Fix

`InlineProseLog.write_inline` (in `widgets/prose.py`) currently has three early-return paths (MSG-DEDUP-H1 sub-fixes A, B, C) plus a success path — all return `None` implicitly. Make `write_inline` return `bool`:
- Change the type annotation to `-> bool`.
- Add `return False` at each MSG-DEDUP-H1 early exit (sub-fix A rewrite-in-place, sub-fix B plain-text dup, sub-fix C prefix-extension rewrite).
- Add `return True` at the normal end of the function.

The `write_fn` lambda in `_commit_to_log_inline` propagates this bool to `_commit_with_ring`. In `_commit_with_ring`, the check `if result is False: return False` uses strict identity, so `False` (dropped) gates counter advancement and `True` (written) allows it. `None` (should not occur after this fix) passes through as success, preserving backward safety.

### Tests (4)

- `test_str5_3_dup_skip_keeps_counters` — emit dup; assert `_logical_index` unchanged.
- `test_str5_3_dup_skip_keeps_plains_array` — assert `len(_log_plains)` unchanged.
- `test_str5_3_legit_followup_writes` — non-dup after dup writes correctly.
- `test_str5_3_post_condition_assertion` — at end of `_commit_to_log_inline`, `len(_log_plains) == _logical_index` always.

---

## STR5-4..10 [MED] microcopy / state-recovery / regex tail

### STR5-4 — `_microcopy_text` AGENT / skill branches bypass `_trim_segments_for_width`

`hermes_cli/tui/streaming_microcopy.py:_microcopy_text` AGENT / skill branches return assembled segments without calling `_trim_segments_for_width`. Narrow terminal overflows. Fix: route every branch through `_trim_segments_for_width(segments, width)`. Tests: 3.

### STR5-5 — Single caller of `microcopy_line` never passes width

`_apply_microcopy` calls `microcopy_line(...)` with default `width=120` — hardcoded in production. Fix: pass `width=self.app.size.width` explicitly: `microcopy_line(..., width=self.app.size.width)`. Test: 1 (assert width override applies).

### STR5-6 — `_apply_write_to_log` tail-window rewrite erases earlier on-screen content when scrolled up

`response_flow._apply_write_to_log` (in `response_flow.py`, not `output_panel`) rewrites the latest line in place for emoji-suffix decoration. When user has scrolled up, the rewrite scrolls them back. Fix: check if the prose_log is scrolled to the bottom — `prose_log.scroll_offset.y >= prose_log.max_scroll_y` — before rewrite; if the user has scrolled up (`scroll_offset.y < max_scroll_y`), emit the decorated line as a new entry instead of rewriting in place. Tests: 2.

### STR5-7 — `_handle_unknown_state` `_prev_raw` reset bug

State-recovery resets `_prev_raw` mid-line but `process_line`'s `try/finally` re-assigns it to the current raw after recovery returns, negating the reset. Fix: add a `_recovery_happened: bool` instance flag, set to `True` inside `_handle_unknown_state`, cleared at the top of `process_line`. In `process_line`'s `finally` block, skip `self._prev_raw = raw` when `_recovery_happened` is True. Tests: 3.

### STR5-8 — `_stall_frozen` + render-timer stop on DEAD prevents microcopy recovery

`StreamingToolBlock` in `tool_blocks/_streaming.py` sets `_stall_frozen = True` and stops `_render_timer` when `stall_level == StallLevel.DEAD`. Both are one-shot — if a late chunk arrives after DEAD (e.g. final flush), `_stall_frozen` prevents re-entry into microcopy and `_render_timer` is None, so flush updates are skipped. Fix: at the top of the line-arrival handler (wherever `_stall_frozen` is checked before early-return), if `_stall_frozen` is True, clear it and restart `_render_timer` with `self.set_interval(1 / 60, self._flush_pending)` (same interval as the initial timer, guarded by `not self._is_unmounted`). Symmetry rule: every "set on DEAD" has a "clear on next-line" counterpart. Tests: 2.

### STR5-9 — `_EMOJI_RE` matches `:42:`, `:3:` timestamps in shell output

`_EMOJI_RE` in `response_flow.py` is `re.compile(r":([a-zA-Z0-9_-]+):")` — the character class allows a leading digit, matching `:42:` in `cron`-style strings. Fix: change to `re.compile(r":([a-zA-Z_][a-zA-Z0-9_-]*):")` — requires a non-digit lead, consistent with standard emoji shortcode naming (`:thumbs_up:` not `:42:`). Tests: 3.

### STR5-10 — `_render_footnote_section` redundant `_sync_prose_log()` inside loop

`_render_footnote_section` calls `_sync_prose_log` per footnote; `_commit_to_log` (called inside) already syncs. Remove the loop-level call. Tests: 1 (no-double-sync assertion via spy).

---

## STR5-11..14 [LOW] microcopy / dead exempt / hot-path

### STR5-11 — STR4-11 entry-warning at `process_line` was not landed

Spec 26 stated an entry-warning at `process_line` would surface stuck state machines. Only the in-handler warning landed. Add the entry warning with a 5s cooldown: add `_process_line_warn_at: float = 0.0` to `ResponseFlowEngine.__init__`; at the top of `process_line`, if `time.monotonic() - self._process_line_warn_at >= 5.0: _log.warning("process_line entered with state=%s", ...); self._process_line_warn_at = time.monotonic()` when state is unexpected. Test: 1.

### STR5-12 — `_microcopy_text` `_SEP` fetched via `_glyph` every call

Cache `_SEP = _glyph(GLYPH_META_SEP)` at module top. Test: 1 (mock `_glyph`, assert called once).

### STR5-13 — `_apply_write_to_log` rotation-skip doesn't validate ring maxlen

Add a debug assertion that `len(_dup_body_ring) <= _dup_body_ring.maxlen`. Test: 1.

### STR5-14 — `_emit_rule` combined heading+rule key — exempt comment needs tag

`_emit_rule` writes directly to `_dup_body_ring` outside `_commit_with_ring`. This is intentional (heading+rule compound key). Doc-only: add `# il-stream-2-exempt: heading+rule uses compound ring key; bypass is intentional` on the line immediately before the ring write so ILSTREAM-2's exemption-pattern gate recognises it. No test.

---

## Files Changed

**Modified:**
- `hermes_cli/tui/tool_result_parse.py` — add `f` prefix at 8 sites (STR5-1)
- `hermes_cli/tui/response_flow.py` — `_commit_with_ring`, `_commit_to_log`, `_commit_to_log_inline`, `_delete_record_committed_prose`, `_apply_write_to_log` scroll guard, `_handle_unknown_state` `_prev_raw` fix + `_recovery_happened` flag, `_EMOJI_RE` pattern, `_render_footnote_section` sync removal, `_process_line_warn_at` entry-warning, `_SEP` module-level cache, ring maxlen assert (STR5-2, STR5-3, STR5-6, STR5-7, STR5-9, STR5-10, STR5-11, STR5-12, STR5-13)
- `hermes_cli/tui/widgets/prose.py` — `InlineProseLog.write_inline` bool return (STR5-3)
- `hermes_cli/tui/streaming_microcopy.py` — AGENT/skill branch width trim, `_apply_microcopy` width threading, `_SEP` cache (STR5-4, STR5-5, STR5-12)
- `hermes_cli/tui/tool_blocks/_streaming.py` — `_stall_frozen` + `_render_timer` resume clear on next-line (STR5-8)
- `tests/tui/test_invariants.py` — ILGLYPH-1, ILSTREAM-2 invariant classes

**New:**
- `tests/tui/test_streaming_v.py`

---

## Implementation order

1. STR5-1 + ILGLYPH-1 first — user-visible literal in production right now; AST gate is cheap.
2. STR5-2 + ILSTREAM-2 — load-bearing contract change.
3. STR5-3 — depends on STR5-2 chokepoint helper return value.
4. STR5-7 — state-recovery `_prev_raw` is independent.
5. STR5-4..10 in parallel — independent.
6. STR5-11..14 last — polish.

## Convergence criterion

ILSTREAM-2 and ILGLYPH-1 must be green. "STR5-N all fixed" is not the stop signal; the gates must prove the next instance of the pattern will fail loudly.
