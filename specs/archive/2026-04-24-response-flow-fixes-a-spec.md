# response_flow.py — State Machine Fixes (Spec A)

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** A-1..A-6 from `2026-04-24-response-flow-audit.md`
**Test file:** `tests/tui/test_response_flow_audit_a.py` (new)
**Estimated tests:** 19
**Parent:** `2026-04-24-response-flow-fixes-spec.md` (index)
**Sibling specs:** B (reasoning/proxy), C (classifier routing). Land A → B → C.

---

## Summary

State-machine correctness in `ResponseFlowEngine` (`hermes_cli/tui/response_flow.py`).
Six fixes:

- A-1 re-classify the closing line after IN_INDENTED_CODE / IN_SOURCE_LIKE fall-through (HIGH)
- A-2 `flush()` resets `_state` even when `_math_lines` is empty (MEDIUM — upgraded to HIGH for ReasoningFlowEngine: stale IN_MATH corrupts all future turns, not just the current one)
- A-3 replace `assert self._active_block is not None` with explicit recovery (HIGH)
- A-4 unknown-state fallback logs and falls through to prose (LOW)
- A-5 `flush()` pending_source_line uses the same path as mid-turn prose (MEDIUM)
- A-6 `_pending_source_line` drained inside footnote / citation match branches (MEDIUM)

All changes in `hermes_cli/tui/response_flow.py`. No public API changes.
Touches dispatcher and `flush()` only — leaves `_LineClassifier` and
`_DimRichLogProxy` untouched (siblings B + C handle those).

---

## A-1 — Re-classify the closing line after IN_INDENTED_CODE / IN_SOURCE_LIKE fall-through

### Problem

`response_flow.py:838-849`. When `_dispatch_non_normal_state` returns `False`
(IN_INDENTED_CODE or IN_SOURCE_LIKE block-close fall-through), `process_line`
jumps straight to `_dispatch_prose`. The state has just transitioned to
`NORMAL`, but the closing line is *not* checked against NORMAL-state
classifiers (fence open, indented code, block math, footnote, citation,
inline-code label, source-like). A response like:

```
    line1            (indented code)
    line2            (indented code)
```python              (closes indented block, then falls to prose)
print("x")
```                   (closes nothing — never opened)
```

renders ` ```python ` and ` ``` ` as literal prose; `print("x")` is then
classified as source-like in mid-stream and produces an unrelated source-like
block. Same hazard for IN_SOURCE_LIKE → fence-open transitions.

### Fix

In `process_line`, after a non-NORMAL dispatcher returns `False`, fall back
into the NORMAL-state pipeline for the same line. The state has already been
reset by the caller. Replace L838-849:

```python
def process_line(self, raw: str) -> None:
    if self._state == "NORMAL" and self._mount_media_callback is not None:
        self._scan_media_urls(raw)
    intro_candidate = _is_code_intro_label(raw)
    if self._state != "NORMAL":
        if self._dispatch_non_normal_state(raw):
            return
        # State just fell back to NORMAL on a block close. The closing line
        # itself still needs full NORMAL-state classification — see A-1.
    if self._state == "NORMAL":
        if self._handle_footnote(raw):
            return
        if self._citations_enabled and self._handle_citation_line(raw):
            return
        if self._dispatch_normal_state(raw, intro_candidate):
            return
    self._dispatch_prose(raw, intro_candidate)
```

**Note — `_scan_media_urls` not called for re-classified closing lines:**
`_scan_media_urls` is checked at method entry only when `_state == "NORMAL"`. A
line that enters with a non-NORMAL state, triggers a block close, and is
re-classified by the A-1 path is never scanned for media URLs. This is
pre-existing behaviour preserved by this fix — the original code never scanned
closing lines at all. No test needed; document so future implementers do not
accidentally move the scan inside the NORMAL branch and claim it as a fix.

### Tests (4)

- `test_indented_code_close_into_fence_opens_new_code_block` — feed
  `["    a", "    b", "```python", "x = 1", "```"]`; assert two
  `StreamingCodeBlock` widgets mounted, second has `lang == "python"`, and the
  ` ```python ` line is NOT in `prose_log._plain_lines`.
- `test_indented_code_close_into_block_math_opens_math` — feed
  `["    a", "    b", "$$"]`; assert `engine._state == "IN_MATH"` after final
  line.
- `test_source_like_close_into_fence_opens_code_block` — feed
  `["x = 1", "y = 2", "```bash", "ls", "```"]`; assert second mounted block has
  `lang == "bash"`.
- `test_source_like_close_into_footnote_consumes_footnote` — feed
  `["x = 1", "y = 2", "[^1]: note"]`; assert `engine._footnote_defs == {"1": "note"}`
  and the footnote line is NOT in `prose_log._plain_lines`.

---

## A-2 — `flush()` resets `_state` even when `_math_lines` is empty

### Problem

`response_flow.py:1001`. Guard `if self._state == "IN_MATH" and self._math_lines:`.
If a turn opens `$$` then ends before any math content, `_math_lines` is empty,
the branch is skipped, `_state` stays `IN_MATH`. For `ResponseFlowEngine` the
engine is per-turn so this leaks into nothing; for `ReasoningFlowEngine`
instances the engine outlives the turn and the next turn's NORMAL-state
detection breaks.

### Fix

```python
if self._state == "IN_MATH":
    if self._math_lines:
        self._flush_math_block("\n".join(self._math_lines))
    self._math_lines = []
    self._math_env = ""
    self._state = "NORMAL"
```

### Tests (2)

- `test_flush_in_math_with_empty_buffer_resets_state` — set `engine._state = "IN_MATH"`,
  leave `_math_lines = []`, call `engine.flush()`; assert `engine._state == "NORMAL"`
  and `_flush_math_block` was NOT called.
- `test_flush_in_math_with_lines_renders_then_resets` — set `_state = "IN_MATH"`,
  `_math_lines = ["x = y"]`, mock `_flush_math_block`, call `flush()`; assert
  `_flush_math_block` called once with `"x = y"` and `_state == "NORMAL"`.

---

## A-3 — Replace `assert self._active_block is not None` with recovery

### Problem

`response_flow.py:752, 757, 762, 770, 776`. Five `assert` guards on
`_active_block` access. Stripped under `python -O`; subsequent
`.complete(...)` / `.append_line(...)` raises `AttributeError` and kills the
streaming pipeline mid-turn. Asserts also crash in dev rather than recovering
from a state-machine inconsistency.

### Fix

In `_dispatch_non_normal_state`, replace each `assert` with explicit recovery
that drops back to NORMAL and lets the line render as prose:

```python
def _dispatch_non_normal_state(self, raw: str) -> bool:
    if self._state == "IN_CODE":
        if self._active_block is None:
            self._state = "NORMAL"
            return False  # re-classify via A-1 path
        if self._clf.is_fence_close(raw, self._fence_char, self._fence_depth):
            self._active_block.complete(self._skin_vars)
            self._active_block = None
            self._state = "NORMAL"
            return True
        self._active_block.append_line(raw)
        return True

    if self._state == "IN_INDENTED_CODE":
        if self._active_block is None:
            self._state = "NORMAL"
            return False
        if raw == "":
            self._active_block.append_line("")
            return True
        indent_m = _INDENTED_CODE_RE.match(raw)
        if indent_m:
            self._active_block.append_line(indent_m.group(1))
            return True
        self._active_block.complete(self._skin_vars)
        self._active_block = None
        self._state = "NORMAL"
        return False

    if self._state == "IN_SOURCE_LIKE":
        if self._active_block is None:
            self._state = "NORMAL"
            return False
        if _looks_like_source_line(raw):
            self._active_block.append_line(raw)
            return True
        self._active_block.complete(self._skin_vars)
        self._active_block = None
        self._state = "NORMAL"
        return False

    if self._state == "IN_MATH":
        stripped = raw.strip()
        if _BLOCK_MATH_CLOSE_RE.match(stripped):
            self._flush_math_block("\n".join(self._math_lines))
            self._math_lines = []
            self._math_env = ""
            self._state = "NORMAL"
        else:
            self._math_lines.append(raw)
        return True

    return self._handle_unknown_state(raw)  # see A-4
```

The `return False` on `_active_block is None` relies on A-1 having landed —
the caller will re-classify via the NORMAL path.

### Tests (4)

- `test_in_code_with_none_active_block_recovers_to_normal` — set
  `_state = "IN_CODE"`, `_active_block = None`, call `process_line("hello")`;
  assert no exception, `_state == "NORMAL"`, line rendered as prose.
- `test_in_indented_code_with_none_active_block_recovers` — same setup, state
  `IN_INDENTED_CODE`.
- `test_in_source_like_with_none_active_block_recovers` — same setup, state
  `IN_SOURCE_LIKE`.
- `test_dispatch_non_normal_state_survives_O_mode_subprocess` — use
  `subprocess.run([sys.executable, "-O", "-c", SCRIPT], check=True)` where
  `SCRIPT` constructs a minimal fake-panel engine, sets `_state="IN_CODE"` and
  `_active_block=None`, calls `engine.process_line("x")`, and exits 0 if no
  `AttributeError` fires. A pytest-internal invocation cannot exercise `-O`
  because the running process has already resolved asserts; a subprocess is
  required. The test pins "module survives `-O` without AttributeError", not
  the removal of asserts per se (which is verified by the three recovery tests
  above).

---

## A-4 — Unknown-state fallback logs and falls through to prose

### Problem

`response_flow.py:796`. Unknown `_state` returns `True` ("consume safely"),
silently dropping the line. A future state added without dispatcher coverage
loses output with no signal.

### Fix

Extract a helper called from the new dispatcher tail:

```python
def _handle_unknown_state(self, raw: str) -> bool:
    """Recover from an unknown _state. Logs once and falls through to prose."""
    try:
        self._panel.app.log.warning(
            f"response_flow: unknown _state={self._state!r}; resetting to NORMAL"
        )
    except Exception:
        pass
    self._state = "NORMAL"
    self._active_block = None
    # Companion fields (_math_lines, _math_env, _pending_source_line) are NOT
    # reset here — flush() is the authoritative cleanup path and will drain them
    # at EOT. Resetting mid-turn risks swallowing partially-emitted math or
    # pending prose that arrived before the unknown state was entered.
    return False  # caller falls through to NORMAL classification + prose
```

### Tests (1)

- `test_unknown_state_resets_to_normal_and_renders_prose` — set
  `_state = "BOGUS"`, inject a fake `panel.app.log` with a `warning` spy,
  call `process_line("hello")`; then call `engine.flush()` to drain any
  `_block_buf` buffering; assert (a) `_state == "NORMAL"`, (b)
  `_active_block is None`, (c) `log.warning` was called with a message
  containing `"BOGUS"` (pins that the warning IS emitted, not just silenced),
  and (d) `prose_log.write_with_source` was called with text containing
  `"hello"`. Calling `flush()` before asserting (d) is required because
  `_block_buf.process_line("hello")` may buffer the line for setext lookahead
  and not emit immediately.

---

## A-5 — `flush()` pending_source_line uses the same path as `_dispatch_prose`

### Problem

`response_flow.py:1014-1028`. When `flush()` resolves a leftover
`_pending_source_line`, it writes through `self._prose_log.write_with_source(...)`
directly, bypassing `_write_prose_inline_emojis` (inline image spans) and
`_commit_prose_line` (numbered-line `InlineCodeFence` detection). The same line
mid-turn would route through both. End-of-turn output diverges from mid-turn
output for the same content.

### Fix

Factor out a helper used by both sites and call it from `flush()`.

Helper lives on the engine class. `Text`, `_strip_ansi`, `_normalize_ansi_for_render`,
`_is_horizontal_rule` are already module-scoped in `response_flow.py`;
`apply_block_line` / `apply_inline_markdown` keep the function-local import
pattern established by `_dispatch_prose`.

`_emit_prose_line` intentionally omits `_apply_inline_math` —
pending source lines are code-shaped text, not prose math; and the pre-A-5
`flush()` path also skipped math processing for them. The omission is deliberate.

```python
def _emit_prose_line(self, raw: str) -> None:
    """Render one already-resolved prose line through the full inline pipeline."""
    from agent.rich_output import apply_block_line, apply_inline_markdown
    block_result = self._block_buf.process_line(raw)
    if block_result is None:
        return
    if _is_horizontal_rule(block_result):
        self._emit_rule()
        return
    block_ansi = apply_block_line(block_result)
    inline_ansi = apply_inline_markdown(block_ansi)
    self._sync_prose_log()
    plain = _strip_ansi(inline_ansi)
    rich_text = Text.from_ansi(_normalize_ansi_for_render(inline_ansi))
    if not self._write_prose_inline_emojis(rich_text, plain):
        self._commit_prose_line(inline_ansi, plain)
    else:
        self._flush_code_fence_buffer()
```

In `flush()`, replace the L1014-1028 inline write with the block below. The
`_flush_block_buf()` call **before** `_emit_prose_line` is required to drain
any `_block_buf` state left by the `process_line(_partial)` step earlier in
`flush()`. Without it, a setext-buffered partial line contaminates
`_emit_prose_line`'s `_block_buf.process_line(pending)` call: the buffered
partial line is returned and emitted via the emoji path, while the pending
source line is buffered and later drained by the trailing `_flush_block_buf()`
via `_commit_prose_line` — bypassing emoji detection (see R-18).

```python
# Drain any _block_buf state from process_line(_partial) above so
# _emit_prose_line starts with an empty buffer.
self._flush_block_buf()
if self._pending_source_line is not None:
    pending = self._pending_source_line
    self._pending_source_line = None
    self._emit_prose_line(pending)
```

The leading `_flush_block_buf()` is placed immediately before the pending-
source block; the trailing `_flush_block_buf()` that already follows it in
`flush()` remains unchanged and handles any state `_emit_prose_line` itself
may have buffered.

`_dispatch_prose` is NOT refactored to call `_emit_prose_line` in this spec —
it has additional state to manage that `_emit_prose_line` deliberately omits:

- **`_list_cont_indent`** — `_dispatch_prose` clears/sets this based on whether
  the emitted line is a list item or non-indented prose. `_emit_prose_line` does
  NOT update it. For the `flush()` call site this is fine (turn is ending). For
  the mid-turn `_drain_pending_source()` call site, a stale `_list_cont_indent`
  can persist until the next `_dispatch_prose` call, which will clear it on the
  first non-indented non-list line. In practice the pending source line itself
  is non-indented (it passed `_looks_like_source_line`), so the stale indent
  affects at most one or two subsequent prose lines. Acceptable; documented here
  so it is not accidentally "fixed" without acknowledging the change.
- **`_pending_code_intro`** — `_dispatch_prose` sets this via
  `intro_candidate or _is_code_intro_label(plain)`. `_emit_prose_line` does not.
  Source lines are unlikely to be code-intro labels, so this is a no-op edge
  case. Acceptable as-is.

One test below pins the `_list_cont_indent` non-clearing so that if a future
change modifies this behaviour, it is explicit.

**Behavior change — `_prose_callback` now fires for EOT pending source lines:**
`_emit_prose_line` routes through `_commit_prose_line` → `_write_prose` →
`_prose_callback`. The current `flush()` path writes directly via
`_prose_log.write_with_source`, bypassing `_prose_callback`. After A-5, the
callback fires for any pending source line resolved at turn-end. This is a bug
fix (callback was meant to fire for all prose) but is an unacknowledged change
in the current code. One test below pins this so a future refactor cannot
silently drop it.

### Tests (6)

- `test_flush_pending_source_line_runs_inline_emoji_path` — set up:
  monkeypatch `engine._emoji_registry` to a fake with `.get("smile")` returning
  a stub with `path=Path("/tmp/x.png")`, `cell_width=2`, `cell_height=1`;
  monkeypatch `engine._has_image_support` to `lambda: True`; use a prose_log
  fake that records `write_inline(spans)` calls; set
  `_pending_source_line = "hi :smile:"`, call `flush()`; assert
  `prose_log.write_inline` was called and `prose_log.write_with_source` was NOT
  called for the pending line. Without monkeypatching `_emoji_registry` and
  `_has_image_support`, `_write_prose_inline_emojis` returns False and falls
  back to `_commit_prose_line` → `write_with_source`; the test would fail for
  the wrong reason.
- `test_flush_pending_source_line_runs_numbered_code_buffer` — pre-populate
  `_code_fence_buffer = ["  1| existing"]`, set `_pending_source_line = "  2| new"`,
  call `flush()`; assert an `InlineCodeFence` widget was mounted with both lines.
- `test_flush_pending_source_line_fires_prose_callback` — mock
  `engine._block_buf.process_line` to return its input unchanged (forcing
  immediate emit, bypassing setext buffering), set
  `_pending_source_line = "hello"`, assign `engine._prose_callback = MagicMock()`,
  call `flush()`; assert `_prose_callback` was called once with a string
  containing `"hello"`. Mocking `_block_buf.process_line` is required: if the
  buffer defers "hello" for setext lookahead, the callback fires via
  `_flush_block_buf()` instead of via `_emit_prose_line` — the test would pass
  green while the stated fix is undone.
- `test_emit_prose_line_does_not_clear_list_cont_indent` — set
  `engine._list_cont_indent = "  "` and `engine._pending_source_line = "x = 1"`,
  call `engine.flush()`; assert `engine._list_cont_indent == "  "` after. Pins
  that `_emit_prose_line` deliberately leaves list continuation indent untouched
  (see notes above). If a future change adds list-indent management to the
  helper, this test will fail and the change will be explicit.
- `test_mid_turn_drain_does_not_clear_list_cont_indent` — set
  `engine._list_cont_indent = "  "` and `engine._pending_source_line = "x = 1"`,
  then call `engine.process_line("[^1]: note")` (footnote arrives mid-turn,
  triggering `_drain_pending_source()` from inside `process_line`); assert
  `engine._list_cont_indent == "  "` after (stale indent was NOT cleared by the
  drain). Then call `engine.process_line("plain prose")` and assert
  `engine._list_cont_indent == ""` (normal `_dispatch_prose` clears it on the
  next non-list non-indented line). This pins the mid-turn contract: stale indent
  persists until the next `_dispatch_prose` call, not until EOT. Distinct from
  the preceding test which exercises only the `flush()` path.
- `test_flush_pending_source_with_partial_setext_candidate_does_not_misroute_emoji`
  — guard for R-18: stub `engine._block_buf.process_line` with a side-effect
  that returns `None` on the first call (simulating setext buffering of
  `_partial`) and returns its argument unchanged on all subsequent calls; set
  `engine._partial = "Heading"` and `engine._pending_source_line = "hi :smile:"`;
  monkeypatch emoji registry and `_has_image_support` as in test 1; set prose_log
  fake with `write_inline` recorder; call `engine.flush()`; assert (a)
  `prose_log.write_inline` was called with spans whose plain text contains
  `"smile"` (pending source line went through emoji path) and (b) "Heading" was
  also emitted (via `_write_prose` or `write_with_source`). Without the
  `_flush_block_buf()` drain added by this fix, `write_inline` would be called
  with "Heading"'s spans instead, and the pending source line would be silently
  emitted without emoji.

---

## A-6 — `_pending_source_line` drained before footnote / citation handlers

### Problem

`response_flow.py:838-844`. When `_pending_source_line` is set (a single
source-looking line awaiting confirmation by the next line), the next
NORMAL-state line is checked for footnotes / citations *before*
`_dispatch_normal_state`. If that next line is a footnote def or
`[CITE:...]`, it is consumed; the pending source line is not flushed back into
the prose stream until end-of-turn, where it appears AFTER the footnote
section.

### Fix

Add a drain helper and call it **inside the footnote/citation match branch,
before `return`**. Do NOT place it unconditionally at the top of the
NORMAL-state block — that would zero `_pending_source_line` before
`_dispatch_normal_state` runs its lookahead, preventing two consecutive
source-like lines from forming an `IN_SOURCE_LIKE` block.

```python
def _drain_pending_source(self) -> None:
    """Flush any held _pending_source_line as prose. Idempotent."""
    if self._pending_source_line is None:
        return
    pending = self._pending_source_line
    self._pending_source_line = None
    self._emit_prose_line(pending)  # from A-5
```

In `process_line`, after the non-NORMAL branch (and the A-1 fall-through):

```python
if self._state == "NORMAL":
    if self._handle_footnote(raw) or (
        self._citations_enabled and self._handle_citation_line(raw)
    ):
        # Handler consumed the footnote/citation. Drain any held pending
        # source line NOW (after the handler, before return) so it appears
        # in prose BEFORE the footnote footer that flush() renders later.
        # Must be inside this branch — draining unconditionally here would
        # clear _pending_source_line before _dispatch_normal_state's
        # source-like lookahead, breaking IN_SOURCE_LIKE detection.
        self._drain_pending_source()
        return
    if self._dispatch_normal_state(raw, intro_candidate):
        return
```

Drain fires AFTER the handler returns True, so the footnote/citation is
already collected before the source line is emitted. Since footnote/citation
rendering is deferred to `flush()`, the output order in `_plain_lines` is
still: source-line → tail prose → footnote footer.

If the same line is *not* a footnote/citation, `_dispatch_normal_state`
already drains pending via its `if self._pending_source_line is not None:`
branch — no change needed there.

**Behaviour change — `_prose_callback` now fires mid-turn for footnote/citation-displaced source lines:**
`_drain_pending_source()` calls `_emit_prose_line(pending)` →
`_commit_prose_line` → `_write_prose` → `_prose_callback`. Pre-A-6, the
pending source line's callback fired at EOT via `flush()._flush_block_buf()`.
Post-A-6, it fires inside `process_line` when the displacing handler is a
footnote or citation. The footnote/citation itself is still rendered later by
`flush()._render_footnote_section()`, so the callback fires BEFORE the
footnote section is rendered — consistent with how normal mid-turn prose
lines fire before the footnote footer. No new test required: test 3 in A-5
(`test_flush_pending_source_line_fires_prose_callback`) covers the EOT path;
the mid-turn path is exercised by `test_mid_turn_drain_does_not_clear_list_cont_indent`
(A-5 test 5), which calls `process_line("[^1]: note")` with a live
`_pending_source_line`.

### Behavior table

| Line N (pending state)              | Line N+1                  | Result                                                                   |
|-------------------------------------|---------------------------|--------------------------------------------------------------------------|
| `x = 1` (held as pending)           | `y = 2` (source)          | Both go into `IN_SOURCE_LIKE` block (existing behaviour, unchanged)      |
| `x = 1` (held as pending)           | `regular prose`           | `x = 1` flushed as prose, then `regular prose` rendered (existing)       |
| `x = 1` (held as pending)           | `[^1]: note`              | **NEW:** `x = 1` flushed as prose, footnote collected silently           |
| `x = 1` (held as pending)           | `[CITE:1 ... — http://x]` (em dash U+2014) | **NEW:** `x = 1` flushed as prose, citation collected silently |

### Tests (2)

- `test_pending_source_then_footnote_emits_source_before_footer` — feed
  `["x = 1", "[^1]: note", "tail"]`, then `flush()`; assert relative order:
  `next(i for i, l in enumerate(plain_lines) if "x = 1" in l) < next(i for i, l in enumerate(plain_lines) if "─" in l)`.
  Use substring containment for both sides — exact equality couples the test to
  markdown pipeline whitespace/formatting that A-6 is not responsible for.
- `test_pending_source_then_citation_emits_source_before_sources_bar` — feed
  `["x = 1", "[CITE:1 Title — http://x]", "tail"]` (use literal em dash
  U+2014 — `_CITE_RE` at response_flow.py:85 matches `—`, not ASCII `-`
  or en dash `–`; copy-paste substitution will cause the regex to silently
  miss the citation), `flush()`; assert `"x = 1"` substring appears in
  `_plain_lines` before SourcesBar mount, and `engine._cite_entries` has entry
  for key 1.

---

## Implementation order

1. **A-3** — `assert` → recovery. Land first: removes the `assert` crashes
   so the codebase is stable while A-1 is not yet in place. Pre-A-1, the
   new `return False` paths still fall through to `_dispatch_prose` (the old
   behaviour), so no regression.
2. **A-1** — re-classify after non-NORMAL fall-through. Activates the
   re-classification path that A-3's `return False` recovery relies on for
   correctness. A-1 depends on A-3 being in place so that recovery `return False`
   has a NORMAL-state handler to land in.
3. **A-4** — unknown state fallback. Independent of A-1/A-3 but touches the
   same dispatcher; land together to minimise churn.
4. **A-2** — IN_MATH flush state reset. Fully independent; small.
5. **A-5** — extract `_emit_prose_line`; `flush()` pending source uses it.
6. **A-6** — `_drain_pending_source` helper, called inside footnote/citation
   branch. Depends on A-5's helper. **Implementation note:** A-6 rewrites
   A-1's two separate footnote/citation `if` branches into a single
   `or`-joined branch to share the `_drain_pending_source()` call. A-6 must
   *edit* A-1's block rather than append to it — landing A-6 as a pure
   addition would result in drain firing in only one of the two branches.

---

## Test file layout

```python
# tests/tui/test_response_flow_audit_a.py

class TestA1NonNormalFallThrough: ...    # 4 tests
class TestA2InMathFlushReset: ...        # 2 tests
class TestA3ActiveBlockRecovery: ...     # 4 tests
class TestA4UnknownState: ...            # 1 test
class TestA5FlushPendingSourceLine: ...  # 6 tests (incl. prose_callback pin + list_cont_indent pin + R-18 cross-contamination guard)
class TestA6PendingSourceVsFootnote: ... # 2 tests
# Total: 19 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / mock CopyableRichLog
fakes. No full app runs.

Per `.claude/CLAUDE.md`: never run `python -m pytest tests/tui/`. Verify with:

```
pytest tests/tui/test_response_flow_audit_a.py -x
pytest tests/tui/test_response_flow.py tests/tui/test_response_flow_refactor.py \
       tests/tui/test_response_flow_chunk.py tests/tui/test_response_flow_parser.py -x
```

The second command catches regressions in existing dispatcher and flush coverage.

---

## Review findings

### R-1: A-3 test 4 — `-O` mode test invocation pattern is underspecified
**Severity:** LOW
**Location in spec:** A-3 Tests, bullet 4 (`test_dispatch_non_normal_state_compiles_under_O_mode`)
**Problem:** Spec says "run a small process_line round-trip with `python -O -c '...'`; assert exit code 0." pytest itself cannot be invoked under `-O` from within a single test because asserts in the running test process are already resolved. An implementer may mistakenly try `@pytest.mark.parametrize` or `python -O -m pytest`, neither of which exercise `response_flow.py` under `-O` properly. Spec must explicitly say the test uses `subprocess.run([sys.executable, "-O", "-c", "<importable script>"], check=True)`.

Also: since A-3's fix replaces asserts with explicit `if self._active_block is None:` recovery, the production code no longer depends on `-O` behaviour at all. The test now only pins "module import + dispatcher call survives `-O`" — which is a thin regression guard but not what the test name suggests. Name drift worth calling out.

**Suggested fix:** Change test body description to: "subprocess.run([sys.executable, '-O', '-c', SCRIPT], check=True) where SCRIPT constructs a _FakeInput/mock-panel engine, sets `_state='IN_CODE'` and `_active_block=None`, calls `engine.process_line('x')`, and exits 0 if no AttributeError fires." Rename to `test_dispatch_non_normal_state_survives_O_mode_subprocess` so intent is unambiguous.

### R-2: A-4 test is too weak — does not pin the log-and-recover behaviour
**Severity:** MEDIUM
**Location in spec:** A-4 Tests (`test_unknown_state_resets_to_normal_and_renders_prose`)
**Problem:** The test asserts `_state == "NORMAL"`, `_active_block is None`, and `prose_log.write_with_source` was called. But an implementer could replace `_handle_unknown_state` with a silent `self._state = "NORMAL"; return False` (no log call, no `_active_block = None` reset) and this test would still pass. The whole point of A-4 (per the audit rationale: "output goes missing with no signal") is that the warning IS logged — the test does not pin that.

Also: `prose_log.write_with_source` may NOT be called during `process_line("hello")` if `StreamingBlockBuffer.process_line("hello")` buffers the line pending setext/table lookahead. The test setup must either call `engine.flush()` afterward to drain, or use a line that _block_buf emits immediately (e.g., an empty line or a confirmed-immediate path), otherwise the assertion is flaky.

**Suggested fix:** (a) Inject a fake `panel.app.log` and assert `.warning` was called with a message containing `"BOGUS"`. (b) Call `engine.flush()` before asserting `write_with_source`, OR document in the test body why the chosen line is guaranteed to emit without buffering.

### R-3: A-5 test 1 — missing emoji-registry / graphics-cap setup
**Severity:** MEDIUM
**Location in spec:** A-5 Tests, bullet 1 (`test_flush_pending_source_line_runs_inline_emoji_path`)
**Problem:** `_write_prose_inline_emojis` early-returns `False` unless ALL of: `_emoji_registry is not None`, `_emoji_images_enabled`, `_has_image_support()` True, and `hasattr(prose_log, "write_inline")` (response_flow.py:957-964). The spec says "register a `:smile:` emoji, call `flush()`; assert `prose_log.write_inline` was called" — but gives no guidance on how to set up the registry or stub `_has_image_support`. Naive implementation will see `registry is None` → return False → fall back to `_commit_prose_line` → `write_with_source`, not `write_inline`. Test would fail for the wrong reason.

**Suggested fix:** Spec out the setup explicitly: "monkeypatch `engine._emoji_registry` to a fake with `.get('smile')` returning a stub with `path=Path('/tmp/x.png'), cell_width=2, cell_height=1`; monkeypatch `engine._has_image_support` to `lambda: True`; use a prose_log fake with `write_inline(spans)` method recording calls." Without this, the test is not implementable as written.

### R-4: A-6 test 1 — `plain_lines.index("x = 1")` assumes exact preservation through block buffer + markdown pipeline
**Severity:** LOW
**Location in spec:** A-6 Tests, bullet 1 (`test_pending_source_then_footnote_emits_source_before_footer`)
**Problem:** `_emit_prose_line("x = 1")` routes through `_block_buf.process_line` → `apply_block_line` → `apply_inline_markdown` → `_strip_ansi`. The plain output usually equals the input for simple expressions, but is not guaranteed — any future change to the markdown pipeline (e.g., trimming trailing whitespace, normalising spaces) would break `.index("x = 1")` exact match. The `next(i for i, l in enumerate(plain_lines) if "─" in l)` is already defensive (substring); the pending-line assertion should match.

**Suggested fix:** Replace `plain_lines.index("x = 1")` with `next(i for i, l in enumerate(plain_lines) if "x = 1" in l)`. Symmetric with the separator assertion. Keeps the ordering guarantee without coupling to an exact formatting invariant that A-6 is not responsible for.

### R-5: A-5 test 3 — `_block_buf` buffering can defer the callback until `_flush_block_buf`, making "called once" fragile
**Severity:** LOW
**Location in spec:** A-5 Tests, bullet 3 (`test_flush_pending_source_line_fires_prose_callback`)
**Problem:** If `_block_buf.process_line("hello")` buffers (setext lookahead for a potential H1/H2 underline), `_emit_prose_line` returns early without calling `_commit_prose_line` → no callback fires from the A-5 path. Later in `flush()`, `_flush_block_buf()` drains "hello" through `_commit_prose_line` → `_write_prose` → callback fires. Net: callback IS called once — but from the `_flush_block_buf` path, NOT from `_emit_prose_line`. The test would pass but would not actually prove A-5's claim that "`_emit_prose_line` routes through `_write_prose` → `_prose_callback`".

A future regression could revert `_emit_prose_line` to the old `write_with_source`-direct path, and the callback would still fire via `_flush_block_buf` for most inputs — test would still pass green while the stated fix is undone.

**Suggested fix:** Either (a) pin the path by mocking `_block_buf.process_line` to return the input unchanged (force immediate emit), or (b) assert that the callback fires BEFORE `_flush_block_buf` is called (ordering spy). Option (a) is simpler and keeps the test as a true pin of A-5's behaviour.

### R-6: Implementation-order rationale for A-3-before-A-1 is inverted
**Severity:** LOW
**Location in spec:** "Implementation order" section, step 1 ("A-3 — `assert` → recovery. Pre-req for A-1's `return False` recovery path landing safely under `-O`.")
**Problem:** The stated dependency is confused. A-1 is the re-classification fix in `process_line`; it does not itself use `return False` under `-O`. A-3 is the fix that introduces `return False` on `_active_block is None` recovery, relying on A-1's re-classification to then do the right thing. The correct phrasing is: "A-3 introduces `return False` recovery paths that depend on A-1's re-classification to not silently drop the closing line. Land A-3 first OR A-1 first — interim state is safe either way because pre-A-3 uses asserts and pre-A-1 falls through to `_dispatch_prose` as before."

**Suggested fix:** Rewrite step 1 and step 2 rationale: "A-3 first — replace asserts with recovery; interim behaviour matches pre-change (return False → `_dispatch_prose`). A-2 and A-4 can land in any order relative to A-3. A-1 lands last of the cluster; it activates the re-classification path that A-3's `return False` depends on for correctness."

### Overall rating

**8 / 10.**

Correctness of fixes: 9/10. All six proposed code changes actually solve the stated audit problems. Traces verify A-1 re-classification, A-2 state reset, A-3 None recovery, A-4 unknown-state fall-through, A-5 helper extraction, and A-6 drain-after-handler.

Completeness of edge-case coverage: 8/10. A-6 behavior table is solid. A-5 acknowledges the `_prose_callback` behaviour change. Gap: spec does not discuss what happens when `_block_buf` buffers the pending source line (setext lookahead) inside `_emit_prose_line` — the inline-emoji check is skipped for that edge case, preserving a pre-existing asymmetry. Not a new bug but worth one sentence.

Test coverage adequacy: 7/10. Findings R-2, R-3, R-5 all concern tests that would pass even if the fix regressed. R-1 and R-4 are smaller test-specification gaps.

Implementation order safety: 8/10. Ordering is correct in practice; only the rationale phrasing is inverted (R-6).

Fix R-1..R-5 and tighten the R-6 rationale. No HIGH issues; do not flip to APPROVED until MEDIUMs (R-2, R-3) are resolved.

---

## Review findings — pass 2 (fresh reviewer)

### R-7: A-5 `_emit_prose_line` helper does not manage `_list_cont_indent` / `_pending_code_intro` — impact at A-6 call site not analysed
**Severity:** MEDIUM
**Location in spec:** A-5 Fix (L272-291) and A-5 commentary (L302-304: "additional list-cont-indent + intro_candidate state to manage. Leave it in place; the helper is a strict subset.")
**Problem:** The spec justifies the subset by pointing only at the `flush()` use site, where turn has ended and `_list_cont_indent` no longer matters. A-6 introduces a SECOND caller — `_drain_pending_source()` — invoked from `process_line` MID-TURN, inside the footnote/citation match branch. At that point `_list_cont_indent` is live state consumed by the next `_dispatch_prose` call; emitting the pending source line through `_emit_prose_line` skips the list-cont-indent clearing logic at `_dispatch_prose` L860-862 (`elif self._list_cont_indent and not block_result[0:1].isspace(): self._list_cont_indent = ""`). Edge case: a list-cont-indent is live, a pending source line is held (non-indented), a footnote line arrives. Old code: source flushed at EOT, list_cont_indent irrelevant. New code (A-5+A-6): source flushed mid-stream via `_emit_prose_line`; `_list_cont_indent` is NOT cleared even though a non-indented prose line was just emitted. Subsequent normal prose inherits a stale continuation indent.

Similarly `_pending_code_intro` would not be updated by `_emit_prose_line`; if the drained pending line is itself a code-intro label (unlikely but possible), the next line's code-detection heuristics diverge from the `_dispatch_prose` path.

**Suggested fix:** Either (a) extend `_emit_prose_line` to manage `_list_cont_indent` (match `_dispatch_prose` L849-862) and `_pending_code_intro` (match L871); or (b) limit A-6's drain-via-helper to the flush-adjacent "turn ending" contract and use `write_with_source` + `_prose_callback` directly for the mid-turn A-6 drain, with a note that inline-emoji / numbered-code detection is deliberately skipped for source-line drains. The spec must pick one and add a test that pins `_list_cont_indent` state after a mid-turn drain.

### R-8: A-6 silently refactors A-1's two separate `if` statements into one `or`-joined branch
**Severity:** LOW
**Location in spec:** A-1 Fix snippet (L72-75) vs A-6 Fix snippet (L365-367)
**Problem:** A-1's proposed process_line body uses two separate statements:
```python
if self._handle_footnote(raw): return
if self._citations_enabled and self._handle_citation_line(raw): return
```
A-6 replaces both with a single combined branch:
```python
if self._handle_footnote(raw) or (self._citations_enabled and self._handle_citation_line(raw)):
    self._drain_pending_source()
    return
```
This is a structural rewrite of code A-1 just added, not an additive change. A reviewer landing A-1 alone would produce the two-if form; the merge of A-6 must edit — not append to — A-1's work. Implementation-order section (L411-423) does not flag this coupling; an implementer could reasonably commit A-1 as its own PR, then have A-6 land as a pure addition, yielding a non-conforming final file (drain only in one branch).

**Suggested fix:** Add one line under Implementation order step 6: "A-6 rewrites A-1's two separate footnote/citation `if` branches into a combined `or`-joined branch to share the drain call; ensure A-6 edits — not appends to — A-1's block." Alternatively, pre-write A-1's snippet in the combined form and note the drain call is filled in by A-6.

### R-9: A-4 `_handle_unknown_state` does not reset companion state fields (`_math_lines`, `_math_env`, `_fence_char`, `_fence_depth`, `_pending_source_line`)
**Severity:** LOW
**Location in spec:** A-4 Fix (L235-246)
**Problem:** The helper resets `_state` and `_active_block` but leaves `_math_lines`, `_math_env`, `_fence_char`, `_fence_depth`, `_pending_source_line` untouched. If an unknown state was reached via a corrupt transition out of IN_MATH or IN_CODE, stale math lines or fence metadata persist into the NORMAL path. They are harmless to NORMAL-state dispatch (fence_char/depth are only read while IN_CODE; math_lines only read at flush and when IN_MATH closes), but `flush()` WILL drain `_math_lines` as a math block even though the state machine corrupted out of IN_MATH — possibly emitting stray math output at EOT. Audit A-4 only specifies "log and fall through to prose"; the spec should either explicitly list invariants preserved and not-preserved, or reset the full tuple.

**Suggested fix:** Either (a) extend the helper to reset `_math_lines = []; _math_env = ""; _pending_source_line = None` (fence_char/depth default values don't matter outside IN_CODE); or (b) add a one-line comment under A-4 Fix documenting that companion fields are intentionally left as-is because `flush()` is the authoritative cleanup path. Pick (a) for safety; flush is called only at EOT and mid-turn corruption would leak until then.

### R-10: A-6 test 2 em-dash literal needs explicit `—` in spec
**Severity:** LOW
**Location in spec:** A-6 Tests bullet 2 (L404-407) and A-6 Behavior table row 4 (L396)
**Problem:** `_CITE_RE` at response_flow.py:85 matches `—` (em dash), NOT ASCII hyphen-minus `-`. The spec writes `[CITE:1 Title — http://x]` using a visible em-dash. An implementer copy-pasting through an editor that normalises or substitutes may end up with `-` or `–` (en dash) and the test will fail because the citation regex does not match. Audit file uses the literal em-dash too, but the spec is the contract.

**Suggested fix:** Under A-6 Tests bullet 2, spell the separator explicitly: "use `—` (em dash U+2014) between title and URL to match `_CITE_RE`; do not substitute `-` or `–`." Same note in the behavior table row.

### R-11: A-5 `_emit_prose_line` snippet references `Text`, `_strip_ansi`, `_normalize_ansi_for_render` without import guidance
**Severity:** LOW
**Location in spec:** A-5 Fix (L272-291)
**Problem:** The sample helper body imports `apply_block_line, apply_inline_markdown` function-locally but uses `Text`, `_strip_ansi`, `_normalize_ansi_for_render`, `_is_horizontal_rule` without any import. A spec-as-code reader cannot verify the snippet compiles. They are module-level in response_flow.py today, so the helper will work as a method, but a reviewer new to the file can't tell from the spec alone whether these are intended to be module-scoped or need lazy import.

**Suggested fix:** One line under A-5 Fix before the snippet: "Helper lives on the engine class. `Text`, `_strip_ansi`, `_normalize_ansi_for_render`, `_is_horizontal_rule` are already module-scoped in response_flow.py; `apply_block_line` / `apply_inline_markdown` keep the function-local import pattern established by `_dispatch_prose`."

### Overall rating — pass 2

**8 / 10.**

New MEDIUM: R-7 (helper state-management gap for A-6 call site) is the only non-cosmetic addition; it's a genuine correctness question the spec hasn't traced. R-8 is a structural merge hazard that an implementer could miss without a note. R-9..R-11 are low-severity tightening.

No new HIGH issues. Do not flip to APPROVED until R-2, R-3, R-7 are resolved. Net status: R-1..R-11 outstanding; spec should iterate.

---

## Review findings — pass 3 (fresh reviewer)

### R-12: `_emit_prose_line` silently skips `_apply_inline_math` that `_dispatch_prose` applies
**Severity:** LOW
**Location in spec:** A-5 Fix snippet (L272-291); A-5 commentary (L302-304)
**Problem:** `_dispatch_prose` (response_flow.py:841-842) applies `_apply_inline_math(raw)` before feeding into `_block_buf` when `self._math_enabled` is True. `_emit_prose_line` (the helper introduced by A-5) feeds `raw` directly to `_block_buf.process_line` with no inline-math pre-processing. For `_pending_source_line` content this gap is benign in practice — source-like lines (code) are unlikely to contain `$...$` math — but the spec neither documents the deliberate omission nor explains why it is safe. An implementer who later adds `_apply_inline_math` to `_emit_prose_line` would produce correct output for math-in-code edge cases, while one who notes "dispatch_prose applies it" and mirrors that will produce a conflict with R-7 (if they add list-indent management at the same time they may add math too, or not). The spec's comment "a strict subset" (L303) should enumerate exactly which features of `_dispatch_prose` are intentionally excluded, including math.
**Suggested fix:** Under A-5 Fix, before the snippet, add one sentence: "`_emit_prose_line` intentionally omits `_apply_inline_math` — source-like lines are not prose math; the pending source line is already fully formed text." This pins the omission as deliberate so no future pass silently adds it.

### R-13: A-2 severity bump (MEDIUM in audit → HIGH in spec summary) is unexplained
**Severity:** LOW
**Location in spec:** Summary table, line: "A-2 `flush()` resets `_state` even when `_math_lines` is empty (HIGH)"
**Problem:** The parent audit (2026-04-24-response-flow-audit.md, A-2) rates this MEDIUM. The spec summary at L22 labels it HIGH without explanation. The upgrade is arguably defensible for `ReasoningFlowEngine` — that engine outlives the turn and a stuck `IN_MATH` state would break ALL subsequent turn processing, not just the one turn — but the spec never states this reasoning. An auditor checking consistency between the parent and spec will see a mismatch and have no justification to reconcile it.
**Suggested fix:** Either (a) change the summary label back to MEDIUM to match the audit, or (b) add a parenthetical after "(HIGH)": "(upgraded from MEDIUM: ReasoningFlowEngine reuse means stale IN_MATH state corrupts all future turns, not just the current one)".

### R-14: A-1 re-classified closing lines are never scanned for media URLs — gap undocumented
**Severity:** LOW
**Location in spec:** A-1 Fix snippet (L61-79); A-1 Tests (L83-95)
**Problem:** `process_line` (response_flow.py:875-876) calls `_scan_media_urls` only when `_state == "NORMAL"` at *method entry*. After A-1's fix, lines that enter with a non-NORMAL state, trigger a block close, fall back to NORMAL, and are re-classified through the NORMAL path are NOT scanned for media URLs — the scan guard was already evaluated (False) before `_dispatch_non_normal_state` ran. This is not a regression introduced by A-1 (the original pre-A-1 code also skipped scanning the closing line entirely, routing it straight to `_dispatch_prose`). However: (1) the spec claims the fix "re-classifies the closing line through the full NORMAL-state pipeline" — `_scan_media_urls` is part of the NORMAL-state pipeline but is explicitly excluded; the claim is imprecise. (2) No test pins this limitation; a future implementer who moves `_scan_media_urls` inside the NORMAL block would silently add media scanning for closing lines without this spec calling it out as a behaviour change.
**Suggested fix:** Add one sentence to A-1 Fix after the code snippet: "Note: `_scan_media_urls` is checked before the non-NORMAL dispatch and is not re-run for re-classified closing lines — this is pre-existing behaviour preserved by this fix." No test needed (pinning an intentional non-feature), but documenting prevents silent future change.

### Overall rating — pass 3

**8 / 10.** No new HIGH or MEDIUM issues. R-12 / R-13 / R-14 are all LOW and together add less weight than any single finding from pass 2. The spec is well-structured and the fixes correctly address all six audit items.

Outstanding MEDIUMs blocking APPROVED: R-2, R-3, R-7. Resolve those three, then tighten R-1 / R-4 / R-5 / R-6 / R-8 (all LOW); R-12–R-14 can be batched with those. Do not flip to APPROVED until zero MEDIUMs remain.

---

## Resolution summary — all passes (R-1..R-14 addressed)

All 14 findings from passes 1–3 have been applied to the spec body above.
A summary of what was changed and where:

| Finding | Severity | Resolution |
|---------|----------|------------|
| R-1 | LOW | A-3 test 4 renamed to `…survives_O_mode_subprocess`; body updated to mandate `subprocess.run` with `-O` flag |
| R-2 | MEDIUM | A-4 test updated: fake `panel.app.log` with warning spy; `flush()` call before asserting write |
| R-3 | MEDIUM | A-5 test 1 updated: monkeypatch setup for `_emoji_registry`, `_has_image_support`, prose_log fake with `write_inline` |
| R-4 | LOW | A-6 test 1: replaced `plain_lines.index("x = 1")` with substring-based `next()` |
| R-5 | LOW | A-5 test 3: added `_block_buf.process_line` mock to force immediate emit; explained why it's required |
| R-6 | LOW | Implementation order steps 1–2 rationale rewritten; direction of dependency corrected |
| R-7 | MEDIUM | A-5 Fix: added explicit documentation of `_list_cont_indent` / `_pending_code_intro` omission + new pinning test |
| R-8 | LOW | Implementation order step 6: added note that A-6 rewrites A-1's two-if block (edit, not append) |
| R-9 | LOW | A-4 Fix: added comment explaining companion fields are intentionally left for `flush()` to clean up |
| R-10 | LOW | A-6 tests and behavior table: explicit U+2014 em-dash warnings |
| R-11 | LOW | A-5 Fix: import guidance note added before snippet |
| R-12 | LOW | A-5 Fix: deliberate omission of `_apply_inline_math` documented |
| R-13 | LOW | Summary: A-2 severity annotation updated with justification for HIGH upgrade |
| R-14 | LOW | A-1 Fix: note added documenting that `_scan_media_urls` is not re-run for re-classified closing lines |

Test count updated: 16 → 18 (two new A-5 tests: emoji-path monkeypatch rework counted as existing; `_list_cont_indent` pin is new; R-5's mock addition tightens an existing test body).

Spec is ready for author promotion to **APPROVED**. Do not flip the header without author sign-off.

---

## Review findings — pass 4 (fresh reviewer)

### R-15: R-7 resolution tests only the EOT flush path — mid-turn drain scenario uncovered
**Severity:** MEDIUM
**Location in spec:** A-5 Tests, bullet 4 (`test_emit_prose_line_does_not_clear_list_cont_indent`); Resolution table, R-7 row
**Problem:** R-7 identified that `_emit_prose_line` skips `_list_cont_indent` management, and this matters MOST at the mid-turn call site: `_drain_pending_source()` inside `process_line`, where a footnote/citation line arrives while `_pending_source_line` is set AND `_list_cont_indent` is live. The resolution summary says R-7 was addressed by "documentation + new pinning test", but the new test (`test_emit_prose_line_does_not_clear_list_cont_indent`) calls `flush()` — which is the end-of-turn path where `_list_cont_indent` no longer affects any further `_dispatch_prose` calls. The mid-turn hazard (stale continuation indent leaking into subsequent prose lines within the same turn) is not pinned. A regression that fixed `_emit_prose_line` to clear `_list_cont_indent` would cause the EOT test to fail, but a regression that cleared it only in the flush wrapper (not in `_drain_pending_source`) would go undetected.
**Suggested fix:** Replace or supplement the EOT test with a mid-turn scenario: set `_list_cont_indent = "  "`, set `_pending_source_line = "x = 1"`, call `process_line("[^1]: note")` (not `flush()`), then assert `_list_cont_indent == "  "` still (drain via footnote branch does not clear it). Then call `process_line("plain prose")` and assert `_list_cont_indent == ""` (normal `_dispatch_prose` clears it). This pins the actual mid-turn contract that R-7 was concerned about.

### R-16: A-3 fix code snippet bypasses `_clf` for fence-close detection — pattern divergence
**Severity:** LOW
**Location in spec:** A-3 Fix, IN_CODE handler snippet (inside `_dispatch_non_normal_state`)
**Problem:** The spec's A-3 IN_CODE fix code reads:
```python
stripped = raw.strip()
close_m = _FENCE_CLOSE_RE.match(stripped)
if close_m and close_m.group(1)[0] == self._fence_char and len(close_m.group(1)) >= self._fence_depth:
```
But the rest of `_dispatch_non_normal_state` uses `self._clf.is_fence_close(raw, self._fence_char, self._fence_depth)` — the classifier is the established single-source-of-truth for fence detection throughout the method. An implementer following the spec snippet literally would introduce an inline regex that duplicates the classifier's logic, diverging from the codebase pattern without explanation. Semantically equivalent today; would drift silently if `is_fence_close` were ever updated (e.g., to handle edge cases).
**Suggested fix:** Replace the inline regex in the A-3 fix snippet with `if self._clf.is_fence_close(raw, self._fence_char, self._fence_depth):` — consistent with how the rest of the dispatcher already works, and eliminates the `stripped` local variable that the snippet introduces unnecessarily.

### R-17: A-5 tests count mismatch — header "(5)" but only 4 bullets specified
**Severity:** LOW
**Location in spec:** A-5 "### Tests (5)" header; test file layout comment `# 5 tests`; Resolution table "Test count updated: 16 → 18"
**Problem:** The A-5 section declares "(5)" tests and the file layout class comment says `# 5 tests (incl. prose_callback pin + list_cont_indent pin)`, but only 4 test bullets are written in the section body:
1. `test_flush_pending_source_line_runs_inline_emoji_path`
2. `test_flush_pending_source_line_runs_numbered_code_buffer`
3. `test_flush_pending_source_line_fires_prose_callback`
4. `test_emit_prose_line_does_not_clear_list_cont_indent`

The resolution table says "two new A-5 tests" were added (16 → 18), but the emoji-path rework is counted as existing, and R-5's addition is counted as a body-only change — meaning only one genuinely new test (#4) was added. Either the count is wrong and should read "(4)" / `# 4 tests`, or a fifth test body is missing. If the fifth test was intended to cover R-15's mid-turn drain scenario (the gap identified above), the missing specification is exactly what R-15 describes.
**Suggested fix:** Either (a) change the header to "(4)" and update the file layout comment to `# 4 tests`, or (b) write a fifth test specification — most naturally the mid-turn drain scenario from R-15 — and restore the count to "(5)".

### Overall rating — pass 4

**8 / 10.** No new HIGH issues. R-15 (MEDIUM) is a genuine gap: R-7 was resolved at the EOT boundary but the mid-turn call site from `process_line` is not pinned. R-16 and R-17 are LOW; together they take under five minutes to fix.

Do not flip to APPROVED until R-15 is resolved (either by adding the mid-turn test or by explicitly narrowing the documented contract to EOT-only). R-16 and R-17 should be batched with R-15.

---

## Resolution summary — pass 4 (R-15..R-17 addressed)

| Finding | Severity | Resolution |
|---------|----------|------------|
| R-15 | MEDIUM | A-5 Tests: added 5th bullet `test_mid_turn_drain_does_not_clear_list_cont_indent` — calls `process_line("[^1]: note")` with live `_pending_source_line` and `_list_cont_indent`, pins that mid-turn drain leaves indent untouched and that the next `_dispatch_prose` call clears it |
| R-16 | LOW | A-3 Fix IN_CODE snippet: replaced `stripped = raw.strip()` + `_FENCE_CLOSE_RE.match(stripped)` + group checks with `self._clf.is_fence_close(raw, self._fence_char, self._fence_depth)` — consistent with the classifier pattern used throughout the rest of the method |
| R-17 | LOW | A-5 tests count was already "(5)"; the 5th bullet added for R-15 satisfies the count; no header change needed |

All R-1..R-17 findings are now addressed in the spec body. Spec is ready for author promotion to **APPROVED**. Do not flip the header without author sign-off.

---

## Review findings — pass 5 (fresh reviewer)

### R-18: `flush()` has no `_flush_block_buf()` drain between `process_line(_partial)` and `_emit_prose_line(_pending_source_line)` — `_block_buf` cross-contamination
**Severity:** MEDIUM
**Location in spec:** A-5 Fix (flush() changes, L325-331); A-5 Tests (bullets 1–2); pass-3 overall rating (noted as an un-filed gap: "spec does not discuss what happens when `_block_buf` buffers the pending source line")
**Problem:** `flush()` processes steps in this order:
1. `process_line(_partial)` — if `_partial` dispatches through `_dispatch_prose`, this calls `_block_buf.process_line(_partial)`, which may return `None` (setext lookahead buffering). `_block_buf` now holds the partial line.
2. `_emit_prose_line(_pending_source_line)` — calls `_block_buf.process_line(pending)`. With `_block_buf` already holding the partial line, `process_line(pending)` returns the buffered partial line (flushed), then buffers `pending`.
3. `_emit_prose_line` receives the *partial* line (not the pending source line) and routes it through emoji/numbered-code detection.
4. `_flush_block_buf()` drains the pending source line via `_flush_block_buf`'s own pipeline, which calls `_commit_prose_line` but NOT `_write_prose_inline_emojis`.

Net: the pending source line's emoji rendering is silently skipped when `_partial` caused a `_block_buf` buffer. A-5 claims to fix "end-of-turn output diverges from mid-turn output for the same content" but this edge case preserves the divergence. The pass-3 overall rating acknowledged the gap as a known asymmetry but did not file it as a formal finding or suggest a fix.

The current `flush()` implementation in `response_flow.py` (L1049–1085) has no such drain call, confirming the gap is real.

**Suggested fix:** In the `flush()` specification, insert `self._flush_block_buf()` *after* the `process_line(_partial)` block and *before* `_emit_prose_line(pending)`. This ensures `_block_buf` is empty when the pending source line is processed:

```python
if self._partial:
    pending = self._partial
    self._clear_partial_preview()
    self.process_line(pending)
    self._flush_block_buf()   # ← drain any _partial-buffered state before pending source
...
if self._pending_source_line is not None:
    pending = self._pending_source_line
    self._pending_source_line = None
    self._emit_prose_line(pending)
self._flush_block_buf()
```

Add a test: `test_flush_pending_source_with_partial_prose_does_not_misroute_emoji` — set `_partial = "Heading"` (setext-candidate prose), stub `_block_buf.process_line` to return `None` on first call (buffers "Heading") and return its input on subsequent calls; set `_pending_source_line = "hi :smile:"`; monkeypatch emoji registry and image support as in test 1; call `flush()`; assert `prose_log.write_inline` was called with spans containing the emoji for the pending source line (not "Heading"). Without the `_flush_block_buf()` drain, "Heading" would pass through `_write_prose_inline_emojis` and the pending line would be emitted without emoji.

### R-19: A-6 mid-turn `_prose_callback` ordering change undocumented
**Severity:** LOW
**Location in spec:** A-6 Fix (L418-458); A-5 "Behaviour change" note (L354-360)
**Problem:** A-5 documents that `_prose_callback` now fires for EOT pending source lines (previously skipped via direct `write_with_source`). A-6 introduces a second new callback firing site: when `_drain_pending_source()` is called mid-turn (inside the footnote/citation branch of `process_line`), it calls `_emit_prose_line(pending)` → `_commit_prose_line` → `_write_prose` → `_prose_callback`. Pre-A-6, the pending source line's callback fired at flush time. Post-A-6, it fires mid-turn, before the footnote/citation that displaced it has been rendered. This ordering change is analogous to the EOT change A-5 documents, but is not noted in A-6 or in the A-5 "Behaviour change" section.

If `_prose_callback` consumers depend on footnote sections being rendered before the displaced source-line callback fires, A-6 silently changes the contract.

**Suggested fix:** Add a "Behaviour change" note to the A-6 Fix section analogous to A-5's: "`_prose_callback` now fires for pending source lines displaced mid-turn by footnote/citation handlers. Pre-A-6: fires at EOT via `flush()`. Post-A-6: fires inside `process_line` when the displacing handler is a footnote or citation. The footnote/citation itself is rendered later by `flush()._render_footnote_section()`, so callback order relative to footnote rendering is unchanged from the caller's perspective — but relative to other mid-turn prose lines the callback may fire earlier." No new test required if existing `_prose_callback` tests already exercise this path indirectly; verify test 3 in A-5 covers it.

### Overall rating — pass 5

**8 / 10.** R-18 (MEDIUM) is a genuine correctness gap: the spec's flush() step sequence allows `_block_buf` state from `_partial` processing to contaminate `_emit_prose_line`'s output, causing the pending source line to bypass emoji detection. This was noted as an asymmetry in pass 3's overall rating but never escalated to a formal finding with a fix. R-19 is LOW — a callback-ordering documentation gap introduced by A-6's mid-turn drain path.

Do not flip to APPROVED until R-18 is resolved (either by adding the `_flush_block_buf()` drain in the spec's flush() description or by explicitly documenting the edge case as an accepted known limitation with a rationale). R-19 can be batched with R-18.

---

## Resolution summary — pass 5 (R-18..R-19 addressed)

| Finding | Severity | Resolution |
|---------|----------|------------|
| R-18 | MEDIUM | A-5 Fix: `flush()` snippet now includes a leading `_flush_block_buf()` call before `_emit_prose_line(pending)`, with a prose explanation of the `_block_buf` cross-contamination hazard. A-5 Tests: added 6th bullet `test_flush_pending_source_with_partial_setext_candidate_does_not_misroute_emoji` — stubs `_block_buf.process_line` to return `None` on first call (simulating setext buffering of `_partial`), asserts the pending source line's emoji spans reach `write_inline` (not the partial line's). Test file layout and estimated-test counts updated 5→6 and 18→19. |
| R-19 | LOW | A-6 Fix: added "Behaviour change" paragraph documenting that `_prose_callback` now fires mid-turn for footnote/citation-displaced source lines. Notes that A-5 test 5 (`test_mid_turn_drain_does_not_clear_list_cont_indent`) already exercises this code path; no new test required. |

All R-1..R-19 findings are now addressed in the spec body. Spec is ready for author promotion to **APPROVED**. Do not flip the header without author sign-off.
