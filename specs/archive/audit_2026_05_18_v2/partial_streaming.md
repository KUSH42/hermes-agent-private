# AUD4-ST — Streaming pipeline audit (post AUD3-ST)

Scope: `response_flow.py`, `inline_prose.py`, `streaming_microcopy.py`, `character_pacer.py`, `services/io.py`, `body_renderers/*` (streaming-adjacent), `_dedup_utils.py`, `tool_blocks/_streaming.py`, `widgets/renderers.py`, `widgets/prose.py`, `widgets/output_panel.py`, `widgets/message_panel.py`.
HEAD: `fc7975c38` (main repo; declared worktree `impl-rsg-inline-ghost` was empty).
Canonical doc: `docs/streaming-concept.md` v0.1c.
Excluded: items already in AUD3-ST H-ST-1..4 / M-ST-1..13 / L-ST-1..8.

---

## HIGH

### H-ST4-1 — I-1 violation: `output_panel.flush_live` calls `write_with_source` directly on a prose log

Location: `hermes_cli/tui/widgets/output_panel.py:519`
```
rl.write_with_source(Text.from_ansi(live._buf), plain)
```
Problem: `rl = msg.current_prose_log()` is a `CopyableRichLog`/`InlineProseLog` — the same target the chokepoint owns. When `engine is None` (engine missing or torn down), this writes directly, bypassing `commit_paragraph`. Concept I-1: "All other call sites must route through it or be on the explicit allowlist." This is neither — and the I-1 AST gate (`test_eopd_single_chokepoint`) only scans `response_flow.py`, `widgets/renderers.py`, `widgets/prose.py` (see `_EOPD_FILES` in `tests/tui/test_invariants.py:7922`), so the bypass is silent. Same target as the chokepoint, no ring/ISPD checks — re-emitting an identical trailing partial after the chokepoint already committed it produces a visible dup.

Fix:
1. Either (a) route through `engine.process_line` even when engine is None (synthesise a transient engine for the partial flush), or (b) widen `_EOPD_FILES` to include `widgets/output_panel.py` and add `flush_live` to `_EOPD_CHOKEPOINT_ALLOWLIST` with an explicit "engine-missing partial recovery; one-shot end-of-turn write, no concurrent producer" justification. Preferred: (a) — keeps the chokepoint contract whole.
2. If (b), document the bypass in concept I-1 as a justified allowlist row.

Test: synthesise an `OutputPanel` with no `_response_engine`, push a partial buffer ending mid-paragraph, call `flush_live` twice (simulating a retry race), assert exactly one paragraph reaches `_log_plains`.

### H-ST4-2 — `_apply_write_to_log` full-rewrite path silently destroys inline ImageSpan lines outside the tail window

Location: `hermes_cli/tui/response_flow.py:1283-1289` (and 1300-1302 for deep-rewrite branch).
```
self._prose_log.clear()
for t, p in zip(self._log_texts, self._log_plains):
    self._prose_log.write_with_source(t, p)
```
Problem: `has_inline_in_tail` (line 1273-1276) only inspects `range(tail_start, self._logical_index)`. If `_inline_lines` contains entries above `tail_start` (older inline-image rows), the else-branch clears the WHOLE prose log and replays every entry via `write_with_source` (not `write_inline`). Older `ImageSpan` rows are silently demoted to text-only — `InlineProseLog._inline_lines` stays empty for those indices and `render_line` falls through to base `RichLog.render_line`. Concept STR2-2: "image-bearing paragraphs are never rewritten" — this is a rewrite that destroys image identity for non-tail entries. Will manifest the moment a long turn has emoji-image rows scrolled into the early window and the tail receives a prefix-extension or NEP-3 update.

Fix: change the `has_inline_in_tail` predicate to `has_inline_anywhere` — `bool(getattr(self._prose_log, "_inline_lines", {}))` — and route to `_rewrite_text_at` whenever any inline row exists in the log, not just the tail.

Test: write 50 prose lines, then a `write_inline` ImageSpan row at idx 5, then 50 more prose lines, then trigger an `_apply_write_to_log(60, new_text)` (e.g. via emoji-suffix re-emit on the tail). Assert `prose_log._inline_lines` still contains key 5 after the rewrite.

### H-ST4-3 — `_pre_engine_lines` is app-global, leaks across messages

Location: `hermes_cli/tui/widgets/renderers.py:543,622-635,637-649` + drain at `widgets/message_panel.py:411-426`.
Problem: `LiveLineWidget` is a single per-app widget (`output_panel.py:356` yields `LiveLineWidget(id="live-line")`). Its `_pre_engine_lines` buffer is never cleared on turn boundary or message switch — only when an engine drains it. If message A buffers lines pre-engine, then message A times out / errors without ever attaching an engine, the buffer survives. The next message B's `MessagePanel.on_mount` drain (`message_panel.py:411-426`) replays A's content into B's engine. Cross-turn / cross-message paragraph leak. Concept FM-1 names the buffer as A's race-recovery mechanism but does not specify per-panel scope.

Fix: clear `_pre_engine_lines` in `OutputPanel.new_message` (or `MessagePanel.on_unmount` of the previous message) BEFORE the next engine attaches. Add an invariant gate that asserts `_pre_engine_lines` is empty at the start of `MessagePanel.on_mount` (after the drain is wired to the *current* engine).

Test: build two `MessagePanel`s, write a chunk to live_line before panel A's engine attaches, abort panel A (no engine attach), mount panel B; assert panel B's `_log_plains` does NOT contain the buffered fragment.

---

## MED

### M-ST4-1 — I-1 gate scope is too narrow: only checks 3 files

Location: `tests/tui/test_invariants.py:7922-7937` (`_EOPD_FILES`, `_EOPD_CHOKEPOINT_ALLOWLIST`), enforced by `test_eopd_single_chokepoint:7969`.
Problem: Concept I-1 says "Only `commit_paragraph` may invoke `write_inline` or `write_with_source` on a prose log." The gate only walks `response_flow.py`, `widgets/renderers.py`, `widgets/prose.py`. A new module that imports `current_prose_log()` and calls `.write_with_source` is invisible to the gate (see H-ST4-1 — already a real example). The gate enforces the local rule "don't add new direct write sites inside the three files" but not the doc rule "no other site writes to a prose log."

Fix: extend gate to walk all of `hermes_cli/tui/**` and resolve `.write_with_source`/`.write_inline` calls whose receiver is named `prose_log`, `_prose_log`, `rl`, `log` (when from `current_prose_log()`), or any `CopyableRichLog`/`InlineProseLog`-typed local. False positives can be silenced with `il-eopd-1-exempt:` justification comments. Update `_EOPD_FILES` to be `_TUI_ROOT.rglob("*.py")`.

Test: synthesise a module `hermes_cli/tui/test_fixtures/_bad_write.py` (or use the existing gate-self-test pattern at `test_invariants.py:6302`) calling `something.write_with_source(t, p)` outside the allowlist; assert the gate flags it.

### M-ST4-2 — `_assert_log_invariant` has duplicate I-3 check (dead code after M-SR-5)

Location: `hermes_cli/tui/response_flow.py:954-973`.
Problem: Lines 954-960 unconditionally warn on I-3 skew (added by M-SR-5). Lines 966-973 do the same check gated on `_DUP_TRACE_ENABLED` and emit a nearly-identical warning (`log_index_violation` vs `I-3 divergence`). The second block is unreachable as a unique signal — it produces a duplicate log line when both are enabled. Confusing for log-grepping (two messages per violation) and dead vocabulary.

Fix: delete lines 966-973. The single unconditional check above already covers I-3 detection.

Test: enable `HERMES_DUP_TRACE=1`, induce an I-3 skew (e.g. `engine._logical_index += 1` without an append), capture logs, assert exactly one `I-3 divergence` line per skew, no `log_index_violation` line.

### M-ST4-3 — `InlineProseLog.on_resize` doesn't call `super().on_resize`; reflow scheduling dead

Location: `hermes_cli/tui/widgets/prose.py:338-367`.
Problem: Concept FM-5 documents this as a "historical" issue with no current visual impact. But the override **never** calls `super().on_resize(event)` — `CopyableRichLog.on_resize` (`renderers.py:147-161`) is the site that schedules `_do_reflow` when the viewport narrows. So for an `InlineProseLog` the reflow path is unreachable from resize today. `_do_reflow` exists in `prose.py:383` and is wired only by call_after_refresh from `renderers.py:161` — which the override starves. The dedup-via-`_replaying=True` path in `prose.py:93,119,138` is dead. FM-5 calls this dead-but-safe; it is dead-and-misleading (the code suggests reflow works).

Fix: choose one — (a) document explicitly in `prose.py:338` docstring that reflow is intentionally disabled (matches FM-5), or (b) wire `super().on_resize(event)` and verify the dedup-during-replay guards work end-to-end. Preferred (a) with a TODO referencing FM-5; promoting to (b) is a separate spec because it reactivates a dormant code path.

Test: assert via AST inspection that `InlineProseLog.on_resize` body either contains `super().on_resize(...)` OR a docstring marker `# FM-5: reflow disabled`. Add an `il-fm-5-disabled` token to gate against silent reactivation without test coverage.

### M-ST4-4 — `_thinking_shimmer` has no error handling on per-char color lookup

Location: `hermes_cli/tui/streaming_microcopy.py:64-77`.
Problem: `_rgb_cached(dim)`/`_rgb_cached(accent)` can raise `ValueError` on a malformed hex string (e.g. a skin token containing `none`, `transparent`, or a CSS var fragment that wasn't resolved). `lerp_color_rgb` on bad input raises. The exception propagates to `microcopy_line` → `_update_microcopy` → tool block, surfacing as a per-frame crash. No try/except, no fallback to dim/accent strings. Microcopy is called from a 60fps tick — one bad colour kills the tick.

Fix: wrap `_rgb_cached + lerp_color_rgb` in a try/except that falls back to a static `style=f"bold {accent}"` per-char on failure; `_log.warning("_thinking_shimmer: rgb parse failed for %r/%r", dim, accent, exc_info=True)`. One-shot warn flag to avoid log spam.

Test: monkeypatch `_rgb_cached` to raise `ValueError`; call `_thinking_shimmer(0.5)`; assert it returns a `Text` instance (not raises) and that the static fallback style is applied.

### M-ST4-5 — CharacterPacer.feed does not protect `on_reveal` callbacks

Location: `hermes_cli/tui/character_pacer.py:70, 73`.
Problem: `flush()` (line 89-94) and `_tick` (line 188-198) wrap `on_reveal(...)` in try/except and track `_reveal_failure_count`. `feed()` calls `on_reveal(chars)` directly at lines 70 and 73 (cps=0 and no-app branches) with no try/except. A throwing reveal callback (e.g. CSS query failure mid-stream) crashes the producer chain. Inconsistent with the rest of the class's failure-bounded contract.

Fix: hoist the existing try/except wrapper from `flush()` into a `_safe_reveal(chars)` helper; call it from feed's two direct-pass-through branches and from flush/tick. Increment `_reveal_failure_count` consistently; stop after 3 failures.

Test: install an `on_reveal` mock that raises on call #2; call `pacer.feed("ab")` twice with cps=0; assert second call is logged via `_log.exception` and `_reveal_failure_count == 1`; third call triggers stop().

### M-ST4-6 — `_pre_engine_lines` cap-drop comment is wrong

Location: `hermes_cli/tui/widgets/renderers.py:626-628`.
```
if len(buf) < self._PRE_ENGINE_CAP:
    buf.append(committed)
# else: cap hit — drop replay candidate; line recovered via replay when engine attaches.
```
Problem: the comment says "line recovered via replay when engine attaches" — but the line is **dropped**, not buffered elsewhere, and the dropped chunks are NOT replayed. The drop is silent (no `_log.warning`). Above 2000 buffered lines the user sees a gap in the rendered output with no diagnostic. Concept FM-1 doesn't allow silent data loss.

Fix: (a) fix the comment to "cap hit — dropping; no recovery — see _log warning"; (b) add one-shot `_log.warning("LiveLineWidget: _pre_engine_lines cap=%d hit; dropping further lines", self._PRE_ENGINE_CAP)` gated on a `_pre_engine_cap_warned` flag.

Test: instantiate `LiveLineWidget` (mock app), patch `_PRE_ENGINE_CAP=3`, feed 5 newlines pre-engine; assert `_pre_engine_lines` has 3 entries and exactly one warning was emitted.

### M-ST4-7 — EOPD-3 ratchet `kind == "inline" and write_fn is None` branch is dead

Location: `hermes_cli/tui/response_flow.py:1064`.
Problem: The only inline call site is `_commit_to_log_inline` (line 1213), which always passes `write_fn=lambda ...`. So `(kind == "inline" and write_fn is None)` is unreachable in current code. The branch exists defensively per H-SR-1 commentary, but no test exercises it and no other code path calls `commit_paragraph(kind="inline", write_fn=None)`. Dead defensive code drifts from production contract.

Fix: either (a) drop the `or (kind == "inline" and write_fn is None)` clause and tighten the comment; or (b) document the defensive contract in the docstring + add a unit test that calls `commit_paragraph(text, plain, kind="inline", write_fn=None)` directly to lock the behavior. Preferred (b).

Test: `engine.commit_paragraph(Text("foo"), "foo", kind="inline")` after a `kind="prose"` commit of `"f"`; assert the ratchet rewrote-in-place (no new entry) — exercises the dead branch.

### M-ST4-8 — `consume_output` outer exception does not reset engine state

Location: `hermes_cli/tui/services/io.py:179-183`.
Problem: An unhandled exception during `engine.feed(chunk)` is caught at line 149-155 (inner try), so the engine survives. But the outer `except Exception: logger.exception ... continue` at 181-183 catches **anything else** — e.g. a torn-down `panel`, `output_queue` corruption, or a state-machine assertion firing inside `process_line` that was promoted past `M-ST-5`'s strict check. After such a crash the consumer keeps running but `engine._state` / `_log_plains` / `_logical_index` may be inconsistent. Subsequent chunks may produce I-3 skews or dups. Concept I-3 calls these soft checks; this path can produce skew with no recovery.

Fix: on outer-except path, attempt `engine.flush()` to drain known state; if that also raises, log and synthesise an end-of-turn None sentinel so the next turn starts clean. Increment a metric `io.consume_output.engine_recovered`.

Test: monkeypatch `engine.feed` to raise `RuntimeError` from outer scope (e.g. before the inner try), enqueue a chunk; assert consumer logs the exception, calls `engine.flush()`, and the next chunk produces a fresh first-chunk-in-turn dispatch.

### M-ST4-9 — `_DimRichLogProxy.write` forwards arbitrary renderables, bypassing chokepoint

Location: `hermes_cli/tui/response_flow.py:633-636`.
```
def write(self, renderable, **kw) -> None:
    # Forwards without dim wrap and without _plain_list update.
    self._log.write(renderable, **kw)
```
Problem: Comment says "Callers that need copy-source MUST use write_with_source instead." But this method exists and is reachable — any caller invoking `proxy.write(rt)` bypasses the chokepoint, the dim wrap, AND `_plain_list` accounting. `ReasoningFlowEngine` is the only consumer; if it ever calls `.write` (vs `.write_with_source`/`.write_inline`), the copy buffer drifts from rendered content. Concept I-1 grants `_DimRichLogProxy.write_inline` an allowlist row (line 7929) but `write` is not allowlisted (because the I-1 gate checks for `write_inline`/`write_with_source` only — not `write`). The bypass is silent.

Fix: either (a) remove `def write` entirely — ReasoningFlowEngine should go through `write_with_source` exclusively; or (b) make it raise `NotImplementedError("use write_with_source")` to fail-loud; or (c) update `_plain_list` here too so the copy buffer stays consistent.

Test: instantiate `_DimRichLogProxy`, call `proxy.write(Text("x"))`, then `proxy.write_with_source(Text("y"), "y")`; assert `_plain_list == ["y"]` regardless — but with current code `_plain_list` excludes "x" so copy buffer is short by one line. Lock the chosen contract.

### M-ST4-10 — `_inline_emit_seen` LRU eviction loses re-emit guard for old paragraphs

Location: `hermes_cli/tui/widgets/prose.py:170-171, 224-225`.
```
if len(self._inline_emit_seen) > 256:
    del self._inline_emit_seen[next(iter(self._inline_emit_seen))]
```
Problem: 256-cap dict-as-LRU is FIFO not LRU (no `move_to_end` on hit). If a long turn has > 256 distinct inline lines, the oldest entries get evicted. A producer that re-emits the 1st line after 300 unique lines later has its Sub-fix B dedup guard fail (line 119) — duplicate inline-image row appended. Less common than concept I-2 ring overflow (64 paragraphs there) but still a real overflow class for image-heavy turns.

Fix: either widen to 1024 with explicit docstring sizing the worst-case turn, or convert to `OrderedDict` + `move_to_end` on hit (true LRU). Concept I-2 says ring is sized for "~50 paragraphs"; 256 is already 5x ring size so probably fine for prose, but inline-images on every paragraph isn't unusual.

Test: write 300 distinct inline lines with unique plain text; then re-emit line #1; assert it's rejected (returns False) — currently it would be appended because line #1's emit_seen entry was evicted.

---

## LOW

### L-ST4-1 — Concept doc references `_commit_with_ring` deprecation but the alias still exists at runtime
Location: `hermes_cli/tui/response_flow.py:1107-1108`. The alias `_commit_with_ring = commit_paragraph` is documented "DEPRECATED" but is still used by `_commit_to_log` (line 1159) and `_commit_to_log_inline` (line 1213). Either complete the rename (replace all call sites with `commit_paragraph`) or drop the "DEPRECATED" marker since this is the canonical internal name.
Fix: rename internal callers to `commit_paragraph`; delete the alias; tighten the IL-stream-2 gate's allowlist accordingly.
Test: AST gate counts `_commit_with_ring` references in `response_flow.py` and asserts 0.

### L-ST4-2 — `_DUP_TRACE_SITES` tuple at module level but only used inside one method
Location: `hermes_cli/tui/response_flow.py:77-86`. Module-level tuple exported via comment "also exported for test assertions" — but no test imports it. Dead doc-only constant if no test consumes it.
Fix: either add a test that imports and asserts each `_dup_trace` site name, or move the tuple inside the engine and drop the "exported" comment.
Test: `from hermes_cli.tui.response_flow import _DUP_TRACE_SITES; assert "prose_main" in _DUP_TRACE_SITES`.

### L-ST4-3 — `streaming_microcopy._GUTTER_STYLE = "dim"` is a literal string token, not a SkinColors reference
Location: `hermes_cli/tui/streaming_microcopy.py:84-89`. Several `_*_STYLE` constants use raw Rich-style strings (`"dim"`, `"bold yellow"`, `"bold #E06C75"`). The DEAD_LEVEL fallback at line 89 is marked `il-tok-1-exempt` but the others are not — they will silently drift if skin tokens change.
Fix: route through `SkinColors` lazily (same pattern as `_thinking_shimmer`); reserve `bold yellow` for accessibility-mode-on terminals where skin is bypassed.
Test: monkeypatch SkinColors to a contrasting palette; assert microcopy's stall suffix style picks up the new palette colour rather than `"bold yellow"`.

### L-ST4-4 — `il-ex-1-exempt: swallow` on three sites in `_drain_chars` without vocabulary keyword
Location: `hermes_cli/tui/widgets/renderers.py:725, 741, 775`. All three say `swallow` — that word is in the IL-8 vocab, but the per-line "why" is missing. Recommendation: add `expected during drain queue empty/idle` or `expected end-of-stream` to each.
Fix: append explanation to each comment so IL-8 specificity gate counts them as well-formed.
Test: IL-8 specificity gate already enforces; widen baseline if needed.

### L-ST4-5 — Concept doc allowlist (7 entries) is out of date vs gate allowlist (8 entries)
Location: `docs/streaming-concept.md:89-99` lists 7 entries; `tests/tui/test_invariants.py:7928-7937` lists 8 (adds `_rewrite_text_at`). Doc drift — concept I-1 table needs row 8.
Fix: append `_rewrite_text_at | widgets/prose.py | H-SR-2 single-entry in-place patch (preserves ImageSpans during rewrite tail-clear avoidance)`. This is a bug-fix-edit allowed during freeze (broken cross-reference).
Test: AST-walk `_EOPD_CHOKEPOINT_ALLOWLIST` and assert each (file, func) pair has a matching row in `streaming-concept.md`.

### L-ST4-6 — `ResponseFlowEngine.flush` clears `_dup_body_ring` at line 2300 AND line 1138
Location: `response_flow.py:1131-1140, 2300`. Two reset paths — one in `_reset_state` (?) at line ~1131-1140 cluster, one in `flush()` at line 2300. Verify both run on every turn boundary; if so the second is redundant.
Fix: trace call graph; collapse duplicate ring-clears into one site or document each site's distinct trigger.
Test: count `_dup_body_ring.clear()` invocations across one turn (instrument with a counter); expect 1, fail if > 1.

### L-ST4-7 — `_handle_turn_abort` swallows `RuntimeError` from a closed loop without log
Location: `hermes_cli/tui/services/io.py:262-279`. `app._event_loop.call_soon_threadsafe` can raise `RuntimeError` on closed loop. The early-return at line 271 guards `None` but not "closed". The `asyncio.QueueFull` branch logs; `RuntimeError` is uncaught and propagates to the worker thread.
Fix: add `except RuntimeError: _log.debug(...)` matching the pattern in `write_output` at line 218.
Test: close `app._event_loop` then call `_handle_turn_abort`; assert no uncaught exception, one debug log.

### L-ST4-8 — `microcopy_line` AGENT branch computes `_thinking_shimmer` twice in narrow-terminal probe path
Location: `hermes_cli/tui/streaming_microcopy.py:308-314`. The probe at line 309 computes a throwaway shimmer; if it overflows width, a static label is returned. Otherwise line 314 recomputes with real elapsed. Minor perf — two passes through `_thinking_shimmer` per tick when narrow. Probe should reuse cached width if invariant.
Fix: cache `_thinking_shimmer` width by `(label_len, len(label))` since the geometry is `len("Thinking…") + 2 + elapsed_chars`. Add a small `lru_cache` on a `_shimmer_width(label_len, elapsed_s)` helper.
Test: bench `microcopy_line` with `width=10` vs `width=200`; assert narrow path probe call count is bounded.

---

## Notes on convergence

Streaming concept's convergence criteria (≤3 MED, 0 HIGH) currently breached: 3 HIGH (H-ST4-1, H-ST4-2, H-ST4-3) + 10 MED. AUD3-ST closed prior issues; this audit finds new ones from gate-scope under-coverage (M-ST4-1), full-rewrite image-loss (H-ST4-2), buffer scope (H-ST4-3), and chokepoint-bypass adjacent files (H-ST4-1). The 14-day clock should not start before these clear.
