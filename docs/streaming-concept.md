# Streaming Concept: One Chokepoint, Two Axes, Exactly-Once Delivery

**Status:** DRAFT
**Version:** 0.2
**Last updated:** 2026-10-17
**Scope:** the response-streaming pipeline from network chunk to rendered paragraph — `LiveLineWidget` intake, `ResponseFlowEngine` routing, the `commit_paragraph` chokepoint, and the `_prose_log` write surface (`InlineProseLog` / `CopyableRichLog`).
**Audience:** anyone touching `hermes_cli/tui/response_flow.py`, `hermes_cli/tui/widgets/renderers.py` (`LiveLineWidget`, `CopyableRichLog`), `hermes_cli/tui/widgets/prose.py` (`InlineProseLog`), or the producer surfaces that feed them.

---

## Why this document exists

The output pipeline has grown several overlapping dedup gates — ISPD-1, ISPD-2, `_dup_body_ring`, `write_inline` Sub-fix B/C, `_inline_emit_seen` — each patching a specific dup class observed at the time. Every six weeks another dup class appears (whole-block re-emit, short-paragraph bypass, trailing-emoji rewrite, prefix-extension leak) and a new local gate is added. The localized-patch pattern is non-convergent: no single layer declares "exactly once", no AST gate forbids new bypass paths, and no doc owns the failure-mode vocabulary.

This document declares the frame. It does not propose a rewrite of the production code. It names what the pipeline *should* enforce so future audits, specs, and reviews share vocabulary and so a fresh reviewer can tell whether a proposed patch is a real fix or another adjacent symptom mask.

### Design voice

Streaming output is a single quiet river: chunks arrive, lines form, paragraphs land. The user sees a steady left-to-right type-on motion with no flicker, no retype, no echo. A trailing emoji is *not* a second paragraph; a slow producer is *not* a second emit; a pre-engine race is *not* a missing line. The pipeline must absorb all three without surfacing them to the user. The aesthetic target is "ticker tape" not "console log": each paragraph appears once, in order, at the right width, and stays put.

---

## The frame at a glance

```
                 chunks (bytes)
                       │
                       ▼
              ┌─────────────────┐
              │ LiveLineWidget  │   intake; live-line render; \n-split
              │  ._buf / .feed  │   pre-engine buffer for race recovery
              └────────┬────────┘
                       │ complete lines
                       ▼
              ┌─────────────────┐
              │ ResponseFlowEngine     routing layer:
              │  .process_line  │     - line-kind detection (prose / code / math / sep)
              │  detect_context │     - block mounts (CodeBlock, MathImage)
              └────────┬────────┘
                       │ rich_text + plain  (one per logical paragraph)
                       ▼
              ┌─────────────────┐
              │ commit_paragraph│   the chokepoint
              │                 │   - ratchet (prefix-extension collapse)
              │                 │   - normalised-key ring (global, all sizes)
              │                 │   - parallel _log_texts/_log_plains tracking
              └────────┬────────┘
                       │ exactly-once
                       ▼
              ┌─────────────────┐
              │ _prose_log      │   write surface:
              │  .write_with_   │   - CopyableRichLog (plain text)
              │   source / .    │   - InlineProseLog (text + ImageSpan)
              │   write_inline  │
              └─────────────────┘
                       │
                       ▼
                  rendered paragraph
                  (visible, copyable, reflowable)
```

The pipeline has **one chokepoint** (`commit_paragraph`), **two orthogonal axes** (KIND × SHAPE), and **four invariants** (single-chokepoint, exactly-once, parallel-tracking, virtual-size-sync). Every dup class observed in the wild maps to a violation of one of those invariants.

---

## The axes

| Axis | Values | Question | Resolver |
|------|--------|----------|----------|
| **KIND** | `PROSE, INLINE, BLANK, SEPARATOR, ALLOWLIST` | What category of paragraph is this? | post-EOPD: `_is_dedup_candidate(plain)` (proposed by EOPD-2). Current code: ad-hoc — `_DUP_BODY_MIN_LEN` length gate (`response_flow.py:269`) + `_SECTION_RULE_RE` + `plain.strip()` checks scattered across `_do_commit` / `_commit_to_log`. |
| **SHAPE** | `TEXT_ONLY, IMAGE_BEARING` | Does this paragraph carry ImageSpan objects? | Decided upstream in `_write_prose_inline_emojis` (`response_flow.py:1861`): when the emoji registry yields one or more `ImageSpan` objects for the line, routing goes to `_commit_to_log_inline` (`response_flow.py:1962-1964`); otherwise the caller falls back to `_commit_to_log`. Image-spans on a *prior* entry are checked at `response_flow.py:1072-1074` to gate STR2-2 (no rewrite of an image-bearing prev). |

`KIND` decides ring participation. `SHAPE` decides the write surface (`write_with_source` vs `write_inline`) and whether the ISPD-1 in-place rewrite is allowed (`STR2-2`: image-bearing paragraphs are never rewritten, only appended-and-deduped).

The two axes are orthogonal: a `PROSE × TEXT_ONLY` paragraph goes through the normal ring + ratchet; an `INLINE × IMAGE_BEARING` paragraph goes through the same chokepoint with a `write_fn` lambda, the same ring lookup, but skips the in-place rewrite.

> **Note on `INLINE` vs `PROSE`.** Code today uses "inline" to mean "this paragraph reaches `_prose_log.write_inline` instead of `.write_with_source`". The KIND axis preserves that meaning. The SHAPE axis exists because a paragraph can be inline-routed even when it has no ImageSpan (e.g. emoji-only lines that the engine wraps for shortcode mounting); the rewrite-safety question is about ImageSpan presence, not routing target.

---

## Invariants

> **Naming note.** `commit_paragraph` is the **post-EOPD** name for the unified chokepoint. Pre-EOPD code reaches the same logic via the private `_commit_with_ring` (`response_flow.py:909`) called by `_commit_to_log` / `_commit_to_log_inline` / `_do_commit`. This document uses `commit_paragraph` throughout to refer to that future single entry point; the rename is part of the EOPD-1 deliverable. Citations to `_commit_with_ring` are for current-code reference only.

### I-1 — Single chokepoint

Only `ResponseFlowEngine.commit_paragraph` *(post-EOPD; see Naming note above)* may invoke `write_inline` or `write_with_source` on a prose log. All other call sites must route through it or be on the explicit allowlist.

Allowlist members and their justifications live in `tests/tui/test_invariants.py::_EOPD_CHOKEPOINT_ALLOWLIST`. Adding an entry is a review block, not a style nit. As-shipped (EOPD-4 landed) the allowlist holds **7 entries**:

| Function | File | Justification |
|---|---|---|
| `write_inline` | `hermes_cli/tui/response_flow.py` | `_DimRichLogProxy` adapter — reasoning-flow bypass; no engine reference |
| `_commit_to_log_inline` | `hermes_cli/tui/response_flow.py` | passes a `write_fn` lambda that wraps `prose_log.write_inline(spans)`; the lambda call site itself is allow-listed |
| `_apply_write_to_log` | `hermes_cli/tui/response_flow.py` | rewrite helper invoked from the ratchet path; performs in-place `write_with_source` on a known logical index |
| `_do_reflow` | `hermes_cli/tui/widgets/renderers.py` | replay loop; ops are by construction previously-committed sequence |
| `write_inline` | `hermes_cli/tui/widgets/prose.py` | `InlineProseLog`'s own method definition |
| `_do_reflow` | `hermes_cli/tui/widgets/prose.py` | replay-from-`_source_ops`; same rationale as renderers' `_do_reflow` |
| `_replay_inline_op` | `hermes_cli/tui/widgets/prose.py` | reflow delegate; calls `write_inline` on a previously-recorded op |

**Enforced by:** `tests/tui/test_invariants.py::test_eopd_single_chokepoint` — AST walk over `hermes_cli/tui/response_flow.py`, `widgets/renderers.py`, `widgets/prose.py`.

**Archive path.** In `windowed` output history, live assistant text does not
reach a prose log. `ArchiveParser` (`transcript/parser.py`), a subclass of
`ResponseFlowEngine`, runs the same grammar against a passive log and writes
archive entries; `HistoricalSegment` paints them. I-1 still holds: the archive
path adds no prose-log writer.

**Stream preview.** `LiveTail` (`transcript/window.py`) is a `Static` that
shows the stream text that has no archive entry yet. `TranscriptWindowController._paint_tail`
is its only writer. The preview is transient: when a history pass mounts the
view of an entry, the controller removes that text from the preview. The
archive owns all content. `LiveTail` is not a prose log and does not commit a
paragraph, so I-1 and I-2 do not apply to it.

### AC-1 — Archive code controls (proposed)

This amendment records the user's 2026-10-17 request. It is not shipped
behavior. Existing I-1 through I-4 keep their meaning.

`HistoricalEntry` owns assistant code controls on the archive path.
`TranscriptWindowController` owns the mounted state and `local_collapse`;
`TranscriptService.update_overrides` owns persisted collapse overrides.
Persist collapse choices only for entries owned by the viewing session,
including entries from an earlier capture of that session. Inherited
ancestor entries are read-only: keep copy and diagnostics, with no collapse
toggle or override write. Determine ownership from the descriptor's source
session. Never change ancestor history or its recorded cutoff. The user
approves this boundary amendment on 2026-10-17.
A code revision must use the same entry identity across control actions,
unloading, remounting, and session resume. Collapsing changes presentation;
it must not change source, projection, or copy endpoints.

Code controls use one compact row. Copy uses `constants.py::ICON_COPY`;
collapse uses `GLYPH_COLLAPSE` and `GLYPH_EXPAND`. The orientation follows
[DSR-3a](concept.md) in `docs/concept.md`:
expanded shows the down triangle; collapsed shows the right triangle.
The source constant owner supplies glyph values; consumers must import them.
Existing `ICON_EXPAND` and `ICON_COLLAPSE` aliases duplicate these values;
new controls use the preferred `GLYPH_*` names. Alias cleanup is separate.

Copy stays reachable when the body is collapsed. Copy uses the archive
snapshot contract in [output history C](output-history-c.md#contract-owners),
including unloaded segments, capacity refusal, and clipboard error feedback.
It copies code source without fences, display gutters, or ANSI escapes.
A failed copy must not show success.

Sealed multi-line code entries owned by the viewing session offer collapse
and expand. Single-line and unsealed entries offer copy only. Controls stay visible during keyboard
focus and pointer use. Each icon has an action tooltip and a readable
accessible label. Accessibility mode uses text action labels, following
`CopyableBlock`'s existing `[Copy]` convention. Collapse leaves the control
row mounted and keeps focus on the activated control.

[ACC](../specs/spec_archive_code_controls.md) owns the product change and
acceptance. [ATM](../specs/spec_archive_only_test_migration.md) owns test
migration and classification. This contract does not retire existing visible
behavior. Archive projections keep three live behaviors: both markdown switches
(`HERMES_MARKDOWN=0` and `/markdown off`) leave prose unstyled, a completed code
copy flashes the entry, and reasoning commits each completed line at once.

### I-2 — Exactly-once paragraph delivery

For any two emits of the same logical paragraph through the pipeline, exactly one reaches the prose log. "Same logical paragraph" is decided by a normalised key. The unified ring norm is:

```
_ring_norm(plain) = _strip_trailing_emoji_shortcodes(_normalise_trailing_emoji(plain))
```

defined at `response_flow.py:275`. Every `_dup_body_ring` read or write site must use `_ring_norm` — the helper exists precisely to prevent the mismatched-norm drift that previously let FM-3-class dups leak. All three ISPD-1 prev-line checks (`_do_commit`, `_commit_to_log`, `_commit_to_log_inline`) now call `_ring_norm` directly; the prior inline-path asymmetry (using `_normalise_trailing_emoji` alone) is closed. STR2-2 image-rewrite-skip remains a separate concern: the inline path still guards in-place rewrites against destroying ImageSpan entries on the previous line.

If `_ring_norm(A) == _ring_norm(B)` and both `A` and `B` are KIND ∈ {PROSE, INLINE}, the second emit is rejected.

The ring (`_dup_body_ring`, `_COMMIT_RING_SIZE=64`) holds the last N normalised keys. Eviction is FIFO. The window is sized to absorb the longest assistant response observed in the wild (~50 paragraphs) plus headroom.

**Scope (L-ST-4).** `_dup_body_ring` is reset **per-turn** via `ResponseFlowEngine.flush()` — not per-session. Paragraphs delivered in a previous turn are not protected from re-delivery in the next turn. This is intentional: the ring is sized for a single response; session-level dedup is out of scope for I-2.

**Implementation note (TDB-D).** `_dup_body_ring` is a `dict[str, None]` (Python 3.7+ ordered dict used as an ordered set), not a `deque`. FIFO eviction is enforced by `_ring_add` before every insert; in-place rewrite (when EOPD-3 replaces prev with its prefix extension) uses `_ring_rewrite` which rebuilds the dict with key substitution, preserving the evicted entry's insertion-order position. This approach eliminates the O(n) `deque.remove()` that previously broke FIFO eviction order, and makes the maxlen bound a hard invariant rather than a `deque` side-effect.

**Enforced by:** ring lookup in `commit_paragraph` + targeted tests in `tests/tui/test_exactly_once_paragraph_delivery.py`.

### I-3 — Parallel tracking lock-step

`_logical_index`, `_log_texts`, `_log_plains`, and the prose log's rendered line count must advance in lock-step. After every successful `commit_paragraph`:

```
len(_log_texts) == len(_log_plains) == _logical_index
```

Failure mode if violated: late-arriving callbacks capture stale indices; ISPD-2 prev-line check misses; the AST gate cannot detect this — only the runtime `_assert_log_invariant` does.

**Checked by:** `_assert_log_invariant(site)` at `response_flow.py:891-907`, called at the end of every commit path. Both halves are soft checks: the `_log_texts`/`_log_plains` length-mismatch path emits `_log.warning` (lines 893-899) and the `_logical_index` skew path also emits `_log.warning` (lines 902-906) — neither raises. The `_logical_index` half is additionally gated on `self._DUP_TRACE_ENABLED` (line 900), so it is silent when tracing is disabled. Runtime divergence is observable in logs but does not crash; a future hardening spec may promote one or both to assertion-level.

**Severity note (L-ST-5).** `_assert_log_invariant` violations are logged at WARNING (not ERROR) because they represent internal consistency checks during development; a violation does not halt the turn. The WARNING level signals "something unexpected happened" without marking the turn as failed.

### I-4 — Virtual-size sync on resize

After `InlineProseLog.on_resize` rebuilds paint plans and `_visual_row_offsets`, `self.virtual_size.height` must equal `_visual_row_offsets[-1]`. Textual's scrollbar reads `virtual_size`; without this sync the scrollbar shows blank space below content (when narrowing) or clips early (when widening).

**Enforced by:** `tests/tui/test_exactly_once_paragraph_delivery.py::TestEOPD5VirtualSize`.

---

## Vocabulary

The pipeline historically used "line", "chunk", "paragraph", "emit", and "commit" interchangeably. This document fixes the terms:

| Term | Definition |
|------|------------|
| **chunk** | A byte slice as it arrives from the network. May contain partial UTF-8, partial ANSI, partial graphemes. Lives only in `LiveLineWidget._buf`. |
| **line** | A `\n`-delimited substring of accumulated chunks. Lives only between `_commit_lines` calls and `engine.process_line` calls. |
| **paragraph** | The logical unit committed by `commit_paragraph`. One paragraph = one entry in `_log_texts` / `_log_plains` = one rendered row block in `_prose_log`. Exactly-once is defined at this level. |
| **emit** | An attempt to deliver a paragraph through the chokepoint. May be rejected (dup, separator allowlist, blank policy). |
| **commit** | A successful emit that advances `_logical_index`. |
| **rewrite** | An ISPD-1 / ratchet operation that replaces the most recent committed paragraph in place rather than appending. |

A *chunk* is not a *line*; a *line* is not a *paragraph*; an *emit* is not a *commit*. Specs and reviews must use these terms verbatim.

---

## Failure modes catalogue

Every dup class observed in the wild maps to one of these. New classes added here as discovered.

### FM-1 — Pre-engine race (whole-block re-emit)

**Mechanism.** A network chunk arrives at `LiveLineWidget` before `MessagePanel._response_engine` is attached. The current code at `renderers.py:615-644` (engine-missing branch — `if engine is None:` body) writes the line directly via `rl.write_with_source` AND buffers it in `_pre_engine_lines` for replay (`renderers.py:633`). When the engine attaches on a later call (`renderers.py:646-650` drain block), each buffered line is processed through `engine.process_line` → `_commit_to_log`; the engine's prev-line equality check (`response_flow.py:1017`) reads from `_log_plains`, which the direct write never populated. Result: the line lands twice.

**Note on current intent.** The comment at `renderers.py:625-627` declares the dup *intentional* — "duplicate prose output is an acceptable cost of structural recovery and is preferable to losing CodeBlock/Markdown widget mounts". EOPD-1 changes that trade-off: pre-engine lines are buffered without the direct write, so the very first chunk renders ~1 frame later but no dup is produced. The structural-recovery property is preserved because the buffered line still reaches `engine.process_line` once the engine attaches.

**Visual signature.** Whole paragraph blocks repeat back-to-back with identical content (e.g. `WORLD NEWS`/`WHO declared…` pair).

**Resolution.** Open. EOPD-1 closes it by removing the direct write at `renderers.py:618-622`; pre-engine lines will be buffered only and rendered ~1 frame later when the engine attaches.

### FM-2 — Short-paragraph ring bypass

**Mechanism.** Pre-EOPD `_dup_body_ring` only registered paragraphs where `len(plain) >= _DUP_BODY_MIN_LEN` (default 40, `response_flow.py:269`). A 24-char paragraph re-delivered to the chokepoint (`John Fleming. Rip bozo 📲`) skipped both registration (line 940) and rejection (line 926).

**Visual signature.** Short paragraphs (< 40 chars) appear twice adjacent or near-adjacent.

**Resolution.** **Full.** EOPD-2 shipped `_is_dedup_candidate(plain)` (`response_flow.py:301`) and the new `_SHORT_LINE_DUP_ALLOWLIST` (`response_flow.py:294`); both `commit_paragraph` (the chokepoint) and the SCP-2 / CSDP-2 / heading-dedup paths now route through `_is_dedup_candidate` exclusively (`response_flow.py:1294, 1316, 1321, 1344, 1348, 2554, 2570`). The `_DUP_BODY_MIN_LEN` constant has no remaining production callsites; it is retained only for legacy test imports. Short substantive paragraphs now participate in the ring regardless of length.

### FM-3 — Trailing-glyph rewrite leak

**Mechanism.** Producer re-sends the same paragraph twice — once without a trailing emoji and once with (`"foo May 17, 2026"` then `"foo May 17, 2026 🐸"`). The consumer receives both. ISPD-1 (`response_flow.py:1023-1035` for `_commit_to_log`; mirror at `response_flow.py:1062-1086` including STR2-2 image-rewrite-skip for `_commit_to_log_inline`) catches it only when `norm(A) == norm(B)` AND `B` arrives immediately after `A` — it is a prev-line-only check. If other paragraphs land between the two emits, ISPD-1 misses.

**Visual signature.** Two near-identical lines, one ending with a trailing glyph that the other lacks.

**Resolution.** Open. EOPD-2 closes it by widening the ring lookup to use the same `norm()` function over the last 64 paragraphs (not just prev). ISPD-1's in-place rewrite stays as the prev-line fast path.

### FM-4 — Prefix-extension leak

**Mechanism.** Producer sends the same paragraph in growing form: `"foo"` then `"foo bar baz"` then `"foo bar baz quux"`. Current `write_inline` Sub-fix C (`prose.py:128-152`, gated by `_PREFIX_EXTEND_MAX_GRAPHEMES = 6`) catches this only when the suffix delta is ≤ 6 graphemes; longer extensions append a new line instead of rewriting.

**Visual signature.** N consecutive lines forming a prefix chain (each strictly extends the prior).

**Resolution.** Open. EOPD-3 closes it by adding a ratchet at the chokepoint: if incoming `startswith` prev committed plain and prev is a dedup candidate, rewrite in place via `_apply_write_to_log` regardless of suffix length. Sub-fix C in `prose.py` is deleted as redundant.

### FM-5 — Reflow ghost replay (historical)

**Mechanism.** `InlineProseLog.on_resize` (`prose.py:311`) overrides without calling `super().on_resize`, so `CopyableRichLog.on_resize`'s reflow scheduling at `renderers.py:146-160` never fires. The `InlineProseLog._do_reflow` body exists but is unreachable from resize today. Listed here because the next time reflow is wired up it must respect I-2 (the replay loop runs with `_replaying=True` which bypasses dedup gates — replay is trusted to be exactly the previously-committed sequence).

**Visual signature.** N/A today (dead path). If reactivated without I-2 guards, would produce whole-log duplication on every resize.

**Resolution.** When reflow is reactivated: every replay of an op through `commit_paragraph` must set `_replaying=True` and the chokepoint must skip the ring lookup (replay is by construction not a fresh emit). Reflow spec must cite this clause.

### FM-6 — `_mount_emoji` re-emit (suspected, unconfirmed)

**Mechanism.** Suspected: `ResponseFlowEngine._mount_emoji` may re-emit a paragraph after mounting an inline emoji widget. Pre-EOPD this was hidden by the `_DUP_BODY_MIN_LEN=40` gate (most emoji-mounting paragraphs are short prefixes). Post-EOPD the ring will catch it; if a test fails on the existing code after widening, this is the smoking gun.

**Visual signature.** TBD; not yet confirmed. Look for short alphanumeric-tag paragraphs (`:sports:`, `:tada:`) appearing twice.

**Resolution.** Follow-up audit after EOPD-2 lands.

### FM-7 — Wide-width cumulative-prefix tail leak

**Mechanism.** Producer emits a paragraph in cumulative-prefix form (`"foo"`, `"foo bar"`, `"foo bar baz quux"`) where the *full* `plain` exceeds the prose-width wrap budget so the committed line spans multiple visual rows. SCP-2 forward-extension at `response_flow.py:_guard_cumulative_prefix` previously returned only the suffix **tail** (`plain[len(prev_plain):]`) to the writer, which then appended a fresh paragraph at the next visual row instead of rewriting the wrapped line in place. EOPD-3 ratchet did not save it because the ratchet is gated on `commit_paragraph`'s ring lookup, and the writer never reached the chokepoint with the full `plain` — it received the tail only. The dup signature was width-dependent: narrow terminals (where prev fit on one row) rewrote correctly via `_ring_rewrite`; wide-content / narrow-pane combos appended.

**Visual signature.** Two adjacent paragraphs in a prefix relationship, the second being the suffix of the first, only on terminal widths where the combined `plain` wraps. Often appears mid-stream while the prefix is still growing.

**Resolution.** Closed by FM-7 fix (spec at `/home/xush/.hermes/spec_streaming_dup_wide_width.md`, 2026-05-19). `_guard_cumulative_prefix` now returns the full `plain` (not the tail) on the forward-extension branch; `_write_prose` routes it through the existing `_apply_write_to_log` → `_ring_rewrite` path so the prior line is rewritten in place regardless of wrap width. The shrink branch in `_write_prose` was dropped as redundant (SCP-2 already filters non-extensions upstream). EOPD-3 ratchet still applies as the second line of defence at the chokepoint.

---

## Convergence criteria

Same four-criterion model as the tool-block subsystem (`docs/concept.md`). The streaming subsystem is **done** (stop auditing, ship, only re-open under criterion (3) failure or intentional version bump) when **all four** hold simultaneously for **14 consecutive days**:

1. **Invariant gates green.** `tests/tui/test_invariants.py::test_eopd_single_chokepoint` and the parallel-tracking assertions (`_assert_log_invariant`) are green on every PR touching the three owner files: `hermes_cli/tui/response_flow.py`, `hermes_cli/tui/widgets/renderers.py` (`LiveLineWidget` + `CopyableRichLog`), `hermes_cli/tui/widgets/prose.py` (`InlineProseLog`).
2. **Concept doc unchanged.** This document has had no edits other than typo fixes, new failure-mode catalogue entries (FM-N additions are allowed; clause edits are not), and changelog entries.
3. **Targeted tests green on every PR.** `tests/tui/test_exactly_once_paragraph_delivery.py` + the response-flow tests listed in CLAUDE.md's targeted-test mapping pass on every PR touching the owner paths.
4. **Audit produces ≤3 MED, 0 HIGH** against this concept.

When all four hold, the streaming subsystem joins the tool-block subsystem at "shipped". Re-open only when (3) fails or this concept is intentionally bumped (e.g. a new producer surface, a new shape axis value).

### Concept doc freeze (proposed, post-implementation)

After EOPD lands and the 14-day clock starts, this document FREEZES for the duration of that clock. During freeze:

- Bug-fix edits to existing clauses are allowed (typo, broken cross-reference, factual correction).
- New `FM-N` failure-mode entries are allowed (the catalogue is append-only).
- Changelog entries describing implementation work that closes existing clauses are allowed.
- New axes, new invariants, new pipeline stages are **rejected**. A PR proposing one is a review block, not a style nit.
- Version bump to 0.2+ is **rejected** until the convergence criteria above are green.

A new clause request during freeze redirects to a successor spec.

---

## Out of scope

- **Producer-side semantics.** Whether DeepSeek / Claude / a tool result emits a paragraph one, two, or three times is a producer concern. This concept is defence-in-depth at the consumer chokepoint. Producer-side fixes are tracked in separate specs.
- **ANSI / OSC8 handling.** OSC-8 hyperlink injection (`response_flow.py:_inject_osc8`) and ANSI stripping (`_strip_ansi`) are upstream of the chokepoint; their failure modes are not dup classes and do not belong here.
- **Tool-block rendering.** `docs/concept.md` owns PHASE × KIND × DENSITY for tool blocks. This concept owns only the prose stream that flows around tool blocks. Tool-block writes that reach a prose log (rare; mostly summary lines) still route through `commit_paragraph` per I-1.
- **Composer / input.** `docs/composer-concept.md` owns MODE × KIND × ASSIST for input. The streaming concept is output-only.
- **ThinkingWidget chroma.** `docs/spec_thinking_chroma_gradient.md` owns the reasoning-output gradient. ThinkingWidget renders via a separate widget — not through `_prose_log` — so it is not subject to I-1 / I-2. The `_DimRichLogProxy.write_inline` allowlist exemption documented in I-1 is the only point where reasoning-flow output adjoins this pipeline.
- **Skin palette.** `docs/project_skin_palette_spec.md` owns colour token resolution. Streaming output uses skin tokens but does not own them.

---

## Cross-references

- `docs/concept.md` — tool-block subsystem (sibling concept; convergence model copied from here)
- `docs/composer-concept.md` — input surface (sibling concept; orthogonal pipeline)
- `docs/project_output_pane_spec.md` — `OutputPanel` mount/anchor contract (upstream of `LiveLineWidget`)
- `/home/xush/.hermes/spec_eopd_exactly_once_paragraph_delivery.md` — the implementation spec for I-1 through I-4 (lives outside the repo, under the user's spec tree)

---

## Changelog

- **0.2 (2026-10-17, DRAFT)** — Add proposed AC-1 for compact archive code
  controls at the user's request. The user approves the same-session
  persistence boundary amendment on 2026-10-17. Runtime acceptance remains
  unverified.

- **0.1f (2026-10-13, archive path note)** — Document the existing windowed
  archive path under I-1. No clause additions; no version bump.
- **0.1g (2026-10-13, stream preview note)** — Name the existing preview
  widget `LiveTail` under the I-1 archive path note. User approved the edit on
  2026-10-13. No clause additions; no invariant changes; no version bump.
- **0.1 (2026-05-17)** — initial draft. Frames pipeline + KIND/SHAPE axes + four invariants + failure-mode catalogue (five confirmed, one suspected). Anchors EOPD spec. APPROVED 2026-05-17 after four review passes (5H/7M/6L → 2H/2M/2L → 1H/2M/0L → 0H, with pass-4 MEDs verified false against current code).
- **0.1a (2026-05-17, same-day post-impl sync)** — drift sync after EOPD landed: I-1 allowlist expanded from 1 to actual 7 entries with per-row justifications; I-2 norm clause rewritten around the shipped `_ring_norm` helper (one remaining inline-ISPD-1 asymmetry flagged); FM-2 Resolution downgraded to "Partial" because SCP-2/CSDP-2/heading-dedup paths still gate on `_DUP_BODY_MIN_LEN`; dead `_DUP_BODY_RING_SIZE` constant deleted. No clause additions; no version bump.
- **0.1b (2026-05-17, follow-up close)** — inline ISPD-1 prev-line check unified to `_ring_norm` (drift item 1 closed); the two equivalent `_strip_trailing_emoji_shortcodes(_normalise_trailing_emoji(...))` compositions in `_do_commit` and `_commit_to_log` simplified to `_ring_norm` for consistency. SCP-2 / CSDP-2 / heading-dedup paths (7 sites) migrated off `len(plain) >= _DUP_BODY_MIN_LEN` onto `_is_dedup_candidate(plain)`; FM-2 Resolution upgraded to "Full". `_DUP_BODY_MIN_LEN` constant kept for legacy test imports only. No clause additions; no version bump.
- **0.1d (2026-05-19, FM-7 catalogue addition)** — append-only entry FM-7 ("Wide-width cumulative-prefix tail leak") added to failure-mode catalogue. Documents the SCP-2 tail-vs-full `plain` bug closed by `spec_streaming_dup_wide_width.md` (forward-extension now returns full `plain`; `_write_prose` shrink branch dropped; rewrite via existing `_ring_rewrite`). No clause edits; no invariant changes; no version bump (catalogue is append-only per freeze rules clause 234).
- **0.1c (2026-05-17, TDB-D implementation)** — I-2 ring implementation note updated: `_dup_body_ring` changed from `deque` to `dict[str, None]` ordered-set with `_ring_add`/`_ring_rewrite` helpers (TDB-D/D-4); FIFO eviction now enforced by `_ring_add` rather than `deque(maxlen=)` side-effect; rewrite preserves insertion-order position. D-1: ring check reordered before EOPD-3 ratchet in `commit_paragraph`. D-2: ISPD-2 consolidated at `commit_paragraph` chokepoint; removed from wrappers. D-3: EOPD-3 ratchet extended from `kind=="prose"` to `kind in ("prose","inline")`. D-5: `assert` on ring overflow replaced with hard `_ring_add` invariant. D-6: `_write_prose_inline_emojis` ring check added before `_apply_write_to_log`. D-7: `flush()` resets `_last_prose_idx` and `_injecting_section_blank`. No clause additions; no version bump.
- **0.1e (2026-10-11, D-6 factual correction)** — the D-6 ring check in `_write_prose_inline_emojis` now skips the slot being rewritten (`_ring_norm(plain) != _ring_norm(prev_plain)`). The rewritten line's own norm is always in the ring and emoji-suffix decoration keeps the norm, so the unguarded check dropped every in-place emoji-suffix upgrade. A norm that matches a different ring slot is still blocked as a cross-turn duplicate. No clause additions; no version bump.
