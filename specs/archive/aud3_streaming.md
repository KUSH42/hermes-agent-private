# AUD3 — Streaming + Rendering Audit (2026-05-18)

Scope: `hermes_cli/tui/streaming_microcopy.py`, `inline_prose.py`, `character_pacer.py`, `content_classifier.py`, `response_flow.py`, `math_renderer.py`, `body_renderers/*`, `_dedup_utils.py`, `agent_phase.py`, `ansi.py`, `_ansi.py`, `osc52.py`, `osc8.py`, `osc_progress.py`, `_osc_writer.py`, `cwd_strip.py`, `services/io.py`, `tool_blocks/_streaming.py` (cross-references).
Reviewer: opus subagent
Files inspected: 22 (production), plus `docs/streaming-concept.md`, `docs/concept.md`.
Filter: skipped issues closed by AUD2-ST (commits `eb7d42a76`, `c08684de7`).

---

## HIGH (correctness / leaks / crashes)

### H-ST-1: `_apply_write_to_log` tail-window clear+rewrite drops every line outside the 32-tail window from the visible prose log (I-3 violation)
- Location: `hermes_cli/tui/response_flow.py:1268-1271`
- Problem: In the tail-window partial-rewrite branch (`logical_index >= len(self._log_texts) - 32`), the code calls `self._prose_log.clear()` (which resets the **entire** RichLog via `super().clear()` at `widgets/renderers.py:369-375` and `widgets/prose.py:416-425` — `_logical_count=0`, `_source_ops.clear()`, `_inline_lines.clear()`, `_inline_emit_seen.clear()`) and then only re-emits `_log_texts[tail_start:]`. The comment "Earlier entries are already scrolled off screen; no clear needed" is incorrect — `clear()` is a global widget reset, not a tail-only operation. After the rewrite the engine's `_log_texts`/`_log_plains` still hold N entries but the widget only renders 32, breaking concept I-3 ("`len(_log_texts) == len(_log_plains) == _logical_index` advance in lock-step" — runtime divergence with the widget's `_logical_count`). Any subsequent scroll-up, reflow replay, or `get_selection` over earlier indices will read inconsistent state.
- Fix sketch: Don't call `_prose_log.clear()`; either (a) use `_rewrite_text_at` (already used in the inline path) for the tail-only mutation, or (b) replay the full `_log_texts`/`_log_plains` after clear (the "deep rewrite" branch at line 1282-1284 already does this) — the partial replay is the bug.
- Test: `_apply_write_to_log` with `_logical_index > 32` rewrites at `_logical_index - 1`; assert that `_prose_log._source_ops` still contains every committed line (count == `len(self._log_plains)`), not just 32.

### H-ST-2: `response_flow._strip_trailing_emoji_shortcodes` and emoji patterns duplicated verbatim in `_dedup_utils.py` — manual-sync drift risk
- Location: `hermes_cli/tui/response_flow.py:172-178, 252-259` vs `hermes_cli/tui/_dedup_utils.py:15-29`
- Problem: `_EMOJI_RE`, `_EMOJI_BASE`, `_EMOJI_MOD`, `_TRAILING_EMOJI_RE`, `_normalise_trailing_emoji`, `_strip_trailing_emoji_shortcodes` are defined in BOTH files with a literal "If the pattern ever changes, update BOTH files" comment in `_dedup_utils.py:13-14`. M-SR-6 created `_dedup_utils._ring_norm` precisely to eliminate this drift; the helper module then re-introduced parallel copies of the inputs. Concept I-2 FM-3 explicitly cites mismatched-norm drift as the leak class this consolidation closes. Future maintainers who update one pattern but not the other will reintroduce a silent FM-3 dup-class.
- Fix sketch: Delete the response_flow.py copies (lines 172, 252-259) and re-export them from `_dedup_utils.py` alongside `_ring_norm`. The `@lru_cache(maxsize=512)` size on response_flow's `_strip_trailing_emoji_shortcodes` is the only behavioural difference (vs 128 in `_dedup_utils`) — bump the helper to 512 and use it everywhere.
- Test: AST invariant: scan response_flow.py for `re.compile.*EMOJI` and `_normalise_trailing_emoji|_strip_trailing_emoji_shortcodes` definitions; assert zero matches outside `_dedup_utils.py`.

### H-ST-3: `commit_paragraph` advances `_logical_index` and appends to `_log_texts`/`_log_plains` even when `write_fn` returns None/True but DID NOT write a row
- Location: `hermes_cli/tui/response_flow.py:1073-1081`
- Problem: For `kind="inline"`, `write_fn` is `lambda _rt, _p: self._prose_log.write_inline(spans)` which can return `True` (wrote), `False` (de-duped — guarded), or **any non-False truthy** value. The current `result is False` check correctly bails on explicit False. But `InlineProseLog.write_inline` at `widgets/prose.py:113-114, 119-125, 145-151` returns `False` on Sub-fix A/B/C dedups — good. However, the `_DimRichLogProxy.write_inline` path (`response_flow.py:647-670`) returns `None` (no explicit return). If a future `write_inline` variant or proxy returns `None` after silently dropping a write (e.g. on widget-detach race), the engine still advances `_logical_index += 1` and appends, breaking I-3 (engine view drifts ahead of widget). The contract is fragile because the chokepoint trusts an external callable to encode "didn't write" as `False` rather than `None`/`True`-equivalent.
- Fix sketch: Tighten contract to `result is True` for advance (negation of current). Update `write_inline`/`_DimRichLogProxy.write_inline` to return `True` on success and `False` on skip. Add docstring on `commit_paragraph` clarifying "write_fn must return True on successful append; anything falsy is treated as dedup". Then change line 1075 to `if not result: return False`.
- Test: write_fn that returns `None` after dropping the write must NOT advance `_logical_index`; assert `_logical_index` unchanged and `_log_texts` length unchanged.

### H-ST-4: `play_effects_async` busy-check race — two concurrent callers both pass the `if self.app._suspend_busy: return False` gate before either sets the flag
- Location: `hermes_cli/tui/services/io.py:287-299`
- Problem: The check at line 287 reads `_suspend_busy` and the set at line 290 are not atomic. Two callers (e.g. two near-simultaneous `/tte` invocations from the user, or one user + one programmatic via lifecycle hook) can both observe `False` and both enter the suspend; the second `with self.app.suspend()` is a programming error on Textual (nested suspend). Both `finally` blocks then write `_suspend_busy = False`. Concept §io: suspend should be exclusive.
- Fix sketch: Use a `threading.Lock` or, since this method only runs on the event-loop thread (it's `async`), use a CAS-style check-and-set in a single statement: `if self.app._suspend_busy: return False; self.app._suspend_busy = True` is fine *only* if no `await` separates the two — which is the case here, so this is actually safe inside a single coroutine but NOT safe across `play_effects_blocking` callers since they go through `run_coroutine_threadsafe` and can be scheduled back-to-back. Adopt `app._suspend_lock = asyncio.Lock()` and `async with ... try_acquire`.
- Test: Two `play_effects_blocking` calls back-to-back from worker threads on a busy event loop; assert exactly one returns True.

---

## MEDIUM (degraded UX, perf, hygiene)

### M-ST-1: `_pool_inflight_count` and `_classify_cache_hits/_misses` global counters mutated across executor threads without lock — racy gauge
- Location: `hermes_cli/tui/services/tools.py:42, 67-85`; `hermes_cli/tui/content_classifier.py:53-65, 196-204`
- Problem: `_pool_inflight_count` is incremented in `_classify_with_timeout` (line 69) which runs on the submitting thread; cache hit/miss counters in `_cached_classify` run on the classifier worker pool (`thread_name_prefix="hermes-classifier"`, max_workers=6). `global counter += 1` is not atomic in Python bytecode (`LOAD_GLOBAL/LOAD_CONST/BINARY_ADD/STORE_GLOBAL`); two workers can observe the same pre-value and both write same post-value, dropping increments. The pool runs at most 6 concurrent workers and `_classify_with_timeout` is single-caller (event loop), so the in-flight gauge is mostly accurate, but hit/miss counters can drift over a long session — surfacing wrong cache stats in any diagnostic.
- Fix sketch: Either wrap counters in `threading.Lock`, or move them off shared state — make `_cache_info()` return a snapshot built from `_classify_cache` membership (currsize) and an `itertools.count()`-style atomic counter.
- Test: 100 concurrent `_cached_classify` calls hitting the same key; assert `_cache_info().hits + .misses == 100` exactly.

### M-ST-2: `inline_prose._sixel_warned` module-global mutated from `_render` running in worker thread (`_prerender_line_images` calls `get_strips` → `_render` from a worker)
- Location: `hermes_cli/tui/inline_prose.py:99, 223-269`
- Problem: `_sixel_warned: bool = False` is written at line 265 (`_sixel_warned = True`) inside `_render`, which is called via `get_strips` from `InlineImageCache`. Halfblock pre-render is offloaded to a worker thread (`widgets/prose.py` docstring at line 454 says "halfblock path: offloads PIL resize to a worker thread"). Two workers can each see `False`, both warn, both write `True` — minor duplicate warning. More importantly, the `_reset_image_cache()` test helper at line 328-334 resets it without a lock, which is fine for tests, but the production write path has no memory-barrier guarantee.
- Fix sketch: Move warn flag to the cache instance and gate by a `threading.Lock`, or use `warnings.warn` once-per-process via Python's stacklevel/`simplefilter`.
- Test: Two threads call `_render` with `SIXEL` cap concurrently on a fresh cache; assert exactly one `warnings.warn` call observed via `pytest.warns`.

### M-ST-3: `streaming_microcopy.StreamingState.total_lines` and `total_bytes` dataclass fields are dead — read by zero callers
- Location: `hermes_cli/tui/streaming_microcopy.py:35-36`
- Problem: `total_lines` and `total_bytes` are declared as `int | None = None` on `StreamingState` but no caller in the codebase reads them (`grep -rn "total_lines\|total_bytes" hermes_cli/tui/streaming_microcopy.py hermes_cli/tui/tool_blocks/_streaming.py` shows only the declarations). They're remnants of an abandoned "show N/M lines" microcopy variant. Carrying them on every microcopy state inflates per-tick allocation marginally; carrying them in the dataclass docstring/spec is documentation drift.
- Fix sketch: Delete both fields. If a future microcopy needs them, re-add then.
- Test: `dataclasses.fields(StreamingState)` returns exactly the live fields.

### M-ST-4: `_render_worker` in `_flush_math_block` schedules `_mount_math_unicode` via `safe_call_from_thread` but uses the worker-captured `_app2` ref, not re-checking detach
- Location: `hermes_cli/tui/response_flow.py:2406-2430`
- Problem: The worker captures `_app2 = getattr(self._panel, "app", None)` at the start (line 2408) but the late-arriving `_mount_math_unicode` (called via `safe_call_from_thread`) runs on the event loop and writes to `self._prose_log` / `_log_texts` / `_logical_index` (`response_flow.py:2432-2443`). Between worker start (panel attached) and event-loop dispatch (worker finishes 1-10s later), the panel may have detached (`self._detached = True`), the prose log may have been swapped, or `flush()` may have run and reset `_log_plains`. `_mount_math_unicode` does not check `self._detached` before calling `self._sync_prose_log` and `self._commit_to_log`. Result: a late math block lands on a stale/cleared engine, possibly raising or appending to a reset log out of order.
- Fix sketch: Add `if self._detached: return` at the top of `_mount_math_unicode` and `_mount_math_image`. Mirror the pattern from `_route_partial`/`feed` entry guards.
- Test: Mount a math block; immediately call `engine.teardown()`; complete the worker's call to `_mount_math_unicode` — assert no exception and `_log_plains` unchanged.

### M-ST-5: I-3 invariant violations are logged at WARNING (not raised in test mode) — drift can ship to production undetected
- Location: `hermes_cli/tui/response_flow.py:942-968`
- Problem: `_assert_log_invariant` warns on both `len(_log_texts) != len(_log_plains)` and `len(_log_texts) != _logical_index` (line 945-960). Concept I-3 explicitly says "future hardening spec may promote one or both to assertion-level" (`streaming-concept.md:133`). With H-ST-1 above, this gate would have caught the bug at runtime — but only as a log line nobody reads. In tests there's no fail-fast; CI is green even when the invariant is broken.
- Fix sketch: Add a class-level `_STRICT_INVARIANT` flag (default False); in test fixture set it True; when True, raise `AssertionError` instead of `_log.warning`. Production stays log-warn; tests fail loudly.
- Test: Add `test_assert_log_invariant_raises_in_strict_mode` — patch `engine._STRICT_INVARIANT = True`, mutate `_log_texts` length, call `_assert_log_invariant("test")`, expect AssertionError.

### M-ST-6: `commit_paragraph` ISPD-1 rewrite path silently swallows write_fn — image-bearing inline gets `_apply_write_to_log` despite EOPD note that this destroys ImageSpans
- Location: `hermes_cli/tui/response_flow.py:1018-1029`
- Problem: When `kind="inline"` and ISPD-1 trailing-emoji dedup fires, the branch at line 1023 calls `_apply_write_to_log(len(_log_plains) - 1, rich_text)` **only when `kind == "prose"`** — the `kind == "inline"` path falls through to `return False` without rewriting. This is correct intent (ImageSpan preservation). But the gating condition `len(plain) > len(_last) and kind == "prose"` is asymmetric: a longer trailing-emoji inline incoming would have been a candidate for rewrite via `_rewrite_text_at` (which CAN preserve ImageSpans — see H-SR-2 path at line 1262-1267). Today's code just drops the longer variant.
- Fix sketch: Extend the ISPD-1 rewrite branch to call `_rewrite_text_at(len(_log_plains) - 1, rich_text, plain)` when `kind == "inline"` and `len(plain) > len(_last)` — this path was added by AUD2-ST H-SR-2 for exactly this case but wasn't wired into ISPD-1's inline branch.
- Test: Send "foo May 17" then "foo May 17 🐸" through `_commit_to_log_inline`; assert the rendered last line is the longer string (rewritten in place), not the short one.

### M-ST-7: `_classify_cache` (`OrderedDict`) read/mutated from classifier worker pool without lock — dict mutation under concurrent access can raise/corrupt
- Location: `hermes_cli/tui/content_classifier.py:48-65`
- Problem: `_classify_cache` is an `OrderedDict` mutated from worker threads (`_cached_classify` is called from `_classify_with_cancel` which runs on `_CLASSIFIER_EXECUTOR`). Operations `move_to_end`, `popitem`, `__setitem__` are not atomic across threads. With max_workers=6 and CPython's GIL these are *probably* safe (each individual dict op is one bytecode), but the read-then-`move_to_end` sequence at line 56-59 is a check-then-mutate that can interleave: thread A reads key, thread B evicts it, thread A's `move_to_end` raises KeyError.
- Fix sketch: Wrap cache access in a single `threading.Lock`. Alternatively, switch to `functools.lru_cache` (thread-safe internally) and accept the larger memory cost — concept doc note at line 193-195 already discusses this tradeoff.
- Test: 50 concurrent `classify_content` calls on distinct keys near capacity (16); assert no KeyError raised, final `cache_info().currsize <= 16`.

### M-ST-8: `_dispatch_prose` runtime `assert self._state == "NORMAL"` — `python -O` strips it; failure mode is silent state-machine drift
- Location: `hermes_cli/tui/response_flow.py:1860-1862`
- Problem: `assert self._state == "NORMAL", f"_dispatch_prose called with _state={self._state!r}; expected NORMAL"` is a real correctness invariant — if the state machine ever falls through from IN_CODE/IN_MATH to prose dispatch without resetting, the assertion catches it. But Python's `-O` flag (used in some prod deployments / packaged wheels) strips `assert` statements; the rest of `_dispatch_prose` then runs with stale state and writes prose to a partially-active code block context. Concept-wise this protects the I-1/I-3 contract for prose commits.
- Fix sketch: Replace with explicit `if self._state != "NORMAL": _log.error(...); return` — preserves the safety check under `-O`. Or convert to a custom `_invariant(...)` helper that raises `RuntimeError` unconditionally.
- Test: Force `_state = "IN_CODE"`, call `_dispatch_prose("foo", False)` with `python -O`; assert `_log.error` was called and no prose write happened.

### M-ST-9: `_classify_with_cancel` cancel-on-entry is the only cancel point — slow classifier ignores cancel for the entire 50ms+ duration
- Location: `hermes_cli/tui/services/tools.py:45-57, 60-86`
- Problem: The cancel_event is checked once at line 55 ("at entry"); if `classify_content` is already running (50ms budget, but `_classify_uncached` does multiple regex + JSON parses), the cancel_event is ignored. Comment at line 48-51 acknowledges this. With max_workers=6 and `_pool_inflight_count` growing during burst, the timeout fires (line 74) but the worker is **still using a CPU slot** for up to 50ms+. The "starvation" log at line 77 is the symptom, not the fix — and the pool is then unavailable to subsequent classifiers, who all hit the timeout and fall back to TEXT. Under sustained burst the cache is bypassed (every payload is "TEXT, 0.0").
- Fix sketch: Add cancel_event checks at each deadline gate inside `_classify_uncached` (lines 89-90, 102-103, 148-151 — they already check `time.monotonic() > _deadline`; piggyback the cancel check). Even partial-cooperative cancel reduces pool starvation during burst.
- Test: Submit 12 classifier tasks back-to-back, cancel half mid-flight; assert `_pool_inflight_count` returns to 0 within 60ms (vs 300ms today).

### M-ST-10: `_make_rule` uses `Text("─" * w)` for a potentially-huge `w` — large width allocates a giant string for every prose rule
- Location: `hermes_cli/tui/response_flow.py:402-421`
- Problem: `_make_rule` computes `w` from `log_widget.size.width` then caps to `app.size.width - 6`. On a 4K terminal at narrow font this can be 400+ cells. Constructing `Text("─" * 400)` allocates a 400-char string and a Rich Text object per rule. `_emit_rule` is called for every `---` markdown line and every CSDP-2.A heading+rule combine. For a long doc with 50 rules, ~20KB extra strings per turn, then ringed via `_log_texts.append`. Memory churn during streaming is observable.
- Fix sketch: Cache `_make_rule` keyed on `(w, style_id)` with `lru_cache(maxsize=4)`. Width rarely changes mid-turn.
- Test: Call `_make_rule(log)` 100 times; assert no more than 4 distinct `Text` objects allocated (by id()).

### M-ST-11: `_emoji_mounts` counter never decremented on widget unmount; cap reaches 50 then silently drops all subsequent emoji
- Location: `hermes_cli/tui/response_flow.py:835, 2150-2156, 2123-2130 (decrement_emoji_mount unused)`
- Problem: `decrement_emoji_mount` exists at line 2123 as a "preventive" hook but is called by zero production sites. `_emoji_mounts` is incremented at line 2156 inside `_do_mount` and reset only in `flush()` (line 2264) — once per turn. A long turn that streams >50 emoji-bearing lines hits the cap at line 2150-2154 and **silently drops** every subsequent emoji image (logged at DEBUG only). The user sees text gaps where images should be.
- Fix sketch: Wire `decrement_emoji_mount` to the emoji widget's `on_unmount` handler so the cap tracks live mounts, not cumulative mounts. Alternatively, bump cap to 200 and log at WARN when cap is hit.
- Test: Mount 50 emoji widgets, unmount 25, mount 25 more; assert all 25 new ones rendered (not dropped).

### M-ST-12: `osc8._cwd` cached once per `inject_osc8` call — but the function is called for every prose line, so `os.getcwd()` syscalls scale with line count
- Location: `hermes_cli/tui/osc8.py:103-110`
- Problem: Comment at line 103 says "hoist os.getcwd() out of per-match closure". Correct as far as it goes — within a single `inject_osc8` call, `_cwd` is computed once. But the function itself is called per-line (every prose line that has a path). A 10k-line response with relative paths makes 10k getcwd() syscalls. `os.getcwd()` is reasonably cheap but is a real syscall on Linux.
- Fix sketch: Lift `_cwd` to a module-level `@lru_cache(maxsize=1)` with a TTL or explicit invalidation on `/cd` command. Or have callers pass a cached cwd through.
- Test: Microbench: 1000 calls to `inject_osc8` with relative paths; assert <100 `os.getcwd()` calls (verified via mock).

### M-ST-13: `_render_worker` (math block) does not capture self.detached; worker continues PIL rasterisation after teardown
- Location: `hermes_cli/tui/response_flow.py:2406-2430`
- Problem: `_render_worker` is spawned via `_app.run_worker(_render_worker, thread=True)` and runs `_get_math_renderer().render_block` (matplotlib PIL render — can take seconds for complex equations). If the engine is torn down mid-render (`teardown()` sets `_detached = True`), the worker continues to completion and uses CPU/memory for a result that will be discarded by `_mount_math_unicode/_mount_math_image`'s detach check (if M-ST-4 fix is applied). Worse, the matplotlib figure handles can leak if the worker is killed mid-`savefig`.
- Fix sketch: Pass a `threading.Event` into the worker; check `if self._detached or stop_event.is_set(): return` between `render_block` and the call_from_thread dispatch.
- Test: Start a slow math render; call `teardown()` immediately; assert the worker exits within 100ms of teardown (not at matplotlib's natural completion).

---

## LOW (cleanup, naming, docs)

### L-ST-1: `_DUP_BODY_MIN_LEN` constant only used by tests — production code is dead but the constant lives in the production file
- Location: `hermes_cli/tui/response_flow.py:271-272`
- Problem: Comment explicitly says "no production callsites remain; retained only for legacy test imports". A test-only constant in production code is hygiene drift; the value is also wrong (40) for the new ring-based dedup but tests will lock that wrong value into asserts.
- Fix sketch: Move to `tests/tui/_streaming_test_fixtures.py` (or similar test helper) and update the four test files importing it to use the new path. Then delete from response_flow.py.

### L-ST-2: `_TURN_ABORT_SENTINEL` typed as `object` — queue type signature is now `str | None | object`, eroding type safety
- Location: `hermes_cli/tui/services/io.py:32`
- Problem: `_output_queue` was originally `asyncio.Queue[str | None]`; the H-AS-5 sentinel widens the runtime type. Static analysers (`mypy`, `pyright`) lose the ability to flag wrong types being enqueued.
- Fix sketch: Define a `Literal[_TURN_ABORT_SENTINEL]`-typed sentinel via `enum.Enum` with a single member (`class _Sentinel(Enum): TURN_ABORT = "_TURN_ABORT_SENTINEL"`). Update queue type to `str | None | _Sentinel`.

### L-ST-3: `_emoji_mounts` reset on `flush()` only — not on `teardown()`
- Location: `hermes_cli/tui/response_flow.py:885-902, 2264`
- Problem: `teardown` clears many fields (line 891-902) but not `_emoji_mounts`. If teardown is called without a preceding flush (test path or error recovery), the next turn would start with a non-zero counter, eating the budget.
- Fix sketch: Add `self._emoji_mounts = 0` to `teardown()`.

### L-ST-4: `streaming-concept.md` Naming note says `commit_paragraph` is the unified name, but the alias `_commit_with_ring` is still the call site of choice in 6+ internal methods (`_do_commit`, `_commit_to_log`, `_commit_to_log_inline`)
- Location: `docs/streaming-concept.md:83`; `hermes_cli/tui/response_flow.py:1093, 1144, 1176, 1198`
- Problem: Per the doc, EOPD-1 renamed the chokepoint; `_commit_with_ring = commit_paragraph` at line 1093 keeps the old name alive "for tests, etc." But internal call sites STILL use `_commit_with_ring` rather than `commit_paragraph` — drift between concept vocabulary and implementation. New contributors will not know which is canonical.
- Fix sketch: Rewrite the three internal call sites to use `commit_paragraph` directly; mark `_commit_with_ring` `# DEPRECATED — backwards-compat alias, do not use in new code`. Then schedule deletion in a future revision.

### L-ST-5: `_DUP_TRACE_SITES` re-exported as a class attribute on `ResponseFlowEngine` at line 800, but module-level tuple is the authoritative source
- Location: `hermes_cli/tui/response_flow.py:77-86, 800`
- Problem: Two names for the same tuple. Adds confusion: which is canonical?
- Fix sketch: Delete the class-level re-export. Tests/callers can import from the module directly.

### L-ST-6: `MathRenderer` instance is a singleton via `_get_math_renderer()` but the class is stateless — needless lazy-init machinery
- Location: `hermes_cli/tui/math_renderer.py:100-130`; `hermes_cli/tui/response_flow.py:231-239`
- Problem: `MathRenderer.render_unicode` and `render_block` have no instance state; the class could be a module of free functions. The singleton+lazy-init pattern (line 234-239) exists only to defer the `from hermes_cli.tui.math_renderer import MathRenderer` import — but that import is cheap (no matplotlib import until `render_block` is called).
- Fix sketch: Replace with module-level functions `render_unicode_math(latex)` / `render_block_math(latex, dpi)`. Delete `MathRenderer` class.

### L-ST-7: `Phase.TOOL_EXEC` is declared but never assigned to `app.status_phase` anywhere in the streaming pipeline
- Location: `hermes_cli/tui/agent_phase.py:17`; cross-ref `services/io.py`
- Problem: The IO consumer only sets `status_phase` to `IDLE`, `REASONING`, `STREAMING`. `TOOL_EXEC` is presumably set elsewhere (tool handlers) but the streaming consumer never observes it. If tool execution overlaps with streaming, who owns the phase write?
- Fix sketch: Audit `app.status_phase = ` assignments project-wide; document who owns `TOOL_EXEC` vs `STREAMING` transitions in `agent_phase.py` docstring.

### L-ST-8: `osc52.write` returns `CopyResult(success=True, ...)` even when the `_osc_writer.write_osc(app=app)` driver-write path silently swallows in its `except Exception` (`_osc_writer.py:35-36`)
- Location: `hermes_cli/tui/osc52.py:97-104`; `hermes_cli/tui/_osc_writer.py:35-41`
- Problem: When `app._driver.write(str_seq)` raises (e.g. driver closed mid-write), `_osc_writer.write_osc` falls through to `os.write(sys.stdout.fileno(), ...)`. The os.write may also fail (line 40-41), and then `_osc_writer.write_osc` returns without raising. Caller `osc52.write` has no way to know — it returns `success=True` unconditionally on the app-driven path.
- Fix sketch: Make `_osc_writer.write_osc` return `bool` (True on success); propagate to `osc52.write` so `CopyResult.success` reflects reality.

---

## Summary
Counts: H=4, M=13, L=8
Total: 25 issues.
