# TAUD-17 — Microcopy Chokepoint Invariant (ILMSG-2) Spec

**Status:** APPROVED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-M3, TB-M4, TB-G1
**Test files:**
- `tests/tui/test_invariants.py` — ILMSG-2 gate tests (3 tests, class `TestILMSG2`)
- `tests/tui/test_kind_override.py` — TB-M3 `pick_renderer` override-walk tests (2 tests, appended to existing file)
**Estimated tests:** 5

---

## Summary

MCL-1 (project `mcl1_microcopy_router` from MEMORY) installed `emit_tool_microcopy` as the single producer for `_body.set_microcopy`. The chokepoint drops microcopy when the block is closed/abandoned. Audit found:
- Two internal bypasses in `tool_blocks/_streaming.py` that are currently correct but undocumented: `_mark_abandoned` (lines 508–512, inside a try/except block) and `_update_microcopy` (line 683). Both must stay outside the chokepoint (routing through it would silently drop the write). A future engineer routing them through the chokepoint would mute the microcopy.
- No AST gate forbids external `_body.set_microcopy` callers outside these two internal locations.
- The KO-2 override skip-list comment in `body_renderers/__init__.py:237–240` excludes `FallbackRenderer` and `ShellOutputRenderer` but does not mention `EmptyStateRenderer`; a reader could incorrectly infer it was omitted by mistake rather than intentionally, since it does not match "always-true".

---

## TB-M4 — Document and protect the `_mark_abandoned` direct write

### Fix

In `tool_blocks/_streaming.py`, inside `_mark_abandoned`, there are **two internal call sites** that must both stay outside the chokepoint:

1. **Lines 508–512** (`_mark_abandoned`): the try/except block that writes `"no result · {cat}"` or `"no result"`.
2. **Line 683** (`_update_microcopy`): `self._body.set_microcopy(text)`.

Both are direct `_body.set_microcopy` calls within the class itself. Routing them through `emit_tool_microcopy` would be wrong: `_mark_abandoned` sets `_abandoned = True` on the line above, so the chokepoint guard would immediately drop the write; `_update_microcopy` is an internal timer callback that runs while the block is live, not an external caller.

**Change:** prepend the following block comment to `_mark_abandoned`, directly above the `try:` statement at line 503 (do not delete or alter any existing lines):

```python
# NB: direct _body.set_microcopy writes inside _mark_abandoned and
# _update_microcopy are INTENTIONAL. Both methods are internal to this
# class and run in contexts where routing through emit_tool_microcopy
# would silently drop the write (_abandoned is already True here, so the
# chokepoint guard fires). ILMSG-2 codifies the full allowlist.
```

No other lines in `_mark_abandoned` or `_update_microcopy` are changed.

---

## TB-G1 / ILMSG-2 — Invariant gate

Append the following to the **end** of `tests/tui/test_invariants.py` (after the last existing class/test). Use the established repo-root anchor (`_REPO_ROOT` is already defined at the top of that file as `pathlib.Path(__file__).parents[2]`). The `re` and `pathlib` imports are already present; no new imports are needed.

```python
# ILMSG-2 — _body.set_microcopy may only be called from the two allowlisted files
_ILMSG2_ALLOWED = frozenset({
    "services/tool_microcopy.py",     # emit_tool_microcopy chokepoint
    "tool_blocks/_streaming.py",       # _mark_abandoned + _update_microcopy (internal only)
})

class TestILMSG2:
    """`_body.set_microcopy` may only be called from:
       1. ``services/tool_microcopy.py`` — ``emit_tool_microcopy`` chokepoint
       2. ``tool_blocks/_streaming.py`` — ``_mark_abandoned`` / ``_update_microcopy``
          (internal; routing through chokepoint would silently drop the write)
    """

    def test_ilmsg_2_passes_on_current_source(self):
        """Gate passes cleanly against the current codebase."""
        violations = []
        for path in (_REPO_ROOT / "hermes_cli" / "tui").rglob("*.py"):
            rel = path.relative_to(_REPO_ROOT / "hermes_cli" / "tui").as_posix()
            if any(rel.endswith(a) for a in _ILMSG2_ALLOWED):
                continue
            src = path.read_text()
            if re.search(r"\._body\.set_microcopy\(", src):
                violations.append(str(path.relative_to(_REPO_ROOT)))
        assert violations == [], f"ILMSG-2: external _body.set_microcopy callers: {violations}"

    def test_ilmsg_2_catches_external_caller(self, tmp_path):
        """Synthetic file outside the allowlist that contains ``._body.set_microcopy(...)``
        is caught by the gate logic directly (not just by pattern matching).
        """
        fake = tmp_path / "bad_caller.py"
        fake.write_text("self._body.set_microcopy('oops')\n")
        # Run the gate scan against tmp_path (which is outside _ILMSG2_ALLOWED)
        violations = []
        for path in tmp_path.rglob("*.py"):
            rel = path.name
            if any(rel == a.split("/")[-1] for a in _ILMSG2_ALLOWED):
                continue
            src = path.read_text()
            if re.search(r"\._body\.set_microcopy\(", src):
                violations.append(str(path))
        assert violations == [str(fake)], \
            f"ILMSG-2: expected exactly [bad_caller.py], got {violations}"

    def test_ilmsg_2_allowlist_documented(self):
        """Both allowlist files exist and contain the required ILMSG-2 comment fragment."""
        for rel in _ILMSG2_ALLOWED:
            path = _REPO_ROOT / "hermes_cli" / "tui" / rel
            assert path.exists(), f"ILMSG-2: allowlist file not found: {rel}"
        # _streaming.py must carry the ILMSG-2 comment added by TB-M4
        streaming = (_REPO_ROOT / "hermes_cli" / "tui" / "tool_blocks" / "_streaming.py").read_text()
        assert "ILMSG-2" in streaming, \
            "ILMSG-2: _streaming.py must contain 'ILMSG-2' in its TB-M4 comment"
        # tool_microcopy.py must carry the chokepoint docstring marker
        chokepoint = (_REPO_ROOT / "hermes_cli" / "tui" / "services" / "tool_microcopy.py").read_text()
        assert "Single chokepoint" in chokepoint, \
            "ILMSG-2: tool_microcopy.py must contain 'Single chokepoint' in emit_tool_microcopy docstring"
```

---

## TB-M3 — Clarify KO-2 override skip-list comment

### Fix

In `body_renderers/__init__.py`, replace the existing comment block at lines 237–240
(the four lines that read `# Skip both terminator renderers: …`) with the following
expanded comment. **Do not introduce a new constant or change any logic.** The `if`
condition at line 241 (`if r is FallbackRenderer or r is ShellOutputRenderer: continue`)
is unchanged.

```python
                # KO-2 skip-list: FallbackRenderer.can_render → True for any
                # kind; ShellOutputRenderer matches any SHELL-category payload.
                # Without this filter, override would be silently caught by one
                # of them instead of the intended specialized renderer.
                # EmptyStateRenderer is NOT listed here — it only matches
                # EMPTY kind, so it participates correctly in the override walk.
                # If a future renderer has can_render → True unconditionally,
                # add it to this condition.
```

### Tests (2)

Both tests call `pick_renderer` (defined in `body_renderers/__init__.py`) directly.
Use `ToolCallState.POST_STREAM` for `phase` and `DensityTier.NORMAL` for `density`
(these are accepted by all renderers that have an `accepts` guard).

- `test_empty_override_short_circuits_to_fallback` — call `pick_renderer` with
  `user_kind_override=ResultKind.EMPTY`, a minimal `ToolPayload` (any non-SHELL
  `category`, `output_raw=""`). Assert `pick_renderer(...) is FallbackRenderer`.
  This exercises the intentional `kind not in (TEXT, EMPTY)` short-circuit at
  line 235: `EMPTY` never enters the REGISTRY walk, so `EmptyStateRenderer` is
  not selected. The TB-M3 comment clarifies that this short-circuit (not the
  skip-list) is why `EmptyStateRenderer` is absent from the walk path for
  `EMPTY`-override requests.
- `test_skip_list_does_not_intercept_log_override` — call `pick_renderer` with
  `user_kind_override=ResultKind.LOG`, a minimal `ToolPayload` with non-SHELL
  `category`, `output_raw=""`. Assert `pick_renderer(...) is LogRenderer`.
  This proves the skip-list renderers (`FallbackRenderer`, `ShellOutputRenderer`)
  did NOT intercept the walk; `LogRenderer.can_render` returned `True` for `LOG`
  kind and was correctly returned.

---

## Implementation order

1. **TB-M4** — Add the ILMSG-2 comment block to `_mark_abandoned` in `tool_blocks/_streaming.py` (no logic change).
2. **TB-M3** — Replace the 4-line comment block at `body_renderers/__init__.py:237–240` with the expanded 8-line comment (no logic change); add the two `pick_renderer` tests.
3. **ILMSG-2** — Add `TestILMSG2` to `tests/tui/test_invariants.py` last, after TB-M4 and TB-M3 have landed, so the gate passes on first run. Step 3 depends on steps 1 and 2: `test_ilmsg_2_allowlist_documented` asserts that `_streaming.py` contains `"ILMSG-2"` (inserted by TB-M4) and that `tool_microcopy.py` contains `"Single chokepoint"` (already present from MCL-1).
