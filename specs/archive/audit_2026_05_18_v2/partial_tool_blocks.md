# Partial audit — Tool block subsystem (2026-05-18 v2)

**Scope:** PHASE × KIND × DENSITY frame implementation in `hermes_cli/tui/tool_blocks/*`, `tool_panel/*`, `body_renderers/*`, `services/{tools,plan_sync,feedback}.py`, `tool_category.py`, `tool_group.py`, `tool_payload.py`, `tool_result_parse.py`, `stall_level.py`, `guardrail_signal.py`.

**Canonical doc:** `docs/concept.md` v3.8.

**HEAD:** `fc7975c38` (verified clean tree).

**AUD3-TB closures explicitly excluded** (H-TB-1..6, M-TB-1..12, L-TB-1..10). All findings below are drift, regressions, or gaps that survived the AUD3 sweep.

---

## HIGH

### H-TB2-1 — `ToolCallState.PENDING` referenced after enum removal

- **Location:** `hermes_cli/tui/tool_panel/layout_resolver.py:525-530`
- **Problem:** The `elif inp.phase in (ToolCallState.GENERATED, ToolCallState.PENDING, ToolCallState.REMOVED, ToolCallState.ERROR):` branch references `ToolCallState.PENDING`, but `PENDING` was **removed** from the `ToolCallState` enum during AUD3-AL (`services/tools.py:101-110` now has only `GENERATED, STARTED, STREAMING, COMPLETING, DONE, ERROR, CANCELLED, REMOVED` — 8 members). The tuple is rebuilt on every call to `_compute_tier`; `ToolCallState.PENDING` raises `AttributeError` the first time this branch is reached (any GENERATED/REMOVED/ERROR phase resolve).
- **Concept clause:** §"PHASE transition model" (v3.7 changelog removed PENDING; v3.6 had added it). Resolver phase routing must use only the canonical 8-state set.
- **Fix:** Drop `ToolCallState.PENDING,` from the tuple. The remaining members (`GENERATED, REMOVED, ERROR`) cover the "pre-start / error / removed → DEFAULT" intent.
- **Test:** Add to `test_invariants.py` a static gate `test_no_referenced_pending`: AST-walk `tool_panel/layout_resolver.py` and any file importing `ToolCallState`, assert no `Attribute(value=Name('ToolCallState'), attr='PENDING')` node. Parametrized resolver test calling `_compute_tier` with `inp.phase=ToolCallState.ERROR` to exercise the elif branch — currently raises `AttributeError`.

### H-TB2-2 — `_format_hint` 14-char contract is dead code

- **Location:** `hermes_cli/tui/tool_panel/_actions.py:788-800`
- **Problem:** `_format_hint(key, label)` claims to enforce the 14-char bracket-key contract (concept §Microcopy contract line 919). It is defined as `@staticmethod` but **never called from anywhere in the codebase** (grep confirms zero callers). All hint tuples in `_collect_hints` (lines 826-883) are constructed as raw `(key, label)` pairs without brackets and without length enforcement. `_render_hints` (line 709) and `_truncate_hints` (line 686) render `f"{key} {label}"` directly — no brackets, no truncation by the 14-char rule. The "H-TB-4" justification comment is fictional.
- **Concept clause:** §"Microcopy contract" rule 1 (bracket-key form `[c]opy`) + rule 3 (≤14 chars). Concept calls this a "review block, not a style nit."
- **Fix:** Either (a) wire `_format_hint` into `_collect_hints` so every appended tuple goes through it (preserving the bracket form by storing `("[c]", "opy")` or returning a single rendered string), and update `_render_hints` to consume the bracketed form — or (b) document the contract violation in the concept doc and delete `_format_hint`. Option (a) is correct per concept.
- **Test:** Parameterised test in `test_microcopy_and_confidence.py`: for every tuple yielded by `_collect_hints` across the matrix (streaming×completed×error×override-set), assert `len(f"[{key}]{label}") <= 14`. Today fails for `("shift+d", "density↑")` (16 chars).

### H-TB2-3 — Classifier sees truncated body (silent ghost code path)

- **Location:** `hermes_cli/tui/tool_panel/_completion.py:206-218`
- **Problem:** Code reads `_untrunc = getattr(block, "_renderer_output_raw", None)` and falls back to `_all_plain`. The comment claims `_renderer_output_raw` "set in `close_streaming_tool_block`" — but the attribute is **never assigned anywhere in the codebase** (verified by grep across `hermes_cli/tui/`). Therefore `_untrunc` is always `None`; the classifier always reads `_all_plain`, which is line-truncated at `_LINE_BYTE_CAP` (2000 B). The documented bug ("Single-blob results (web search JSON) become one truncated line in `_all_plain` → invalid JSON → classifier falls back to TEXT → no swap") is **the current behaviour**, not the fixed behaviour.
- **Concept clause:** §"Renderer dispatch contract" — classification correctness drives KIND axis routing; truncated input silently demotes specialized KINDS to TEXT.
- **Fix:** Either populate `block._renderer_output_raw` from `close_streaming_tool_block` / `close_streaming_tool_block_with_diff` in `services/tools.py:970,1027` (cache the joined raw string before per-line byte-cap is applied), or accept that `_all_plain` is the only available source and delete the dead `_renderer_output_raw` branch + its misleading comment.
- **Test:** `test_classifier_sees_full_payload`: build a StreamingToolBlock, append a single 5000-char line (exceeding `_LINE_BYTE_CAP=2000`), call `_update_kind_from_classifier`, assert classifier receives ≥4000 chars (or the documented full payload). Currently receives truncated 2000-char form.

---

## MED

### M-TB2-1 — `_allowed_recovery` drifts from concept recovery-hint table

- **Location:** `hermes_cli/tui/tool_result_parse.py:129-140`
- **Problem:** The recovery-hint map disagrees with concept §"Error category taxonomy" (lines 886-897) on three categories:
  - `EINVAL`: impl=`{edit_args, retry}`, concept=`{edit_args}` only.
  - `SIGNAL`: impl=`{retry, edit_args}`, concept=`{retry}` only.
  - `RUNTIME`: impl=`{retry, edit_args}`, concept=`{retry}` only.
- **Fix:** Align impl to concept (preferred — concept is canonical); or update concept changelog with rationale (bug-fix-class edit allowed even during freeze).
- **Test:** Parametrized `test_recovery_hints_match_concept` that asserts `_allowed_recovery(cat)` matches a hard-coded table copied verbatim from concept lines 886-897.

### M-TB2-2 — `BinaryRenderer._is_binary` flags ANSI-laden text

- **Location:** `hermes_cli/tui/body_renderers/binary.py:23-28`
- **Problem:** `_is_binary` returns True for any string containing a control byte `< 0x20` other than `\t\n\r`. `\x1b` (ESC, start of ANSI sequences) qualifies. Non-SHELL outputs that happen to carry ANSI (e.g. a `web_search` tool returning a coloured snippet) and have non-EMPTY/non-TEXT classification will route to BinaryRenderer in the Phase-C walk (registry position 13, after Empty), producing a misleading "N bytes · <sha8>" chip in place of the real body. SHELL is shielded by Rule 1 short-circuit; FILE/AGENT/WEB are not.
- **Fix:** Strip ANSI before the predicate (`hermes_cli.tui.ansi.strip_ansi`), or restrict `_is_binary` to true non-text bytes (e.g. `\x00`).
- **Test:** `test_binary_renderer_ignores_ansi`: payload `"\x1b[31mhello\x1b[0m\n"` with cls_result `(JSON, 0.7)` must not route to `BinaryRenderer`; payload `"\x00\x01\x02"` must.

### M-TB2-3 — `SkillRenderer.kind` set to bare string, breaks ResultKind typing

- **Location:** `hermes_cli/tui/body_renderers/skill.py:18,108-113`
- **Problem:** `BodyRenderer.kind: ClassVar[ResultKind]` (`body_renderers/base.py:20`). `SkillRenderer.kind` is assigned via `_set_kind()` to `KIND_SKILL = "skill"` (a bare string from `constants.py:84`). `ResultKind` enum has no `SKILL` member (`tool_payload.py:14-23`). Equality `SkillRenderer.kind == ResultKind.X` happens by `str.__eq__` (ResultKind is `str, Enum`), so it silently returns False; auto-kind detection in `_streaming.py:1275-1278` (`if rk.value == result_value`) folds SKILL to PLAIN because no `RendererKind` has value `"skill"`. Cycle order `t`/`T` therefore cannot select SKILL.
- **Fix:** Either add `SKILL = "skill"` to `ResultKind` (concept addition — needs approval) or treat SkillRenderer as a hard-keyed renderer (only via `tool_name` filter in `_PHASE_C_RENDERERS`) and document that its `kind` annotation is irrelevant. Pick one and align the type annotation.
- **Test:** `test_skill_renderer_kind_typing`: `SkillRenderer.kind` must be a `ResultKind` member OR documented exception via a class-level marker (e.g. `_uses_tool_name_keying = True`); the registry must not contain a renderer whose `kind` is a bare string.

### M-TB2-4 — `_CHIP_STARTING` / `_CHIP_FINALIZING` dead constants, violate microcopy rule 5

- **Location:** `hermes_cli/tui/tool_blocks/_header.py:41-42`
- **Problem:** `_CHIP_STARTING = "…STARTING"` and `_CHIP_FINALIZING = "…FINALIZING"` are defined but never referenced. They also violate concept §Microcopy contract rule 5 ("uppercase short forms, never sentence-case or long forms") — the `…` prefix is sentence-case lead-in, not status-chip style.
- **Fix:** Delete both constants (dead code), or wire them at the STARTED/COMPLETING phase chip render site if they are intended.
- **Test:** AST gate in `test_invariants.py` rejects any module-level string constant matching `r"^[…\.]+[A-Z]+"` inside `tool_blocks/_header.py`.

### M-TB2-5 — `retry_tool_call` does not guard against terminalized prior

- **Location:** `hermes_cli/tui/services/tools.py:1657-1688`
- **Problem:** `retry_tool_call(tool_call_id)` guards on `prior = self._tool_views_by_id.get(tool_call_id)` being None (logs warning, returns). But `_terminalize_tool_view` (line 1670) is called unconditionally — if `prior.state` is already a terminal state (e.g. user mashes `r` twice in <1 frame; first retry hasn't yet popped `_tool_views_by_id`), `_set_view_state` correctly no-ops on same-state writes, but `_tool_views_by_id.pop` runs twice for no reason and the second `start_tool_call` sees `prior` already terminal. Worse: `prior.tool_name` could be `None` (line 1668 `original_name = prior.tool_name`), and `start_tool_call` requires a non-None `tool_name` (`_compose_skill_label`, `get_display_name`).
- **Fix:** Early-return if `prior.state in _TERMINAL_STATES`; raise/log if `prior.tool_name` is None. Make `retry_tool_call` idempotent on terminal state.
- **Test:** `test_retry_tool_call_idempotent_on_terminal`: terminalize prior via `_terminalize_tool_view` first (but skip the pop) — call retry — assert no new block mounted; assert no exception.

### M-TB2-6 — `cancel_tool_call` clobbers `kind=EMPTY` over a classified stream

- **Location:** `hermes_cli/tui/services/tools.py:1592-1606`
- **Problem:** Comment says "ensure kind is set before terminalization … (EMPTY for unclassified)" but the guard `if view.kind is None: set_axis(view, "kind", ResultKind.EMPTY)` is correct ONLY if no streaming classifier ever populates `view.kind` before CANCELLED. In the streaming branch, `pick_renderer` keys on `payload.category`, not `view.kind`, so `view.kind` may remain None even when a specialized streaming renderer is live. After CANCELLED with kind=EMPTY, `_maybe_swap_renderer` resolver routing diverges from the renderer the user just saw — visual surprise on cancel. The fix is to leave `view.kind=None` and route the post-cancel renderer via `payload.category` (mirrors STREAMING).
- **Fix:** Drop the EMPTY clobber; let renderer resolution use the same path as the live block.
- **Test:** `test_cancel_preserves_visible_renderer`: spin up a ShellRenderer-backed streaming block, cancel, assert next render is still ShellOutputRenderer / ShellRenderer (NOT EmptyStateRenderer).

### M-TB2-7 — PlanSyncBroker dispatch on REMOVED has no plan-side effect, by design — but ToolGroup rollup still consumes it

- **Location:** `hermes_cli/tui/services/plan_sync.py:64-65`, `hermes_cli/tui/tool_group.py:186-203`
- **Problem:** PlanSyncBroker drops REMOVED silently (`pass` clause). But ToolGroup's `_recompute_group_state` treats REMOVED as terminal (`terminal = {DONE, ERROR, CANCELLED, REMOVED}`, line 188). A preempted child that goes STARTED→REMOVED can therefore tip a group into DONE if it was the last non-terminal sibling. Concept §"ToolGroupState transition graph" line 832-833 says DONE requires "all children DONE, none ERR/CANCEL" — REMOVED is not mentioned. A REMOVED child should keep the group in RUNNING (or count as CANCELLED) per the concept's "no ERR; ≥1 CANCEL; rest DONE/CANCEL → CANCELLED" rule.
- **Fix:** Decide: REMOVED counts as CANCEL for group rollup (most aligned with concept §preemption-CANCELs rule) — update `_recompute_group_state` to map REMOVED into the CANCEL bucket; or REMOVED is invisible to group rollup (filtered out of `raw_states`).
- **Test:** `test_group_rollup_remove_does_not_finalize_done`: group with children {DONE, REMOVED}, expected group state = CANCELLED (not DONE).

### M-TB2-8 — `append_tool_output` warns on unexpected phase, but never on TERMINAL — silent drop

- **Location:** `hermes_cli/tui/services/tools.py:1238-1247`
- **Problem:** Lines 1238-1239: `if view.state in _TERMINAL_STATES: return` — silent drop, no log. Concept §View-state lookup contract rule 4 says "Terminal-state events are no-ops" — *logged and dropped*, not just dropped. The next branch (line 1242) WARNs on non-streaming-permitted phase; the inconsistency hides late-chunk leakage. A renaming-resilient way to log this exists with `logger.debug` per concept rule 1.
- **Fix:** Add `logger.debug("late chunk on terminal view %s state=%s; dropped", tool_call_id, view.state)` to the terminal-state branch.
- **Test:** `test_late_chunk_terminal_logs`: terminalize a view, append a line, capture logs, assert a debug record naming the tool_call_id.

### M-TB2-9 — `BinaryRenderer` missing from `__all__`

- **Location:** `hermes_cli/tui/body_renderers/__init__.py:320-361`
- **Problem:** `BinaryRenderer` is imported (line 75), added to `_PHASE_C_RENDERERS` (line 134), and used by tests / external code. The public `__all__` list omits it — external `from hermes_cli.tui.body_renderers import BinaryRenderer` works only because the name is also a module attribute, but `from ... import *` won't pull it. Inconsistent with the rest of the public renderer surface.
- **Fix:** Add `"BinaryRenderer"` to `__all__` between `FallbackRenderer` and `REGISTRY`.
- **Test:** `test_all_renderers_exported`: every member of `_PHASE_C_RENDERERS + _STREAMING_TIER_RENDERERS` (minus `PlainBodyRenderer` per the documented exception) appears in `__all__`.

### M-TB2-10 — `_get_streaming_renderer_map` imports private `_STREAMING_RENDERER_BY_CATEGORY`, but ToolBlock._render_diff_line uses it for COMPLETED diffs

- **Location:** `hermes_cli/tui/tool_blocks/_block.py:85-94, 236-247`
- **Problem:** `_render_diff_line` calls `_get_streaming_renderer_map()` to find a renderer for FILE category, then calls `renderer.render_diff_line(plain)`. But the map keys streaming-tier renderers only (`FileRenderer` etc.) — these are `BodyRenderer` subclasses, not the Phase-C `DiffRenderer`. The static ToolBlock (post-completion) calling into a streaming renderer to render diff lines mixes tiers — concept §"renderer dispatch contract" rule "pick_renderer phase argument selects the renderer tier" is violated.
- **Fix:** Use `DiffRenderer.render_diff_line` directly (Phase-C tier) for completed blocks; reserve the streaming-tier renderer for live blocks (StreamingToolBlock).
- **Test:** `test_diff_line_uses_phase_c_for_static_block`: render a static ToolBlock with diff content, assert the renderer class used is `DiffRenderer`, not `FileRenderer`.

---

## LOW

### L-TB2-1 — `BodyRenderer.kind` ClassVar annotation untyped on SkillRenderer

- **Location:** `hermes_cli/tui/body_renderers/skill.py:18`
- **Problem:** `kind: ClassVar  # set at module level below` — no actual type. The base class declares `ClassVar[ResultKind]`. mypy/pyright will accept this only because subclass narrowing isn't enforced.
- **Fix:** Either `kind: ClassVar[ResultKind]` (then `KIND_SKILL` must be a `ResultKind` member) or `kind: ClassVar[str]` with a base-class-level documented exception.
- **Test:** `test_renderer_kind_types`: every renderer's `kind` attribute is a `ResultKind` instance.

### L-TB2-2 — `_pop_pending_gen_for` may leave inconsistent name_queue

- **Location:** `hermes_cli/tui/services/tools.py:1282-1316`
- **Problem:** When exact-match gen_index hits (line 1284-1293), entry is removed from both gen_index dict and name_queue. But when `view.tool_name != tool_name` on the exact-match hit, control falls through to the FIFO walk (line 1296), which pops the head of the queue but doesn't drain the stale exact-match gen_index — `_tool_views_by_gen_index` still holds the prior view at its original gen_index. The fallback dict-walk at 1306 cleans up eventually, but the queue can hold a ghost entry that the next call misses with O(N) scan.
- **Fix:** If the exact-match miss is due to `view.tool_name != tool_name`, fall through cleanly without consuming queue entries that don't belong to `tool_name`.
- **Test:** `test_pop_pending_gen_for_mismatched_name_no_queue_consumption`.

### L-TB2-3 — Skeleton timer fires even when DEAD reached before mount

- **Location:** `hermes_cli/tui/tool_blocks/_streaming.py:436-441`
- **Problem:** `_maybe_mount_skeleton` guards with `if self._stall_level == StallLevel.DEAD: return` (line 439-442) — early-out, but the timer reference is cleared on the previous line (`self._skeleton_timer = None`). If DEAD was reached, the timer reference is intact only until the callback runs. The comment "Unreachable in production (skeleton fires at 100ms, DEAD only at 90s+). Guard exists for tests that set HERMES_TOOL_SKELETON_DELAY_MS > 90000" — but tests can set that, and skeleton can still partially fire: line 438 nulls the timer reference before checking DEAD, so subsequent `_dismiss_skeleton` is a no-op cleanup but the icon/text was momentarily computed in lines 450-456. Cheap waste.
- **Fix:** Early-return *before* `self._skeleton_timer = None` on the DEAD branch, or restructure so guard happens first.
- **Test:** N/A (test-only path); fix is documentation-grade.

### L-TB2-4 — `_render_hints` always drops contextual hints on narrow width

- **Location:** `hermes_cli/tui/tool_panel/_actions.py:717, 724`
- **Problem:** `narrow = width < 50`; if narrow, `shown_contextual = []`. ALL contextual hints are dropped at <50 cells, including recovery hints (`[r]etry`, `[a]edit-args`) which concept §Hint priority rule 1 says are highest priority and "never dropped while ERR remains." Recovery hints are inserted into contextual (lines 858-864), so error blocks <50 cells lose retry visibility.
- **Fix:** Inside `_build_hint_text`, promote recovery items from contextual to primary BEFORE the narrow trim, OR keep at least the first contextual when its key is in `_RECOVERY_KINDS`.
- **Test:** `test_recovery_hint_survives_narrow_width`: error panel at width=40, assert `[r]etry` visible in hint text.

### L-TB2-5 — `_format_duration_v4` typo-prone import path

- **Location:** `hermes_cli/tui/tool_blocks/_shared.py` (used in `_streaming.py:46, 717` and others)
- **Problem:** Function widely re-exported (ARC2-3 in `__init__.py:55-56`). No bug; flag as housekeeping only — the re-export pattern (`format_duration_v4 = _format_duration_v4`) duplicates a function reference; downstream consumers can't easily distinguish "public" from "private". Low priority renaming opportunity.
- **Fix:** Rename `_format_duration_v4` to `format_duration_v4` and drop the alias; bulk-update imports.
- **Test:** N/A.

### L-TB2-6 — `complete()` early-return swallows duplicate-complete calls without log

- **Location:** `hermes_cli/tui/tool_blocks/_streaming.py:546-547`
- **Problem:** `if self._completed: return` — silently. Concept §PHASE owns liveness implies completion is event-sourced; duplicate `complete()` events may indicate a bug (the AUD3-AL stack-related fix). Should `logger.debug`.
- **Fix:** `logger.debug("complete() called twice on tool_call_id=%s; ignoring", self._tool_call_id)`.
- **Test:** `test_complete_idempotent_logged`: call complete twice, assert one debug log fires.

### L-TB2-7 — `_compose_skill_label` falls through to `get_display_name` when `is_skill_tool` False, but spec_for is called regardless of MCP prefix

- **Location:** `hermes_cli/tui/services/tools.py:306-321`
- **Problem:** `spec_for(tool_name).primary_arg or "name"` is called only when `is_skill_tool` returns True, so OK. But the comment "M-TB-9: use canonical primary_arg from spec_for" needs spec_for to be defined for arbitrary skill tools — e.g. `mcp__<server>__skill_<name>` may not be registered, and `spec_for` returns a default ToolSpec with `primary_arg=None` (`tool_category.py:484`). The `or "name"` fallback is correct, but `(args or {}).get("name")` then probes for a kwarg `name` that may never exist for arbitrary MCP skills. Result: panel label is `base` only (skill name suffix missing) — silent UX drop, no log.
- **Fix:** Add a debug log when the skill kwarg lookup misses, including the tool_name and the kwargs probed.
- **Test:** `test_compose_skill_label_logs_missing_arg`.

### L-TB2-8 — `mark_plan_done` ignores `dur_ms=0` debug case

- **Location:** `hermes_cli/tui/services/tools.py:1528`
- **Problem:** Early-return `self.mark_plan_done(tool_call_id, is_error=is_error, dur_ms=0)` is called when `view is None` in `complete_tool_call`. dur_ms=0 makes the plan row finalise with no duration display. Concept §"per-tier behavior contract" expects duration chip. The view-is-None path is a defensive fallback (orphan complete) — logging it would help.
- **Fix:** Add `logger.warning("complete_tool_call: no view for %s; recording dur=0 on plan", tool_call_id)`.
- **Test:** N/A.

### L-TB2-9 — `_build_streaming_lookup` walks every ToolCategory × renderer combo with try/except

- **Location:** `hermes_cli/tui/body_renderers/__init__.py:155-186`
- **Problem:** Probe-style discovery with synthetic `_FakePayload` — only `category` attribute set. Renderers expecting other payload fields will raise and be caught. The `il-ex-1-exempt` comment says "treated as no-match". This means a real bug in a renderer's `can_render` (e.g. AttributeError on `payload.output_raw`) silently maps to "no streaming renderer for category X" → all streaming for that category falls into `PlainBodyRenderer` at the force-return. No alert.
- **Fix:** Hard-fail on AttributeError during probe (signal that renderer needs more than `category`); allow only narrow exception types that genuinely indicate "this renderer doesn't accept this category".
- **Test:** `test_streaming_lookup_no_silent_swallow`: inject a renderer whose `can_render` raises ValueError, assert probe raises (or warns at WARNING level).

### L-TB2-10 — `_action_class` confuses `copy_err` with `error`-tinted action

- **Location:** `hermes_cli/tui/tool_blocks/_block.py:30-37`
- **Problem:** `if kind == "copy_err": return "error"`. But `copy_err` is conceptually a copy action (concept §hint priority KIND-specific) — colouring it error-red conflates the action's *target* (stderr) with the action *kind* (copy). At HERO/DEFAULT this paints the chip red over an otherwise-DONE block, false signalling per redundant-signal table.
- **Fix:** Map `copy_err` to `"copy"` (or a new `"copy-err"` distinct class) so stderr-copy chips don't impersonate error state.
- **Test:** Snapshot the ActionChipsRow for a non-error DONE block with stderr → assert `copy_err` chip's class is NOT `-error`.

---

## Notes for the next iteration

- The 14-char microcopy contract (H-TB2-2) is the single most-cited contract in concept §Microcopy but has no working enforcement in code. A targeted spec to either wire `_format_hint` or formally bless the current non-bracket form is needed.
- `ToolCallState.PENDING` (H-TB2-1) is a one-character delete; do not delay.
- Group rollup REMOVED treatment (M-TB2-7) is the only finding here that requires concept-doc input (decision between two reasonable options).
- No new HIGH findings in `services/feedback.py` — DA-I/DA-J + M-ST-* fixes appear stable.
- AUD3-TB H-TB-1..6 / M-TB-1..12 / L-TB-1..10 closures verified intact; not re-raised.
