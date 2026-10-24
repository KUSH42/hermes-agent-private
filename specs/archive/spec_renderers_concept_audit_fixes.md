# Renderers Concept — Audit Fixes Spec (RCA)

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Audit of `docs/renderers-concept.md` v0.1 — M-RC-1 (FM-R-7 understates live violation), M-RC-2 (override-walk wording), L-RC-1 (stale `base.py:21` comment), L-RC-2 (`decision` open gap framing), L-RC-3 (citation drift), L-RC-4 (`__all__` checklist vagueness), L-RC-5 (none — verification only).
**Test file:** `tests/tui/test_renderers_concept_audit.py`
**Estimated tests:** ~14 (mix of AST gates and small code fixes)

---

## Summary

Audit of `docs/renderers-concept.md` found two live FM-R-7 violations:
`StreamingSearchRenderer.__init__` (drops both `decision` and `view_state`
when forwarding to super) and `DiffRenderer.__init__` (accepts `**kwargs`
but explicitly passes only `app=app, decision=decision` to super, silently
dropping `view_state`). This spec closes M-RC-1 by fixing both and landing
the AST gate the FM-R-7 row promises; fixes a wording issue (M-RC-2);
cleans stale source comment (L-RC-1); resolves the `decision` open-gap
framing (L-RC-2); adds a citation invariant gate (L-RC-3); and clarifies
the checklist (L-RC-4).

No new concept-level surfaces. No ClassVar additions. Doc structure
unchanged.

---

## RCA-1 — Close live FM-R-7 violation + add AST gate

### Problem

Two live violations found by static inspection:

**1. `hermes_cli/tui/body_renderers/streaming.py:612`** (`StreamingSearchRenderer.__init__`):

```python
def __init__(self, payload: object = None, cls_result: object = None, *, app: object = None) -> None:
    super().__init__(payload, cls_result, app=app)  # type: ignore[arg-type]
    self._last_emitted_path: str | None = None
```

Drops both `decision` and `view_state` — neither accepted nor forwarded.

**2. `hermes_cli/tui/body_renderers/diff.py:360`** (`DiffRenderer.__init__`):

```python
def __init__(
    self,
    payload: "ToolPayload",
    cls_result: "ClassificationResult",
    *,
    app=None,
    decision=None,
    **kwargs,
) -> None:
    super().__init__(payload, cls_result, app=app, decision=decision)
    ...
```

Accepts `**kwargs` (so `view_state` is silently absorbed) but passes only
`app=app, decision=decision` to super — `view_state` is never forwarded.

The FM-R-7 row in `docs/renderers-concept.md` documents this exact failure
mode as "tracked open; AST check, owner: next renderer-touching PR" — but
no gate exists and these are the live violations.

### Fix

(a) **Fix `StreamingSearchRenderer.__init__`:**

```python
def __init__(
    self,
    payload: "ToolPayload | None" = None,
    cls_result: "ClassificationResult | None" = None,
    *,
    app=None,
    decision: "LayoutDecision | None" = None,
    view_state: "ToolCallViewState | None" = None,
) -> None:
    super().__init__(payload, cls_result, app=app, decision=decision, view_state=view_state)
    self._last_emitted_path: str | None = None
```

(b) **Fix `DiffRenderer.__init__`** — add `view_state` to the explicit
forward (drop the `**kwargs` absorber since it was masking the bug):

```python
def __init__(
    self,
    payload: "ToolPayload",
    cls_result: "ClassificationResult",
    *,
    app=None,
    decision=None,
    view_state=None,
) -> None:
    super().__init__(payload, cls_result, app=app, decision=decision, view_state=view_state)
    ...  # rest of body unchanged
```

(c) **AST gate `test_body_renderer_init_forwards_base_kwargs`** in
`tests/tui/test_invariants.py`:

For every class in `hermes_cli/tui/body_renderers/` that subclasses
`BodyRenderer` and defines `__init__`, parse the AST and assert:

1. The `__init__` signature explicitly accepts all five base kwargs
   (`payload`, `cls_result`, `app`, `decision`, `view_state`) OR absorbs
   them via `**kwargs`.
2. The body contains a `super().__init__(...)` call that:
   - passes all five (positionally for `payload`/`cls_result`; by keyword
     for `app`, `decision`, `view_state`) — OR
   - forwards via `**kwargs` with no filtering (i.e., the `**kwargs`
     absorber in the signature is passed through as `**kwargs` to super,
     not dropped while individual kwargs are passed explicitly).

Critical: a class that absorbs with `**kwargs` but then calls
`super().__init__(..., decision=decision)` without also forwarding
`**kwargs` or explicit `view_state` fails criterion 2. This is exactly
the `DiffRenderer` anti-pattern that was the live bug.

Allowlist (small, justified):
- `ShellOutputRenderer` (`shell.py:19`) — uses `**kwargs` forwarding;
  passes the gate naturally.
- `VirtualSearchList` (`search.py:260`) — a Textual `Widget` subclass,
  not a `BodyRenderer` subclass; the gate's class filter naturally
  excludes it. No exemption token needed.
- No exemption tokens for BodyRenderer subclasses. If a subclass legitimately
  drops a kwarg, the gate fails until the FM-R-7 row is updated and an
  `# il-fmr7-exempt: <reason>` comment is added.

(c) **Update FM-R-7 row in `docs/renderers-concept.md`:**
Change "Tracked open: add AST check…" to:
```
FM-R-7 closed by `test_body_renderer_init_forwards_base_kwargs` (RCA-1, 2026-05-19).
```

### Tests (7)

- `test_streaming_search_renderer_forwards_view_state` — instantiate with `view_state=vs`; assert `renderer._view_state is vs`.
- `test_streaming_search_renderer_forwards_decision` — same for `decision`.
- `test_diff_renderer_forwards_view_state` — instantiate `DiffRenderer` with `view_state=vs`; assert `renderer._view_state is vs`.
- `test_diff_renderer_forwards_decision` — same for `decision`.
- `test_body_renderer_init_forwards_base_kwargs` — AST gate (invariant).
- `test_ast_gate_catches_synthetic_drop` — write a temp subclass that drops `view_state`; assert gate fails.
- `test_ast_gate_catches_kwargs_absorb_without_forward` — temp subclass that accepts `**kwargs` but only forwards `decision=decision` to super (the DiffRenderer anti-pattern); assert gate fails.

---

## RCA-2 — Fix "two passes" wording in override walk

### Problem

`docs/renderers-concept.md` § "User override surface" reads:

> walks `REGISTRY` in two passes (`__init__.py:284-303`): (a) tool-name-keyed renderers first… (b) kind-axis renderers next…

But `body_renderers/__init__.py:284-303` is a **single `for r in REGISTRY:` loop** with branching on `_kind_axis_keyed`. The Phase-C path is the one with two sequential passes (lines 313 and the subsequent kind-axis Rule 3 walk).

### Fix

Rewrite that paragraph:

> In the override path, walks `REGISTRY` once (`__init__.py:284-303`): each entry is checked against `_kind_axis_keyed` — tool-name-keyed renderers gate on `can_render` only (lines 286-289); kind-axis renderers skip `FallbackRenderer` and `ShellOutputRenderer` (they would silently catch every override) and gate on `accepts()` (lines 298-303). Note: the Phase-C pre-rule walk (lines 313-318) is a separate pass over the same registry that *does* gate tool-name-keyed renderers on `accepts()` — this override-path description applies only to lines 284-303.

> *(Previous wording "two passes" was incorrect: there is one `for r in REGISTRY:` loop with two branching arms.)*

### Tests (0)

Doc-only edit. Covered by RCA-6's citation-invariant gate.

---

## RCA-3 — Clean stale `base.py:25` comment

### Problem

`hermes_cli/tui/body_renderers/base.py:25` (the concept doc mistakenly cites this as `base.py:21`):
```python
supports_streaming: ClassVar[bool] = False  # only ShellOutputRenderer = True
```

Out of date — `ShellRenderer`, `StreamingCodeRenderer`, `StreamingSearchRenderer`, `FileRenderer`, etc. all set `True`. Doc admits the staleness; cheap to fix.

### Fix

Replace the inline comment:

```python
supports_streaming: ClassVar[bool] = False  # streaming-tier subclasses override to True; see _STREAMING_TIER_RENDERERS
```

Also delete the "Known stale source comment" paragraph in `docs/renderers-concept.md` § ClassVar surface.

### Tests (1)

- `test_base_supports_streaming_comment_current` — read `base.py`, assert the literal `"only ShellOutputRenderer = True"` does NOT appear.

---

## RCA-4 — Resolve `decision` open-gap framing

### Problem

`docs/renderers-concept.md` § Instance contract has an "Open gap — `decision` not threaded" paragraph that reads as TODO with no owner. The reality is benign: `decision_or_default()` synthesises one at first read, and no renderer today needs the pre-resolved value.

### Fix

Rewrite that paragraph as a settled design note:

> **`decision` is not threaded through `_swap_renderer` by design.** Both call sites (`_completion.py:302` primary, `_completion.py:340` fallback) construct the renderer with `payload, cls_result, app=, view_state=` only. The renderer reads `decision` lazily via `decision_or_default()`, which synthesises a `LayoutDecision(tier=density, footer_visible=…, width=width, reason="initial", clamp_rows=None)` when `self._decision is None`. If a future renderer needs the resolved decision at construction time, thread it through both call sites in the same PR.

No code change. Just removes the "Open gap" framing.

Note: the `_completion.py:302` and `_completion.py:340` line numbers in the proposed design note are accurate at spec-write time (2026-05-19). They WILL be validated by the RCA-6 citation gate (which reads citations from `docs/renderers-concept.md` and resolves source files including `hermes_cli/tui/tool_panel/` — so `_completion.py` citations land in the gate's scope after the doc edit). If these lines shift due to future edits above them, the gate will catch the drift. The design note's semantic content (lazy `decision_or_default()` synthesis) remains correct even if line numbers shift, but the gate provides the early-warning.

### Tests (0)

Doc-only. Citation gate (RCA-6) covers the `_completion.py:302` / `_completion.py:340` references in `docs/renderers-concept.md`.

---

## RCA-5 — Clarify `__all__` checklist item

### Problem

§ "Adding a new renderer — checklist" step 7 reads:

> Export from `__all__` in `__init__.py`. Step 6 alone is not enough — registry walk and external imports use different paths. Match the precedent of the closest existing renderer.

Vague. What breaks if you skip it?

### Fix

Replace step 7:

> Export from `__all__` in `hermes_cli/tui/body_renderers/__init__.py`. This controls `from hermes_cli.tui.body_renderers import *` semantics and ensures every registry member is a first-class package export. Note: direct module-path imports (`from hermes_cli.tui.body_renderers.foo import FooRenderer`) still work regardless of `__all__` membership — missing from `__all__` does not cause an import-time error. The value of this step is documentation hygiene and consistency: every class in `REGISTRY` should be reachable via the package's public API, not just via its private module path.

### Tests (1)

- `test_all_registry_renderers_in_dunder_all` — for every class in `REGISTRY`, assert `cls.__name__ in body_renderers.__all__`.

---

## RCA-6 — Citation invariant gate

### Problem

`docs/renderers-concept.md` has ~20 file:line citations (`_completion.py:302/305/313-317/320/325/396-401/340`, `__init__.py:284-303/313-318/45/13`, `base.py:21`, `skill.py:27-28`, etc.). No automated checker exists; one refactor can invalidate several at once.

### Fix

New invariant gate `test_renderers_concept_citations`:

**Anchor extraction rule (precise):** For each citation ``(`foo.py:N`)`` in the doc, extract all backtick-quoted identifiers in the same sentence (the span between the nearest preceding period/newline and the next period/newline). A match is found when at least one such backtick-quoted identifier appears verbatim within the source lines `[N-5, N+5]` (10-line window, 0-indexed). If no backtick-quoted identifier exists in the sentence, fall back to any Python identifier (`[A-Za-z_][A-Za-z0-9_]+`) of length ≥ 6 that appears in the same sentence and in the source window. If neither yields a match, **skip** the citation (don't fail) and emit a `pytest.warning` naming the unmatched citation — this avoids false failures on prose-only sentences. Only fail when a backtick-quoted identifier is found in the sentence but none of them appear in the source window (meaning the citation has drifted past the code it describes).

1. Parse `docs/renderers-concept.md` for the regex `` `([a-z_][a-z0-9_/]*\.py):(\d+)(?:-(\d+))?` ``.
2. For each match: resolve the file path (try `hermes_cli/tui/body_renderers/`, `hermes_cli/tui/tool_panel/`, `hermes_cli/tui/tool_blocks/`, `hermes_cli/tui/services/` in order). Fail if the file does not exist.
3. Extract backtick-quoted identifiers from the surrounding sentence in the doc.
4. Assert at least one appears in `source_lines[max(0,N-6):N+5]` (10-line window). Fail with: citation string, sentence text, actual source content at window.
5. If no backtick identifiers in sentence: emit `warnings.warn(...)` and skip — do not fail.

This is loose enough to survive line-shift refactors (the identifier still appears within ±5 lines) but tight enough to catch citations that drift to unrelated code or files that no longer exist.

```python
def test_renderers_concept_citations():
    doc = Path("docs/renderers-concept.md").read_text()
    citation_re = re.compile(r"`([a-z_][a-z0-9_/]*\.py):(\d+)(?:-(\d+))?`")
    MODULE_ROOTS = [
        Path("hermes_cli/tui/body_renderers"),
        Path("hermes_cli/tui/tool_panel"),
        Path("hermes_cli/tui/tool_blocks"),
        Path("hermes_cli/tui/services"),
    ]
    backtick_id_re = re.compile(r"`([A-Za-z_][A-Za-z0-9_]+)`")

    for m in citation_re.finditer(doc):
        filename, start = m.group(1), int(m.group(2))
        src_path = next((r / filename for r in MODULE_ROOTS if (r / filename).exists()), None)
        assert src_path is not None, f"Citation file not found: {filename}"
        src_lines = src_path.read_text().splitlines()
        window = "\n".join(src_lines[max(0, start - 6) : start + 5])

        # sentence = the run of text containing the citation match position
        pos = m.start()
        sent_start = max(doc.rfind("\n", 0, pos), doc.rfind(". ", 0, pos)) + 1
        sent_end = min(
            (doc.find("\n", pos) if doc.find("\n", pos) != -1 else len(doc)),
            (doc.find(". ", pos) + 2 if doc.find(". ", pos) != -1 else len(doc)),
        )
        sentence = doc[sent_start:sent_end]
        anchors = backtick_id_re.findall(sentence)

        if not anchors:
            warnings.warn(f"No backtick anchor in sentence for {filename}:{start} — skipped")
            continue

        assert any(a in window for a in anchors), (
            f"Citation `{filename}:{start}` — none of {anchors!r} found "
            f"within ±5 lines.\nSource window:\n{window}"
        )
```

Path resolution: try `body_renderers/`, `tool_panel/`, `tool_blocks/`, `services/` in order. Document this in the test docstring.

### Tests (3)

- `test_renderers_concept_citations` — main gate.
- `test_citation_gate_catches_synthetic_drift` — monkeypatch a citation to point at the wrong line; assert gate fails with informative message.
- `test_citation_gate_handles_line_range` — verify `:300-310` ranges work.

---

## Out of scope

- New ClassVars (none — RCA does not extend the author surface).
- Changes to renderer dispatch logic (`pick_renderer`).
- Concept-doc version bump beyond patch (v0.1 → v0.1a). RCA-1's FM-R-7
  update and RCA-2/3/4/5's wording fixes are minor; no v0.2 needed.
- Threading `decision` through `_swap_renderer`. RCA-4 explicitly settles
  the framing as "by design"; an actual threading change is a separate
  spec when needed.

---

## Implementation order

1. **RCA-1** first — fixes both live violations (`StreamingSearchRenderer` +
   `DiffRenderer`) and lands the AST gate.
2. **RCA-3** next — clean `base.py:21` comment (1-line change).
3. **RCA-5** — `__all__` gate (small, independent).
4. **RCA-6** — citation gate (larger, depends on stable doc; do after
   doc edits in RCA-2/4 land so anchors are correct).
5. **RCA-2** — doc edit (override-walk wording).
6. **RCA-4** — doc edit (decision open-gap framing).

RCA-2 and RCA-4 can land together as a single doc-edit commit; the
citation gate (RCA-6) runs against the post-edit content.

---

## Concept-doc edit summary

After all RCA-1..6 land, `docs/renderers-concept.md` changes:

- FM-R-7 row: "closed by `test_body_renderer_init_forwards_base_kwargs`".
- "Known stale source comment" paragraph (§ClassVar surface, citing `base.py:21`): deleted (correct line is 25; comment is also fixed in source).
- "Open gap — `decision` not threaded" paragraph (§Instance contract): rewritten as design note.
- "User override surface" §: "two passes" → "one pass with branching".
- Checklist step 7 (`__all__`): expanded with rationale.
- Version bump: v0.1 → v0.1a (patch — no contract changes).

No new clauses. No new ClassVars. No new dispatch rules.
