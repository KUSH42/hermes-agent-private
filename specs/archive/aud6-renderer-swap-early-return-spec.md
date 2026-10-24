# AUD6-RND — Renderer Swap Early-Return Defeats Tool-Name-Keyed Walk

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-RND-1, H-RND-2, M-RND-1
**Test file:** `tests/tui/test_aud6_rnd_fixes.py`
**Estimated tests:** ~18

---

## Summary

Screenshots `2026-05-18 18-57-54.png` and `2026-05-18 18-58-28.png` show
`skill`, `browser_navigate`, and `browser_snapshot` tool blocks rendering raw
single-line JSON (`{"success": true, "snapshot": "..."}`) overflowing past the
viewport — even though `SkillRenderer`, `BrowserNavigateRenderer`, and
`BrowserSnapshotRenderer` exist and are registered.

**Secondary finding:** `BrowserSnapshotRenderer` is missing `_kind_axis_keyed = False`.
`SkillRenderer` and `BrowserNavigateRenderer` declare it correctly. Without the attribute,
`getattr(r, "_kind_axis_keyed", True)` defaults to `True` — the pre-rule walk's
`not getattr(...)` guard evaluates `False` and skips `BrowserSnapshotRenderer` entirely.
This must be fixed in the same commit as the `_maybe_swap_renderer` reorder or
`browser_snapshot` remains broken post-fix.

AUD5-TR (commit `0ab64b7d9`) added a "pre-rule" tool-name-keyed walk inside
`pick_renderer()` so these renderers fire regardless of the classifier verdict.
That walk works in isolation (tested), but its caller —
`_completion._maybe_swap_renderer()` — short-circuits **before** calling
`pick_renderer` whenever the classifier returns `ResultKind.TEXT` (or category
== SHELL). For browser/skill payloads the classifier frequently lands on TEXT
(filtered single-line JSON, opaque short strings, a11y trees), so the swap
never fires. The streamed raw RichLog body remains visible.

This spec moves the tool-name-keyed dispatch decision **above** the early
returns so that `_maybe_swap_renderer` consults the resolver first and only
short-circuits when no specialized renderer claims the payload.

---

## H-RND-1 — `_maybe_swap_renderer` returns on TEXT before consulting `pick_renderer`

### Problem

`hermes_cli/tui/tool_panel/_completion.py:368-372` (line numbers approximate — verify on HEAD):

```python
# KO-3-A: only honor TEXT/EMPTY/SHELL early-returns when no override.
if override is None:
    if result.kind in (ResultKind.TEXT, ResultKind.EMPTY):
        return                    # ← BAILS BEFORE pick_renderer()
    if self._category == ToolCategory.SHELL:
        return
```

`pick_renderer()` was extended by AUD5-TR with a pre-rule walk (lines 313-318
of `body_renderers/__init__.py`):

```python
# Pre-rule: tool-name-keyed renderers ALWAYS fire, regardless of kind.
for r in REGISTRY:
    if not getattr(r, "_kind_axis_keyed", True):
        if not r.accepts(phase, density):
            continue
        if r.can_render(cls_result, payload):
            return r
```

But because `_maybe_swap_renderer` returns first, the pre-rule walk is dead
code for the tools it was added for. Observable in screenshots:

| Tool | Classifier likely returns | Symptom |
|------|---------------------------|---------|
| `skill` (JSON payload `{"name": "news", ...}`) | TEXT (low confidence; small filtered JSON looks like text) | Raw `{"success": true, "name": "news"...}` single-line dump, off-screen |
| `browser_navigate` (`{"url": ..., "title": ...}`) | TEXT | Raw JSON dump alongside `apnews.com` link footer |
| `browser_snapshot` (`{"snapshot": "  - link \"...\" [ref=e1]:\\n   - /url: ..."}`) | TEXT | Raw escaped-`\n` blob spanning the whole row |

All three are `_kind_axis_keyed=False` renderers — by intent, they must fire
regardless of `ResultKind`.

### Fix

File: `hermes_cli/tui/tool_panel/_completion.py`

Reorder `_maybe_swap_renderer` so the tool-name-keyed pre-rule walk runs
**before** the TEXT/EMPTY/SHELL short-circuits. Concretely: hoist `view`,
`override`, `phase`, `density` resolution above the short-circuit; call
`pick_renderer` first; if the returned class is a tool-name-keyed renderer
(`_kind_axis_keyed=False`), bypass the short-circuit and proceed to swap.

```python
def _maybe_swap_renderer(
    self,
    result: "ClassificationResult",
    payload: "ToolPayload",
) -> None:
    try:
        self.remove_class("--streaming")
    except Exception:  # il-ex-1-exempt: remove_class may fail on partial mount; intentional_fire_and_forget
        pass
    try:
        from hermes_cli.tui.tool_payload import ResultKind
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
        from hermes_cli.tui.services.tools import ToolCallState

        _lookup = getattr(self, "_lookup_view_state", lambda: None)
        view = getattr(self, "_view_state", None) or _lookup()
        override = view.user_kind_override if view is not None else None
        phase = view.state if view is not None else ToolCallState.COMPLETING
        density = view.density if view is not None else DensityTier.DEFAULT

        renderer_cls = pick_renderer(
            result, payload,
            phase=phase, density=density,
            user_kind_override=override,
        )

        # H-RND-1: tool-name-keyed renderers bypass the TEXT/EMPTY/SHELL
        # short-circuit. They were registered for these exact tools and must
        # fire regardless of classifier verdict.
        is_tool_name_keyed = not getattr(renderer_cls, "_kind_axis_keyed", True)

        if not is_tool_name_keyed and override is None:
            if result.kind in (ResultKind.TEXT, ResultKind.EMPTY):
                return
            if self._category == ToolCategory.SHELL:
                return

        if view is not None and renderer_cls in getattr(view, "failed_renderer_classes", frozenset()):
            renderer_cls = FallbackRenderer

        if override is None and renderer_cls is FallbackRenderer:
            return
        self._swap_renderer(renderer_cls, payload, result)
    except Exception:
        _log.debug("Tool body renderer swap failed", exc_info=True)
```

### Behavior table

| `result.kind` | `category` | `override` | `renderer_cls` returned by `pick_renderer` | Old behavior | New behavior |
|---|---|---|---|---|---|
| TEXT | RESEARCH | None | `SkillRenderer` (`_kind_axis_keyed=False`) | **return** (bug) | swap to SkillRenderer |
| TEXT | BROWSER | None | `BrowserSnapshotRenderer` (`_kind_axis_keyed=False`) | **return** (bug) | swap to BrowserSnapshotRenderer |
| TEXT | BROWSER | None | `BrowserNavigateRenderer` (`_kind_axis_keyed=False`) | **return** (bug) | swap to BrowserNavigateRenderer |
| TEXT | OTHER | None | `FallbackRenderer` | return | return (unchanged) |
| EMPTY | OTHER | None | `EmptyStateRenderer` (kind-axis) | return | return (unchanged — short-circuit still applies) |
| TEXT | SHELL | None | `ShellOutputRenderer` (kind-axis) | return | return (unchanged) |
| anything | SHELL | None | tool-name-keyed renderer (hypothetical future) | return | swap (correct — name-keyed should still fire) |
| TEXT | any | set (`t`-cycle) | per override path | swap | swap (unchanged) |

### Tests

In `tests/tui/test_aud6_rnd_fixes.py`:

1. `test_h_rnd_1_skill_text_kind_swaps_to_skill_renderer` — payload
   `tool_name="skill"`, classifier returns
   `ClassificationResult(kind=TEXT, confidence=0.1)`. Assert `_swap_renderer`
   is invoked with `SkillRenderer`.
2. `test_h_rnd_1_browser_navigate_text_kind_swaps` — same with
   `tool_name="browser_navigate"` → `BrowserNavigateRenderer`.
3. `test_h_rnd_1_browser_snapshot_text_kind_swaps` — same with
   `tool_name="browser_snapshot"` → `BrowserSnapshotRenderer`.
4. `test_h_rnd_1_mcp_prefixed_browser_snapshot_swaps` — `tool_name`
   `mcp__playwright__browser_snapshot` → `BrowserSnapshotRenderer`.
5. `test_h_rnd_1_empty_kind_still_short_circuits` — TEXT EMPTY non-keyed →
   no swap (existing semantics).
6. `test_h_rnd_1_shell_category_text_still_short_circuits_when_no_keyed_match`
   — SHELL category + Bash tool → no swap.
7. `test_h_rnd_1_failed_renderer_set_still_honored` — tool-name-keyed
   `SkillRenderer` in `failed_renderer_classes` → `FallbackRenderer` and
   override-None → return.
8. `test_h_rnd_1_override_to_text_still_works` — `override=ResultKind.TEXT`
   on skill tool → `FallbackRenderer` swap (override path unchanged).

---

## H-RND-2 — Shell-category short-circuit also defeats name-keyed renderers

### Problem

Same `_completion.py:371-372`:

```python
if self._category == ToolCategory.SHELL:
    return
```

This is intentional today (SHELL keeps `ShellOutputRenderer` as the streaming
body — no swap needed because the streaming renderer is already the right
one). But if any future tool-name-keyed renderer lands on a SHELL-category
tool (e.g. a specialised `Bash` summary renderer keyed on `tool_name=="Bash"`
that produces tabular output), the short-circuit silently blocks it.

This is the same defect as H-RND-1: the renderer choice belongs to
`pick_renderer`, not to the caller's pre-flight kind/category sniff.

### Fix

Covered by the H-RND-1 reordering: `is_tool_name_keyed` check bypasses **both**
the TEXT/EMPTY and the SHELL short-circuits. No additional change.

### Tests

9. `test_h_rnd_2_shell_category_with_tool_name_keyed_renderer_swaps` — register
   a stub `BashTableRenderer(_kind_axis_keyed=False, can_render→True for
   tool_name=="Bash")`. Assert swap fires under SHELL category. Use a fixture
   that adds the stub to `REGISTRY` for the test and tears it down via
   `monkeypatch.setattr`.

---

## M-RND-1 — Add invariant gate: name-keyed renderers must not be silently bypassed

### Problem

The H-RND-1 defect existed for one full audit cycle (AUD5-TR landed a
pre-rule walk that the caller silently bypassed). There is no test that
exercises the **end-to-end** path from "classifier returns TEXT for a skill
tool" → "SkillRenderer body widget is mounted". AUD5-TR's tests
(`test_aud5_tr_fixes.py`) only exercise `pick_renderer` directly, not the
swap path. The regression was invisible to CI.

### Fix

Add an invariant gate in `tests/tui/test_invariants.py`:

```python
def test_invariant_tool_name_keyed_renderers_swap_on_text_kind():
    """For every BodyRenderer with _kind_axis_keyed=False, asserting:
    _maybe_swap_renderer(ClassificationResult(TEXT, low-conf), payload) must
    invoke pick_renderer (not short-circuit) when can_render returns True.

    Rationale: the AUD5-TR pre-rule walk is dead code if the caller
    (_maybe_swap_renderer) returns before consulting the resolver.
    Re-introducing a TEXT/EMPTY/SHELL early-return that ignores
    tool-name-keyed renderers must fail this gate.
    """
    from hermes_cli.tui.body_renderers import REGISTRY
    from hermes_cli.tui.tool_panel import _completion as _comp
    import inspect

    src = inspect.getsource(_comp._maybe_swap_renderer)
    # The reordering keeps `pick_renderer` invocation above the early-return
    # for tool-name-keyed renderers. Pin the order via source slicing.
    pick_idx = src.find("pick_renderer(")
    text_short_circuit = src.find('ResultKind.TEXT')
    assert pick_idx >= 0, "pick_renderer call missing from _maybe_swap_renderer"
    if text_short_circuit >= 0:
        assert pick_idx < text_short_circuit, (
            "pick_renderer must be called BEFORE the TEXT short-circuit; "
            "otherwise tool-name-keyed renderers (skill / browser_*) are "
            "silently bypassed (regresses AUD5-TR / AUD6-RND H-RND-1)."
        )
    name_keyed = [
        r for r in REGISTRY
        if not getattr(r, "_kind_axis_keyed", True)
    ]
    assert len(name_keyed) >= 3, (
        f"Expected ≥3 tool-name-keyed renderers (Skill, BrowserNavigate, "
        f"BrowserSnapshot); found {[r.__name__ for r in name_keyed]}"
    )
```

### Tests

10. `test_m_rnd_1_invariant_pick_renderer_called_before_short_circuit` —
    the gate above (also added to `test_invariants.py`).
11. `test_regression_h_rnd_1_skill_renderer_mounted_end_to_end` —
    integration: build a real `ToolBlock`, stream a JSON payload, call
    `_update_kind_from_classifier` with a synthetic TEXT classifier result,
    assert the body widget after swap is `SkillRenderer.build_widget()`
    output (a `CopyableRichLog` whose first write is a `Group` containing
    a `Syntax` renderable). Must fail against pre-fix HEAD (per
    CLAUDE.md "regression tests for every HIGH fix" rule).

---

## Implementation order

1. **Pre-fix — `BrowserSnapshotRenderer._kind_axis_keyed`:** Add
   `_kind_axis_keyed: ClassVar[bool] = False` to `BrowserSnapshotRenderer`
   in `hermes_cli/tui/body_renderers/browser_snapshot.py` (matching the
   `BrowserNavigateRenderer` pattern). Must land in the same commit as step 2.
2. **H-RND-1 + H-RND-2** (same edit) — reorder `_maybe_swap_renderer`.
3. **M-RND-1** — add invariant gate to `test_invariants.py` and the
   `test_regression_h_rnd_1_*` regression test.
4. Run targeted suite per CLAUDE.md mapping:
   `pytest tests/tui/test_aud6_rnd_fixes.py tests/tui/test_invariants.py
   tests/tui/test_aud5_tr_fixes.py tests/tui/test_renderer_registry_streaming.py
   tests/tui/test_tool_body_renderer_regression.py`.

## Verification

- Manual: open AP News session, call `skill name="news"` → expect formatted
  `✦ news` header + pretty-printed JSON (Syntax-highlighted, soft-wrapped).
- Manual: call `browser_navigate https://apnews.com` → expect ` 200 ` chip +
  styled URL + bold title (no raw JSON dump).
- Manual: call `browser_snapshot` → expect a11y tree with dimmed `[ref=e1]` /
  `/url:` annotations, **not** raw escaped `\n` JSON blob.
- All three tools' bodies must wrap to viewport width, never overflow.

---

## Out of scope

- The "args preview" line under the tool header (`name: news`, `full: False`,
  `direction: down`) shown in screenshots is a separate concern — see
  `aud6-arg-preview-redundancy-spec.md` (split for surgical scope and
  independent rollback).
- Concept doc: no clauses added. The pre-rule walk is already concept-level
  (KIND axis vs tool-name-keyed renderer is concept §6 vocabulary). This spec
  fixes a regression in the resolver wiring, not a new contract.
