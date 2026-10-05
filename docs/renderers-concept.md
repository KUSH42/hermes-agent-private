# Renderers Concept: One Registry, Two Tiers, Stable Author Surface

**Status:** APPROVED
**Version:** 0.1a
**Last updated:** 2026-05-19
**Review:** 4 passes (general-purpose subagents); converged at 0 HIGH + 0 MED, 10/10 after LOW cleanup. RCA patch (2026-05-19): FM-R-7 closed, stale comment deleted, decision design note, override-walk wording, `__all__` rationale.
**Scope:** the `BodyRenderer` author surface — base ClassVars, lifecycle hooks, registry registration, axis keying, swap semantics. Owns `hermes_cli/tui/body_renderers/` only. Does **not** redefine the PHASE × KIND × DENSITY frame; that lives in `docs/concept.md`.
**Audience:** anyone adding a new renderer, modifying an existing renderer's contract surface, or auditing `body_renderers/` against `tool_panel/_completion.py` and `tool_blocks/_streaming.py`.

---

## Why this document exists

`docs/concept.md` declares the 3-axis frame and where renderers sit inside it. It does not document *how to add one*. The actual contract surface — `supports_streaming`, `_kind_axis_keyed`, `accepted_phases`, `visible_cap_override`, `previewable`, `view_state` kwarg, `build()`/`render_stream_line()`/`finalize()` lifecycle, `_renderer_swapped` double-clear, hint-policy interaction — is spread across audit specs (AUD6-RND, AUD7-JSON, AUD8-SKL, AUD8-SNP, APV-E, APV-OP) and the skill changelog. This is non-convergent: every new renderer rediscovers the surface, every reviewer re-derives the swap contract from grep output.

This note names what the code already enforces so:

1. A new renderer can be added by reading one doc, not eight specs.
2. A reviewer can tell whether a proposed renderer change touches the contract (concept-level) or only the body (renderer-local).
3. The base class's ClassVar surface is enumerated in one place and changes to it are visible as concept-doc edits, not silent.

This doc does **not** introduce new axes. Renderer dispatch is still PHASE × KIND × DENSITY (concept.md §The frame). What's added here is the *author surface*: the names and contracts a renderer subclass touches.

---

## The frame at a glance

```
                  ClassificationResult + ToolPayload + (phase, density)
                                       │
                                       ▼
                            ┌─────────────────────┐
                            │   pick_renderer()   │
                            │  body_renderers/    │
                            │  __init__.py        │
                            └──────────┬──────────┘
                                       │ type[BodyRenderer]
                                       ▼
                            ┌─────────────────────┐
                            │   StreamingToolBlock│
                            │   ._swap_renderer   │
                            │   (_completion.py)  │
                            └──────────┬──────────┘
                                       │ instance(payload, cls_result,
                                       │          app=, view_state=)
                                       ▼
              ┌────────────────────────┴────────────────────────┐
              │                                                 │
        STREAMING tier                                    Phase-C tier
   render_stream_line()                                   build()
   append_line() / _flush_pending                         build_widget()
   finalize() at phase boundary                           swap on phase change
              │                                                 │
              └────────────────────────┬────────────────────────┘
                                       ▼
                            ┌─────────────────────┐
                            │   CopyableRichLog   │
                            │   (default widget)  │
                            └─────────────────────┘
```

Two tiers, one registry. Tier is selected by the `phase` argument to `pick_renderer`, not by inheritance — both tiers subclass `BodyRenderer`. A renderer opts into a tier by declaring `accepted_phases` and, for the streaming tier, `supports_streaming = True`.

**Membership vs opt-in are decoupled.** Placement in `_PHASE_C_RENDERERS` vs `_STREAMING_TIER_RENDERERS` controls *registry order* and category-lookup population, not tier acceptance. `SkillRenderer` lives in the streaming tuple purely for specificity ordering but keeps `supports_streaming = False` and **overrides `accepts()` to return True for every phase** (`skill.py:27-28`) so it participates in both tiers' walks while still rendering only via `build()` (AUD7-JSON H-JSON-1). The dispatch decision is always made by `accepts()`, not by tuple membership and not by `accepted_phases` alone — a subclass may widen by overriding the method.

---

## The BodyRenderer ClassVar surface (single source of truth)

Every ClassVar on `BodyRenderer` is part of the author contract. Adding a new ClassVar to the base class is a **concept-level change** and requires editing this section. Renderers may shadow these but must not invent new dispatch-affecting ClassVars unless this doc adds them first.

| ClassVar | Type | Default | What it controls |
|---|---|---|---|
| `kind` | `ResultKind \| str` | abstract — must set | KIND-axis identity. Used by classifier-driven dispatch and by `t` / `Shift+T` user override. Non-`ResultKind` value (e.g. `"skill"`) requires `_kind_axis_keyed = False`. |
| `supports_streaming` | `bool` | `False` | Renderer overrides `render_stream_line()` and is willing to render during STARTED/STREAMING. |
| `truncation_bias` | `"head" \| "tail" \| "priority" \| "hunk-aware"` | `"tail"` | Which side of the body is kept when `_apply_clamp` truncates. |
| `kind_icon` | `str` | `"⬜"` | Single-glyph header chip. Must carry an `# il-glyph-exempt: pre-DSR literal` comment if the literal contains a pre-DSR codepoint. |
| `accepted_phases` | `frozenset[ToolCallState]` | empty `frozenset()` literal — resolved inside `accepts()` to `{COMPLETING, DONE}` | Tier opt-in. Streaming-tier renderers set `_STREAMING_PHASES`. Override `accepts()` to add density logic. |
| `visible_cap_override` | `int \| None` | `None` (= inherit block default) | Per-renderer cap applied to `StreamingToolBlock._visible_cap` before `build_widget`. Snapshot uses `1`; others inherit. |
| `_kind_axis_keyed` | `bool` | `True` (implicit via `getattr` default) | If `False`, renderer is tool-name-keyed and walked **before** the KIND comparison in both the override and Phase-C branches. Required for `SkillRenderer`, `BrowserNavigateRenderer`, `BrowserSnapshotRenderer`, `BrowserConsoleRenderer`. |
| `previewable` | `bool` | `False` | True iff the renderer can show a proposed-content preview during `awaiting_user_input`. Read by `_swap_renderer` (`_completion.py:305`) and stored at `view_state.previewable_renderer`, which is consumed by approval-overlay rendering. Currently `FileRenderer` only (APV-OP-3). |

**Rule:** if a new behavioural axis is needed for renderer selection, it goes here first, in this table, with a name and a default. No silent ClassVar additions to subclasses that the registry then reads via `getattr`. The AUD6 `_kind_axis_keyed` and AUD8 `visible_cap_override` incidents both started as undocumented `getattr` reads against subclass state; they should not have shipped without this row.


---

## Instance contract — `__init__`

```python
def __init__(
    self,
    payload: ToolPayload | None = None,
    cls_result: ClassificationResult | None = None,
    *,
    app=None,
    decision: LayoutDecision | None = None,
    view_state: ToolCallViewState | None = None,
) -> None:
```

Five surfaces. Renderers may **read** all five but should not mutate `payload` or `cls_result` — both are shared with the classifier and the dispatch trace. `view_state` was added in APV-E and threads the full `ToolCallViewState` (including `awaiting_user_input`) so renderers can show approval placeholders without re-querying services.

**Subclasses overriding `__init__` MUST forward all five kwargs.** Dropping `view_state` is silent until the first approval-flow path hits the renderer; APV-E exists because `FileRenderer` did this. Any new ctor argument added here also goes through `_swap_renderer` and must be added at the primary instantiation (`tool_panel/_completion.py:302`) AND the FallbackRenderer construction (`_completion.py:340`).

`decision` is threaded through both `_swap_renderer` call sites (DTH-1, 2026-05-19). Renderers receive the resolver-computed `LayoutDecision` at construction and may read it via `self._decision` or the unchanged `decision_or_default()` accessor. When `_swap_renderer` runs before the resolver has produced a decision (rare; pre-mount race), a synthetic decision with `reason="swap-pre-resolve"` is constructed at the call site. Renderers constructed outside `_swap_renderer` (tests, direct mounts) hit `decision_or_default()`'s `"bypass-default"` synthesis path, which logs a WARNING with stack so the bypassing caller is identifiable.

---

## Lifecycle hooks

### Phase-C tier (`accepted_phases ⊇ {COMPLETING, DONE}`)

| Hook | When called | Return | Must implement? |
|---|---|---|---|
| `can_render(cls_result, payload)` | once per dispatch attempt by `pick_renderer` | `bool` | Yes (abstract on base) |
| `accepts(phase, density)` | once per dispatch attempt | `bool` | No (default = phase ∈ accepted_phases) |
| `build()` | once after instance ctor; may run on a worker thread when the panel offloads via `_start_slow_render` in `tool_panel/_footer.py`, keyed by `_slow_renderer_classes_by_block`. Do not touch the Textual app from inside. | `Rich ConsoleRenderable` | Yes (abstract) |
| `build_widget(density, clamp_rows)` | once after `build()` for custom Widget cases | `Textual Widget` | No (default wraps `build()` in `CopyableRichLog`) |
| `summary_line(*, density=None, cls_result=None)` | for COMPACT footer | `str \| None` | No (default `"(N rows)"` or `None`) |
| `extract_sidecar(tool_call, all_plain)` | once after `finalize` | `None` (mutate `tool_call`) | No (default no-op) |

`build()` is the chokepoint. It may run in a worker thread. It must not touch the Textual app from inside the worker.

### Streaming tier (`accepted_phases = _STREAMING_PHASES`, `supports_streaming = True`)

| Hook | When called | Return | Must implement? |
|---|---|---|---|
| `render_stream_line(raw, plain)` | per complete line, on event loop | `Rich ConsoleRenderable` | Yes (else `NotImplementedError` at run-time) |
| `finalize(all_plain, **kw)` | once at COMPLETING boundary | `ConsoleRenderable \| None` (None = no swap) | No (default = no swap) |
| `preview(all_plain, max_lines)` | for collapsed body footer | `ConsoleRenderable` | No (default = dim tail) |
| `extract_sidecar(tool_call, all_plain)` | once after `finalize` | `None` | No (default no-op) |

Streaming renderers should be cheap per call. Heavy work (Pygments re-highlight, full-body Syntax) belongs in `finalize`. `StreamingCodeRenderer.finalize_code` is the canonical example.

---

## Registry registration

Two tuples in `body_renderers/__init__.py`:

```python
_PHASE_C_RENDERERS = (...)       # specificity order high → low
_STREAMING_TIER_RENDERERS = (...)
REGISTRY = [*_PHASE_C_RENDERERS, *_STREAMING_TIER_RENDERERS]
```

**Specificity order matters.** Tool-name-keyed renderers (`_kind_axis_keyed = False`) must precede the kind-axis renderers that would otherwise match the same payload. The current order encodes:

- `SkillRenderer` is the first entry in both `_PHASE_C_RENDERERS` and `_STREAMING_TIER_RENDERERS`; the tool-name-keyed pre-rule walk in `pick_renderer` (`__init__.py:313-318`) fires before any KIND comparison, so SkillRenderer wins on any skill-tool payload regardless of where the kind-axis renderers sit.
- `BrowserNavigateRenderer`, `BrowserSnapshotRenderer`, `BrowserConsoleRenderer` precede `JsonRenderer` in `_PHASE_C_RENDERERS` (browser tools key on tool_name; their payloads are JSON-shaped and JsonRenderer would otherwise win the kind-axis walk).
- In the streaming tier, `SkillRenderer` precedes `AgentRenderer` and `MCPBodyRenderer` so the same pre-rule logic applies before the category-keyed lookup.

When adding a tool-name-keyed renderer, place it **before** every kind-axis renderer whose `can_render` might match the same `payload`. Verify with the AUD6-RND regression test pattern (probe each `ToolCategory` against the streaming lookup; duplicates raise).

`_STREAMING_RENDERER_BY_CATEGORY` is built once at import; if `can_render` raises `AttributeError` on the synthetic probe payload (only `category` is set), the renderer is treated as no-match and a warning is logged. Renderers that need richer payload during `can_render` must guard against the minimal probe.

`PlainBodyRenderer` is the streaming fallback — its `can_render` always returns `False` so it never wins the walk; the streaming branch force-returns it after the walk exhausts. Do not add it to the registry tuple. (This mirrors the import-time docstring at `body_renderers/__init__.py:13`; keep both in sync.)

---

## User override surface — `RendererKind` and the `t` cycle

The `t` / `Shift+T` keybind cycles a tool block through `RENDERER_KIND_CYCLE = (DIFF, CODE, PLAIN, JSON, TABLE, LOG)` (defined in `body_renderers/__init__.py:45`). The selected `RendererKind` is passed to `pick_renderer` as `user_kind_override`, which:

- synthesises a high-confidence `ClassificationResult` with `kind=override`;
- stamps `_user_forced=True` on a *copy* of the original `cls_result` so renderers can render a disclosure caption via `_user_forced_caption_renderable()`;
- in the override path, walks `REGISTRY` once (`__init__.py:284-303`): each entry is checked against `_kind_axis_keyed` — tool-name-keyed renderers gate on `can_render` only (lines 286-289); kind-axis renderers skip `FallbackRenderer` and `ShellOutputRenderer` (they would silently catch every override) and gate on `accepts()` (lines 298-303). Note: the Phase-C pre-rule walk (lines 313-318) is a separate pass that *does* gate tool-name-keyed renderers on `accepts()` — the override-path description above applies only to lines 284-303. *(Previous wording "two passes" was incorrect: there is one `for r in REGISTRY:` loop with two branching arms.)*
- short-circuits TEXT and EMPTY overrides directly to `FallbackRenderer`.

A renderer is **reachable via the cycle** only if its `kind` matches a member of `RENDERER_KIND_CYCLE`. Renderers whose `kind` is outside that tuple (e.g. tool-name-keyed renderers like SkillRenderer with `kind="skill"`) are not user-selectable and don't participate in the override path.

---

## Swap semantics (`_swap_renderer` in `tool_panel/_completion.py`)

The swap happens when phase transitions across the COMPLETING boundary or when a user `t` override fires. Steps the swap performs (citations point at `tool_panel/_completion.py`):

1. Resolve `view_state` from the block, then resolve `decision` from `self._resolver._last_decision` (or synthesise a pre-resolve placeholder if the resolver hasn't fired yet), then instantiate the new renderer with `payload, cls_result, app=, view_state=, decision=` (line 302). See "Instance contract" above for the threading semantics.
2. **If** `getattr(new_renderer_cls, "supports_streaming", True)` is `False` (lines 312–317). The `getattr` default is `True` (defensive — inverse of the base ClassVar default of `False`); subclasses always set the attr so the divergence is unobservable in practice.
   (a) set `self._block._renderer_swapped = True` **before** the first clear, so any late-arriving chunks delivered via `call_from_thread` after this point are dropped by `append_line` / `_flush_pending` early-return (AUD8-SKL H-SKL-2);
   (b) then call `body_pane.clear_streaming_lines()` to drop raw streamed lines that would otherwise persist alongside the Phase-C widget (AUD7-JSON H-JSON-2).
   These two actions are skipped for streaming-tier swaps.
3. **Unconditionally** (lines 320–322): if `renderer.visible_cap_override is not None`, write it to `self._block._visible_cap` so OmissionBar thresholds fire correctly (AUD8-SNP H-SNP-1).
4. Capture `saved_renderer = self._body_pane._renderer` (line 325) so a double-failure can revert.
5. Call `renderer.build_widget()` and assign `self._body_pane._renderer = renderer` only on success (lines 327–328).
6. If `build_widget` raises, fall back to `FallbackRenderer` with `view_state.failed_renderer_classes.add(type(renderer))` populated (lines 337–340, APV-E). If the fallback also raises, revert to `saved_renderer`.
7. **After** mount/`BlockSwapped` post (lines 396–401): if `supports_streaming = False`, call `clear_streaming_lines()` a **second** time to sweep any lines that arrived between the pre-mount clear at step 2(b) and the DOM mutation completing (AUD8-SKL H-SKL-2). This double-clear is load-bearing — removing either call regresses FM-R-1.

A renderer must not assume its `build()` ever returns to a clean state on a *second* call — the second build is always a separate instance after a swap. State that needs to survive a swap belongs on `ToolCallViewState`, not on the renderer instance.

---

## Author surface that is **not** stable

Things that look like ClassVars but are not part of the contract — do not key dispatch on these:

- `kind_icon` is display-only; treat as cosmetic.
- `_hit_scores` (set on `SearchRenderer`) is local to `_priority_clamp` — not a generic mechanism.
- `_low_confidence_disclosed`, `_user_forced` are flags stamped onto `cls_result` by `pick_renderer`; renderers read but should not write them.
- Per-renderer `_visible_cap` written via `visible_cap_override` is the **only** sanctioned cross-cutting override. Other layout fields (clamp_rows, footer_visible) come from `LayoutDecision`, not from the renderer.

If a new cross-cutting override is genuinely needed, add it to the ClassVar table above and to `_swap_renderer` in one PR. Do not introduce a third sidecar mechanism.

---

## Failure-mode catalogue (FM-R-*)

Patterns that have shipped, broken, and been fixed at least once. Cited here so the next reviewer can grep the symptom.

| Code | Symptom | Root cause | Fix landed |
|---|---|---|---|
| FM-R-1 | Renderer swap leaves stale lines visible above new content | `_renderer_swapped` set after first clear, race with pending `append_line`; single clear insufficient because chunks could land during DOM mutation | AUD8-SKL H-SKL-2 — flag set BEFORE first clear; second `clear_streaming_lines()` after mount catches in-flight chunks (`_completion.py:396-401`) |
| FM-R-2 | Snapshot renderer body fills 30+ rows ignoring cap | `_visible_cap` not re-applied at swap | AUD8-SNP H-SNP-1 — `visible_cap_override` ClassVar wired through `_swap_renderer` |
| FM-R-3 | Browser tool body silently rendered as JSON | Renderer is tool-name-keyed but lacked `_kind_axis_keyed = False`; JsonRenderer's permissive `can_render` won the walk | AUD6-RND H-RND-1/2 — class attr added, pre-rule walk in `pick_renderer` |
| FM-R-4 | Approval-pending FileRenderer shows nothing until approval | Renderer didn't receive `view_state`; could not check `awaiting_user_input` | APV-E — `view_state` kwarg added to `__init__` and both `_swap_renderer` sites |
| FM-R-5 | Streaming-tier `pick_renderer` returns wrong class for unhashable category | `_STREAMING_RENDERER_BY_CATEGORY.get` raises `TypeError` | TBM-6 — try/except falls back to linear walk |
| FM-R-6 | Renderer probe at import suppresses a real `AttributeError` in `can_render` | Bare `except Exception` in `_build_streaming_lookup` swallowed all errors | L-TB2-9 — `AttributeError` now surfaces as a `warning` log with `exc_info=True` so the synthetic-probe gap is visible; the renderer is still treated as no-match (the loop continues to the next category), but the louder log lets the next reviewer locate the missing payload field. Non-`AttributeError` falls through to the `debug`-logged no-match path. |
| FM-R-7 | Renderer's `__init__` override silently drops `view_state` | Subclass forgot to forward kwarg; downstream `view_state`-dependent path fails opaquely | FM-R-7 closed by `test_body_renderer_init_forwards_base_kwargs` (RCA-1, 2026-05-19). |

When a new failure mode is found, append a row here in the same PR that fixes it. The presence of a row is what makes the next reviewer's first move be "grep the table" rather than "rediscover from scratch".

---

## Adding a new renderer — checklist

1. Subclass `BodyRenderer` in a new file under `body_renderers/`.
2. Set `kind` (and `_kind_axis_keyed = False` if tool-name-keyed).
3. Decide tier: Phase-C only → leave `accepted_phases` empty; streaming → set `accepted_phases = _STREAMING_PHASES` and `supports_streaming = True`. (Exception: a tool-name-keyed renderer placed in `_STREAMING_TIER_RENDERERS` purely for specificity ordering may keep `supports_streaming = False` and the default `accepted_phases` — `SkillRenderer` is the precedent.)
4. Implement `can_render` and either `build()` (Phase-C) or `render_stream_line()` (+ optional `finalize`) (streaming).
5. If the renderer needs a non-default visible cap, set `visible_cap_override` (do **not** mutate `_visible_cap` from inside `build`).
6. Add to `_PHASE_C_RENDERERS` or `_STREAMING_TIER_RENDERERS` at the correct specificity position (see Registry section).
7. Export from `__all__` in `hermes_cli/tui/body_renderers/__init__.py`. This controls `from hermes_cli.tui.body_renderers import *` semantics and ensures every registry member is a first-class package export. Note: direct module-path imports (`from hermes_cli.tui.body_renderers.foo import FooRenderer`) still work regardless of `__all__` membership, but convention is to export through the package API. Match the precedent of the closest existing renderer.
8. Add targeted tests per the project test mapping (`docs/streaming-concept.md` and `CLAUDE.md` testing section).
9. If a new ClassVar was introduced for dispatch, add a row to the ClassVar table above in the same PR.

---

## Out of scope

- The PHASE × KIND × DENSITY frame and its perception budgets — see `docs/concept.md`.
- Streaming pipeline mechanics (commit_paragraph, ratchet, ring dedup) — see `docs/streaming-concept.md`.
- Skin tokens and palette resolution — see `docs/project_skin_palette_spec.md`.
- Composer (input) rendering — see `docs/composer-concept.md`.

This doc owns only the `body_renderers/` author surface. When the boundary is unclear, prefer to extend an existing doc over moving content into this one.
