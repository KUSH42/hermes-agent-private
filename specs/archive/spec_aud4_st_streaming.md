# Streaming — AUD4-ST Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-ST4-1..3, M-ST4-1..10, L-ST4-1..8 (see `audit_2026_05_18_v2/partial_streaming.md`)
**Test file:** `tests/tui/test_aud4_st_fixes.py`
**Estimated tests:** ~30

---

## Summary

Close the 21 issues AUD4 found in the streaming pipeline after AUD3-ST. The HIGH tier
restores `commit_paragraph` chokepoint discipline (a missed bypass at
`output_panel.flush_live`), prevents the full-rewrite path from silently demoting
`ImageSpan` rows outside the tail window, and scopes the app-global
`_pre_engine_lines` buffer to its owning message. MED+LOW tier widens the I-1 AST
gate to all of `hermes_cli/tui/**`, removes duplicate / dead invariant logging,
hardens `_thinking_shimmer` and `CharacterPacer.feed` against per-frame failures,
ties `_pre_engine_lines` cap-drops to a visible warning, and clears doc / naming
drift. Cites concept doc clauses I-1, I-3 and FM-1, FM-3, FM-5. No new concept
clauses; this is bug-fix-edit territory and respects the freeze through
2026-05-11.

---

## H-ST4-1 — `output_panel.flush_live` bypasses the I-1 chokepoint when engine is None

### Problem

`hermes_cli/tui/widgets/output_panel.py:506-524`:

```python
rl = msg.current_prose_log()
engine = getattr(msg, "_response_engine", None)
if engine is not None:
    engine.process_line(live._buf)
    engine._partial = ""
else:
    plain = _strip_ansi(live._buf)
    if isinstance(rl, CopyableRichLog):
        rl.write_with_source(Text.from_ansi(live._buf), plain)
    else:
        rl.write(Text.from_ansi(live._buf))
```

When `engine is None`, `flush_live` writes directly to the same `CopyableRichLog`
target that `commit_paragraph` owns. Concept I-1 (`docs/streaming-concept.md:85-87`):
"Only `ResponseFlowEngine.commit_paragraph` may invoke `write_inline` or
`write_with_source` on a prose log. All other call sites must route through it or
be on the explicit allowlist." This site is neither. The I-1 AST gate
(`tests/tui/test_invariants.py:7969 test_eopd_single_chokepoint`, scope
`_EOPD_FILES` at line 7922) walks only `response_flow.py`, `widgets/renderers.py`,
`widgets/prose.py`, so the bypass is silent.

Because the write hits the same target with no ring or ISPD checks, an end-of-turn
retry race (two `flush_live` calls back to back when engine attaches mid-flush) can
emit the trailing partial twice. Concept FM-1 (engine-missing race recovery) names
the LiveLineWidget pre-engine buffer as the correct mechanism — not a direct
chokepoint bypass.

### Fix

Route the engine-missing partial through the chokepoint. Replace lines 517-521 with
a one-shot transient engine path: create a `ResponseFlowEngine` bound to `msg`
(matching what `MessagePanel.on_mount` does), call its `process_line(live._buf)`
followed by `flush()`, then drop it. The engine constructor is cheap (no I/O); a
single partial fits in `_pre_engine_lines` semantics. This keeps the chokepoint
contract whole and gives the partial the ring + ISPD checks the rest of the
pipeline relies on.

Alternative (rejected): widening `_EOPD_FILES` and adding `flush_live` to the
allowlist. Rejected because the flush is not a "previously-committed sequence
replay" (the existing allowlist rationale) — it is a fresh write at an unspecified
logical index. Allowlisting it would mask exactly the FM-1 race the chokepoint
exists to absorb.

### Tests (2)

- `test_h_st4_1_flush_live_no_engine_routes_through_chokepoint` — synthesise an
  `OutputPanel` with `msg._response_engine = None`, push a partial buffer ending
  mid-paragraph, call `flush_live`; assert exactly one `commit_paragraph` call
  (patched via `mock.patch.object(ResponseFlowEngine, "commit_paragraph")`) and
  zero direct `rl.write_with_source` calls.
- `test_h_st4_1_flush_live_retry_race_no_dup` — same setup; call `flush_live` twice
  back-to-back with the same partial; assert `len(rl._log_plains)` (or stub
  equivalent) is exactly 1 (ring dedup catches the second emit).

---

## H-ST4-2 — `_apply_write_to_log` full-rewrite path destroys ImageSpans outside tail window

### Problem

`hermes_cli/tui/response_flow.py:1273-1289`:

```python
has_inline_in_tail = any(
    i in getattr(self._prose_log, "_inline_lines", {})
    for i in range(tail_start, self._logical_index)
)
if has_inline_in_tail:
    if hasattr(self._prose_log, "_rewrite_text_at"):
        self._prose_log._rewrite_text_at(logical_index, new_text, new_plain)
    else:
        self._prose_log.write_with_source(new_text, new_plain)
else:
    self._prose_log.clear()
    for t, p in zip(self._log_texts, self._log_plains):
        self._prose_log.write_with_source(t, p)
```

`has_inline_in_tail` inspects only indices `[tail_start, logical_index)`. If
`_inline_lines` holds entries above `tail_start` (older inline-image rows), the
else-branch clears the WHOLE prose log and replays every entry via
`write_with_source` — not `write_inline`. Older `ImageSpan` rows are silently
demoted to text-only: `InlineProseLog._inline_lines` stays empty for those indices
and `render_line` falls through to base `RichLog.render_line`. This manifests the
moment a long turn has emoji-image rows scrolled into the early window and the
tail receives a prefix-extension or NEP-3 update.

Concept STR2-2 / `docs/streaming-concept.md` Sub-fix B: "image-bearing paragraphs
are never rewritten". This branch is a rewrite path that destroys image identity
for non-tail entries.

### Fix

Change the predicate to `has_inline_anywhere`:

```python
has_inline_anywhere = bool(getattr(self._prose_log, "_inline_lines", {}))
if has_inline_anywhere:
    if hasattr(self._prose_log, "_rewrite_text_at"):
        self._prose_log._rewrite_text_at(logical_index, new_text, new_plain)
    else:
        self._prose_log.write_with_source(new_text, new_plain)
else:
    self._prose_log.clear()
    for t, p in zip(self._log_texts, self._log_plains):
        self._prose_log.write_with_source(t, p)
```

Apply the same change to the symmetric deep-rewrite branch at lines 1293-1302 (it
already uses `has_inline_in_full` correctly — verify and leave as-is). The fix is
two replacements of `has_inline_in_tail` → `has_inline_anywhere` and updating its
computation. Cites: I-3 parallel tracking + STR2-2 rewrite ban.

### Tests (2)

- `test_h_st4_2_full_rewrite_preserves_old_inline_lines` — build engine with
  `InlineProseLog` stub; write 50 prose lines; call `write_inline` ImageSpan at
  idx 5; write 50 more prose lines; trigger
  `_apply_write_to_log(60, new_text, new_plain)` (tail-rewrite path); assert
  `prose_log._inline_lines` still contains key 5 after the rewrite.
- `test_h_st4_2_rewrite_uses_rewrite_text_at_when_any_inline_exists` — patch
  `_rewrite_text_at`; commit 40 prose + 1 inline at idx 0 + 40 prose; trigger
  rewrite at idx 75; assert `_rewrite_text_at.call_count == 1` and
  `prose_log.clear.call_count == 0`.

---

## H-ST4-3 — `_pre_engine_lines` is per-`LiveLineWidget` (app-global), leaks across messages

### Problem

`LiveLineWidget` is a single per-app widget yielded by
`output_panel.py:356` (`LiveLineWidget(id="live-line")`). Its `_pre_engine_lines`
buffer (`widgets/renderers.py:543, 622-635`) is reset only by the engine drain
path (`widgets/message_panel.py:411-426`). If message A buffers lines pre-engine,
then aborts without ever attaching an engine, the buffer survives. The next
message B's `MessagePanel.on_mount` drain replays A's content into B's engine —
a cross-turn / cross-message paragraph leak.

Concept FM-1 names the pre-engine buffer as A's race-recovery mechanism but does
not specify per-panel scope. The bug is that the buffer's effective scope (the
LiveLineWidget instance) is wider than the recovery scope (a single message).

### Fix

Clear `_pre_engine_lines` on turn-end / new-message transitions. The cleanest hook
is `OutputPanel.new_message` (the existing method that creates a fresh
`MessagePanel`) — clear before the new `MessagePanel.on_mount` drain runs:

1. In `OutputPanel.new_message` (`widgets/output_panel.py:408`), after line 419
   (`_collect_abandoned_blocks()`) and before line 420 (`panel = MessagePanel(...)`):
   query the live-line widget and call `live._pre_engine_lines.clear()` + reset
   `live._pre_engine_warned = False`.
   Use `NoMatches` exemption with `il-ex-1-exempt: live-line absent in test harnesses`.
2. Add an invariant gate `test_pre_engine_lines_drained_on_engine_attach` in
   `tests/tui/test_invariants.py`: walk `MessagePanel.on_mount` source via AST,
   assert the drain block at lines 411-426 is present AND that `pe_buf.clear()` is
   reached on every code path that reaches the drain.

This addresses FM-1 without changing the buffer's role — it just bounds its
lifetime to one message.

### Tests (2)

- `test_h_st4_3_pre_engine_buffer_cleared_on_new_message` — build two MessagePanel
  stubs sharing one LiveLineWidget; feed a chunk to live_line before A's engine
  attaches; abort A (no engine attach); call `OutputPanel.new_message()` to mount
  B; assert `live._pre_engine_lines == []` BEFORE B's `on_mount` drain runs;
  assert B's `_log_plains` does NOT contain A's fragment.
- `test_h_st4_3_invariant_gate_drain_present` — AST walk `MessagePanel.on_mount`;
  assert presence of the `pe_buf.clear()` call inside the drain branch.

---

## M-ST4-1 — I-1 chokepoint AST gate scope is too narrow

### Problem

`tests/tui/test_invariants.py:7922-7937`:

```python
_EOPD_FILES = [
    _TUI_ROOT / "response_flow.py",
    _TUI_ROOT / "widgets" / "renderers.py",
    _TUI_ROOT / "widgets" / "prose.py",
]
```

The gate enforces the doc rule "no other site writes to a prose log" only for
these 3 files. Concept I-1 (`docs/streaming-concept.md:87`): "All other call sites
must route through it or be on the explicit allowlist." H-ST4-1 is a real example
of a new module reaching `current_prose_log()` and calling `write_with_source`
without the gate noticing.

### Fix

Widen `_EOPD_FILES` to `list(_TUI_ROOT.rglob("*.py"))` (excluding the test
directory). Update `test_eopd_single_chokepoint` (`test_invariants.py:7969`) to
walk all of `hermes_cli/tui/**`. Add an `il-eopd-1-exempt: <reason>` mechanism so
false-positive call sites can be silenced with explicit justification — pattern
copies the existing `il-ex-1-exempt:` shape elsewhere in test_invariants.py.

After widening, run the gate locally; any new violations either get fixed
(preferred) or get `il-eopd-1-exempt:` comments. H-ST4-1's fix above already
removes the `output_panel.py:519` violation, so the gate widening should be clean
on the same PR.

Cites: I-1.

### Tests (2)

- `test_m_st4_1_gate_walks_all_tui_files` — assert
  `len(_EOPD_FILES) >= 50` (sanity check that rglob picked up more than the
  prior 3 entries).
- `test_m_st4_1_gate_self_test_flags_bad_write` — synthesise a Python source
  string with `something.write_with_source(t, p)` at module scope, parse via AST,
  pass it through the gate's helper function, assert it is reported as a
  violation. Mirror the existing self-test pattern at
  `test_invariants.py:6302`.

---

## M-ST4-2 — `_assert_log_invariant` has duplicate I-3 check

### Problem

`hermes_cli/tui/response_flow.py:954-973`:

```python
if len(self._log_texts) != self._logical_index:
    _log.warning(
        "I-3 divergence: site=%s logical_index=%d len_texts=%d", ...
    )
    if self._STRICT_INVARIANT:
        raise AssertionError(...)
if self._DUP_TRACE_ENABLED:
    if len(self._log_texts) != self._logical_index:
        _log.warning(
            "log_index_violation site=%s logical_index=%d len_texts=%d", ...
        )
```

Lines 966-973 do the same skew check gated on `_DUP_TRACE_ENABLED`. The block is
unreachable as a unique signal — when both are enabled, the same violation produces
two log lines with different vocabulary (`I-3 divergence` vs `log_index_violation`).
Confusing for log-grepping; dead vocabulary.

### Fix

Delete lines 966-973 entirely. The unconditional check above already covers I-3
detection; trace gating was an earlier-revision artefact.

Cites: I-3.

### Tests (1)

- `test_m_st4_2_single_i3_warning` — set `HERMES_DUP_TRACE=1` (or directly set
  `engine._DUP_TRACE_ENABLED = True`); append directly to `engine._log_texts`
  (bypass `commit_paragraph`) to induce skew; call `_assert_log_invariant("test")`
  with `_log.warning` patched; assert exactly one `I-3 divergence` warning and
  zero `log_index_violation` warnings.

---

## M-ST4-3 — `InlineProseLog.on_resize` never chains to `super().on_resize`

### Problem

`hermes_cli/tui/widgets/prose.py:338-367` overrides `on_resize` without calling
`super().on_resize(event)`. `CopyableRichLog.on_resize`
(`widgets/renderers.py:147-161`) is the site that schedules `_do_reflow` via
`call_after_refresh`. For an `InlineProseLog`, the reflow path is unreachable
from resize today. The dedup-via-`_replaying=True` guards in `prose.py:93,119,138`
are dead.

Concept FM-5 calls this "historical, no current visual impact" — but the code as
written *suggests* reflow works. The mismatch is misleading.

### Fix

Take the documenting option (FM-5-style intentional disable). Update the docstring
at `prose.py:338`:

```python
def on_resize(self, _event: "events.Resize") -> None:
    """Resize handler.

    FM-5: this override does NOT chain to super().on_resize. CopyableRichLog's
    reflow scheduler is intentionally disabled for InlineProseLog because the
    inline rendering path owns its own _build_paint_plan recompute below.
    Promoting reflow to this widget is a separate spec; see streaming-concept.md
    FM-5 for the failure-mode catalogue entry.
    """
```

Add token `# il-fm-5-disabled-1-exempt` immediately above the method def to gate
silent reactivation. Add an AST invariant gate
`test_m_st4_3_inline_prose_on_resize_disabled` that asserts the method body does
NOT contain `super().on_resize(...)` OR the docstring contains the literal
`FM-5: this override does NOT chain` (either is permitted; reactivation requires
removing both markers + adding the gate exemption + adding test coverage).

Cites: FM-5.

### Tests (1)

- `test_m_st4_3_inline_prose_on_resize_documented_disabled` — AST inspect
  `InlineProseLog.on_resize`; assert (a) no `super().on_resize` call AND
  (b) docstring contains `"FM-5"`.

---

## M-ST4-4 — `_thinking_shimmer` crashes on malformed skin hex

### Problem

`hermes_cli/tui/streaming_microcopy.py:64-77`:

```python
rgb_dim = _rgb_cached(dim)
rgb_accent = _rgb_cached(accent)
...
color = lerp_color_rgb(rgb_dim, rgb_accent, factor)
```

`_rgb_cached` raises `ValueError` on a malformed hex string (CSS var leak,
`none`, `transparent`). `lerp_color_rgb` raises on bad inputs. `_thinking_shimmer`
is on a 60fps tick — one bad colour kills every frame. No try/except.

### Fix

Wrap the two `_rgb_cached` calls + the per-char `lerp_color_rgb` loop in
try/except. On failure, fall back to a static-colour result and one-shot warn:

```python
_thinking_shimmer_warned: bool = False

def _thinking_shimmer(shimmer_phase, elapsed_s, *, colors=None):
    ...
    try:
        rgb_dim = _rgb_cached(dim)
        rgb_accent = _rgb_cached(accent)
    except (ValueError, TypeError) as exc:
        global _thinking_shimmer_warned
        if not _thinking_shimmer_warned:
            _log.warning(
                "_thinking_shimmer: rgb parse failed for dim=%r accent=%r; using static fallback",
                dim, accent, exc_info=True,
            )
            _thinking_shimmer_warned = True
        result = Text(f"{GLYPH_CHEVRON} ", style="dim")
        result.append(label, style=f"bold {accent}")
        elapsed_str = f"  {int(elapsed_s)}s" if elapsed_s >= 1.0 else ""
        result.append(elapsed_str, style="dim")
        return result
    # ... existing loop ...
```

Cites: FM-3 (microcopy must not surface to user as a crash).

### Tests (1)

- `test_m_st4_4_shimmer_falls_back_on_bad_hex` — monkeypatch `_rgb_cached` to
  raise `ValueError`; call `_thinking_shimmer(0.5, 0.0)`; assert (a) returns a
  `Text` instance, (b) `Text.plain` contains "Thinking…", (c) `_log.warning`
  called exactly once even after 3 invocations (one-shot latch).

---

## M-ST4-5 — `CharacterPacer.feed` does not protect `on_reveal`

### Problem

`hermes_cli/tui/character_pacer.py:70, 73`:

```python
self._on_reveal(chars)  # line 70 — no-app branch
...
self._on_reveal(chars)  # line 73 — cps==0 branch
```

`flush()` (line 89-94) and `_tick` (line 188-198) wrap `on_reveal` in try/except
and increment `_reveal_failure_count`. `feed()` does not. Inconsistent failure
contract; a throwing reveal callback crashes the producer chain.

### Fix

Hoist the existing try/except into a private helper:

```python
def _safe_reveal(self, chars: str) -> None:
    try:
        self._on_reveal(chars)
    except Exception:
        _log.exception("CharacterPacer: on_reveal raised")
        self._reveal_failure_count += 1
        if self._reveal_failure_count >= 3:
            self.stop()
    else:
        self._reveal_failure_count = 0
```

Replace direct `self._on_reveal(chars)` calls at lines 70, 73 in `feed`, and at
line 90 in `flush`, and the equivalent call in `_tick`, with `self._safe_reveal(chars)`.
The existing `flush` and `_tick` try/except blocks become redundant; remove the
duplication.

Cites: I-1 (single producer chokepoint — same discipline applies to the reveal
callback boundary).

### Tests (1)

- `test_m_st4_5_feed_safe_reveal` — install `on_reveal` mock that raises on
  call #2; call `pacer.feed("ab")` with `cps=0` twice; assert second call logs
  via `_log.exception` and `_reveal_failure_count == 1`; third failure triggers
  `stop()`.

---

## M-ST4-6 — `_pre_engine_lines` cap-drop is silent

### Problem

`hermes_cli/tui/widgets/renderers.py:626-628`:

```python
if len(buf) < self._PRE_ENGINE_CAP:
    buf.append(committed)
# else: cap hit — drop replay candidate; line recovered via replay when engine attaches.
```

The comment is wrong: the line is *dropped*, not recovered. The drop is silent.
Concept FM-1 doesn't permit silent data loss — the buffer exists to absorb a race,
not to forget data.

### Fix

1. Fix the comment to "cap hit — dropping; no recovery — see _log warning".
2. Add a one-shot warning gated on `_pre_engine_cap_warned`:

```python
if len(buf) < self._PRE_ENGINE_CAP:
    buf.append(committed)
elif not getattr(self, "_pre_engine_cap_warned", False):
    _log.warning(
        "LiveLineWidget: _pre_engine_lines cap=%d hit; dropping further lines",
        self._PRE_ENGINE_CAP,
    )
    self._pre_engine_cap_warned = True
```

Initialise `self._pre_engine_cap_warned = False` in `on_mount` next to
`_pre_engine_warned`.

Cites: FM-1.

### Tests (1)

- `test_m_st4_6_pre_engine_cap_warn_once` — instantiate `LiveLineWidget` (mock app),
  patch `_PRE_ENGINE_CAP = 3`, feed 5 newline-separated chunks pre-engine; assert
  `_pre_engine_lines == 3 entries` and `_log.warning` called exactly once.

---

## M-ST4-7 — `commit_paragraph` EOPD-3 dead `kind=="inline" and write_fn is None` branch

### Problem

`hermes_cli/tui/response_flow.py:1064`:

```python
if (kind == "prose" or (kind == "inline" and write_fn is None)) and self._log_plains:
```

The only inline call site is `_commit_to_log_inline` at line 1213, which always
passes `write_fn=lambda ...`. So `(kind == "inline" and write_fn is None)` is
unreachable in current code. Defensive code with no test coverage drifts from
production contract.

### Fix

Take the lock-the-contract option (b): keep the defensive branch but add a test
that locks the behaviour. Update the comment above line 1064 to read:

```python
# H-SR-1: inline with write_fn=None is the defensive contract for callers that
# bypass the lambda — currently no such call site exists, but the ratchet must
# handle the case to preserve I-3 parity if a future caller appears.
# M-ST4-7: covered by test_m_st4_7_inline_no_write_fn_ratchet.
```

Cites: I-3.

### Tests (1)

- `test_m_st4_7_inline_no_write_fn_ratchet` — commit prose `"f"` via
  `commit_paragraph`; call `engine.commit_paragraph(Text("foo"), "foo", kind="inline")`
  (no `write_fn`); assert the ratchet rewrote-in-place (no new entry; previous
  prose replaced) — exercises the dead branch and locks the defensive contract.

---

## M-ST4-8 — `consume_output` outer except can leave engine in skewed state

### Problem

`hermes_cli/tui/services/io.py:181-183`:

```python
except (SystemExit, KeyboardInterrupt, asyncio.CancelledError):
    raise
except Exception:
    logger.exception("consume_output: chunk dispatch failed; continuing")
    continue
```

An unhandled exception in `engine.feed` is caught at lines 149-155 (inner try) so
the engine survives. But the outer except catches anything else — torn-down panel,
queue corruption, state-machine assertion firing inside `process_line`. After
such a crash the consumer keeps running but `engine._state` / `_log_plains` /
`_logical_index` may be inconsistent — subsequent chunks produce I-3 skews or
dups with no recovery.

### Fix

On outer-except path, attempt `engine.flush()` to drain known state. If that
raises, log and continue:

```python
except Exception:
    logger.exception("consume_output: chunk dispatch failed; attempting engine recovery")
    try:
        msg = panel.current_message
        if msg is not None:
            engine = getattr(msg, "_response_engine", None)
            if engine is not None:
                engine.flush()
    except Exception:
        # Recovery best-effort; next turn starts fresh via flush sentinel
        logger.exception("consume_output: engine.flush during recovery also failed")
    continue
```

Cites: I-3 (recovery must reset parallel-tracking arrays).

### Tests (1)

- `test_m_st4_8_outer_except_invokes_flush` — patch the consumer's chunk
  dispatch (e.g. `panel.live_line.feed`) to raise `RuntimeError` once; enqueue
  a chunk; run one consumer step; assert `engine.flush` was called exactly once
  during the recovery path.

---

## M-ST4-9 — `_DimRichLogProxy.write` silently bypasses chokepoint + plain_list

### Problem

`hermes_cli/tui/response_flow.py:633-636`:

```python
def write(self, renderable, **kw) -> None:
    # Forwards without dim wrap and without _plain_list update.
    self._log.write(renderable, **kw)
```

The method is reachable. Any caller invoking `proxy.write(rt)` bypasses the
chokepoint, the dim wrap, AND `_plain_list` accounting. The I-1 AST gate checks
for `write_inline`/`write_with_source` only — `write` is invisible to it.
`ReasoningFlowEngine` is the only consumer today; if it ever calls `.write` (vs
`.write_with_source`/`.write_inline`), the copy buffer drifts.

### Fix

Fail-loud option (b): make `write` raise `NotImplementedError`:

```python
def write(self, renderable, **kw) -> None:
    raise NotImplementedError(
        "_DimRichLogProxy.write removed — callers must use write_with_source "
        "(I-1 chokepoint discipline). See AUD4-ST M-ST4-9."
    )
```

This converts a silent drift into a hard test failure if a future producer adds
a `.write` call site. Reasoning-flow already routes through `write_with_source`;
no production caller is broken.

Cites: I-1.

### Tests (1)

- `test_m_st4_9_dim_proxy_write_raises` — instantiate `_DimRichLogProxy` with a
  stub log; call `proxy.write(Text("x"))`; assert `NotImplementedError` is raised
  with message containing `"write_with_source"`.

---

## M-ST4-10 — `_inline_emit_seen` FIFO-cap (256) re-emit guard breaks for image-heavy turns

### Problem

`hermes_cli/tui/widgets/prose.py:170-171, 224-225`:

```python
if len(self._inline_emit_seen) > 256:
    del self._inline_emit_seen[next(iter(self._inline_emit_seen))]
```

This is FIFO, not LRU — no `move_to_end` on hit. If a turn has > 256 distinct
inline lines, the oldest entries are evicted. A producer that re-emits the 1st
line after 300 unique lines later has its Sub-fix B dedup guard fail (line 119):
duplicate inline-image row appended.

Concept I-2 ring is sized for ~50 paragraphs; 256 is 5x ring size, which is fine
for prose but not for image-heavy turns where every paragraph is inline.

### Fix

Convert to true LRU via `OrderedDict` + `move_to_end` on hit. Update both
write_inline (line 169) and `_rewrite_inline` (line 223) to:

```python
self._inline_emit_seen[_norm_key] = line_index
self._inline_emit_seen.move_to_end(_norm_key)
if len(self._inline_emit_seen) > 256:
    self._inline_emit_seen.popitem(last=False)
```

Change the type annotation on `__init__` to
`self._inline_emit_seen: OrderedDict[str, int] = OrderedDict()`. Also add a
`move_to_end(_norm_key)` call at the hit site (`prose.py:119`, the dedup
check).

Cites: I-2 (exactly-once).

### Tests (1)

- `test_m_st4_10_inline_emit_seen_lru` — write 300 distinct inline lines via
  `InlineProseLog.write_inline`; touch line #1 (re-access) at line 150 (calls
  the dedup hit path); then continue writing distinct lines to 300; re-emit
  line #1; assert it is rejected (`write_inline` returns `False`); without LRU
  the entry would have been evicted at line ~257.

---

## L-ST4-1 — `_commit_with_ring` alias still alive at 3 internal call sites

### Problem

`hermes_cli/tui/response_flow.py:1108` defines
`_commit_with_ring = commit_paragraph` marked DEPRECATED. But internal callers at
1159, 1191, 1213 still use it. Already partially addressed by AUD3 L-ST-4 but
incomplete.

### Fix

Replace `self._commit_with_ring(...)` at lines 1159, 1191, 1213 with
`self.commit_paragraph(...)`. Preserve the `il-stream-2-exempt` justification
comments. Keep the alias for backwards-compat test imports but mark it
"FOR-TESTS-ONLY":

```python
# L-ST4-1: alias kept for test imports only; production code calls commit_paragraph.
_commit_with_ring = commit_paragraph
```

### Tests (1)

- `test_l_st4_1_no_commit_with_ring_production_calls` — AST walk
  `response_flow.py`; count `Attribute` nodes whose attr is `_commit_with_ring`
  (excluding the alias-assign at line 1108); assert count == 0.

---

## L-ST4-2 — DROPPED (audit issue resolved)

The audit says `_DUP_TRACE_SITES` has no test imports. Verified against HEAD:
`tests/tui/test_response_flow_dup_instrumentation.py:23`,
`tests/tui/test_dup_trace_sites.py:10`, and
`tests/tui/test_aud_k_low_code.py:20` all import it. The audit finding is
incorrect; no change required. **Drop.**

---

## L-ST4-3 — `_GUTTER_STYLE`, `_STALL_STYLE`, `_ERROR_STYLE` are raw Rich-style literals

### Problem

`hermes_cli/tui/streaming_microcopy.py:84-89`:

```python
_GUTTER_STYLE = "dim"
_VALUE_STYLE = ""
_SEP_STYLE = "dim"
_ELAPSED_STYLE = "dim"
_STALL_STYLE = "bold yellow"
_ERROR_STYLE = "bold #E06C75"   # il-tok-1-exempt: DEAD-level fallback constant
```

`_STALL_STYLE = "bold yellow"` and `_GUTTER_STYLE/_SEP_STYLE/_ELAPSED_STYLE = "dim"`
are raw style strings, not `SkinColors` references. `_ERROR_STYLE` has an
`il-tok-1-exempt` justification; the others don't. They silently drift if skin
tokens change.

### Fix

`"dim"` is a Rich semantic style (not a colour token) — it's safe to keep. Add
`il-tok-1-exempt: rich semantic style, not a colour token` comments to
`_GUTTER_STYLE`, `_SEP_STYLE`, `_ELAPSED_STYLE`. For `_STALL_STYLE = "bold yellow"`,
route through `SkinColors.warning` lazily (same lazy-import pattern as
`_thinking_shimmer`):

```python
def _stall_style(colors=None) -> str:
    from hermes_cli.tui.body_renderers import SkinColors
    warning = (colors or SkinColors._fallback()).warning
    return f"bold {warning}"
```

Replace `_STALL_STYLE` references with `_stall_style(colors)`. Delete the
module-level `_STALL_STYLE` constant.

### Tests (1)

- `test_l_st4_3_stall_style_routes_through_skin` — monkeypatch `SkinColors._fallback`
  to return a stub with `.warning = "#FF00FF"`; call `_stall_style(colors=None)`;
  assert returns `"bold #FF00FF"`.

---

## L-ST4-4 — `_drain_chars` IL-8 exemptions say only "swallow"

### Problem

`hermes_cli/tui/widgets/renderers.py:725, 741, 775` — all three
`il-ex-1-exempt: swallow` comments. The word "swallow" passes the IL-8 vocab gate
but the per-line "why" is missing; IL-8 specificity gate is satisfied by vocab,
but the comments are not informative.

### Fix

Append explanation to each:

- line 725 (`asyncio.TimeoutError`): `swallow — drain queue idle timeout, expected during stream pauses`
- line 741 (`asyncio.QueueEmpty`): `swallow — burst-drain inner loop exhausted queue mid-iteration, expected end-of-burst`
- line 775 (`asyncio.QueueEmpty`): `swallow — sync flush() exhausted queue, expected end-of-stream`

### Tests (1)

- `test_l_st4_4_drain_chars_il8_specificity` — AST walk `renderers.py`; for each
  of lines 725, 741, 775, parse the inline comment; assert it contains both
  `swallow` AND one of `idle`, `end-of-burst`, `end-of-stream`.

---

## L-ST4-5 — Concept doc allowlist (7 entries) out of date vs gate (8 entries)

### Problem

`docs/streaming-concept.md:89-99` lists 7 entries. `tests/tui/test_invariants.py:7928-7937`
lists 8 — the gate adds `_rewrite_text_at` (per H-SR-2). Doc drift. Permitted as a
bug-fix-edit during concept-doc freeze (broken cross-reference).

### Fix

Append row 8 to the streaming-concept.md table at line 99:

```
| `_rewrite_text_at` | `hermes_cli/tui/widgets/prose.py` | H-SR-2 single-entry in-place patch — preserves ImageSpans during rewrite (tail-clear avoidance) |
```

Update the "holds **7 entries**" text on line 89 to "holds **8 entries**".

Add an AST gate `test_l_st4_5_doc_allowlist_matches_gate` in
`tests/tui/test_invariants.py` that parses the markdown table in
`streaming-concept.md` and asserts each `(file, func)` pair has a matching row in
`_EOPD_CHOKEPOINT_ALLOWLIST`.

### Tests (1)

- `test_l_st4_5_doc_allowlist_matches_gate` — as described.

---

## L-ST4-6 — `_dup_body_ring.clear()` called from two sites per turn

### Problem

`hermes_cli/tui/response_flow.py:1138` (`_reset_log_state`) and `2300` (`flush`)
both call `_dup_body_ring.clear()`. Per-turn flow: end-of-turn `flush()` clears
the ring; the next turn's `_reset_log_state` (called on engine attach) clears it
again. Redundant; one is enough.

### Fix

Audit which one is the canonical turn-boundary reset. `_reset_log_state` is
called when `_prose_log` is replaced (engine swap / new MessagePanel mount), so
it must reset the ring for correctness. `flush()` is called at end-of-turn; the
ring reset there is a defensive duplicate.

Delete `self._dup_body_ring.clear()` from `flush()` (line 2300). Add a comment
above the `_reset_log_state` site at line 1138:

```python
# L-ST4-6: single ring-reset site. flush() does NOT clear the ring; the next
# engine attach triggers _reset_log_state which is the canonical reset.
self._dup_body_ring.clear()
```

Cites: I-2.

### Tests (1)

- `test_l_st4_6_single_ring_reset_per_turn` — instrument
  `_dup_body_ring.clear` via `mock.patch.object`; run a synthetic turn (feed →
  flush → next turn attach → reset_log_state); assert `clear.call_count == 1`
  after the full cycle (one reset on engine attach, zero on flush).

---

## L-ST4-7 — `_handle_turn_abort` doesn't catch `RuntimeError` from closed loop

### Problem

`hermes_cli/tui/services/io.py:262-279`. `app._event_loop.call_soon_threadsafe`
raises `RuntimeError` on closed loop. The early-return at line 271 guards `None`
but not "closed". `asyncio.QueueFull` is caught; `RuntimeError` propagates to the
worker thread.

### Fix

Mirror the pattern at `write_output` line 218:

```python
try:
    app._event_loop.call_soon_threadsafe(
        app._output_queue.put_nowait, _TURN_ABORT_SENTINEL
    )
except asyncio.QueueFull:  # il-ex-1-swallow: queue full means consumer is backed up
    _log.warning("IOService._handle_turn_abort: queue full, abort sentinel dropped")
except RuntimeError:  # il-ex-1-exempt: closed event loop during teardown; no consumer to reset
    _log.debug("IOService._handle_turn_abort: event loop closed; abort sentinel dropped")
```

### Tests (1)

- `test_l_st4_7_handle_turn_abort_closed_loop` — patch
  `app._event_loop.call_soon_threadsafe` to raise `RuntimeError`; call
  `_handle_turn_abort`; assert no exception propagates and one debug log entry.

---

## L-ST4-8 — `microcopy_line` AGENT narrow path recomputes shimmer twice

### Problem

`hermes_cli/tui/streaming_microcopy.py:307-314`. Probe at line 309 computes a
throwaway `_thinking_shimmer(shimmer_phase, 0.0, ...)`. If it overflows width, a
static label is returned; otherwise line 314 recomputes with real elapsed. Two
shimmer constructions per tick when narrow.

### Fix

The shimmer's geometry is `len("Thinking…") + 2 + elapsed_chars` where
`elapsed_chars` = `len(f"  {int(elapsed_s)}s")` if `elapsed_s >= 1.0` else 0. Use
`cell_len` of a synthesised string rather than constructing a Rich `Text`:

```python
if width is not None:
    from rich.cells import cell_len
    elapsed_chars = len(f"  {int(state.elapsed_s)}s") if state.elapsed_s >= 1.0 else 0
    shimmer_width = cell_len(f"{GLYPH_CHEVRON} Thinking…") + elapsed_chars
    if shimmer_width > width:
        segments = [("thinking…", _VALUE_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)
result = _thinking_shimmer(shimmer_phase, state.elapsed_s, colors=colors)
```

One shimmer construction in the narrow-overflow case (none) and one in the
normal case (the final call).

### Tests (1)

- `test_l_st4_8_no_double_shimmer_in_narrow_probe` — patch `_thinking_shimmer` to
  count calls; call `microcopy_line(state=..., cat=ToolCategory.AGENT, width=10)`;
  assert `_thinking_shimmer.call_count == 0` (overflow → static label) for narrow
  width AND `== 1` for wide width.

---

## Implementation order

1. **H-ST4-1 first** (chokepoint bypass) — biggest user-visible risk; one-file
   change; lands before M-ST4-1 widens the gate (so the gate widening is clean).
2. **H-ST4-2** (full-rewrite ImageSpan loss) — image-heavy turns regress today;
   one-line predicate fix.
3. **H-ST4-3** (pre-engine buffer leak) — adds new invariant gate; depends on
   neither H above.
4. **M-ST4-1** (widen I-1 gate) — must land after H-ST4-1 to avoid red CI.
5. **M-ST4-2 / M-ST4-3 / M-ST4-7 / M-ST4-9 / M-ST4-10** in any order — small
   localized edits with no cross-dep.
6. **M-ST4-4 / M-ST4-5 / M-ST4-6** (defensive try/except + warnings) — group as
   one PR or one commit; all FM-1/FM-3 hardening.
7. **M-ST4-8** (consume_output recovery) — depends on no other; test needs
   careful patching.
8. **LOW** in any order.

---

## Test file layout

```python
# tests/tui/test_aud4_st_fixes.py

class TestHighStreaming:
    # H-ST4-1 (2), H-ST4-2 (2), H-ST4-3 (2)
    ...  # 6 tests
class TestMedStreaming:
    # M-ST4-1 (2), M-ST4-2..M-ST4-10 (1 each, 9)
    ...  # 11 tests
class TestLowStreaming:
    # L-ST4-1 (1), L-ST4-3..L-ST4-8 (1 each, 6) — L-ST4-2 DROPPED
    ...  # 7 tests
# Total: 24 tests + 6 new invariant gate tests (in test_invariants.py
# for M-ST4-1, M-ST4-3, L-ST4-5, etc.) = ~30 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks. No full app
runs unless the widget requires a mounted DOM.

---

## New AST invariant gates

This spec adds the following gates to `tests/tui/test_invariants.py`:

1. **M-ST4-1 gate widening** — `_EOPD_FILES` becomes `list(_TUI_ROOT.rglob("*.py"))`
   minus tests; gate `test_eopd_single_chokepoint` walks them all; supports
   `il-eopd-1-exempt:` justification comments.
2. **M-ST4-3** — `test_m_st4_3_inline_prose_on_resize_documented_disabled`.
3. **H-ST4-3** — `test_pre_engine_lines_drained_on_engine_attach` (AST walk over
   `MessagePanel.on_mount`).
4. **L-ST4-5** — `test_l_st4_5_doc_allowlist_matches_gate` (parses
   `streaming-concept.md` table and cross-checks `_EOPD_CHOKEPOINT_ALLOWLIST`).
5. **L-ST4-4** — `test_l_st4_4_drain_chars_il8_specificity` (assertions on the
   three exempt comments' content).

Each gate has a one-line rationale citing the concept clause it enforces.
