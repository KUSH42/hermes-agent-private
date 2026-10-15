# Tool Call System — Audit Round 3

**Status:** APPROVED (audit findings; not a fix spec)
**Date:** 2026-04-25
**Branch:** `feat/tcs-audit-round2` @ d9c525006 (post-R2)
**Scope:** Tool call pipeline after the four 2026-04-25 consolidations:
- Density Resolver / Move 1 (`project_density_resolver`)
- Renderer Registry 2a + 2b (`project_renderer_registry_2a/2b`)
- Axis Bus on `ToolCallViewState` (`project_axis_bus_view_state`)
- TCS Audit Round 2 (`project_tcs_audit_round2`)

**Frame:** `docs/concept.md` — every block is `(PHASE × KIND × DENSITY)` with one resolver per axis and a shared `SkinColors + _grammar` vocabulary. Resolvers don't read each other's private state; vocabulary cannot reach axes.

**Method:** Explore-agent traversal of `services/tools.py`, `tool_panel/`, `tool_blocks/`, `body_renderers/`, `sub_agent_panel.py`. HIGH findings spot-verified by direct read.

**Output:** Findings list ranked by severity. Fix specs come after triage.

**Numbering note:** `Cat. N` labels below are internal audit taxonomy (assigned by traversal order, not severity). Section numbers and TL;DR row numbers are independent. Triage spec names (R3-AXIS etc.) reference section numbers, not Cat. numbers.

---

## TL;DR — top issues

| # | Issue | Severity | Where |
|---|-------|----------|-------|
| 1 | `view.state` direct mutation on STARTED→STREAMING (`append_tool_output`) bypasses `set_axis` — AXIS-2 watchers never fire on the most common transition | **HIGH** | `services/tools.py:1150-1151` |
| 2 | `view.state` direct mutation on `_cancel_first_pending_gen` GENERATED→CANCELLED bypasses both `set_axis` and `_terminalize_tool_view` (R2-HIGH-01 helper) | **HIGH** | `services/tools.py:796` |
| 3 | `ChildPanel` skips `DensityResolver` entirely — `_compact_mode` is a parallel density flag; parent collapse does not propagate to children | **MEDIUM** | `tool_panel/_child.py:25,34-40` |
| 4 | `SubAgentPanel` has no `DensityResolver` wiring — child tool blocks cannot inherit a clamp from the agent block | **MEDIUM** | `sub_agent_panel.py` |
| 5 | `r` keybind bound to `retry`; concept §3 KIND-cycle affordance still missing (the only outstanding "small UI affordance" from the original frame) | **MEDIUM** | `tool_panel/_core.py:84` |
| 6 | Hardcoded hex fallbacks in `_header.py` bypass `SkinColors` (`#ef4444`, `#FFA726`, `#5f87d7`, `#444444`, `#555555`, `#6e6e6e`) — vocabulary leak | **MEDIUM** | `tool_blocks/_header.py:277,329,368,375,396,398,431` |
| 7 | Bare `except Exception: pass` at 18+ sites in `services/tools.py` (incl. `_cancel_first_pending_gen:801-802`) — violates project rule (must log+exc_info or comment) | **MEDIUM** | `services/tools.py` (see §6) |
| 8 | `complete_tool_call` post-close direct write of terminal state bypasses `set_axis` (R2 acknowledged same-value-harmless; load-bearing only for `is_error`) | **LOW** | `services/tools.py:1234` |
| 9 | Modal `collapsed = False` override on error scattered across `set_result_summary` and `_post_complete_tidy` — same rule, two writers | **LOW** | `tool_panel/_completion.py:359,469` |
| 10 | `_stamp_kind_on_completing` runs classifier but stamped kind is not passed into the downstream `_maybe_swap_renderer` pick — re-reads from `view` instead | **LOW** | `services/tools.py:1307-1334` vs `tool_panel/_completion.py:249-253` |
| 11 | `_DROP_ORDER` (header tail trim) is orthogonal to `DensityResolver` tier — no per-tier drop policy; concept §"single density resolver" not yet realized at the header layer | **LOW** | `tool_blocks/_header.py:54-115` |

---

## 1. Axis-bus violations (Cat. 1) — **HIGH**

After AXIS-1..5 landed, every state transition was supposed to flow through `set_axis(view, "state", new)` so AXIS-2 watchers (collapse mirror, density tier, Plan row sync) fire. Three sites still write `view.state` directly:

### 1A. `append_tool_output` — STARTED→STREAMING bypass
`services/tools.py:1150-1151`
```python
if view.state == ToolCallState.STARTED:
    view.state = ToolCallState.STREAMING   # ← direct mutation
```
**Impact:** First-output transition is the *most common* state change; watchers don't fire. Density resolver doesn't observe the phase change to STREAMING. Axis-bus design hole.
**Fix sketch:** `set_axis(view, "state", ToolCallState.STREAMING)`.

### 1B. `_cancel_first_pending_gen` — GENERATED→CANCELLED bypass
`services/tools.py:794-803`
```python
if v.state == ToolCallState.GENERATED and v.tool_name == tool_name:
    v.state = ToolCallState.CANCELLED   # ← direct mutation
    del self._tool_views_by_gen_index[gen_idx]
    if v.block is not None:
        try: v.block.remove()
        except Exception: pass            # ← also Cat. 6
```
**Impact:** R2-HIGH-01 introduced `_terminalize_tool_view` as the single terminal-cleanup writer. This helper bypasses both the axis bus and the R2 helper; the cancel is a one-off path that didn't get refactored. Block removal is bare-`except` swallowed.
**Fix sketch:** Route through `_terminalize_tool_view(view.tool_call_id, terminal_state=CANCELLED, ..., view=v, gen_index=gen_idx)`. GENERATED never incremented `_open_tool_count`, so step-3 prev_state gate already protects.

### 1C. `complete_tool_call` post-close terminal write
`services/tools.py:1234`
```python
view.state = ToolCallState.ERROR if is_error else ToolCallState.DONE
view.is_error = is_error
self._tool_views_by_id.pop(tool_call_id, None)
```
**Status:** R2-HIGH-01 spec § R2-HIGH-01 step 9 explicitly *kept* this as a same-value direct write (helper already wrote via `set_axis`; setattr same-value is harmless and watcher does not retrigger). **Technically benign** — severity is LOW (readability/copy-hazard only, no behavioural impact):
- The presence of two writers (helper via `set_axis`, then a direct attribute write) makes the contract harder to read — anyone porting this to a new state will mis-copy the pattern.
- `view.is_error = is_error` *is* still load-bearing (helper writes `_turn_tool_calls[id].is_error` but not `view.is_error`).

**Fix sketch:** Either (a) extend helper to also set `view.is_error`, then drop line 1234 entirely, or (b) leave as-is and add a short `# R2-HIGH-01: same-value direct write; is_error-only payload` comment. Option (a) is cleaner.

---

## 2. Resolver duplication / split ownership (Cat. 2) — **MEDIUM/LOW**

Concept §3.2 calls for "one density resolver per block — header / body / footer subscribe."

### 2A. `_DROP_ORDER` orthogonal to `DensityResolver`
`tool_blocks/_header.py:54-115`. Header tail-segment drops obey their own width-only policy. `DensityResolver` produces `DensityTier ∈ {HERO, DEFAULT, COMPACT, TRACE}`, but `_DROP_ORDER` does not consult tier. Result: a `TRACE`-tier block can still render a wide tail; a `HERO`-tier block has no way to opt out of drops.
**Fix sketch:** Header subscribes to `view.density`; `_trim_tail_for_tier(tier)` per-tier policy table.

### 2B. View-state mirror non-atomic
`tool_panel/_core.py:264-268` — `_on_tier_change` writes `self.density` then `view.density` separately. Window of inconsistency is sub-tick; current consumers tolerate it. Flag only because the axis-bus contract is "view-state is source of truth." LOW.

---

## 3. Renderer registry context (Cat. 3) — **LOW**

Move 2a/2b unified streaming + classified renderers under `pick_renderer(classification, phase, density)`. Current state is clean:
- `body_renderers/__init__.py:126-133` — `accepts()` ABC checked correctly.
- `_stamp_kind_on_completing` (line 1307-1334) runs classifier once at COMPLETING; `_maybe_swap_renderer` (`_completion.py:249-253`) reads `view.kind` and `view.density` — correct, slightly indirect.

### 3A. Stamp→swap re-read instead of carry
`_stamp_kind_on_completing` returns `None` and writes to `view.kind`; `_maybe_swap_renderer` then reads it back from `view.kind`. Fine in practice, but the contract would be tighter if stamp returned the result and the swap consumed it directly. LOW; refactor opportunity.

### 3B. Hardcoded `phase=STREAMING` in `BodyPane.__init__`
`tool_panel/_footer.py:147-151` — initial renderer pick uses STREAMING phase before any data. Acceptable: the stream loop will re-pick on first append. LOW.

---

## 4. Nested / child panel frame gaps (Cat. 4) — **MEDIUM**

Concept §"Where this frame does not fit cleanly" flagged this as an open frame limit. Findings confirm:

### 4A. `ChildPanel._compact_mode` parallel to `DensityResolver`
`tool_panel/_child.py:25` defines `self._compact_mode: bool = True`. Compose at line 34-40 omits `collapsed_strip` and yields only `body_pane + footer_pane + hint_row`. The parent `ToolPanel.__init__` runs (super() at line 24) but the resolver-driven affordances are bypassed.

### 4B. No parent→child density propagation
`SubAgentPanel` (file: `sub_agent_panel.py`) holds child tool blocks but does not clamp child density when the agent panel is collapsed. Concept models this as "child density resolver inherits a clamp from parent." Not implemented; parent collapse hides the agent block but child blocks remain at whatever tier their independent resolver picked.

**Fix sketch:** Two paths possible —
1. *Inheritance:* `ChildPanel` reads parent `SubAgentPanel.density` and clamps `self.density = min(parent, own_resolver_result)`.
2. *Subscription:* `SubAgentPanel` exposes a density signal; child resolvers add a `DensityInputs.parent_clamp` field.

Option 2 is cleaner with current resolver shape but bigger spec.

---

## 5. Modal overrides (Cat. 5) — **LOW**

### 5A. `is_error → collapsed=False` written twice
`tool_panel/_completion.py:357-359` (set_result_summary) and `:468-469` (_post_complete_tidy) both contain the same `if summary.is_error: self.collapsed = False`. Concept allows this as a modal override but the duplicate writers are a bug magnet.
**Fix sketch:** Move the override into `DensityResolver.resolve()` (`tool_panel/density.py:81-82` already has `if inp.is_error: return DensityTier.DEFAULT` — extend this to also clear `collapsed` via the existing axis-bus mirror).

---

## 6. Exception-handling sweep (Cat. 6) — **MEDIUM**

Project rule: every `except` re-raises, logs with `exc_info=True`, or has a comment justifying the swallow. Current `services/tools.py` has these `except Exception: pass`-style sites (verified by grep on `except Exception` in the file):

| Line | Context | Recommended action |
|------|---------|-------------------|
| ~198 | gen-index post-mount | log debug, exc_info |
| ~216 | _explicit_parent_map cleanup | log debug |
| ~330 | depth warning mount | log debug, exc_info |
| ~346 | block.remove on duplicate | log debug, exc_info |
| ~389 | adoption helper | log debug |
| ~415 | DOM query during close | log debug |
| ~476 | second close-with-diff DOM remove | log debug |
| ~516 | DrawbrailleOverlay.signal | already has `logger.debug` (post-R2) |
| ~544 | service teardown | log warning |
| ~549 | service teardown | log warning |
| ~708 | parent map cleanup | log debug |
| ~755 | gen index lookup | log debug |
| ~770 | gen lookup | log debug |
| ~801-802 | `_cancel_first_pending_gen` block.remove (Cat. 1B) | route through helper |
| ~887 | gen-cleanup | log debug |
| ~899/902 | post-cancel cleanup | log debug |
| ~964 | second cancel cleanup | log debug |

Most are best-effort DOM operations; `logger.debug(..., exc_info=True)` is the right severity. None are user-blocking. MEDIUM only because the count is high and the project has a clear rule.

---

## 7. Vocabulary leaks (Cat. 7) — **MEDIUM**

### 7A. Hex fallbacks in `_header.py`
`tool_blocks/_header.py` has hardcoded hex fallbacks at:
- `:277` `icon_dim = "#6e6e6e"`
- `:329` `get_css_variables().get(_ek_var, "#ef4444")` — error fallback
- `:368` `Text("  ·", style="dim #444444")` — separator
- `:375` `getattr(self, "_focused_gutter_color", "#5f87d7")` — focus accent
- `:396/398` `"#FFA726"` — warn fallback
- `:431` `Text(f" · ", style="dim #555555")` — meta separator

All are *fallbacks* for missing CSS vars. After DESIGN.md skin rework landed, these tokens are guaranteed present in shipped skins. The hex fallbacks now serve only as no-skin defensive defaults; consider:
- Centralize fallback hexes in `SkinColors._FALLBACK_PALETTE` (single map) instead of inline.
- Or: drop fallbacks entirely if `SkinColors.get(name)` is documented to never return missing.

LOW alone; MEDIUM because each leak is a new surface where a skin author cannot reach.

### 7B. Inline Rich styles
Many `Text(..., style="bold dim")` etc. in `_header.py`. These are generic Rich style words, not color tokens — acceptable per concept ("vocabulary is glyphs + color tokens"). Style-word usage is fine. LOW.

---

## 8. Affordance gap (Cat. 10) — **MEDIUM**

`r` is bound to `action_retry` (`tool_panel/_core.py:84`, `_actions.py:206`). Concept §3 explicitly calls out KIND-cycle as the only remaining UI affordance:

> *"The remaining missing thing is small: a user override on the resolved KIND (`r` to cycle renderer on a focused block). That is a UI affordance, not an architectural change."*

State surface needed: `view.user_kind_override: ContentKind | None`. `pick_renderer` reads override before classifier result. `r` cycles through `[None, code, json, diff, table, log, search, text]`.

Conflict: `r` is taken by retry. Options —
1. Move retry to `R` (uppercase), give cycle to `r`.
2. Keep retry on `r`, give cycle to `K` (KIND).
3. `r` cycles when block is focused-and-completed; otherwise retries. Context-sensitive.

Recommend option 2 (`K` for kind cycle) — least disruption, mnemonic.

---

## 9. Dead code (Cat. 9) — none requiring action

- `_DROP_ORDER` HERO/TRACE comments are forward-looking placeholders, not dead.
- `BodyPane._renderer` initial value is overwritten on first append, not a leak.
- `watch_collapsed` actively used.

---

## What this audit does NOT cover

- **Background/long-running tools that exit viewport while STREAMING** — concept §"does not fit cleanly" flags this as a cross-block concern (session strip / status bar territory), not a tool-block axis issue. Out of scope here.
- **Provider-specific quirks** (anthropic/openai/...) — assumed correct unless they leak into `services/tools.py`.
- **Test-only patterns** — no test file findings here; test fixes are downstream of source fixes.

---

## Triage / suggested split

If implementing as separate specs (recommended):

1. **R3-AXIS** (HIGH §1A, §1B; LOW §1C) — close axis-bus holes (1A, 1B); route `_cancel_first_pending_gen` through `_terminalize_tool_view`; optionally consolidate post-close write (1C). ~6-8 tests. Smallest blast radius, highest correctness payoff.
2. **R3-NESTED** (MED §4) — parent→child density propagation. Pick option 1 (clamp) or option 2 (subscription). ~10-12 tests. Needs a design call before spec.
3. **R3-VOCAB** (MED §6, §7) — centralize hex fallbacks (§7A) AND exception-handling sweep on `services/tools.py` (§6). ~8 tests. Cleanup spec. **Note:** §6 exception sweep is part of R3-VOCAB, not a standalone spec.
4. **R3-AFFORDANCE** (MED §8) — `K` keybind + `view.user_kind_override` field + override-aware `pick_renderer`. ~6 tests. Closes the last open item from concept §3.

R3-AXIS first; R3-AFFORDANCE second (cheap, satisfying); R3-NESTED + R3-VOCAB in parallel.
**Parallel overlap note:** R3-NESTED and R3-VOCAB both touch `tool_panel/density.py` (§5A fix routes through `DensityResolver.resolve()`; §4B subscription option adds `DensityInputs.parent_clamp`). Coordinate on that file if running in parallel.

Recommend NOT bundling. Each addresses an orthogonal frame axis (state, hierarchy, vocabulary, KIND).
