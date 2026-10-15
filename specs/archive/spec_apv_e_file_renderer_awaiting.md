# FileRenderer — Awaiting-Approval Placeholder Spec (APV-E)

**Status:** IMPLEMENTED
**Date:** 2026-05-19 (rev3)
**Branch base:** `feat/textual-migration`
**Addresses:** APV-C-3 deferred (FileRenderer shows proposed content as committed while approval pending)
**Test file:** `tests/tui/test_apv_e_file_renderer_awaiting.py`
**Estimated tests:** 8 new + 5 un-skipped = 13 total

---

## Summary

When `Write` tool approval is pending, `FileRenderer` currently renders the proposed file content as if it were the committed result. APV-C added `awaiting_user_input: bool` to `ToolCallViewState` and `set_awaiting_approval` to `StreamingToolBlock`, but could not wire the record into body renderers without touching >3 files. This spec does exactly that: adds an optional `view_state` kwarg to `BodyRenderer.__init__`, threads it through both call sites in `_completion.py`, and updates `FileRenderer.build()` to show a placeholder when awaiting.

---

## APV-E-1 — Add `view_state` to `BodyRenderer.__init__`

### Problem

`BodyRenderer.__init__` (`hermes_cli/tui/body_renderers/base.py:45-56`) receives `payload`, `cls_result`, and optional `app` / `decision` kwargs. It has no access to `ToolCallViewState`. Without it, renderers cannot check `awaiting_user_input`.

### Fix

Add an optional kwarg to `BodyRenderer.__init__`:

```python
# body_renderers/base.py
def __init__(
    self,
    payload: ...,
    cls_result: ...,
    *,
    app: "HermesApp | None" = None,
    decision: ... = None,
    view_state: "ToolCallViewState | None" = None,  # ADD THIS
) -> None:
    ...
    self._view_state = view_state
```

This is additive and backward-compatible — all existing instantiation sites that omit `view_state` continue to work with `self._view_state = None`. Bare test instantiations (e.g. `FileRenderer(payload, cls_result)` at `tests/tui/test_render_shell_selection_streaming.py:262,337,347,360` and `tests/tui/test_body_renderers.py:70,175,184,261`) are unaffected because the kwarg is optional.

### Tests (2)

- `test_apv_e_1_view_state_stored` — instantiate `FallbackRenderer` (concrete) with `view_state=mock_record`; assert `renderer._view_state is mock_record`.
- `test_apv_e_1_view_state_defaults_none` — instantiate without kwarg; assert `renderer._view_state is None`.

---

## APV-E-2 — Thread `view_state` through both instantiation call sites in `_completion.py`

### Problem

`_swap_renderer` (`hermes_cli/tui/tool_panel/_completion.py:285-345`) instantiates renderers at **two** sites:

- Line 298: `renderer = new_renderer_cls(payload, cls_result, app=self.app)` — primary renderer.
- Line 333: `fallback = FallbackRenderer(payload, fallback_cls, app=self.app)` — fallback after primary's `build_widget` raises.

The `_lookup_view_state()` idiom is already established at `_completion.py:255-256` and `:327-328`:

```python
_lookup = getattr(self, "_lookup_view_state", lambda: None)
view = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
```

It is **not** present at line 298 prior to this spec — it must be inserted.

### Fix

**Site 1 (line 298, primary instantiation).** Insert the existing lookup idiom immediately before the instantiation:

```python
# _completion.py — _swap_renderer, before line 298
_lookup = getattr(self, "_lookup_view_state", lambda: None)
view_state = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
renderer = new_renderer_cls(payload, cls_result, app=self.app, view_state=view_state)
```

**Site 2 (line 333, fallback instantiation).** The `view_state` variable is already obtained inside the `except` block at lines 327-328 — reuse it directly:

```python
# _completion.py — _swap_renderer except branch, modify line 333
fallback = FallbackRenderer(payload, fallback_cls, app=self.app, view_state=view_state)
```

If `_lookup_view_state()` returns None (e.g., before the tool is registered), pass it as-is — `FileRenderer` guards for None.

### Tests (2)

- `test_apv_e_2_view_state_passed_on_primary_instantiation` — monkeypatch `new_renderer_cls` to capture kwargs; call `_swap_renderer`; assert `view_state` kwarg was passed and matches the panel's view_state.
- `test_apv_e_2_view_state_passed_on_fallback_instantiation` — make the primary `build_widget` raise; assert `FallbackRenderer` was constructed with the same `view_state`.

---

## APV-E-3 — `FileRenderer.build()` shows placeholder when awaiting approval

### Problem

`FileRenderer.build()` (`hermes_cli/tui/body_renderers/streaming.py:298-300`) returns `payload.output_raw` as dimmed text unconditionally:

```python
def build(self) -> "ConsoleRenderable":
    text = (self.payload.output_raw or "").strip() if self.payload else ""
    return Text(text, style="dim")
```

When `awaiting_user_input` is True, the proposed content is rendered as if bytes were written.

### Fix

```python
# body_renderers/streaming.py — FileRenderer.build()
def build(self) -> "ConsoleRenderable":
    view = getattr(self, "_view_state", None)
    if view is not None and getattr(view, "awaiting_user_input", False):
        return Text("⏸ Awaiting approval — respond in the overlay above", style="dim")
    text = (self.payload.output_raw or "").strip() if self.payload else ""
    return Text(text, style="dim")
```

Notes:
- **Awaiting takes precedence over any result.** APV-C-5 (`services/tools.py:1578-1582`) clears `awaiting_user_input=False` before completion, so the joint state `awaiting=True ∧ result≠None` is transient. The precedence rule resolves the race deterministically: if `awaiting_user_input=True` is observed at build-time, render the placeholder regardless of whether a result is also present.
- **No denied-marker rendering in this spec.** `ClassificationResult` (`hermes_cli/tui/tool_payload.py:26-30`) is a frozen dataclass with only `kind`, `confidence`, `metadata` — no `.success` or `.error` fields. Denial semantics live in approval-state (`view.awaiting_user_input` clears + the approval result lands elsewhere), not on `cls_result`. Surfacing a denied marker requires a dedicated denial signal that does not currently exist; that is out of scope. Once awaiting clears, the renderer falls through to the existing dim `output_raw` path — not a regression vs. HEAD behaviour.
- **No bytes-written formatting in this spec.** `FileRenderer` is shared across `read_file/write_file/patch/diff` (docstring at `streaming.py:279-285`). Bytes-written semantics only apply to `write_file` and would require args inspection; that is out of scope.

### Behavior table

| `awaiting_user_input` | `cls_result` | Rendered body |
|---|---|---|
| True | any (incl. transient result) | `⏸ Awaiting approval — respond in the overlay above` (precedence) |
| False | any | existing dim `output_raw` render (unchanged) |

### Tests (4)

- `test_apv_e_3_awaiting_renders_placeholder` — `view_state.awaiting_user_input=True`; `build()` returns Text containing "Awaiting approval".
- `test_apv_e_3_no_proposed_content_in_placeholder` — same; rendered plain text does not contain `payload.output_raw` content.
- `test_apv_e_3_awaiting_takes_precedence_over_present_result` — `awaiting=True` AND `payload.output_raw` populated as if a result had arrived; placeholder still renders (precedence rule).
- `test_apv_e_3_none_view_state_renders_normally` — `view_state=None`; existing render path unchanged (asserts `payload.output_raw` content appears).

---

## APV-E-4 — Un-skip the 5 `pytest.mark.skip` stubs in `TestApvC3BodyRenderer`

### Problem

`tests/tui/test_tool_block_approval_state.py:160-179` contains 5 tests marked `pytest.mark.skip(reason="APV-C-3: FileRenderer needs record access refactor touching >3 files")`. After APV-E, all 5 can be implemented.

### Fix

Replace the skip stubs with real assertions. The actual test names in HEAD are:

- `test_placeholder_renders_when_awaiting` — set `view_state.awaiting_user_input=True`, build, assert "Awaiting approval" appears.
- `test_normal_render_when_not_awaiting` — `awaiting_user_input=False`, build, assert `payload.output_raw` appears.
- `test_placeholder_text_content` — assert the placeholder string equals `"⏸ Awaiting approval — respond in the overlay above"`.
- `test_placeholder_is_text_type` — assert `isinstance(build_result, Text)`.
- `test_placeholder_style_is_dim` — assert the renderable's style is `"dim"`.

All 5 tests use the same `_make_payload` / `_make_cls_result` / fake `view_state` pattern from APV-E-3's test class (`TestApvE3FileRenderer`); duplicate the helpers locally in `test_tool_block_approval_state.py` to keep the file self-contained.

### Tests (5, replacing skips — no new file)

The skip decorators are removed; the bodies are filled in with the assertions above.

---

## Implementation order

1. **APV-E-1** — additive base class change, zero risk.
2. **APV-E-2** — insert `_lookup_view_state()` idiom at line 298 + thread `view_state=` through both renderer constructions.
3. **APV-E-3** — `FileRenderer.build()` conditional logic (awaiting > existing).
4. **APV-E-4** — un-skip the 5 stubs in `test_tool_block_approval_state.py`.

---

## Test file layout

```python
# tests/tui/test_apv_e_file_renderer_awaiting.py

class TestApvE1ViewStateKwarg: ...       # 2 tests
class TestApvE2InstantiationThreading: ...  # 2 tests
class TestApvE3FileRenderer: ...         # 4 tests
# Total: 8 new tests (+ 5 un-skipped in test_tool_block_approval_state.py)
```

All tests use `SimpleNamespace` / `MagicMock` for view state. No full app run needed — `FileRenderer` is unit-testable in isolation.

---

## Out-of-scope

- **`[o]` open-proposed-view hint** — requires tool-action infrastructure (separate spec).
- **Denied-state marker** — `ClassificationResult` carries no `.success`/`.error` fields today; surfacing a "denied" body requires a dedicated denial signal (separate spec).
- **Bytes-written formatting** for `write_file` completion — needs args parsing + size diffing; not blocking APV-C-3.
- **Other renderer types** — only `FileRenderer` rendered proposed content as committed; other renderers do not display approval-pending data.
- **APV-D-1 deferred tests** in `test_reasoning_separator_hygiene.py` — covered by APV-F, not this spec.
