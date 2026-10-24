# v6 Tool blocks audit — survivors after Spec 33 (TB5-1..18)

Scope: `hermes_cli/tui/tool_blocks/`, `hermes_cli/tui/tool_panel/`, `hermes_cli/tui/body_renderers/`, `services/tools.py` axis surface, `tool_blocks/_shared.py`, animation header, sub-agent panel. Baseline: HEAD of `feat/textual-migration` post-Spec 33 (commit referenced by MEMORY.md `project_spec33_tool_blocks_v.md`). Numbering: **TB6-N**.

**Counts:** HIGH=5, MED=6, LOW=4 (15 total)

---

## Findings

### TB6-1 [HIGH] `_block_alive()` helper has zero callers — TB5-2 fix is a stub
**File:** `tool_panel/_helpers.py:8` (helper defined); `tool_panel/_footer.py:611-615` (TB5-2 site, unchanged).
The helper was added but **no production code imports it**. `FooterPane._render_footer` still does the exact stale-read pattern v5 flagged: `_block = getattr(parent, "_block", None); _is_streaming = _block is not None and getattr(_block, "_completed", True) is False`. After `mount_static` ran (which nulls `parent._block` to None) `_is_streaming` becomes False and actions render — happens to look right for ERROR mount-static, but two divergent sources of truth ("is_streaming" reactive at line 561 vs ad-hoc local at 612) still live in the same widget; one of them is unused.
**Fix sketch:** Replace lines 611-615 with `_is_streaming = self._is_streaming`. Delete `_block_alive` or wire it at the other claimed sites (TB5-6 classifier, TB5-13 — neither uses it either). Add an ILBLOCKALIVE-1 gate that scans for `getattr(*, "_block", None).*_completed` reads outside the helper.

---

### TB6-2 [HIGH] ILCYCLE-1 gate is blind to the two surviving cycle definitions (ResultKind not RendererKind)
**Files:** `tool_panel/_actions.py:22-32` `_build_cycle_kinds()` returns `(None, CODE, DIFF, SEARCH, LOG, JSON, TABLE)` (7 `ResultKind` members); `tool_panel/_actions.py:647` `_next_kind_label` uses `(None, CODE, JSON, DIFF, TABLE, LOG, SEARCH)` (7 `ResultKind` members, **different order**).
ILCYCLE-1 (`test_cycle_single_source_ast_gate`) only checks for `RendererKind.*` sequence literals. Both surviving cycles use `ResultKind.*` and slip past it. Three independent orderings still ship — the v5 TB5-1 "UX disaster vector" is unchanged for the post-stream user. `t` mid-stream advances via `RENDERER_KIND_CYCLE` (DIFF→CODE→PLAIN→JSON→TABLE→LOG); after completion `t` advances via `_build_cycle_kinds` (CODE→DIFF→SEARCH→…); the hint label advertises a third order.
**Fix sketch:** Either (a) collapse `_build_cycle_kinds` and `_next_kind_label` into a single `RESULT_KIND_CYCLE` tuple in `tool_payload.py` and have both call sites import it; (b) broaden ILCYCLE-1 to also flag `ResultKind.*` sequences ≥3 outside that single source. (a) is the contract; (b) is the gate.

---

### TB6-3 [HIGH] TB5-7 only half-stripped — header still has `_streaming_kind_hint` attribute, watcher, and two render-time reads
**Files:** `tool_blocks/_header.py:169, 214, 240-242, 251-262, 414-416, 550-552`; `tool_blocks/_streaming.py:432` `_best_kind_icon` reads `view.streaming_kind_hint`.
`services/tools.py` dropped the field from `_AXIS_FIELDS` and from `ToolCallViewState`. But `ToolHeader._on_axis_change` still has an `if axis == "streaming_kind_hint":` branch (line 251) that's unreachable now (no producer, axis name not in `_AXIS_FIELDS`). The `attach_stream_axis_watcher` method (line 239) is also dead — only ever fires for axes that don't include the hint. Two read sites (lines 414, 550) check `self._streaming_kind_hint is not None` — always False because no writer remains. `_best_kind_icon`'s `getattr(view, "streaming_kind_hint", None)` (line 432) always returns None now; the entire if-branch (433-438) is dead code.
**Fix sketch:** Delete `_streaming_kind_hint` attribute + the four header sites that read/clear it + the `if axis == "streaming_kind_hint"` branch + the kind/state defensive clears (lines 257-262, 273-277) + `_best_kind_icon` hint branch (lines 432-438) + `attach_stream_axis_watcher` if no other axis subscribes. Then strengthen ILDEAD-AXIS-1 to also scan for `getattr(view, "<retired_axis>", …)` reads, not just writes.

---

### TB6-4 [HIGH] TB5-11 `BlockSwapped` event has no listener — `parent._block` desync survives
**Files:** `tool_blocks/_shared.py:160` declares `BlockSwapped`; `tool_panel/_completion.py:343` posts it; **no `on_block_swapped` handler exists anywhere in `hermes_cli/tui/`**.
The TB5-11 fix posts a message into the message bus for which no consumer is registered. `parent._block` remains the OLD widget (the original ToolBlock that `_swap_renderer` no-ToolBlock fallback abandoned) — exactly the bug TB5-11 was supposed to fix. Every downstream `parent._block` reader (cycle, kind revert, footer, classifier, slow-renderer registry) still hits the stale block.
**Fix sketch:** Add `on_block_swapped` to `ToolPanel` in `_core.py` that updates `self._block` if `message.panel_id == self.id` and triggers any required re-sync (clear slow-renderer cache, etc.). Add a unit test asserting that after `_swap_renderer`'s fallback path runs, `panel._block is new_widget`.

---

### TB6-5 [HIGH] TB5-12 `_do_kind_revert` re-render path still short-circuits on `result.kind in (TEXT, EMPTY)`
**Files:** `tool_blocks/_streaming.py:1258-1261`, `tool_panel/_completion.py:367-369` `_maybe_swap_renderer`.
Comment at `_streaming.py:1258` claims "always re-render even when view.kind is None (= default)" but the call goes through `_maybe_swap_renderer(_EMPTY, _tp)`. `_EMPTY` (i.e. `_STREAMING_EMPTY_CLS`) has kind=EMPTY or TEXT. The very next thing `_maybe_swap_renderer` does is read `override = view.user_kind_override` — which `_do_kind_revert` just cleared to None at line 1236. Then line 367-369: `if override is None: if result.kind in (TEXT, EMPTY): return`. The early-return fires. Body never swaps back. Exactly v5 TB5-12, unchanged behaviour despite the new comment.
**Fix sketch:** Either (a) make `_do_kind_revert` populate `view.kind` from `_update_kind_from_classifier` (synchronous re-classification) before calling `_maybe_swap_renderer`; (b) pass a `force=True` kwarg through `_maybe_swap_renderer` that bypasses the override-None guard; (c) carry the explicit "I just reverted" intent as an axis on view-state and check it.

---

### TB6-6 [MED] `BlockRemoved.tool_call_id` field name still misleading — same identifier, two different intended values
**Files:** `tool_blocks/_shared.py:155`; `tool_panel/_footer.py:255-256`; `tool_panel/_core.py:422` `on_block_removed`.
TB5-3 changed the **value** passed (`_panel_tc_id`) but kept the field name `tool_call_id`. The Message docstring says "Carries the tool_call_id (or None)" — but the semantic is now "panel registry key". Any new caller reading the field name will reasonably assume it's the BLOCK's tool_call_id. v5 TB5-3 spec called this out but the rename was skipped.
**Fix sketch:** Rename to `panel_key: str | None`; update producer + consumer. Or document in the docstring that this is the PANEL's view-state key, not the block's id.

---

### TB6-7 [MED] TB5-15 sentinel only works for base-class `summary_line` — every override still returns "(no output)" string
**Files:** `body_renderers/base.py:103-117` (returns None for empty); `log.py:181-192`, `table.py:181`, `search.py:570`, `json.py:154`, `diff.py:546`, `browser_*.py` (each returns `"(no output)"` literal for empty).
`_render_compact_body` (`tool_panel/_footer.py:304`) now checks `if summary is None` — but only the base-class renderer ever returns None. All concrete subclasses return strings (often `"(no output)"`). The fallback to `f"({len(lines)} rows)"` from `_all_plain` never fires for log/table/search/etc. The fix landed in the abstract-only path; the v5 finding ("renderer.summary_line legitimately returns '(no output)' which collides with the empty sentinel") is unresolved for every overriding renderer.
**Fix sketch:** Update each `summary_line` override to return None (not `"(no output)"`) on empty. Add a test that every renderer's `summary_line({empty payload})` returns None.

---

### TB6-8 [MED] `density_reason` is a sibling state-field of the `density` axis but not in `_AXIS_FIELDS` — written by direct assignment
**File:** `services/tools.py:131`, `tool_panel/_core.py:505` `_publish_layout_axis`.
`vs.density_reason = dr` bypasses `set_axis`. Tier and reason should be a tuple-axis or two-coupled axes; today they can be observed out of order by a watcher (watcher fires for `density` after the write at line 506 — the watcher reads `view.density_reason` and may see the OLD reason if the watcher inspects state mid-publication on another thread). ILDEAD-AXIS-1 (which only enumerates `_AXIS_FIELDS`) does not consider this a violation; it's also not coverable by `HERMES_AXIS_BUS_STRICT`.
**Fix sketch:** Promote `density_reason` into `_AXIS_FIELDS` with its own `set_axis`/watcher invocation, OR fold it into the `density` axis value as `(tier, reason)` and update all readers.

---

### TB6-9 [MED] TB5-6 `_replaced` guard misses the v5 classifier path — `_update_kind_from_classifier` still writes `view.kind` from a possibly-stale block
**File:** `tool_panel/_completion.py:198-238`.
The guard was added inside `StreamingToolBlock._do_cycle_kind` and `_do_kind_revert` (lines 1087, 1229) — covers the user-driven mid-stream paths. But the v5 spec also called out `_update_kind_from_classifier` (TB5-6 in v5 audit at lines 198-238) where the classifier writes `view.kind` from an empty `block._all_plain` when `self._block is None` post-mount_static. That site has no `_replaced` / `_block_alive` guard — line 203 still reads `block = self._block`, and if it's None falls through to an empty `output_raw=""`, classifying empty content → writing TEXT/EMPTY to `view.kind`.
**Fix sketch:** Early-return from `_update_kind_from_classifier` when `self._block is None` OR when `_block_alive(self) is False` (use the helper from TB6-1) OR when `view.state == ToolCallState.ERROR`.

---

### TB6-10 [MED] `_best_kind_icon` only-caller fallback now always hits the default — kind glyph regression vs. SLR-3 intent
**File:** `tool_blocks/_streaming.py:427-442` reads `view.streaming_kind_hint`.
TB5-7 deletion left this function with a never-true `hint is not None` branch (TB6-3 above). The chain now reduces to `header_icon or "▸"`. Before TB5-7 there was at least a theoretical fast-path for first-chunk classification; now skeleton glyph for first 100ms is always the tool's static icon. Functional impact small (no user complains today) but the SLR-3 feature ("per-kind icon during STREAMING") is fully retired without acknowledgement in the spec.
**Fix sketch:** Either remove the SLR-3 dead code (clean removal), or restore the writer in `_streaming.py.append_line` calling `renderer_cls.streaming_kind_hint(first_chunk)` and add `streaming_kind_hint` back to `_AXIS_FIELDS`. Don't leave half-removed.

---

### TB6-11 [MED] ILDEAD-AXIS-1 gate is satisfied even by writers in test files — false-clean
**File:** `tests/tui/test_tool_blocks_v.py:639-689` `TestILDEADAXIS1`.
The walker iterates `tui_dir.rglob("*.py")` only (production code) — good. But it does NOT filter by phase: a `set_axis(view, "kind", None)` inside a fixture/test-helper module under `hermes_cli/tui/` (none today, but possible) would qualify as a "non-None" writer if the AST sees a name not a Constant. Also, any module that wraps the call (`set_axis(view, name, value)` with `name` as a variable, not a constant) silently exits the inner loop at line 675-676 — so a renamed call site through a helper would be invisible. The gate is currently passing because all writers are still literal-string call sites; it's fragile.
**Fix sketch:** Lower the bar to "literal-string axis-name OR comment exempt"; or invert the gate to "no `_AXIS_FIELDS` entry is allowed unless ≥1 writer is recorded by the static analyzer at module load." Mark fragility in the gate's docstring.

---

### TB6-12 [LOW] Cycle-kind RendererKind→ResultKind map (TB5-18 completeness gate) is by-string `.value` lookup — typo-vulnerable
**File:** `tool_blocks/_streaming.py:62-78` `_ensure_renderer_kind_map`.
The map is built by iterating `RendererKind` and matching `.value` to a ResultKind. If a new `RendererKind` is added whose `.value` doesn't exactly match a `ResultKind.value` (case, dashes), the gate `test_renderer_kind_to_result_kind_completeness` passes via `_ensure_renderer_kind_map()` populating only the matches — wait, the gate asserts `set(populated.keys()) == set(RendererKind)`. So a missing match fails the test. Good. But the test exercises only `_ensure_renderer_kind_map`'s code path; if the builder silently skips unmatched entries the dict won't contain them and the gate fires. OK in current form, but worth a comment noting that the gate hinges on the builder's all-or-nothing behaviour.
**Fix sketch:** Add `assert rk.value in {k.value for k in ResultKind}, f"RendererKind.{rk.name}.value={rk.value!r} has no ResultKind.value match"` directly in `_ensure_renderer_kind_map` for clearer failure.

---

### TB6-13 [LOW] Two duplicate `_AGENT_PRIMARY_ARGS` consultations in `_secondary_args_text` and `header_label_v4` — TB5-16 fix is one-sided
**File:** `tool_blocks/_shared.py:309-313` (AGENT secondary returns "") + `tool_blocks/_shared.py:507-516` (`header_label_v4` AGENT primary).
TB5-16 fix returns "" early for AGENT in `_secondary_args_text`, dodging the duplicate display. But the underlying double-consultation pattern (two functions agreeing on which arg is primary by hard-coded category) survives. Adding a new category that wants a primary arg means editing two locations in lockstep.
**Fix sketch:** Move primary-arg selection into a single `_pick_primary_arg(category, tool_input)` helper that both `header_label_v4` and `_secondary_args_text` consult.

---

### TB6-14 [LOW] `_pulse_paused` getattr in `_pulse_step` (animation.py:542) defends against an attribute that's now always present
**File:** `animation.py:481` (class default), `542` (`getattr(self, "_pulse_paused", False)`).
TB5-14 fix added `_pulse_paused = False` clear in `_pulse_stop`. Combined with the class default at 481, the attribute always exists. The defensive `getattr(self, "_pulse_paused", False)` is now redundant — direct attribute read works. Minor: makes the contract less clear ("if absent, treat as not paused" reads like the attribute is sometimes absent).
**Fix sketch:** Change to `self._pulse_paused`; if a test stub doesn't initialise it, the test should be fixed.

---

### TB6-15 [LOW] `RENDERER_KIND_CYCLE` type annotation is bare `tuple`, loses RendererKind type info
**File:** `body_renderers/__init__.py:45`.
`RENDERER_KIND_CYCLE: tuple = (RendererKind.DIFF, ...)` — should be `tuple[RendererKind, ...]`. A downstream caller doing `for k in RENDERER_KIND_CYCLE: k.value` has no static type guarantee. Trivial.
**Fix sketch:** Annotate as `tuple[RendererKind, ...]` (or use spec's literal `tuple[RendererKind, ...]` from the spec file at line 41).

---

## v5 gate verdict

| Gate | Status | Notes |
|---|---|---|
| **ILCYCLE-1** | PARTIAL | Catches RendererKind sequences only; two ResultKind cycle definitions slip past (TB6-2). |
| **ILDEAD-AXIS-1** | PARTIAL | Detects no-non-None-writer fields, but ignores residual READERS (TB6-3) and `density_reason` sibling state (TB6-8). Fragile to literal/variable name args (TB6-11). |

## TB5-N closure status

| ID | Claimed | Actual |
|---|---|---|
| TB5-1 | DONE | Mid-stream only; post-stream + hint cycles survived (TB6-2) |
| TB5-2 | DONE | Helper exists with zero callers; stale read remains (TB6-1) |
| TB5-3 | DONE | Value fixed but misleading field name retained (TB6-6) |
| TB5-4 | DONE | `_retry_pending_layout` wired |
| TB5-5 | DONE | Order swapped |
| TB5-6 | DONE | Block-internal sites guarded; classifier site (TB6-9) not guarded |
| TB5-7 | DONE | Axis removed from contract; residual readers/watcher survived (TB6-3, TB6-10) |
| TB5-8 | DONE | Unconditional dereg |
| TB5-9 | DONE | Kwarg removed |
| TB5-10 | DONE | `_collapsed_strip = None` |
| TB5-11 | INCOMPLETE | Message posted, no listener (TB6-4) |
| TB5-12 | INCOMPLETE | Comment changed; behaviour unchanged due to upstream guard (TB6-5) |
| TB5-13 | DONE | `is_replaced` kwarg honored |
| TB5-14 | DONE | `_pulse_paused = False` in `_pulse_stop` |
| TB5-15 | INCOMPLETE | Base returns None; overrides still return string (TB6-7) |
| TB5-16 | DONE | AGENT secondary "" |
| TB5-17 | DONE | `effective_max` widens on wide terminals |
| TB5-18 | DONE | Completeness gate live |

**Closure rate: 13/18 fully closed; 5/18 incomplete or stub** (TB5-1, TB5-2, TB5-11, TB5-12, TB5-15).

## Totals
HIGH=5, MED=6, LOW=4, **15 total**.
