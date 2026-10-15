# Streaming — EOPD (Exactly-Once Paragraph Delivery) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** Reflow-time + commit-time prose duplications in `InlineProseLog`; missing end-to-end exactly-once invariant across LiveLineWidget → ResponseFlowEngine → `_commit_to_log{,_inline}` → `write_inline`/`write_with_source`. Replaces the localised ISPD-1/ISPD-2/Sub-fix C patches with a single owner and a global window. Closes the recurring dup class observed in news-dump screenshots (whole-block re-emit of `WORLD NEWS`/`WHO declared…`; short-paragraph dups like `John Fleming. Rip bozo`; trailing-emoji rewrites like the opener line ending in 🐸).
**Test file:** `tests/tui/test_exactly_once_paragraph_delivery.py`
**Estimated tests:** 31

---

## Summary

The output pipeline currently has three commit chokepoints (`_commit_to_log`, `_commit_to_log_inline`, and the LiveLineWidget direct-write fallback at `renderers.py:619-622`) plus four overlapping dedup gates (ISPD-1 trailing-emoji, ISPD-2 exact-adjacent, `_dup_body_ring` with `_DUP_BODY_MIN_LEN=40`, and `write_inline` Sub-fix B/C). The gates each cover a slice but no single layer asserts "exactly once". Two real-world holes survive:

1. **Short-paragraph ring bypass.** `_dup_body_ring` only stores plains where `len(plain) >= 40`. Paragraphs shorter than 40 chars (e.g. `John Fleming. Rip bozo 📲`) skip ring registration and therefore skip ring rejection on the next emit.
2. **LiveLineWidget pre-engine direct write.** When the first chunk arrives before the engine attaches (`renderers.py:600-651`), the line is written *directly* via `rl.write_with_source` AND buffered for replay through `engine.process_line`. The engine's ISPD-2 check (`response_flow.py:1017`) reads from `_log_plains` which the direct write never populates — so when replay reaches `_commit_to_log`, the prev-line equality check misses and the line lands twice. The comment at `renderers.py:624-627` even acknowledges this ("duplicate prose output is an acceptable cost"). EOPD makes it unacceptable.

EOPD collapses to **one commit chokepoint** (`_commit_with_ring`), expands the ring to **all paragraphs regardless of length** (with a separate normalised-key store keyed by content hash for short lines), and adds an **AST invariant gate** that forbids any direct call to `write_inline` or `write_with_source` on a prose log outside the chokepoint module. The LiveLineWidget direct-write fallback is removed; if the engine is missing, the line is buffered only and rendered when the engine attaches.

---

## EOPD-1 — Single chokepoint enforcement

### Problem

`write_inline` and `write_with_source` are called from multiple sites:

- `response_flow.py:933` — `self._prose_log.write_with_source(rich_text, plain)` inside `_commit_with_ring` (canonical).
- `response_flow.py:1091` — `self._prose_log.write_inline(spans)` via `write_fn` inside `_commit_with_ring` (canonical).
- `response_flow.py:640` — `self._log.write_inline(wrapped)` inside `_DimRichLogProxy.write_inline` (non-canonical: bypasses ring).
- `renderers.py:619-622` — direct `rl.write_with_source(Text.from_ansi(committed), plain)` in `LiveLineWidget._commit_lines` fallback (non-canonical: bypasses ring + populates display without populating `_log_plains`).
- Tests and a few rare direct-write call sites.

The first non-canonical site (line 640) is the `_DimRichLogProxy` adapter for reasoning-flow consumers; it is exempt via the EOPD-4 allowlist (see EOPD-1 fix step 2). The second (line 619-622) is the documented "acceptable cost" dup source; it must go.

### Fix

1. **Mark `_commit_with_ring` as the single chokepoint** by relocating it to a small public-named method `commit_paragraph` on `ResponseFlowEngine` and adding a docstring contract:

   ```python
   def commit_paragraph(
       self,
       rich_text: "Text",
       plain: str,
       *,
       kind: str,
       write_fn: "Callable[[Text, str], bool | None] | None" = None,
   ) -> bool:
       """EOPD chokepoint. The ONLY function that may invoke
       prose_log.write_with_source / write_inline. All other call sites must
       route through here or use _OverlayProseLogAdapter (which itself routes
       through here). Enforced by tests/tui/test_invariants.py::test_eopd_single_chokepoint.
       """
   ```

   `commit_paragraph` must be the `def` (the canonical function body). `_commit_with_ring` becomes a plain class-body alias: `_commit_with_ring = commit_paragraph` — no separate function body. Keep this alias for backward compatibility within `response_flow.py` only (internal callers `_commit_to_log`, `_commit_to_log_inline`, etc. continue using the private name). **No decorator may be applied to `commit_paragraph`**: a decorator wraps the function in a new callable, making `ResponseFlowEngine._commit_with_ring is ResponseFlowEngine.commit_paragraph` False (the alias would point to the unwrapped function, the attribute to the wrapper).

   **Required `test_invariants.py` gate migrations for this rename:**
   - `TestILSTREAM1._ALLOWLIST` (line 5944): add `"commit_paragraph"` alongside `"_commit_with_ring"`. The AST walker finds mutations inside a `FunctionDef` named `commit_paragraph` after the rename; the allowlist must include it or ILSTREAM-1 flags `_last_prose_idx` and `_dup_body_ring` mutations inside `commit_paragraph` as violations.
   - `TestILSTREAM2._get_chokepoint_ranges` (line 6229): extend the name check from `"_commit_with_ring", "_apply_write_to_log"` to include `"commit_paragraph"`. The alias `_commit_with_ring = commit_paragraph` is an `Assign` node (not a `FunctionDef`), so the gate no longer finds the chokepoint ranges for ring writes inside the body. Without this change, all `_dup_body_ring.append` calls inside `commit_paragraph` are flagged as violations. Keep `"_commit_with_ring"` in the list — after the rename it has no matching `FunctionDef` and is a harmless no-op, but removing it would silently break the gate if the alias is ever converted back to a full def.
   - Also add `TestILSTREAM1` and `TestILSTREAM2` to the targeted test list for this spec (alongside the usual `test_exactly_once_paragraph_delivery.py` and `test_invariants.py`).

2. **Exempt `_DimRichLogProxy.write_inline`** from the EOPD-4 gate via the allowlist rather than rerouting through `commit_paragraph`. `_DimRichLogProxy` holds only `(real_log: CopyableRichLog, plain_list: list[str])` — it has no engine reference. Rerouting would require threading an engine reference into the constructor, which changes `ReasoningFlowEngine.__init__` and risks dedup-colliding reasoning-output paragraphs with main-response paragraphs. The proxy is a reasoning-flow adapter; its ring bypass is acceptable because reasoning output is already visually distinct (dim italic) and rendered separately. Add `("hermes_cli/tui/response_flow.py", "write_inline")` to `_EOPD_CHOKEPOINT_ALLOWLIST` with a justification comment. Note: `_DimRichLogProxy.write_with_source` (lines 606-611) calls `self._log.write(...)` — not `write_with_source` — so it is outside the gate's filter (`write_inline`/`write_with_source` attribute names only); no separate allowlist entry is needed for it.

3. **Remove the LiveLineWidget direct-write fallback** at `renderers.py:619-622`. Replace with: buffer to `_pre_engine_lines` only, and update the `_pre_engine_warned` debug log message from `"line rendered direct + buffered for replay"` to `"line deferred — no engine attached; will render on engine attach"`. The visible effect is that the *very first* mid-stream chunk that arrives before engine attach is rendered ~1 frame later (when the engine attaches and the buffer drains). This is a tiny latency cost; the comment at `renderers.py:624-627` is deleted as obsolete. Also update the cap-hit comment at `renderers.py:635` (currently "line is still visible via the direct write above") to remove the stale reference. **Known regression:** lines that exceed `_PRE_ENGINE_CAP` (2000) before the engine attaches are now dropped with no visible output. Previously they were displayed via the direct write. This is acceptable; exceeding 2000 pre-engine lines is not reachable in normal usage. If it becomes a concern, raise `_PRE_ENGINE_CAP`.

### Behavior table

| Caller | Before EOPD | After EOPD |
|--------|-------------|------------|
| `_commit_to_log` (main prose path, line 1038) | calls `_commit_with_ring` directly | calls `commit_paragraph` directly |
| `_do_commit` (SECT-2 blank injection, line 984 — called from `_commit_to_log:1004` and `_write_emoji_line` ~1933) | calls `_commit_with_ring` directly | calls `_commit_with_ring` (alias → `commit_paragraph`); **no textual edit at call site** — the alias handles it |
| `_commit_to_log_inline` | calls `_commit_with_ring` w/ `write_fn` | calls `commit_paragraph` w/ `write_fn` |
| `_DimRichLogProxy.write_inline` | direct `self._log.write_inline` | still direct (EOPD-4 allowlisted; reasoning-flow bypass) |
| `LiveLineWidget._commit_lines` no-engine path | direct `rl.write_with_source` + buffer | buffer only |
| Tests | direct `prose_log.write_with_source` | direct write OK (test code); gate skips tests dir |

### Tests (6)

- `test_dim_proxy_write_inline_calls_log_directly` — `_DimRichLogProxy.write_inline` calls `self._log.write_inline` (not `commit_paragraph`); confirms the allowlist rationale and guards against accidental rerouting.
- `test_liveline_no_engine_fallback_buffers_only` — feed chunks with engine=None, assert `rl.write_with_source` is NOT called and `_pre_engine_lines` length grows.
- `test_liveline_engine_attach_drains_buffer_once` — after engine attach, `_pre_engine_lines` drains exactly once (length goes to 0; same engine call count as line count).
- `test_liveline_no_engine_then_attach_renders_each_line_once` — three lines pre-engine, attach, assert exactly three calls to `commit_paragraph`.
- `test_commit_paragraph_canonical_attribute` — assert `ResponseFlowEngine.commit_paragraph.__doc__` contains the string `"EOPD chokepoint"` (anchors the contract).
- `test_commit_with_ring_alias_present` — assert `ResponseFlowEngine._commit_with_ring is ResponseFlowEngine.commit_paragraph` (class-level identity, not instance-level — bound method objects differ per lookup). Backcompat alias holds for internal callers.

---

## EOPD-2 — Global ring covers all paragraphs

### Problem

`_DUP_BODY_MIN_LEN = 40` (`response_flow.py:269`) gates ring registration. Short paragraphs bypass the ring entirely:

```python
# response_flow.py:926
if kind == "prose" and len(plain) >= _DUP_BODY_MIN_LEN and _norm in self._dup_body_ring:
    return False
...
# response_flow.py:940
if kind == "prose" and len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(_norm)
```

Consequence: `John Fleming. Rip bozo 📲` (24 chars) ends up in the log twice if the producer re-emits.

Reason for the 40-char threshold (per `feedback_ispd1_only_normalised_dedup.md`): false positives on very short repeated tokens (`":sports:"` headers, `"---"` separators, `"`"` fence markers).

### Fix

Replace the length gate in `commit_paragraph` with a **content-class gate**. Do NOT set `_DUP_BODY_MIN_LEN = 0` — `_guard_cumulative_prefix` (SCP-2 path, `response_flow.py:1169-1238`) uses `len(plain) >= _DUP_BODY_MIN_LEN` at five sites (lines 1181, 1203, 1208, 1231, 1235) to gate ring reads/writes. Setting it to 0 makes all those checks always-true, causing separators like `"---"` to be added to the ring and silently dropped on re-emit — breaking the intentional "pass through unconditionally" at line 1211. Instead, add a comment on `_DUP_BODY_MIN_LEN` marking it as SCP-2-only after EOPD-2, and only replace the length check inside `commit_paragraph`. The CSDP-2 heading dedup path at `response_flow.py:2419, 2435` also uses `_DUP_BODY_MIN_LEN` — it is **out of scope** for this spec; heading dedup via that path is a secondary concern and its ring-gate mismatch (short headings added via `commit_paragraph` but missed by CSDP-2 check) is a follow-up item.

`_is_dedup_candidate` is defined as a **module-level function in `response_flow.py`** — it references `_SECTION_RULE_RE` which lives at `response_flow.py:108` and must be in the same module. It is not a method on `ResponseFlowEngine`. Add `_SHORT_LINE_DUP_ALLOWLIST`, `_EMOJI_SHORTCODE_RE`, and `_COMMIT_RING_SIZE` adjacent to the existing `_DUP_BODY_MIN_LEN` / `_DUP_BODY_RING_SIZE` block at lines 267-268. Define `_is_dedup_candidate` immediately after that block (before `ResponseFlowEngine` class definition).

```python
_DUP_BODY_MIN_LEN = 40  # SCP-2 path only after EOPD-2; commit_paragraph uses _is_dedup_candidate instead
_DUP_BODY_RING_SIZE = 8  # EOPD-2: dead after _COMMIT_RING_SIZE introduced; delete in follow-up cleanup
_SHORT_LINE_DUP_ALLOWLIST: frozenset[str] = frozenset({
    "---",  # also caught by _SECTION_RULE_RE below; kept as explicit fast-path
    "----", "—", "──", "‧", "›", "•", "⋯",
})  # known repeating separators; never deduped
_EMOJI_SHORTCODE_RE = re.compile(r"^:[a-z0-9_+-]+:$")  # e.g. ":sports:", ":tada:"

def _is_dedup_candidate(plain: str) -> bool:
    """EOPD-2: classify a plain string for ring participation.

    Returns False for known repeating separators (rules, bullets, fence
    markers), True for any prose-bearing content. Length is no longer a gate.
    """
    stripped = plain.strip()
    if not stripped:
        return False
    if stripped in _SHORT_LINE_DUP_ALLOWLIST:
        return False
    if _SECTION_RULE_RE.match(stripped):
        return False
    # Pure punctuation runs (e.g. "...", "•••") are separators, not prose.
    if all(not ch.isalnum() for ch in stripped):
        return False
    # Emoji shortcodes (e.g. ":sports:", ":tada:") are excluded — _mount_emoji
    # may re-emit them as part of its own rendering pipeline; ring-blocking them
    # would silently prevent legitimate re-emits that _mount_emoji depends on.
    if _EMOJI_SHORTCODE_RE.match(stripped):
        return False
    return True
```

The ring key uses **`_normalise_trailing_emoji` only** — NOT `_strip_trailing_emoji_shortcodes`. ISPD-1 (in `_commit_to_log` and `_do_commit`) applies both normalizers for comparison; the ring uses only the emoji normalizer. This means `"foo :tada:"` and `"foo"` are caught as adjacent dups by ISPD-1 but NOT by the ring. Extending the ring key to include shortcode stripping would change ring membership for existing valid entries and is deferred to a follow-up. Do not add `_strip_trailing_emoji_shortcodes` to the `_norm = ...` line by analogy with ISPD-1.

Then in `commit_paragraph`, replace the two `len(plain) >= _DUP_BODY_MIN_LEN` guards with `_is_dedup_candidate(plain)`:

```python
_norm = _normalise_trailing_emoji(plain) if plain else plain
if kind == "prose" and _is_dedup_candidate(plain) and _norm in self._dup_body_ring:
    return False
...
if plain.strip():
    if kind == "prose":
        self._last_prose_idx = self._logical_index - 1
    if kind == "prose" and _is_dedup_candidate(plain):
        self._dup_body_ring.append(_norm)
```

**Also update `_apply_write_to_log`** (`response_flow.py:1114, 1123`). It currently gates its ring-refresh on `len(old_plain) >= _DUP_BODY_MIN_LEN` and `len(new_plain) >= _DUP_BODY_MIN_LEN`. Replace both guards with `_is_dedup_candidate(old_plain)` / `_is_dedup_candidate(new_plain)`. Without this, after EOPD-3 ratchet rewrites a short string (e.g. `"John Fleming. Rip bozo 📲"`), `_apply_write_to_log` will skip the ring-refresh step and leave a stale old-norm in the ring — the opposite of what STR4-3 intended. The existing `except ValueError: pass` at line 1118 (guards the `_dup_body_ring.remove(old_norm)` call) handles the case where `old_norm` is not in the ring (evicted or never added because `_is_dedup_candidate` excluded it); this handler remains unchanged and is correct after EOPD-2.

Introduce a new constant `_COMMIT_RING_SIZE = 64` for the `commit_paragraph` ring (`self._dup_body_ring = deque(maxlen=_COMMIT_RING_SIZE)`). The init site in `_init_fields` (line 838) changes `deque(maxlen=_DUP_BODY_RING_SIZE)` to `deque(maxlen=_COMMIT_RING_SIZE)`. After this change, `_DUP_BODY_RING_SIZE` is referenced only at its definition (line 268) — it becomes dead code. Deleting `_DUP_BODY_RING_SIZE` is out of scope for this spec. The SCP-2/CSDP-2 ring reads at lines 1181, 1203, 1208, 1231, 1235, 2419, 2435 use `_DUP_BODY_MIN_LEN` (not `_DUP_BODY_RING_SIZE`) — they are unaffected by this change.

**Lines NOT changed by EOPD-2 (SCP-2/CSDP-2 asymmetry):** The SCP-2 ring reads in `_guard_cumulative_prefix` (lines 1181, 1203, 1208, 1231, 1235) and CSDP-2 heading reads (lines 2419, 2435) still gate on `len(plain) >= _DUP_BODY_MIN_LEN` — do NOT change these. After EOPD-2, short prose lines added by `commit_paragraph` sit in `_dup_body_ring` but SCP-2/CSDP-2 will not find them (they require `len >= 40`). This asymmetry is intentional; short lines rarely appear as cross-section duplicates. Widening SCP-2/CSDP-2 for short lines is a follow-up.

### Behavior table

| Plain | Before | After |
|-------|--------|-------|
| `John Fleming. Rip bozo 📲` (24 ch) | bypasses ring | ring-protected |
| `WORLD NEWS (everything is on fire, shocker)` (43 ch) | ring-protected | ring-protected |
| `---` (separator) | bypasses ring | bypasses ring (allowlist) |
| `:sports:` (8 ch, shortcode) | bypasses ring | bypasses ring (`_EMOJI_SHORTCODE_RE` match; `_mount_emoji` owns its own dedup) |
| `"ok"` (2 ch, prose) | bypasses ring | ring-protected (prose alnum, no shortcode pattern) |
| `   ` (whitespace) | bypasses ring | bypasses ring |

### Tests (9)

- `test_ring_catches_24char_dup` — feed `"John Fleming. Rip bozo 📲"` twice, assert second call returns False.
- `test_ring_allows_shortcode_repeats` — feed `":sports:"` twice, assert both calls commit (shortcode excluded via `_EMOJI_SHORTCODE_RE` to preserve `_mount_emoji` re-emit semantics).
- `test_ring_catches_short_prose_dup` — feed `"ok"` (2 ch, alnum, non-shortcode) twice, assert second call returns False (ring protects all prose-bearing content regardless of length). (Confirms intended widening; if `_mount_emoji` re-emits these, that's a separate bug.)
- `test_ring_allows_section_rule_repeats` — feed `"---"` 10 times, assert all 10 commit (separators are allowed to repeat).
- `test_ring_allows_dot_runs` — feed `"..."` twice, assert both commit (pure punctuation is allowlisted via `_is_dedup_candidate`).
- `test_ring_allows_whitespace_repeats` — feed `""` 3 times, assert all 3 reach `_do_commit` (blank-line policy unchanged).
- `test_ring_window_64` — feed 64 distinct paragraphs, then re-feed the first; assert the first is rejected (still in window). Feed a 65th distinct, then re-feed the original first; assert it commits (evicted).
- `test_normalise_collapses_trailing_emoji` — `_normalise_trailing_emoji("foo 🐸") == _normalise_trailing_emoji("foo")` so feeding both in sequence dedups the second.
- `test_normalise_collapses_trailing_shortcode` — verify that `_normalise_trailing_emoji("foo :tada:")` normalises to a form that equals `_normalise_trailing_emoji("foo")` (i.e. shortcode suffix stripped by the normaliser); assert that feeding both in sequence dedups via the ring. Note: if `_normalise_trailing_emoji` does NOT strip `:tada:`, this test documents that shortcode-only trailing extensions are caught by ISPD-1 (which calls `_strip_trailing_emoji_shortcodes` in addition) rather than by the ring.

---

## EOPD-3 — Prefix-extension threshold + ratchet

### Problem

`prose.py:128-152` (Sub-fix C) catches trailing-glyph rewrites only when the suffix delta is ≤ 6 graphemes (`_PREFIX_EXTEND_MAX_GRAPHEMES = 6`). Producer emits like:

```
emit 1: "ok bestie here's ur news dump no cap"
emit 2: "ok bestie here's ur news dump no cap — fresh off AP News on this fine May 17, 2026"
emit 3: "ok bestie here's ur news dump no cap — fresh off AP News on this fine May 17, 2026 🐸"
```

Between (1) and (2) the suffix delta is ~45 graphemes — far over 6. Sub-fix C does nothing; both (1) and (2) land in the log. Result: two adjacent lines, the second being a prefix-extension of the first.

### Fix

Two-part:

**(a)** Move the prefix-extension check **into the chokepoint** (`commit_paragraph`), so it applies to all paths (including overlay adapter and ring-bypassed allowlist content). The ratchet check runs **before the ring lookup** — this makes ordering semantics unambiguous and prevents future reordering from accidentally ring-rejecting an extended form whose normalised key differs from the previous entry's key.

**(b)** Replace the fixed grapheme cap with a **ratchet**: if the incoming plain `startswith` the previous *committed prose plain* AND the previous committed plain is not itself a separator/blank, rewrite the previous entry in place via `_apply_write_to_log` (same path used by ISPD-1) instead of appending. No grapheme cap.

```python
# in commit_paragraph, AFTER the `_norm = _normalise_trailing_emoji(...)` line
# and BEFORE the ring membership check.
# (Placing ratchet before ring prevents accidental ring-reject of an extension;
# the `_norm` variable is already computed and available but not used in the ratchet body.)
if kind == "prose" and self._log_plains:
    from hermes_cli.tui.inline_prose import ImageSpan  # noqa: PLC0415  # lazy: inline_prose doesn't import response_flow; no circular risk; cached after first call
    prev_plain = self._log_plains[-1]
    prev_has_image = any(
        isinstance(s, ImageSpan)
        for s in getattr(self._log_texts[-1], "_spans", [])
    )
    if (
        prev_plain
        and self._last_prose_idx is not None  # None until first prose commit; avoids TypeError on >= comparison
        and self._last_prose_idx == len(self._log_plains) - 1  # tail IS last prose; no non-prose commits since
        and _is_dedup_candidate(prev_plain)
        and not prev_has_image  # STR2-2: never rewrite ImageSpan entries via _apply_write_to_log
        # Note: Text._spans stores the actual span objects (including ImageSpan) embedded by write_inline.
        # This mirrors the existing pattern at response_flow.py:1073-1074 (_commit_to_log_inline ISPD-2 guard).
        and plain != prev_plain
        and plain.startswith(prev_plain)
    ):
        # EOPD-3 ratchet: incoming extends prev — rewrite in place, do not append.
        # Invariant: rich_text.plain must equal plain (both derived from same source).
        # _apply_write_to_log handles ring refresh (EOPD-2) and sets _log_plains[idx] in place.
        self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
        self._last_prose_idx = len(self._log_plains) - 1  # invariant: equals guard value; explicit contract doc
        return True
```

The ratchet path returns `True` **without** incrementing `_logical_index` or appending to `_log_texts`/`_log_plains` — `_apply_write_to_log` mutates the existing slot in-place.

**Why `_log_texts` is omitted from the outer guard (M3):** `_log_texts` is always parallel to `_log_plains` (same length by invariant). If `self._log_plains` is non-empty then `self._log_texts` is also non-empty; the redundant check is removed for clarity. `self._log_texts[-1]` is still accessed safely inside the `if` block for the ImageSpan check.

**Why `_last_prose_idx is not None` guard is required (H1):** `_last_prose_idx` is typed as `int | None` and initialized to `None` in `_init_fields`. Comparing `None >= 0` raises `TypeError` in Python 3. Using `is not None` is the correct guard; it naturally handles the "no prose has been committed yet" case (ratchet cannot fire with no previous prose entry). The subsequent equality check `== len(self._log_plains) - 1` ensures the ratchet only fires when the tail IS the last prose entry (i.e., no non-prose commits have intervened). This prevents accidentally overwriting a non-prose tail entry (e.g. a code block whose text happens to be a prefix of the incoming prose).

**Why ring refresh is removed from the ratchet body (M2):** After EOPD-2, `_apply_write_to_log` already refreshes the ring (`_is_dedup_candidate`-gated remove + append at lines 1114, 1123). Adding a second remove/append in the ratchet body would cause `ValueError` on the second remove (the deque's `remove()` is not idempotent). The ratchet delegates ring management entirely to `_apply_write_to_log`.

**`_assert_log_invariant` is called transitively via `_apply_write_to_log`:** `_apply_write_to_log` calls `self._assert_log_invariant("_apply_write_to_log")` at lines 1137 and 1154. Because the ratchet path calls `_apply_write_to_log`, it does NOT need an explicit `_assert_log_invariant` call after `return True` — the invariant fires inside the helper.

If ISPD-1 already rewrote `_log_plains[-1]` before `commit_paragraph` was reached, the ratchet's `prev_plain = self._log_plains[-1]` will reflect the post-ISPD-1-rewrite value — this is correct and requires no special handling.

**Sub-fix C in `prose.py:128-152` is modified, not deleted.** The ratchet in `commit_paragraph` covers prose lines (`kind == "prose"`). Sub-fix C guards `InlineProseLog.write_inline`, which serves inline lines (`kind == "inline"` via `_commit_to_log_inline`). These are separate paths: removing Sub-fix C entirely would leave inline prefix-extensions without coverage. Instead: **remove the `<= _PREFIX_EXTEND_MAX_GRAPHEMES` grapheme cap** from Sub-fix C, making it unlimited. The `_PREFIX_EXTEND_MAX_GRAPHEMES` constant is deleted. The Sub-fix C branch itself (`prose.py:128-152`) is retained; only the cap guard inside it is removed.

`tests/tui/test_msg_dedup_prefix.py` must be updated: the test `test_trailing_emoji_dedup_paint_plan_replaced` (line 73) imports `_PREFIX_EXTEND_MAX_GRAPHEMES` — remove that import. Any tests that assert a large-delta inline extension is NOT collapsed (i.e. tests that rely on the old `<= 6 graphemes` cap to prevent rewrite) must be deleted or updated to expect rewriting.

**ISPD-1 and ISPD-2 are kept.** ISPD-1 fires before `commit_paragraph` is called; copies live in `_commit_to_log` (lines ~1022-1035, normal prose path) and `_do_commit` (lines 964-981, SECT-2 blank injection path). ISPD-2 exists in both `_commit_to_log` (line 1012, normal prose path) and `_commit_to_log_inline` (line 1056, inline path). Both cover the narrow trailing-emoji-rewrite and exact-adjacent-duplicate cases. The EOPD-3 ratchet handles the general `startswith`-extension case inside the chokepoint. The two checks are complementary: ISPD-1/2 short-circuit before the chokepoint for the known trailing-emoji pattern; EOPD-3 catches prefix-extensions that ISPD-1 misses (longer tails, non-emoji extensions). Removing ISPD-1/2 is out of scope for this spec — doing so would require verifying no ordering interactions with the ratchet and is a separate cleanup.

### Behavior table

| Sequence | Before (Sub-fix C cap=6 for inline; ISPD-1 for prose) | After (chokepoint ratchet for prose; cap-less Sub-fix C for inline) |
|----------|---------------------------------------------------------|---------------------------------------------------------------------|
| `"foo"` → `"foo "`  (1 ch) | rewrite | rewrite |
| `"foo"` → `"foo 🐸"` (2 graph) | rewrite | rewrite (ISPD-1 in `_commit_to_log` intercepts before `commit_paragraph` is called; ratchet is never reached for trailing-emoji cases) |
| `"foo"` → `"foo bar baz quux"` (12 graph, no emoji) | append (cap exceeded) | rewrite (via EOPD-3 ratchet in chokepoint) |
| `"foo"` → `"foo"` | (caught earlier by ring/ISPD-2) | (caught earlier by ring) |
| `"foo"` → `"bar foo"` (not a prefix) | append | append |
| `"---"` → `"--- baz"` | append (separator allowlist) | append (separator allowlist) |

### Tests (9)

- `test_ratchet_collapses_45_grapheme_extension` — exact news-dump sequence (`"ok bestie here's ur news dump no cap"` then the long extension); assert single line in `_log_plains` after both emits, contents = long form.
- `test_ratchet_collapses_non_emoji_extension` — `"foo bar"` then `"foo bar baz quux extra words"` (no emoji, no trailing-emoji normaliser involvement); assert single line. This exercises the ratchet specifically — ISPD-1 would not intercept this because no trailing emoji is involved.
- `test_ispd1_still_covers_short_emoji_extension` — `"foo"` then `"foo 🐸"`; assert single line. This verifies ISPD-1 still handles the trailing-emoji case now that Sub-fix C's grapheme cap is removed. ISPD-1 fires in `_commit_to_log` (lines ~1022-1035, the normal prose commit path) before `commit_paragraph` is reached; a separate copy of ISPD-1 also fires in `_do_commit` (lines 964-981, the SECT-2 blank injection path). Do not confuse Sub-fix C (which guards `InlineProseLog.write_inline`, the inline writer) with ISPD-1 (which guards the engine commit paths); they are separate and cover different call paths.
- `test_ratchet_skips_separator_prev` — prev `"---"`, new `"--- baz"`; assert two lines (separator never gets ratcheted).
- `test_ratchet_skips_non_prefix` — prev `"foo"`, new `"bar foo"`; assert two lines.
- `test_ratchet_updates_ring` — prev `"foo bar baz quux quux quux quux quux quux quux"` (prose alnum, `_is_dedup_candidate` returns True; in ring after first commit); new `"foo bar baz quux quux quux quux quux quux quux extra"`; assert ring contains new normalised form, not old.
- `test_sub_fix_c_constant_removed` — `import hermes_cli.tui.widgets.prose as prose_mod; assert not hasattr(prose_mod, "_PREFIX_EXTEND_MAX_GRAPHEMES")` (anchors the constant deletion).
- `test_sub_fix_c_grapheme_cap_removed` — read prose.py source via `inspect.getsource(InlineProseLog.write_inline)` (wrap in `textwrap.dedent()` before `ast.parse` per `feedback_inspect_getsource_ast_parse.md`), assert the source does NOT contain `"_PREFIX_EXTEND_MAX_GRAPHEMES"` (anchors cap removal; the branch body itself remains, only the cap guard is gone).
- `test_ratchet_skips_non_prose_tail` — commit prose `"foo"`, then commit blank `""` (non-prose or blank commit that advances the tail), then commit prose `"foo bar"`; assert `_log_plains` has two prose entries (ratchet did NOT fire because `_last_prose_idx != len(_log_plains) - 1` after the blank).

---

## EOPD-4 — Invariant gate: single chokepoint

### Problem

No CI gate today asserts that `write_inline` / `write_with_source` on a prose log are only called from `commit_paragraph`. Future code can re-introduce a direct call.

### Fix

Add to `tests/tui/test_invariants.py`:

**`_EOPD_FILES` and `_EOPD_CHOKEPOINT_ALLOWLIST` must be module-level constants** in `test_invariants.py` — not local variables inside `test_eopd_single_chokepoint`. `TestEOPD4InvariantGate.test_eopd_gate_catches_synthetic_violation` monkeypatches `_EOPD_FILES` (cannot monkeypatch a local variable in another function); `test_eopd_allowlist_exact` reads `_EOPD_CHOKEPOINT_ALLOWLIST` by name from `test_invariants` module.

```python
# Module-level constants in tests/tui/test_invariants.py (above test_eopd_single_chokepoint):
import ast
from pathlib import Path

_TUI = Path(__file__).resolve().parents[2] / "hermes_cli" / "tui"
_EOPD_FILES = [
    _TUI / "response_flow.py",
    _TUI / "widgets" / "renderers.py",
    _TUI / "widgets" / "prose.py",
]
_EOPD_CHOKEPOINT_ALLOWLIST = {
    # _DimRichLogProxy.write_inline calls self._log.write_inline directly —
    # intentional bypass; reasoning-flow proxy has no engine reference and its
    # ring-bypass is acceptable (dim-italic output is visually distinct).
    ("hermes_cli/tui/response_flow.py", "write_inline"),
    # _commit_to_log_inline passes write_inline as a write_fn callback TO
    # commit_paragraph — this IS routing through the chokepoint, but the AST
    # gate can't distinguish "direct call" from "call-as-callback". The lambda
    # body `self._prose_log.write_inline(spans)` triggers the gate's attr check.
    ("hermes_cli/tui/response_flow.py", "_commit_to_log_inline"),
    # _apply_write_to_log calls write_with_source at lines 1136, 1146, 1150 as part
    # of the in-place log rewrite/replay path. It is always called from commit_paragraph
    # (via the ratchet) or from ISPD-1 (which fires before commit_paragraph). It is not
    # an independent chokepoint bypass — it's internal write infrastructure.
    ("hermes_cli/tui/response_flow.py", "_apply_write_to_log"),
    # renderers.py/_do_reflow calls write_with_source at line 419 to replay ops during
    # CopyableRichLog reflow — not a prose-log commit path.
    ("hermes_cli/tui/widgets/renderers.py", "_do_reflow"),
    # InlineProseLog.write_inline calls super().write_with_source() at line 177 as
    # internal plumbing — it IS the InlineProseLog write method itself, not a bypass.
    ("hermes_cli/tui/widgets/prose.py", "write_inline"),
    # prose.py/_do_reflow drains _pending_during_reflow via self.write_inline at line 378;
    # reflow-internal replay path, not a new commit to the chokepoint.
    ("hermes_cli/tui/widgets/prose.py", "_do_reflow"),
    # prose.py/_replay_inline_op delegates to write_inline at line 384 as part of
    # the CopyableRichLog replay infrastructure; called only from _do_reflow.
    ("hermes_cli/tui/widgets/prose.py", "_replay_inline_op"),
}


def test_eopd_single_chokepoint() -> None:
    """EOPD-4: write_inline / write_with_source on prose logs may only be
    called from ResponseFlowEngine.commit_paragraph (and tests).

    Scoped to the three files that own prose-log writes:
      response_flow.py, renderers.py, prose.py.
    Scanning all of hermes_cli/tui/ would produce false positives from
    tool-block files (tool_blocks/_block.py, _streaming.py, etc.) which
    legitimately call write_with_source on CopyableRichLog for code/tool output
    — a different log type with no chokepoint requirement.
    """
    violations: list[str] = []
    for path in _EOPD_FILES:
        tree = ast.parse(path.read_text())
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            rel = str(path.relative_to(_TUI.parents[1]))
            if fn.name == "commit_paragraph":
                continue
            if (rel, fn.name) in _EOPD_CHOKEPOINT_ALLOWLIST:
                continue
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                if not isinstance(f, ast.Attribute):
                    continue
                if f.attr in ("write_inline", "write_with_source"):
                    violations.append(f"{rel}:{node.lineno} in {fn.name}()")
    assert not violations, (
        "EOPD-4: direct write_inline/write_with_source outside "
        "commit_paragraph:\n" + "\n".join(violations)
    )
```

The allowlist has **seven** entries. Two cover intentional bypasses: `write_inline` (for `_DimRichLogProxy`) and `_commit_to_log_inline` (lambda passes `write_inline` as a `write_fn` callback to `commit_paragraph`). Five cover internal write-infrastructure: `_apply_write_to_log` (calls `write_with_source` as an in-place rewrite helper), `_do_reflow` in `renderers.py` (reflow replay on `CopyableRichLog`), `write_inline` in `prose.py` (calls `super().write_with_source()` as InlineProseLog's own write plumbing), `_do_reflow` in `prose.py` (drains `_pending_during_reflow` via `write_inline`), and `_replay_inline_op` in `prose.py` (replay delegate; called only from `_do_reflow`). Note: the entry `("hermes_cli/tui/response_flow.py", "write_inline")` matches ALL functions named `write_inline` in `response_flow.py`; currently only `_DimRichLogProxy.write_inline` exists there.

The `_commit_to_log_inline` entry silences the **entire function body** — the AST walk skips all nodes inside it. This is intentional but means any future direct `write_inline` added directly in `_commit_to_log_inline` (not as a `write_fn` callback) would be missed. Mitigation: `test_eopd_allowlist_exact` anchors the allowlist to exactly seven entries; code review is the guard for changes to `_commit_to_log_inline`. Note: `_commit_with_ring` is an attribute alias (`_commit_with_ring = commit_paragraph`) after EOPD-1 — it has no `FunctionDef` body, so the gate never encounters it. Adding new entries requires updating this spec + reviewer sign-off.

### Tests (3)

`test_eopd_single_chokepoint` lives in `tests/tui/test_invariants.py` (it is a CI invariant gate; it does not belong in `TestEOPD4InvariantGate`). The three tests in `TestEOPD4InvariantGate` in the new test file are:

- `test_eopd_gate_catches_synthetic_violation` — write a temp .py file with a direct `write_inline` call, monkeypatch `_EOPD_FILES` to `[tmp_path / "fake_module.py"]`, assert the gate reports the violation.
- `test_eopd_allowlist_exact` — assert `_EOPD_CHOKEPOINT_ALLOWLIST == {("hermes_cli/tui/response_flow.py", "write_inline"), ("hermes_cli/tui/response_flow.py", "_commit_to_log_inline"), ("hermes_cli/tui/response_flow.py", "_apply_write_to_log"), ("hermes_cli/tui/widgets/renderers.py", "_do_reflow"), ("hermes_cli/tui/widgets/prose.py", "write_inline"), ("hermes_cli/tui/widgets/prose.py", "_do_reflow"), ("hermes_cli/tui/widgets/prose.py", "_replay_inline_op")}`. Anchors the allowlist to exactly 7 entries; guards against accidental expansion.
- `test_commit_to_log_inline_has_exactly_one_write_inline` — AST-parse `response_flow.py`, find the `FunctionDef` named `_commit_to_log_inline`, walk its body and count `write_inline` attribute calls; assert exactly 1, and assert it is inside a `Lambda` node (not a direct `Call` outside a lambda). This ensures the allowlist silences only the `write_fn` callback pattern — any future direct `write_inline` added in `_commit_to_log_inline` outside a lambda is caught.

---

## EOPD-5 — Scrollbar virtual-size sync on resize

### Problem

`InlineProseLog.on_resize` (`prose.py:311-337`) rebuilds `_visual_row_offsets` after recomputing paint plans, but never updates `RichLog.virtual_size`. Textual's scrollbar reads `widget.virtual_size.height`. When new paint plans add visual rows (text wraps to more rows at narrow width), the displayed scrollbar extent stays at the pre-resize value — manifesting as "blank scrollbar space" below content.

### Fix

**Inside** the `if cell_px_changed or width_changed:` block, immediately after `self._rebuild_visual_row_offsets()` (before the block closes and before the trailing `self.refresh()`):

```python
# EOPD-5: sync virtual_size so the scrollbar reflects post-resize row count.
new_height = self._visual_row_offsets[-1] if self._visual_row_offsets else 0
self.virtual_size = Size(self.virtual_size.width, new_height)
```

Do NOT place this outside the `if cell_px_changed or width_changed:` block. The guard `width_changed = new_width != self._last_content_width and new_width > 0` (`prose.py:319`) means a zero-width resize produces `width_changed = False`. If neither `cell_px_changed` nor `width_changed` is True, the block is skipped and `virtual_size` must not be updated (no rebuild occurred). Placing the update outside the block would incorrectly zero `virtual_size` on a zero-width resize.

**Why `_visual_row_offsets[-1]` is the correct height**: `InlineProseLog.write()` tracks `delta = len(self.lines) - before` after every `super().write()` call and appends `delta` to `_visual_row_offsets`. On resize, `on_resize` updates `_logical_visual_rows[idx]` only for inline lines (images may span different row counts at the new width), then rebuilds `_visual_row_offsets`. After rebuild, `_visual_row_offsets[-1]` reflects the post-resize visual row total for inline lines; prose-line entries retain stale write-time deltas (`_logical_visual_rows` is not recomputed for them). Setting `virtual_size.height = _visual_row_offsets[-1]` is strictly better than the current state (which never updates `virtual_size`): for inline-line resize it is accurate; for prose-line wrap changes it is stale but at least no longer stuck at the pre-resize value. Full prose-resize correctness requires recomputing prose deltas at the new width, which is out of scope. For a pure-prose widget with no inline lines, if `_rebuild_visual_row_offsets` leaves `_visual_row_offsets` empty (can happen if `_logical_count == 0`), the `else 0` guard in the code snippet sets `virtual_size.height = 0` — this is acceptable since an empty widget has zero visible rows.

Add `from textual.geometry import Size` to the existing `textual.*` import block in `prose.py` (around line 18, alongside `from textual import events, work` or in the same `from textual.geometry import …` line if one exists). Do not add it inside the method.

**`Widget.virtual_size` is writable in Textual 8.x.** It is a `Reactive[Size]` declared on `Widget` (not a Python `@property`); direct assignment triggers Textual's reactive notification pipeline, which schedules a layout/scroll-bar refresh. This is the documented way to manually update the virtual scroll extent. No override of a setter is required.

### Tests (4)

- `test_virtual_size_grows_on_narrow_resize` — write 3 long lines at width=80; resize to width=20 (forces wrap); assert `virtual_size.height` > pre-resize.
- `test_virtual_size_shrinks_on_wide_resize` — write 3 long lines at width=20; resize to width=120 (forces unwrap); assert `virtual_size.height` < pre-resize.
- `test_virtual_size_matches_offsets_tail` — after any resize, assert `widget.virtual_size.height == widget._visual_row_offsets[-1]`. Note: this asserts the reactive setter was called (mechanical update check); it does NOT assert that `_visual_row_offsets[-1]` equals the true visual height for prose lines (see EOPD-5 known limitation).
- `test_virtual_size_zero_width_resize_noop` — patch `_cell_px` to return the same value as `_last_cell_px` (so `cell_px_changed=False`); trigger `on_resize` with `new_width=0`; assert `virtual_size` is unchanged (zero-width produces `width_changed=False`; both guards are False; the `if` block is skipped).

---

## Implementation order

1. **EOPD-2** first (ring widening). Lowest-risk, no API change, immediately reduces dup frequency.
2. **EOPD-3** (ratchet in chokepoint). Depends on EOPD-2 ring shape but does not block EOPD-1.
3. **EOPD-1** (single chokepoint + LiveLineWidget direct-write removal). Largest behavior change; depends on EOPD-2/3 being in so the chokepoint already carries the new logic.
4. **EOPD-4** (invariant gate). Lands last so the gate is green on first commit.
5. **EOPD-5** (scrollbar). Independent of 1-4; can be split off and shipped alone if 1-4 stall.

---

## Test file layout

```python
# tests/tui/test_exactly_once_paragraph_delivery.py

class TestEOPD1Chokepoint: ...      # 6 tests
class TestEOPD2GlobalRing: ...      # 9 tests
class TestEOPD3Ratchet: ...         # 9 tests
class TestEOPD4InvariantGate: ...   # 3 tests (test_eopd_single_chokepoint lives in test_invariants.py only)
class TestEOPD5VirtualSize: ...     # 4 tests
# Total: 31 tests
```

All tests use a real `ResponseFlowEngine` instance with a stub `_prose_log` (records `write_with_source` / `write_inline` calls in a list). `LiveLineWidget` tests use the same stub plus a `_FakeApp` providing `query_one(OutputPanel)`. No mounted DOM required.

---

## Out of scope

- Producer-side fix (the source of the streaming intermediate emits — DeepSeek / Claude / token-by-token rendering decisions). EOPD is defence-in-depth at the consumer chokepoint. Producer cleanup is a separate spec.
- `docs/concept.md` updates. Tool-block subsystem owns that doc and it is FROZEN through 2026-05-11. EOPD touches `response_flow.py`, `renderers.py`, `prose.py` — none of which are tool-block paths. No concept-doc edit required.
- The `_mount_emoji` re-emit path (`response_flow.py:1997+`). After EOPD-2, shortcode strings (`:sports:` etc.) are excluded from the ring via `_EMOJI_SHORTCODE_RE`, so `_mount_emoji` re-emits are not blocked. Broader emoji re-emit semantics are a follow-up.
