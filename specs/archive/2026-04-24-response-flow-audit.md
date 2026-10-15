# response_flow.py audit — 2026-04-24

**File:** `hermes_cli/tui/response_flow.py` (1332 lines)
**Scope:** correctness, ReasoningFlowEngine parity, classifier usage, code quality, test gaps.
**Method:** full read of source + enumerated existing tests in `tests/tui/test_response_flow*.py`.

---

## Category A — Correctness bugs

### A-1: IN_INDENTED_CODE / IN_SOURCE_LIKE close path skips NORMAL-state code detection — HIGH

- **File+line:** `response_flow.py:773`, `response_flow.py:783`, dispatcher at `response_flow.py:838-849`
- **Problem:** When `_dispatch_non_normal_state` returns `False` (block-close fall-through), `process_line` jumps straight to `_dispatch_prose`. But `_state` was just reset to `NORMAL`, and the line that *closed* the block could itself be a fence opener, an indented-code start, block math, a footnote def, citation, code-intro label, or another source-like line. All of those paths are in `_dispatch_normal_state` / `_handle_footnote` / `_handle_citation_line` and get bypassed. A response containing an indented code block immediately followed by ` ```python ` will render the second fence as literal prose.
- **Fix:** After a non-NORMAL dispatcher returns `False`, re-enter the NORMAL-state path. Replace the dispatcher block with:

  ```python
  elif self._dispatch_non_normal_state(raw):
      return
  # state may have transitioned to NORMAL during fall-through close;
  # re-run NORMAL-state detection so the closing line itself is classified.
  if self._state == "NORMAL":
      if self._handle_footnote(raw): return
      if self._citations_enabled and self._handle_citation_line(raw): return
      if self._dispatch_normal_state(raw, intro_candidate): return
  self._dispatch_prose(raw, intro_candidate)
  ```

- **Test:** `test_indented_code_close_into_fence_opens_new_code_block` — feed `"    line1"`, `"    line2"`, ` "```python" `, `"x = 1"`, ` "```" ` ; assert two `StreamingCodeBlock` widgets mounted and the second has lang=`python`, not literal `` ```python `` rendered as prose.

### A-2: `flush()` leaves `_state = "IN_MATH"` when math buffer is empty — MEDIUM

- **File+line:** `response_flow.py:1001`
- **Problem:** Guard is `if self._state == "IN_MATH" and self._math_lines:`. If a turn opens `$$` then ends before any math content, `_math_lines` is empty, the branch is skipped, and `_state` stays `IN_MATH`. For `ResponseFlowEngine` the engine is per-turn so this leaks at end-of-turn; for `ReasoningFlowEngine` instances may be reused, breaking the next turn's NORMAL-state detection.
- **Fix:** Drop the `self._math_lines` half of the guard:

  ```python
  if self._state == "IN_MATH":
      if self._math_lines:
          self._flush_math_block("\n".join(self._math_lines))
      self._math_lines = []
      self._math_env = ""
      self._state = "NORMAL"
  ```

- **Test:** `test_flush_resets_in_math_with_empty_buffer` — set `engine._state = "IN_MATH"`, leave `_math_lines = []`, call `engine.flush()`, assert `engine._state == "NORMAL"`.

### A-3: `assert self._active_block is not None` crashes silently in `python -O` — HIGH

- **File+line:** `response_flow.py:752, 757, 762, 770, 776`
- **Problem:** Five `assert` statements guard `_active_block` access. With `-O` (optimised mode), all asserts are stripped; the next `.complete(...)` / `.append_line(...)` then raises `AttributeError: 'NoneType' object has no attribute ...` and the streaming pipeline dies mid-turn. The asserts also obscure the real recovery: a None block in a non-NORMAL state is itself a state-machine bug we should log or recover from, not crash.
- **Fix:** Replace each `assert self._active_block is not None` with:

  ```python
  if self._active_block is None:
      # State-machine inconsistency — drop back to NORMAL and treat line as prose
      self._state = "NORMAL"
      return False  # or True for handlers that don't fall through
  ```

  (Pick `False` for the IN_INDENTED_CODE/IN_SOURCE_LIKE handlers so the line still renders as prose; `True` for IN_CODE close path so the close fence isn't rendered as prose either.)
- **Test:** `test_dispatch_non_normal_state_recovers_when_active_block_none` — set `_state = "IN_CODE"` and `_active_block = None`, call `_dispatch_non_normal_state("hello")`, assert no exception and `_state == "NORMAL"` afterwards.

### A-4: `_dispatch_non_normal_state` unknown-state fallback silently drops the line — LOW

- **File+line:** `response_flow.py:796`
- **Problem:** Unknown `_state` returns `True` ("consume safely"), which means the line is dropped silently. If a future state is added and a code path forgets to handle it, output goes missing with no signal.
- **Fix:** Either return `False` (fall through to prose so the user still sees the line) or add a debug log:

  ```python
  # Unknown state — log and fall through to prose so output isn't dropped silently.
  try:
      self._panel.app.log.warning(f"response_flow: unknown _state={self._state!r}")
  except Exception:
      pass
  self._state = "NORMAL"
  return False
  ```

- **Test:** `test_dispatch_non_normal_state_unknown_state_renders_prose` — set `_state = "BOGUS"`, call `process_line("hello")`, assert `_prose_log.write_with_source` was called with the line.

### A-5: `flush()` pending_source_line bypass of inline-emoji + numbered-line buffering — MEDIUM

- **File+line:** `response_flow.py:1014-1028`
- **Problem:** When `flush()` resolves a leftover `_pending_source_line`, it writes through `self._prose_log.write_with_source(...)` directly, skipping `_write_prose_inline_emojis` and `_commit_prose_line` (numbered-line/`InlineCodeFence` detection). The same line entering the engine through normal flow would be checked for `:emoji:` and numbered-code patterns; at flush it isn't. End-of-turn diverges from mid-turn.
- **Fix:** Reuse the same path used by `_dispatch_prose`. Replace the inline write at L1024-1028 with a call into `_commit_prose_line` after also running `_write_prose_inline_emojis`, or factor out a `_emit_prose_line(inline_ansi, plain)` helper used by both sites.
- **Test:** `test_flush_pending_source_line_runs_emoji_and_numbered_paths` — set engine `_pending_source_line` to a numbered-code-shaped line preceded by another in `_code_fence_buffer`; call `flush()`; assert an `InlineCodeFence` was mounted.

### A-6: `_handle_footnote` / `_handle_citation_line` consume lines while `_pending_source_line` is held — LOW/MEDIUM

- **File+line:** `response_flow.py:838-844` (dispatcher) interacting with `response_flow.py:516, 662-683`
- **Problem:** When `_pending_source_line` is set (a single source-looking line awaiting confirmation by the next line), the next NORMAL-state line is checked for footnotes / citations *before* `_dispatch_normal_state` runs. If that next line is a footnote def or `[CITE:...]`, it is consumed and the pending source line is never flushed back into the prose stream. It still flushes at end-of-turn, but order vs. surrounding prose is wrong.
- **Fix:** In `process_line`, if `_pending_source_line is not None`, drain it through `_dispatch_normal_state(raw=…)` logic first, OR change `_handle_footnote`/`_handle_citation_line` to first call `_drain_pending_source()` if pending is set.
- **Test:** `test_pending_source_then_footnote_preserves_order` — feed source-like line `x = 1` (becomes pending), then `[^1]: note`, then plain prose; assert prose log has order: `x = 1` (as prose), then prose continues. Currently the source line is emitted at flush, after the footnote section.

### A-7: `feed()` may double-process the partial when called immediately before `flush()` — LOW

- **File+line:** `response_flow.py:578-602, 994-1000`
- **Problem:** `_route_partial` feeds to `_active_block.feed_partial(fragment)` continuously; `flush()` then calls `process_line(self._partial)` for the leftover. If `_partial` ends in content that *also* matches the active code block's previously-fed partial, the block can double-render the line for one frame. Minor visual flicker, not data loss.
- **Fix:** Call `self._clear_partial_preview()` before `process_line(pending)` (already done at L999), but additionally guard `_route_partial` to only feed when state hasn't transitioned mid-feed. Acceptable to leave as-is; document as a known cosmetic.
- **Test:** N/A — accept and document.

---

## Category B — ReasoningFlowEngine gaps

### B-1: `_skin_vars = {}` produces wrong syntax theme + missing footnote-ref-color in reasoning code blocks — MEDIUM

- **File+line:** `response_flow.py:1288-1289`
- **Problem:** `ReasoningFlowEngine.__init__` sets `_skin_vars = {}` and `_pygments_theme = "monokai"`. When a code block opens inside reasoning, `block.complete(self._skin_vars)` receives `{}` — any skin-var lookups inside `StreamingCodeBlock.complete` (e.g. footer color, copy hint colour) silently fall back. Also `_render_footnote_section` reads `self._skin_vars.get("footnote-ref-color", "dim")` — always `"dim"`, never the user's skin colour.
- **Fix:** Pull skin vars from the panel's app like `ResponseFlowEngine` does:

  ```python
  self._skin_vars: dict[str, str] = panel.app.get_css_variables()
  self._pygments_theme: str = self._skin_vars.get("preview-syntax-theme", "monokai")
  ```

- **Test:** `test_reasoning_engine_uses_app_skin_vars` — construct `ReasoningFlowEngine` with a panel whose `app.get_css_variables()` returns `{"preview-syntax-theme": "github-dark", "footnote-ref-color": "yellow"}`; assert `engine._pygments_theme == "github-dark"` and `engine._skin_vars["footnote-ref-color"] == "yellow"`.

### B-2: ReasoningFlowEngine does not call `refresh_skin` — MEDIUM

- **File+line:** `response_flow.py:1154` (no caller for ReasoningFlowEngine)
- **Problem:** `refresh_skin()` exists on the parent so `HermesApp.apply_skin()` can hot-reload colours. ReasoningFlowEngine inherits it, but because it set `_skin_vars = {}` at construction, hot-reloading still does the right thing IF apply_skin is wired to call into reasoning engines too. Audit assumes it is; if not, reasoning code blocks never theme-refresh. Worth verifying at the caller site (out of scope here, flag only).
- **Fix:** Verify `HermesApp.apply_skin()` walks both response engines and reasoning engines.
- **Test:** `test_reasoning_engine_refresh_skin_updates_theme` — call `engine.refresh_skin({"preview-syntax-theme": "dracula"})`, assert `engine._pygments_theme == "dracula"`.

### B-3: `_DimRichLogProxy.write` does not append to `_plain_list` → copy-source drift — MEDIUM

- **File+line:** `response_flow.py:403-404` and callers `_emit_rule` (parent at L1207-1211, override at L1330-1332), `_render_footnote_section` (separator at L1063 calls `write_with_source` so OK), `_flush_code_fence_buffer` (L1196-1205 uses `write_with_source` so OK).
- **Problem:** Any caller that does `self._prose_log.write(renderable)` on the proxy bypasses `_plain_list`. Parent `_emit_rule` does this and then directly mutates `_prose_log._plain_lines.append("---")` — but on the proxy `_plain_lines` is the real log's list, NOT the panel's `_plain_lines` that the proxy was constructed with. Net effect: the rule's plain marker gets appended to the wrong list, and the reasoning panel's copy buffer drifts from its rendered content. The override at L1330-1332 dodges this by writing to `_reasoning_log` directly and appending to `_plain_lines` correctly, but only because it never touches the proxy.
- **Fix:** Either (a) change `_DimRichLogProxy.write()` to also append a plain representation to `self._plain_list`, or (b) document that `proxy.write` is forbidden — only `write_with_source` is allowed — and add a `def write(self, *a, **k): raise NotImplementedError("use write_with_source")`. Option (b) is safer because plain text isn't always derivable from a renderable.
- **Test:** `test_dim_proxy_write_either_appends_or_raises` — call `proxy.write(Text("x"))`, assert that `plain_list` contains an entry OR a NotImplementedError is raised. (Currently neither happens.)

### B-4: ReasoningFlowEngine `_init_fields` omitted fields are fine but undocumented — LOW

- **File+line:** `response_flow.py:1282-1301`
- **Problem:** Fields set in `ResponseFlowEngine.__init__` after `_init_fields` but NOT explicitly set in `ReasoningFlowEngine.__init__`: `_math_dpi`, `_math_max_rows`. They inherit defaults from `_init_fields` (150 / 12). This is benign because `_math_enabled = False` in reasoning, but the asymmetry is silent. Add a comment in the override stating "math-image fields intentionally inherit defaults — math is disabled in reasoning."
- **Fix:** One-line comment in `ReasoningFlowEngine.__init__` between `_math_renderer_mode = "unicode"` and `_mermaid_enabled = False`.
- **Test:** N/A.

### B-5: Double-flush in `ReasoningFlowEngine.process_line` is a no-op for prose but discards table/setext lookahead silently — LOW

- **File+line:** `response_flow.py:1303-1314`
- **Problem:** `super().process_line(raw)` already calls `_flush_block_buf` in many paths (e.g. `_dispatch_normal_state` flushes before opening code/math). The post-call `self._flush_block_buf()` is intentionally aggressive — but the docstring at L1308-1311 understates the cost: setext headings render as prose followed by the rule generated by the H2 underline detection in `StreamingBlockBuffer` — but because we flush every line, the buffer never gets to see two lines together, so no setext gets recognised at all. Doc says "render as prose + HR"; actual behaviour may be plain prose with the `===` line literal. Verify against `StreamingBlockBuffer` semantics.
- **Fix:** No code change required if behaviour is acceptable; update the docstring to match observed behaviour exactly. Worth one targeted test to pin the behaviour down.
- **Test:** `test_reasoning_engine_setext_heading_renders_as_two_prose_lines` — feed `"Heading"` then `"========"`; assert prose log contains both as separate lines (not collapsed into a setext title).

### B-6: ReasoningFlowEngine emoji + media wiring — confirmation only

- `_write_prose_inline_emojis` checks `hasattr(prose_log, "write_inline")`. The proxy's `__getattr__` forwards, so `hasattr(proxy, "write_inline")` is True iff the wrapped `_reasoning_log` has it. Verify `_reasoning_log` (CopyableRichLog used inside ReasoningPanel) implements `write_inline`. If it does not, the path correctly returns False and falls back to `_commit_prose_line`. **No bug**, but add a one-line comment in `_write_prose_inline_emojis` explaining the proxy-via-getattr behaviour, since it's non-obvious.

---

## Category C — _LineClassifier completeness

### C-1: `_LineClassifier` is dead code — `self._clf` is constructed but never used — MEDIUM

- **File+line:** `response_flow.py:534` (init), `response_flow.py:414-475` (class), zero call sites in `response_flow.py`.
- **Problem:** `grep -n "self._clf"` in the file returns one hit — the assignment in `_init_fields`. Every code path uses inline regex or module-level helpers (`_FOOTNOTE_DEF_RE.match`, `_FENCE_OPEN_RE.match`, `_looks_like_source_line`, `_is_code_intro_label`, etc.). The classifier exists only to be exercised by `test_response_flow_refactor.py::test_R01..R15`. It is parallel implementation of the dispatcher's regex calls — any future change risks the classifier and the dispatcher drifting apart silently.
- **Fix:** Pick ONE: either (a) refactor `_dispatch_normal_state`, `_dispatch_non_normal_state`, `_handle_footnote`, `_handle_citation_line` to call `self._clf.is_*` instead of the inline regexes — single source of truth for line classification — or (b) delete `_LineClassifier`, delete `_clf`, delete `test_R01..R15`. Option (a) is the better refactor; option (b) is the smaller diff.
- **Test:** If choosing (a), add `test_classifier_used_by_dispatcher_for_fence_open` — patch `_LineClassifier.is_fence_open` to return None for ` ```py ` and assert the dispatcher does NOT open a code block. Currently this test would fail because the dispatcher bypasses the classifier.

### C-2: `is_fence_close` parameters are never wired — MEDIUM

- **File+line:** `response_flow.py:443-445`
- **Problem:** `is_fence_close(raw, fence_char, fence_depth)` is a perfectly correct stateless predicate, but the dispatcher at L744-756 reimplements it inline. Same drift risk as C-1.
- **Fix:** Same as C-1 — either route through `self._clf.is_fence_close(raw, self._fence_char, self._fence_depth)` or delete.
- **Test:** Same as C-1 family.

### C-3: `is_footnote_continuation` `footnote_open` argument design is unused — LOW

- **File+line:** `response_flow.py:427-428`, `response_flow.py:618` (inline)
- **Problem:** Inline implementation tests `self._footnote_def_open and (raw.startswith("    ") or raw.startswith("\t"))`. Classifier accepts the boolean as a parameter — fine if it's used. Currently it isn't called. If C-1 is fixed by routing through the classifier, the call site is `self._clf.is_footnote_continuation(raw, self._footnote_def_open is not None)`.
- **Fix:** Resolved by C-1's option (a).

---

## Category D — Code quality / maintainability

### D-1: `_dispatch_normal_state` is 100 lines mixing 6 detection paths — LOW

- **File+line:** `response_flow.py:635-735`
- **Problem:** Hard to reason about ordering invariants (math before fence, fence before indented code, indented before inline-label, inline-label before source-like). A bug in ordering is invisible until a real document hits the wrong path. Method has explicit `return False` at end (good — won't fall off and return None).
- **Fix:** Split into `_try_pending_code_intro`, `_try_pending_source_resolution`, `_try_block_math`, `_try_fence_open`, `_try_indented_code`, `_try_inline_label`, `_try_source_like`. Each returns bool. `_dispatch_normal_state` becomes a sequence of `if X(raw, ...): return True`.
- **Test:** N/A — refactor preserves behaviour; existing tests catch regressions.

### D-2: `_extract_emoji_refs` and `_mount_emoji` are dead in production — LOW

- **File+line:** `response_flow.py:886-901, 955-992`
- **Problem:** `grep -rn` for callers shows both methods only referenced from `tests/tui/test_emoji_registry.py`. Production emoji rendering goes through `_write_prose_inline_emojis` (L903) which uses `InlineProseLog`. `_mount_emoji` and `_extract_emoji_refs` appear to be remnants from the pre-inline emoji design.
- **Fix:** Either delete (and update `test_emoji_registry.py`), or document at the top of each method "Test-only public API; production path is `_write_prose_inline_emojis`."
- **Test:** N/A.

### D-3: `_handle_citation_line` uses `_n` / `_cite_m` style locals; inconsistent with `_handle_footnote` — LOW

- **File+line:** `response_flow.py:608-633`
- **Problem:** Cosmetic; `_handle_footnote` uses `_fn_m`, `_handle_citation_line` uses `_cite_m`. Underscore-prefix on locals reads like "private to enclosing scope" but they're just regex match objects. Minor noise.
- **Fix:** Drop the underscore prefix.
- **Test:** N/A.

### D-4: `flush()` recursively calls `process_line` on `_partial` — recursion guard not present — LOW

- **File+line:** `response_flow.py:997-1000`
- **Problem:** If `_partial` itself contains content that a buggy `process_line` re-routes back into `feed`, infinite recursion. Currently no such path exists, but `process_line` does call `_open_code_block` which does nothing reentrant. Safe today; document the invariant ("process_line MUST NOT call feed/flush") with a short comment near `flush` and `feed`.
- **Fix:** Comment only.
- **Test:** N/A.

### D-5: `_DimRichLogProxy.__getattr__` blanket forwarding — LOW

- **File+line:** `response_flow.py:406-407`
- **Problem:** Any attribute miss is forwarded. If `_log` ever exposes a stateful method that should be intercepted (e.g. `clear()`, future `write_inline()` variants), the proxy invisibly leaks. Today `write_inline` is one such method that gets forwarded — it bypasses dim-italic wrapping. Look at `_write_prose_inline_emojis`: when emojis are present, it calls `prose_log.write_inline(spans)` — for the proxy this forwards to `_reasoning_log.write_inline`, **without** dim-italic styling. So reasoning emoji lines render at full intensity, not dim — a visual inconsistency vs. reasoning prose, which is dim.
- **Fix:** Add explicit `write_inline` to the proxy that wraps each `TextSpan.text` in a dim italic style before forwarding. Or disable inline-emoji path entirely in reasoning by overriding `_write_prose_inline_emojis` in `ReasoningFlowEngine` to return False.
- **Test:** `test_reasoning_inline_emoji_line_is_dim_italic` — feed reasoning engine `"hi :smile:"` with a registered emoji; assert the text portion of the emitted line is styled `dim italic`. (Currently fails: text spans render at default intensity.)

### D-6: `_emit_rule` mutates `_prose_log._plain_lines` directly — abstraction leak — LOW

- **File+line:** `response_flow.py:1207-1211`
- **Problem:** Reaches into a private attribute of `CopyableRichLog`. Any rename/refactor of CopyableRichLog breaks this. Also bites the proxy (see B-3).
- **Fix:** Add `CopyableRichLog.write_with_source(rich, plain)` if not present, and use it for the rule. Or add a `record_plain(plain)` helper.
- **Test:** N/A — covered indirectly by HR tests.

---

## Category E — Missing test coverage

Existing tests enumerated:
- `test_response_flow.py` — 49 tests covering prose, fences, indented code, source-like, ANSI, lang detection, list indents.
- `test_response_flow_refactor.py` — R01-R15 (classifier), D01-D04 (init field invariants), P01-P06 (process_line dispatch).
- `test_response_flow_parser.py` — P1a-P5e (block buffer + numbered code + math + source detection).
- `test_response_flow_chunk.py` — A1-E3 (feed/partial/flush integration).

Gaps found:

### E-1: No test for unclosed fence at `flush()` — covered indirectly (`test_code_block_flush_incomplete`); confirm it asserts `_state == "NORMAL"` after — MEDIUM
- Add `test_flush_with_open_fence_resets_state` — open fence, append two lines, call `flush()`; assert `engine._state == "NORMAL"` and `engine._active_block is None` and the block was `flush()`-ed (not `complete()`-ed).

### E-2: No test for IN_MATH state at `flush()` — HIGH (ties to A-2)
- Two tests: (a) `flush()` with `_state="IN_MATH"` and non-empty `_math_lines` — assert `_flush_math_block` called; (b) `flush()` with `_state="IN_MATH"` and empty `_math_lines` — assert `_state` reset to NORMAL (currently fails — see A-2).

### E-3: No test for IN_INDENTED_CODE / IN_SOURCE_LIKE close-into-NORMAL re-classification — HIGH (ties to A-1)
- See A-1 test recommendation.

### E-4: No test for ReasoningFlowEngine double-flush behaviour — MEDIUM (ties to B-5)
- Add `test_reasoning_engine_table_pipe_lines_do_not_render_as_table` — feed `"| a | b |"` then `"| 1 | 2 |"`; assert two prose lines emitted (no table widget), proving setext/table lookahead is defeated by the immediate flush.

### E-5: No test for `_pending_source_line` carried across a footnote / citation — MEDIUM (ties to A-6)
- See A-6 test recommendation.

### E-6: No test for proxy `write` without `_plain_list` update — MEDIUM (ties to B-3)
- See B-3 test recommendation.

### E-7: No test verifying `_clf` is actually consulted by the dispatcher — MEDIUM (ties to C-1)
- See C-1 test recommendation. Currently the classifier could be deleted entirely with all dispatcher-level tests still passing — that is the smell.

### E-8: No test for inline-emoji line in reasoning being dim — LOW (ties to D-5)
- See D-5 test recommendation.

---

## Severity totals

- **HIGH (4):** A-1, A-3, E-2, E-3
- **MEDIUM (10):** A-2, A-5, A-6, B-1, B-2, B-3, C-1, C-2, E-4, E-5, E-6, E-7
- **LOW (8):** A-4, A-7, B-4, B-5, B-6, C-3, D-1..D-6, E-1, E-8

(Issue counts cross-mapped: some category-E gaps are the test side of category-A/B/C bugs.)

---

## Undocumented invariants worth promoting to the TUI skill reference

1. **`_init_fields` is the single source of truth for instance-field defaults.** Both `ResponseFlowEngine.__init__` and `ReasoningFlowEngine.__init__` MUST call it first; any field added to `_init_fields` is automatically inherited by `ReasoningFlowEngine` (this is already documented; promote the *negative* form: do not add fields directly to either `__init__`).

2. **`_dispatch_non_normal_state` returning `False` means the state has just transitioned to NORMAL and the *current* line still needs handling.** Today the caller jumps straight to `_dispatch_prose`, skipping NORMAL-state code detection. This is the source of A-1.

3. **`_DimRichLogProxy` only intercepts `write_with_source`.** Any other method on `CopyableRichLog` that the engine calls bypasses the dim-italic wrap. This bites `write_inline` (D-5) and `write` (B-3).

4. **`flush()` invariants:** must leave `_state == "NORMAL"`, `_active_block is None`, `_math_lines == []`, `_pending_source_line is None`, `_partial == ""`, `_code_fence_buffer == []`, `_block_buf` empty, `_emitted_media_urls == set()`. (Footnote/citation collections are intentionally *not* cleared until after their respective render passes.)

5. **`_LineClassifier` is currently parallel implementation, not a dependency.** Either consolidate (preferred) or delete; do not let it linger as a third source of truth.

6. **MARKDOWN_ENABLED kill-switch only takes effect in `MessagePanel.on_mount()`** — once an engine is constructed, toggling the env var has no effect on it.

---

## Overall score

**6 / 10**

Strengths: clean separation of `_init_fields`, well-named state machine, `_dispatch_*` decomposition. Tests cover the happy paths and most state transitions thoroughly.

Weaknesses: A-1 is a real bug that will silently render valid markdown wrong. A-3 turns into hard crashes under `python -O`. C-1 is technical-debt rot already setting in (parallel classifier with no callers). B-1/B-3/D-5 mean reasoning panel rendering diverges from response panel rendering in ways nobody has noticed yet because no test asserts on the dim-italic wrap path through emojis/inline. The engine *works* for common traffic; it has cliffs at the edges and quietly accumulating divergence between the two engines.
