# TUI Deep Audit v2 — 2026-05-13 (post-spec-01..13)

**Scope:** `hermes_cli/tui/` (~65k LOC) + bundled skins + `tests/tui/`.
**Method:** 6 parallel Opus subagents on disjoint slices (architecture, threading, streaming, widgets, skin/animation, perf/exceptions/tests). Read-only.
**Baseline:** all 86 findings from `2026-05-13-tui-deep-audit.md` are landed (specs 01..13, polish/* PRs, EXC-V2, AXIS-V2, LIFE-V2, MOD-R1..R5, SPEC-SWAP, SPEC-CRL-CLEAR, SPEC-FCR, TAUD-1..18). This pass hunts for **survivors, regressions introduced by the fixes, and gaps the prior audit missed**.

**Severity scale:** HIGH = correctness/maintenance hazard or user-visible breakage; MED = real smell w/ measurable cost; LOW = worth noting.

---

## Finding index

| ID       | Sev  | Title                                                                            |
|----------|------|----------------------------------------------------------------------------------|
| ARC2-1   | HIGH | Broken `plan_panel_stub` import in v2 layout (swallowed)                         |
| ARC2-2   | HIGH | `_clear_thinking_reserve` defined twice in `widgets/__init__.py` (silent shadow) |
| ARC2-3   | HIGH | 12+ cross-pkg imports of private `_grammar/_shared/_streaming/_frame` modules    |
| ARC2-4   | MED  | Dead re-exports in `overlays/__init__.py` `__all__`                              |
| ARC2-5   | MED  | `tool_panel/__init__` exports 10 private mixin names nobody imports              |
| ARC2-6   | MED  | `services/__init__.py` exports 13 of 23 service modules — split regime           |
| ARC2-7   | MED  | `child_panel.py` shim still alive after ARC-13 retirement                        |
| ARC2-8   | MED  | `widgets/__init__.py` is a god-package importing every widget at import time     |
| ARC2-9   | MED  | `tool_payload.py` Phase B docstring; `ResultKind.BINARY` has no consumer         |
| ARC2-10  | MED  | `types/` package houses one class (`SkillCandidate`)                             |
| ARC2-11  | MED  | `ResultKind`/`ToolPayload` lazy-imported in 50+ sites; one uses `__import__()`   |
| ARC2-12  | MED  | Two "hooks" services overlapping: `AppHooksService` vs `AgentLifecycleHooks`     |
| ARC2-13  | MED  | Underscore-prefixed names imported across pkgs (`_strip_ansi`, `_get_renderer`)  |
| ARC2-14  | LOW  | 56 inline `from hermes_cli.*` imports in `app.py` — lazy-import overuse          |
| ARC2-15  | LOW  | `widgets/__init__.py` import-time pulls `overlays._aliases` (wrong direction)    |
| ARC2-16  | LOW  | Package-level `_`-prefix modules (`_app_constants`, `_app_utils`, `_ansi`)       |
| ARC2-17  | LOW  | `__all__` advertises `_`-names (encourages star-import of internals)             |
| ARC2-18  | LOW  | Transitional shim comments accumulating w/o retirement criteria                  |
| ARC2-19  | LOW  | `headless_session.py` orphaned from live `cli.py`                                |
| ARC2-20  | LOW  | Inconsistent `_`-prefix convention on subpackage module filenames                |
| THR2-1   | HIGH | `_AnimatedEmojiWidget._advance_frame` self-perpetuating timer (no guard/track)   |
| THR2-2   | HIGH | `_AnimatedEmojiWidget.on_mount` worker bare `call_from_thread` (no try)          |
| THR2-3   | HIGH | `BashService._exec_sync` per-line `call_from_thread` — event-loop flood          |
| THR2-4   | MED  | `ThemeManager._source_path` torn read across watcher thread + event loop         |
| THR2-5   | MED  | `tool_panel/_footer._render_in_worker` reads `is_mounted` from worker            |
| THR2-6   | MED  | `ClipboardService._cancel_evt` reassigned without lock                           |
| THR2-7   | MED  | `services/commands.py` 10s revert-SDF / preview-engine timers untracked          |
| THR2-8   | MED  | `tool_group._sweep_abandoned_children` no `is_mounted` guard                     |
| THR2-9   | MED  | `overlays/_legacy.py` worker `call_from_thread` lacks RuntimeError catch         |
| THR2-10  | MED  | `services/tools._state_lock` non-reentrant + plan_broker callout                 |
| THR2-11  | MED  | `AnimationClock.subscribe/unsubscribe` not thread-safe (discipline gap)          |
| THR2-12  | MED  | `_NotifyListener._on_event` marshalling-by-convention only                       |
| THR2-13  | LOW  | `MpvPoller.stop` 0.5s join + null handle leaks zombie pollers                    |
| THR2-14  | LOW  | `app.on_unmount` static timer-sweep tuple — additions silently leak              |
| THR2-15  | LOW  | InterruptOverlay countdown timer re-entry between `_tick`→`_activate`            |
| THR2-16  | LOW  | `CharacterPacer._timer` not weak-bound to widget — fires post-unmount            |
| THR2-17  | LOW  | `_sweep_abandoned_children` + `sessions_poll_timer` not in ILMIXIN-1 scope       |
| THR2-18  | LOW  | `_banner_data_cache` daemon worker can leave partial cache on exit               |
| STR2-1   | HIGH | `flush()` IN_MATH branch forgets to `flush()` an orphan `_active_block`          |
| STR2-2   | HIGH | `_commit_to_log_inline` ISPD-1 rewrites prev line via `_apply_write_to_log`, destroying its ImageSpans |
| STR2-3   | HIGH | `_TRAILING_EMOJI_RE` `☀-➿` range eats `✓ ✗ ← → ↑ ↓`, and bare ZWJ/FE0F as graphemes |
| STR2-4   | HIGH | `PartialJSONCodeExtractor.feed` is O(n²) on `self._buf[1:]` per char             |
| STR2-5   | HIGH | `PartialJSONCodeExtractor` doesn't pair UTF-16 surrogates — emits lone surrogates|
| STR2-6   | MED  | `_handle_unknown_state` clears `_prev_raw` but `finally` rewrites it same line   |
| STR2-7   | MED  | `_get_prose_width` blanket `except Exception` with no `il-ex-1-exempt` tag       |
| STR2-8   | MED  | `_emit_rule` ring check runs before `_sync_prose_log` may clear the ring         |
| STR2-9   | MED  | Inline-math substitution in `_dispatch_prose` runs on raw line pre-buffering     |
| STR2-10  | MED  | Math worker leaves orphan PNG on detached-panel mount failure                    |
| STR2-11  | MED  | `microcopy_line` empty-Text return silently disables microcopy on unknown cat    |
| STR2-12  | MED  | `_update_microcopy` no `_abandoned` early-return — pulse restarts post-stop      |
| STR2-13  | MED  | `_dup_body_ring` updated in `_commit_to_log_inline` but NOT in `_commit_to_log`  |
| STR2-14  | MED  | `_render_footnote_section` single `_sync_prose_log` for multi-write loop         |
| STR2-15  | MED  | `_last_prose_plain` instance attr never initialised in `_init_fields`            |
| STR2-16  | MED  | `_route_partial` exception handler resets `_state` but leaves `_partial`         |
| STR2-17  | MED  | `_emit_rule` combined `heading_key + "\n---"` ring key is dead — never collides  |
| STR2-18  | LOW  | `_LITERAL_ANSI_RE` matches only `\x1b…`; misses `\033…` and `…`            |
| STR2-19  | LOW  | AGENT-microcopy double-gutter latent if path routed through `_microcopy_text`    |
| STR2-20  | LOW  | `_cached_classify` re-slices an already-truncated input; redundant work          |
| STR2-21  | LOW  | `flush()` doesn't reset `StreamingBlockBuffer` internal state (engine-reuse)     |
| STR2-22  | LOW  | `InlineImageCache._render` writes to `sys.__stdout__` on cache miss in render    |
| STR2-23  | LOW  | `_DimRichLogProxy.__getattr__` forwards `clear()`; `_plain_list` not cleared     |
| STR2-24  | LOW  | `_emit_complete_code_block` ordering fragile — heading flush required defensively|
| STR2-25  | LOW  | `_write_prose_inline_emojis` no per-turn `_MAX_EMOJI_MOUNTS` cap (LRU bounds it) |
| WID2-1   | HIGH | `MinSizeBackdrop` not a `ModalOverlayMixin` — modal stack desync on removal      |
| WID2-2   | MED  | `action_dismiss_autocomplete` bypasses `_resolve_assist` (ILASSIST-1 violation)  |
| WID2-3   | MED  | `_NowSection.show_call` mounts same-id child before async remove completes       |
| WID2-4   | MED  | `SubAgentPanel._open_time` captured in `__init__`, not `on_mount`                |
| WID2-5   | MED  | `InterruptOverlay.present(replace=…)` focus gap during pop→re-push               |
| WID2-6   | MED  | `CompletionOverlay` not in modal arbiter; escape order misroutes                 |
| WID2-7   | MED  | `HermesInput.can_focus` as `@property` may be ignored by Textual traversals      |
| WID2-8   | MED  | `ContextMenu.show()` `push_modal` runs before `await child.remove()` — re-entry  |
| WID2-9   | LOW  | `SkillPickerOverlay` duplicate escape binding (`dismiss_picker` vs `dismiss_modal`)|
| WID2-10  | LOW  | `InterruptOverlay` BINDINGS shadow mixin's escape with wrong action name         |
| WID2-11  | LOW  | `ReferenceModal.show_overlay()` not re-entry guarded                             |
| WID2-12  | LOW  | `StatusBar.watch(app, …)` not unwatched on unmount                               |
| WID2-13  | LOW  | `_PlanEntry.on_key` escape unconditionally `event.stop()` even on failure        |
| WID2-14  | LOW  | `SubAgentHeader.compose` reassigns instance attrs each compose                   |
| WID2-15  | LOW  | `_BudgetSection.on_click` no `has_focus_capturing_modal()` check                 |
| WID2-16  | LOW  | `PreviewPanel._render_syntax` swallows pygments errors silently                  |
| WID2-17  | LOW  | `Tooltip` mount can DuplicateIds on rapid hover                                  |
| WID2-18  | LOW  | `dismiss_top_modal` swallows `dismiss_overlay` exception → UX freeze             |
| WID2-19  | LOW  | `DrawbrailleOverlay` class-level mutable scalar state                            |
| WID2-20  | LOW  | `HermesInput.on_focus` blur-redirect doesn't `event.stop()`                      |
| WID2-21  | LOW  | `ToolsScreen` calls `pop_modal` twice on dismiss (no-op but brittle)             |
| SKN2-1   | HIGH | `_get_sine_table` `lru_cache` keys before `period = min(period, 2048)` — IndexError on >2048 |
| SKN2-2   | HIGH | `apply_skin`/`apply_named_skin` skip `_rgb_cached.cache_clear()`; stale colours  |
| SKN2-3   | HIGH | `_color_utils._resolve_color` rejects 8-char `#RRGGBBAA` valid skin colours      |
| SKN2-4   | MED  | TTE cache GC leaves legacy `*.pkl.gz` files (v1→v2 format migration)             |
| SKN2-5   | MED  | `_DRAWBRAILLE_FALLBACK` indexes `COMPONENT_VAR_DEFAULTS` raw (VarSpec migration breaks) |
| SKN2-6   | MED  | `_get_sine_table` maxsize=64 may thrash silently                                 |
| SKN2-7   | MED  | `tool-header-max-gap` declared in 4 places but no Python/TCSS reader             |
| SKN2-8   | MED  | `CharacterPacer._reveal_failure_count` reset only on non-empty batch             |
| SKN2-9   | MED  | `sdf_splash` hard-codes `bake_timeout_s=10.0`, ignores cfg                       |
| SKN2-10  | MED  | `accent-dim` semantic only fans to one target; `*-dim` siblings drift            |
| SKN2-11  | MED  | `$drawbraille-fg` declared in both TCSS literal + Python defaults (drift)        |
| SKN2-12  | MED  | `load_dict()` skips `validate_skin_payload` — test/preview overrides unchecked   |
| SKN2-13  | LOW  | `sdf_morph` in `ANIMATION_LABELS` but not `ENGINES` — asymmetric                 |
| SKN2-14  | LOW  | `_get_carousel_engine` relies on `set_ambient_engine` returning None             |
| SKN2-15  | LOW  | `BrailleCanvas.frame()` mixes U+2800 / U+0020 (cell-width assumption)            |
| SKN2-16  | LOW  | `_apply_hot_reload_payload` may leave `_source_mtime_ns` stale on partial fail   |
| SKN2-17  | LOW  | `_HEX_RE` differs between `skin_loader` and `theme_manager`                      |
| SKN2-18  | LOW  | `_apply_overrides` bare `except` swallows non-validation exceptions silently     |
| SKN2-19  | LOW  | `_check_drift` typo-detection in inverse pass relies on `_INVERSE_ALLOWLIST`     |
| SKN2-20  | LOW  | `CrossfadeEngine.next_frame` advances both engines every tick (state drift)      |
| SKN2-21  | LOW  | `gc_banner_data_cache` only cleans `.tmp`, leaks expired `.json`                 |
| EXC2-1   | HIGH | `sub_agent_panel` `bool(os.environ.get(...))` — same bug class as TAUD-11        |
| EXC2-2   | HIGH | `BashService._proc.wait()` no timeout; `kill()` no SIGKILL escalation            |
| EXC2-3   | HIGH | `play_effects_blocking` `future.result()` unbounded — except clause unreachable  |
| EXC2-4   | HIGH | `_NotifyListener` bare `except OSError: pass` on bind/listen failure             |
| EXC2-5   | MED  | OSC52 `bytes_input` understates real input after pre-slice                       |
| EXC2-6   | MED  | ILEX-3 gate's `# il-w1:` accepts empty rationale (helper defined, never called)  |
| EXC2-7   | MED  | `_cell_px_cache` not invalidated on tty-loss latch (mux reattach)                |
| EXC2-8   | MED  | `desktop_notify._last_fired` dedup dict grows until size threshold               |
| EXC2-9   | MED  | `safe_run` `il-ex-1-exempt: swallow` tag mislabels routes-to-callback            |
| EXC2-10  | LOW  | `BashService.run()` `_running` flag can stick True on worker registration fail   |
| EXC2-11  | LOW  | `il-ex-1-exempt` tag overloaded (routes vs swallows) — review-signal dilution    |
| PRF2-1   | MED  | `kitty_graphics` image_id 32-bit wrap with no in-flight tracking                 |
| PRF2-2   | MED  | `SessionIndex.write` sync flock + rename on event loop per change                |
| PRF2-3   | MED  | `_cached_classify` keyed on uncapped 64KiB raw text (hash cost)                  |
| PRF2-4   | LOW  | `_get_sine_table` silent period cap (>2048) misaligns animations                 |
| PRF2-5   | LOW  | `_subscriber_failures.pop` runs on every success tick (no empty-guard)           |
| PRF2-6   | LOW  | `_rgb_cached` LRU churn from `lerp_color` hex re-feed                            |
| TST-1    | HIGH | Test suite 5853 `MagicMock` vs 286 `spec=` — production renames don't break tests|
| TST-2    | MED  | `pytest.skip("…deferred")` hides coverage gaps with no tracking                  |
| TST-3    | MED  | `test_emoji_registry` PIL-skip masks env regressions (PIL is prod-required)      |
| TST-4    | LOW  | `test_dead_code_sweep` skips describing "live consumers" — wrong outcome shape   |

**Totals:** 15 HIGH · 43 MED · 52 LOW = **110 findings**.

---

## §1 · Architecture & module boundaries (ARC2-*)

### ARC2-1 [HIGH] Broken `plan_panel_stub` import in v2 layout
**Where:** `app.py:975-976`. `from hermes_cli.tui.widgets.plan_panel_stub import PlanPanelStub` — file does not exist. The enclosing `try/except: pass` (`il-ex-1-exempt`) silently swallows. V2 layout runs without left-pane plan widget. Sibling `context_panel_stub.py` exists; only this one is missing.
**Fix:** Restore the stub, or replace the import with `PlanPanel`. Remove the silent swallow once intent is decided.

### ARC2-2 [HIGH] Duplicate `_clear_thinking_reserve`
**Where:** `widgets/__init__.py:111` defines it locally; `widgets/__init__.py:385` re-imports it from `output_panel` — the re-import wins (silent shadow). `output_panel.py:644` also defines it.
**Fix:** Single home in `output_panel.py:644`. Delete the local def at `widgets/__init__.py:111` and the redundant re-import.

### ARC2-3 [HIGH] Private cross-pkg imports proliferated
**Where:** 12+ sites reach into `_grammar`, `_shared`, `_streaming`, `_frame` modules across package boundaries (`streaming_microcopy.py:13,19`, `body_renderers/streaming.py:40`, `tool_blocks/_block.py:260`, `_streaming.py:697`, `_header.py:296,342,347`, `tool_panel/_footer.py:248`, `services/tool_microcopy.py:24,43`, `widgets/utils.py:366`, `widgets/renderers.py:949`, `overlays/_legacy.py:276`). Prior ARC-16 fix didn't hold.
**Fix:** Promote shared names (`SkillColors`, `BodyFrame`, `_format_duration_v4`, `GLYPH_*`, `get_tier_gutter_glyphs`, `_DIFF_*_RE`, `StreamingToolBlock`) to non-underscore names re-exported via each package `__init__.py`. Then update importers.

### ARC2-4 — ARC2-20
Bulleted in finding index. Bundled into **Spec 14**.

---

## §2 · Threading, async, lifecycle (THR2-*)

### THR2-1 [HIGH] `_AnimatedEmojiWidget._advance_frame` self-perpetuating timer
**Where:** `emoji_registry.py:374-379`. Recursive `self.set_timer(delay, self._advance_frame)` with no `is_mounted` guard, no ManagedTimerMixin registration, no list to cancel. After widget unmount the timer keeps firing and re-scheduling.
**Fix:** Inherit `ManagedTimerMixin`, register via `_register_timer`, `if not self.is_mounted: return` at top of `_advance_frame`.

### THR2-2 [HIGH] `_AnimatedEmojiWidget.on_mount` worker no `call_from_thread` guard
**Where:** `emoji_registry.py:342-360`. Worker calls `self.app.call_from_thread(self._start_animation)` with no try; on shutdown / mid-decode unmount, raises unhandled `RuntimeError`. `_start_animation` also lacks `is_mounted` guard.
**Fix:** Wrap call in `try/except RuntimeError`; `is_mounted` guard at top of `_start_animation`.

### THR2-3 [HIGH] BashService event-loop flood
**Where:** `services/bash_service.py:99`. `for line in self._proc.stdout: self.app.call_from_thread(block.push_line, raw)`. A `find /` produces thousands of marshalled calls per second; spinner/animation timers trip the 16ms log_lag warning continuously.
**Fix:** Coalesce — accumulate into local list, single `call_from_thread(block.push_lines, batch)` every N lines or M ms. Mirror `services/io.py` batching.

### THR2-4 — THR2-18
See finding index. Bundled into **Spec 15**.

---

## §3 · Streaming pipeline (STR2-*)

### STR2-1 [HIGH] `flush()` IN_MATH orphan `_active_block`
**Where:** `response_flow.py:1828-1849`. IN_MATH branch closes math state but never `_active_block.flush()`. If `_handle_unknown_state` recovery left an active block while state retargeted to IN_MATH, the block leaks past turn end.
**Fix:** After IN_MATH closes math, `if self._active_block is not None: self._active_block.flush(); self._active_block = None` defensively.

### STR2-2 [HIGH] `_commit_to_log_inline` ISPD-1 rewrite destroys prev-line ImageSpans
**Where:** `response_flow.py:990-993` vs `1730-1745`. If the previous line carried an ImageSpan and current emoji-line is a trailing-emoji "dup", `_commit_to_log_inline` calls `_apply_write_to_log(idx, rich_text)` which re-routes through `write_with_source` — destroying ImageSpans on the previous line.
**Fix:** In `_commit_to_log_inline`, before `_apply_write_to_log`, probe `_log_texts[-1]` for any ImageSpan (mirror line 1733); if found, skip the rewrite (drop incoming).

### STR2-3 [HIGH] `_TRAILING_EMOJI_RE` over-greedy on arrows/checks/ZWJ
**Where:** `response_flow.py:242-244`. The class `[\U0001F300-\U0001FAFF☀-➿‍️]` includes `☀-➿` (U+2600..U+27BF) — covering `✓ ✗ ← → ↑ ↓`, and bare ZWJ/FE0F as graphemes. Lines ending in arrows or check-marks dedup against unmarked versions.
**Fix:** Restrict class to documented emoji blocks; allowlist specific check/cross codepoints. Never treat bare ZWJ as a grapheme.

### STR2-4 [HIGH] `PartialJSONCodeExtractor.feed` is O(n²)
**Where:** `partial_json.py:71-152`. Per-char `ch = self._buf[0]; self._buf = self._buf[1:]` inside `in_string`/`unicode_escape`. For a 2 MB JSON code arg, ~10^12 ops worst case.
**Fix:** Track integer cursor `_pos`; only slice at break boundaries.

### STR2-5 [HIGH] `PartialJSONCodeExtractor` lone surrogates
**Where:** `partial_json.py:143-156`. Doesn't pair `😀` → emits two lone surrogates. `.encode('utf-8')` downstream raises.
**Fix:** Hold high surrogate (D800-DBFF); combine with following low surrogate (DC00-DFFF) into single codepoint; emit `�` on mismatch.

### STR2-6 — STR2-25
See finding index. Bundled into **Spec 16**.

---

## §4 · Widgets, overlays, composer (WID2-*)

### WID2-1 [HIGH] `MinSizeBackdrop` not in modal arbiter contract
**Where:** `min_size_overlay.py:57`, `app.py:1080-1089`. Manual `push_modal/pop_modal` rather than `ModalOverlayMixin`. Any code path that removes the widget without `pop_modal` (screen rebuild, error path) leaves a stale stack entry — `is_modal_active()` stays True forever, `top_modal()` returns dangling widget.
**Fix:** `MinSizeBackdrop(ModalOverlayMixin, Widget)` with `_push_modal_on_mount=False`, or `on_unmount` override that pops.

### WID2-2 [MED] `action_dismiss_autocomplete` bypasses single-write-site
**Where:** `input/_autocomplete.py:283-286`. Calls `_hide_completion_overlay()` directly instead of `_resolve_assist(AssistKind.NONE)` — violates TAUD-6 ILASSIST-1 invariant. `assist` reactive desyncs from UI.
**Fix:** `self._resolve_assist(AssistKind.NONE)`. Investigate why ILASSIST-1 AST sweep didn't flag this.

### WID2-3 — WID2-21
See finding index. Bundled into **Spec 17**.

---

## §5 · Skin / animation / TTE (SKN2-*)

### SKN2-1 [HIGH] `_get_sine_table` cache key not clamped → IndexError
**Where:** `animation.py:85-94`. `lru_cache` keys on original `period`; `period = min(period, 2048)` clamps after lookup. Caller `shimmer_text` does `sine_tbl[char_tick % period_int]` with **unclamped** period_int → IndexError on indices ≥2048 when period >2048.
**Fix:** Clamp `period` before `@lru_cache`. Or clamp `period_int = min(period, 2048)` in callers.

### SKN2-2 [HIGH] Skin hot-swap doesn't clear `_rgb_cached`
**Where:** `services/theme.py:69-132`, `theme_manager.py:722,779`. `apply_skin`/`apply_named_skin` do NOT call `_rgb_cached.cache_clear()` (only watcher path does). Stale colour cache persists; shimmer/lerp uses old skin until cache evicts naturally.
**Fix:** Call `_animation._rgb_cached.cache_clear()` inside `_do_refresh_runtime_skin_consumers`.

### SKN2-3 [HIGH] `_color_utils._resolve_color` rejects 8-char hex
**Where:** `_color_utils.py:76`. `len(raw) in (4, 7)` only; an alpha-bearing `#RRGGBBAA` (permitted by upstream `_HEX_RE` in `skin_loader` and `theme_manager`) falls through to `_rich_to_hex` and returns the cyan fallback.
**Fix:** Add `len(raw)==9` branch that truncates alpha and expands to 7-char hex.

### SKN2-4 — SKN2-21
See finding index. Bundled into **Spec 18**.

---

## §6 · Perf / IO / Exceptions / Tests

### EXC2-1 [HIGH] `bool(os.environ.get(...))` in `sub_agent_panel`
**Where:** `sub_agent_panel.py:27-29`. Same env-truthy bug class fixed in TAUD-11 elsewhere. `HERMES_NO_UNICODE=false` enables accessible mode.
**Fix:** Use `_env.is_truthy_env(...)`. Add a sweep gate.

### EXC2-2 [HIGH] BashService no kill escalation
**Where:** `services/bash_service.py:100`, `kill():48-63`. `wait()` no timeout. `kill()` sends SIGINT only — no SIGTERM/SIGKILL escalation. A SIGINT-ignoring child locks UI permanently.
**Fix:** Bounded `wait(timeout=N)`; on `TimeoutExpired`, escalate to SIGKILL.

### EXC2-3 [HIGH] `play_effects_blocking` unbounded future
**Where:** `services/io.py:247-252`. `future.result()` no timeout; `concurrent.futures.TimeoutError` except clause unreachable.
**Fix:** Pass explicit timeout (30s); engage the existing except.

### EXC2-4 [HIGH] `_NotifyListener` silent bind failure
**Where:** `session_manager.py:285-286`. `except OSError: pass` on bind/listen — user gets no notifications, no clue why.
**Fix:** `_log.warning(..., exc_info=True)`.

### EXC2-5 — TST-4
See finding index. Bundled into **Spec 19**.

---

## §A · Spec roadmap

Findings group into 6 specs.

| Spec | Title | IDs | Tests (est) | Severity ceiling |
|------|-------|-----|-------------|------------------|
| 14   | Architecture hygiene — broken/duplicate/shadowed bindings; private-import sweep; shim retirement | ARC2-1..20 | ~25 | HIGH |
| 15   | Lifecycle II — timer tracking, worker `call_from_thread` guards, BashService coalescing, kill escalation | THR2-1..18 | ~30 | HIGH |
| 16   | Streaming gaps II — `flush()` orphan, `_commit_to_log_inline` ImageSpan destroy, `_TRAILING_EMOJI_RE` over-greedy, PartialJSON O(n²) + surrogates, ring asymmetry | STR2-1..25 | ~35 | HIGH |
| 17   | Modal arbiter & assist invariant — MinSizeBackdrop modal contract, ILASSIST-1 gap, focus-restore re-entry, completion overlay arbiter | WID2-1..21 | ~25 | HIGH |
| 18   | Skin correctness II — sine-table clamp ordering, hot-swap cache invalidation, 8-char hex, TTE legacy GC, `accent-dim` fan-out, `tool-header-max-gap` retirement | SKN2-1..21 | ~25 | HIGH |
| 19   | IO & exception discipline — bash kill, TTE future timeout, NotifyListener log, env-truthy sweep, ILEX-3 rationale gate, test scaffold hardening | EXC2-*, PRF2-*, TST-* | ~30 | HIGH |

Each spec follows the established format: per-finding **Problem / Fix / Behavior table / Tests / Invariant gate (if applicable)**. Specs are independent and can land in parallel. Recommended order: 16 → 15 → 17 → 19 → 18 → 14 (correctness first; hygiene last).

---

## Cross-cutting observations

1. **`il-ex-1-exempt` tag dilution.** 971 occurrences; covers (a) real swallows, (b) routing to callback, (c) routing to fallback. The gate's review-signal is diluted. Spec 19 splits the tag into `il-ex-1-route` vs `il-ex-1-swallow`.

2. **Single-write-site invariants holding well except one.** ILASSIST-1 (composer assist) had a bypass in `action_dismiss_autocomplete`. The MCL-1 microcopy chokepoint, the AXIS-V2 axis bus, and the dual chokepoint commit (`_commit_to_log` + `_commit_to_log_inline`) appear intact, but the **inline chokepoint diverges from the prose chokepoint on `_dup_body_ring` update** (STR2-13) — the kind of subtle asymmetry these invariants are supposed to prevent.

3. **Lazy-import sprawl.** 50+ lazy imports of `ResultKind`/`ToolPayload` from a leaf module that has no incoming TUI deps. One uses `__import__()`. Indicates the lazy-import discipline drifted from "break cycles" to "habit". Spec 14 cleans up.

4. **Timer-tracking discipline.** ManagedTimerMixin coverage swept high-traffic blocks but missed `emoji_registry`, `tool_group`, `character_pacer`, several overlays. Spec 15 closes.

5. **Test suite quality is the weakest layer.** 95% of mocks are unconstrained `MagicMock`. Production attribute renames silently pass. PIL-skip masks env regressions. `pytest.skip(...deferred)` accrues without tracking. Spec 19 partially addresses; a dedicated test-quality pass would be worthwhile follow-up.

6. **Drift between TCSS `$var` literals and Python `COMPONENT_VAR_DEFAULTS`.** The `_check_drift` gate covers forward+inverse but is now noting decoration-only declarations (SKN2-7, SKN2-11) that have no Python or TCSS reader. The gate flags absence; it doesn't flag dead-weight presence.

7. **Worker shutdown semantics inconsistent.** Some `call_from_thread` sites wrap in `try/except RuntimeError` (`media_player`, `_footer`); most don't (`overlays/_legacy`, `emoji_registry`, `bash_service` push_line). A blanket helper `safe_call_from_thread` would close the discipline.
