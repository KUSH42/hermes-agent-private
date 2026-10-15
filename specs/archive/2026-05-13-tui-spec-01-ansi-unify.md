# TUI Spec 01 — Unify `_strip_ansi` implementations

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (ARC-1)
**Severity:** HIGH
**Test file:** `tests/tui/test_ansi_unified.py`
**Estimated tests:** 7

---

## Summary

Two divergent `_strip_ansi` implementations coexist in the TUI — one in
`response_flow.py` (full: strips canonical escapes AND orphan fragments) and one
in `widgets/utils.py` (weak: strips canonical escapes only). This spec creates
a single authoritative `hermes_cli/tui/_ansi.py` module, migrates both
implementations to import from it, and adds an invariant gate to prevent future
divergence.

---

## 1. Problem

Two divergent `_strip_ansi` implementations parse the same byte stream with different escape regexes:

| Site                              | Function                  | Regex(es)                                        | Behaviour                                          |
|-----------------------------------|---------------------------|--------------------------------------------------|----------------------------------------------------|
| `response_flow.py:418`            | local `_strip_ansi`       | `_ANSI_STRIP_RE` + `_STRIP_ORPHAN_RE`            | Strips canonical escapes AND orphan `;NN m` fragments. |
| `widgets/utils.py:137`            | `_strip_ansi`             | `_ANSI_RE` only                                  | Strips canonical escapes only — leaves orphans.    |

The weaker variant is re-exported via `widgets/__init__.py:61` and consumed by:
- `tool_blocks/_streaming.py:28`
- `tool_blocks/_shared.py:33`
- `widgets/code_blocks.py:25`
- `tool_blocks/__init__.py:64-65` (re-export)

Memory entry `project_strip_ansi_bg_fg_corruption_fix.md` documents this exact failure mode: the bg-stripper ate the blue channel of a 24-bit FG when B in 40–49 because consumers used the weaker stripper.

`response_flow.py` also defines three additional ANSI-related regexes whose fate
must be decided:

| Name                | Line  | Regex                                                                    | Used by                                        |
|---------------------|-------|--------------------------------------------------------------------------|------------------------------------------------|
| `_ORPHANED_CSI_RE`  | 282   | `(?<!\x1b)\[[0-9;]+[A-Za-z]`                                            | `response_flow.py:1168` (partial-buffer clean) |
| `_ANSI_STRIP_RE`    | 284   | `\x1b\[[0-9;]*[A-Za-z]\|…OSC…\|\x1b[@-Z\\-_]`                          | `_strip_ansi` (local, line 424)                |
| `_NORM_ORPHAN_RE`   | 288   | `(?<![\x1b0-9;])(?:;[0-9;]+[A-Za-z]\|\[[0-9;]*m)`                      | `_normalize_ansi_for_render` (line 436)        |

Note: `_NORM_ORPHAN_RE` uses a stricter lookbehind (`(?<![\x1b0-9;])`) than
`_STRIP_ORPHAN_RE` (`(?<!\x1b)`) to prevent matching `;37m` inside `\x1b[1;37m`.
They must remain distinct and both must move to `_ansi.py`.

`response_flow.py` also defines `_LITERAL_ANSI_RE` (line 229), which matches the
*escaped text representation* `\\x1b[…` — this is a distinct purpose (literal
replacement, not ANSI stripping) and stays in `response_flow.py`.

## 2. Fix

Create `hermes_cli/tui/_ansi.py` owning:
- `_ANSI_RE` (canonical CSI/OSC/Fe escapes — unified from `widgets/utils.py:23`
  and `response_flow.py:284` `_ANSI_STRIP_RE`; both have identical patterns,
  confirmed by code inspection)
- `_STRIP_ORPHAN_RE` (orphan `;NN m` / `[NN m` fragments — moved from `response_flow.py:287`)
- `_NORM_ORPHAN_RE` (stricter orphan normaliser — moved from `response_flow.py:288`)
- `_ORPHANED_CSI_RE` (bare `[digits…]` sequences — moved from `response_flow.py:282`)
- `strip_ansi(text: str) -> str` — applies `_ANSI_RE` then `_STRIP_ORPHAN_RE`
- `normalize_ansi_for_render(text: str) -> str` — the `_normalize_ansi_for_render` logic using `_NORM_ORPHAN_RE`

Pattern verified identical between `response_flow._ANSI_STRIP_RE` and
`widgets/utils._ANSI_RE`:
`\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]`
`_ansi.py` exports this as `_ANSI_RE` only — `_ANSI_STRIP_RE` is not
re-exported (no consumers need that name after migration).

Update call sites:

- **`response_flow.py`** — delete local `_strip_ansi`, `_ANSI_STRIP_RE`,
  `_STRIP_ORPHAN_RE`, `_NORM_ORPHAN_RE`, `_ORPHANED_CSI_RE`. Import
  `_ANSI_RE, _STRIP_ORPHAN_RE, _NORM_ORPHAN_RE, _ORPHANED_CSI_RE,
  strip_ansi, normalize_ansi_for_render` from `_ansi`. Replace the local
  `_strip_ansi` call sites with `strip_ansi`. Replace `_normalize_ansi_for_render`
  body to delegate to `normalize_ansi_for_render` from `_ansi` (or remove the
  wrapper and update callers directly — implementer's choice).
- **`widgets/utils.py`** — delete local `_ANSI_RE` definition. Import `_ANSI_RE`
  and `strip_ansi` from `_ansi`. Replace `_strip_ansi` body with a 1-line
  delegation: `_strip_ansi = strip_ansi`. The `_strip_ansi` private alias is kept
  for backward import compatibility.
- **`widgets/__init__.py:61`** — re-export stays pointed at `widgets.utils._strip_ansi`
  (no change needed — it picks up the delegated version automatically).
- Downstream consumers (`tool_blocks/_streaming.py`, `tool_blocks/_shared.py`,
  `widgets/code_blocks.py`, `tool_blocks/__init__.py`) need **no changes** — they
  import `_strip_ansi` from `widgets`, which continues to work via the preserved
  compat alias.

## 3. Scope (in)

- `hermes_cli/tui/_ansi.py` — new module.
- `hermes_cli/tui/response_flow.py:282-288, 418-437` — delete local regexes/function/normalizer; import from `_ansi`.
- `hermes_cli/tui/widgets/utils.py:23-27, 137-139` — remove local `_ANSI_RE`; import from `_ansi`; replace `_strip_ansi` body with 1-line delegation.
- Targeted test file: `tests/tui/test_ansi_unified.py`.

## 4. Scope (out)

- Adding new ANSI handling (24-bit fg/bg, OSC, DCS) — separate spec.
- ANSI-→-Rich span conversion — unrelated path in `Text.from_ansi`.
- `_LITERAL_ANSI_RE` in `response_flow.py:229` — different purpose (matches
  escaped text `\\x1b[…` not actual escapes); stays in `response_flow.py`.

## 5. Tests

- **A1** — `strip_ansi("\x1b[31mfoo\x1b[0m")` returns `"foo"`.
- **A2** — `strip_ansi("foo;41mbar")` returns `"foobar"` (orphan `;NN m` branch
  of `_STRIP_ORPHAN_RE`).
- **A2b** — `strip_ansi("foo[41mbar")` returns `"foobar"` (orphan `[NNm` branch
  of `_STRIP_ORPHAN_RE`, no leading ESC).
- **A3** — `strip_ansi("\x1b[38;2;255;100;200mtext")` returns `"text"` (24-bit
  FG fully consumed; NO blue-channel residue).
- **A4** — Import identity: `from hermes_cli.tui.widgets.utils import _strip_ansi`
  and `from hermes_cli.tui._ansi import strip_ansi` — assert that calling
  `_strip_ansi("\x1b[31mfoo\x1b[0m")` returns `"foo"`, confirming the alias
  delegates to the canonical implementation. (Direct `is` identity check is
  optional; behavioral equivalence is sufficient and avoids CPython binding
  details.)
- **A5** — `from hermes_cli.tui._ansi import strip_ansi` succeeds (canonical
  import guard).
- **A6** — `normalize_ansi_for_render("foo;37mbar")` returns `"foobar"` but
  `normalize_ansi_for_render("\x1b[1;37mfoo")` returns `"foo"` (no false-positive
  stripping inside a valid sequence — verifies the stricter `_NORM_ORPHAN_RE`
  lookbehind is preserved).

## 6. Invariant gate

`tests/tui/test_invariants.py::TestILANSI1` — AST sweep over `hermes_cli/tui/**/*.py`:

1. No `re.compile(…)` call whose compiled pattern matches actual ESC bytes
   (i.e. whose first string argument's evaluated value starts with `\x1b[` — the
   two-character sequence ESC + `[`) defined outside `_ansi.py`. Implementation:
   walk all `ast.Call` nodes where the function is `re.compile`; extract and
   `ast.literal_eval` the first argument; flag if the result starts with `'\x1b['`
   and the source file is not `_ansi.py`.
   `_LITERAL_ANSI_RE` in `response_flow.py` does **not** trigger this gate: its
   pattern is `r"\\x1b\[[0-9;?]*[a-zA-Z]"` whose evaluated value starts with
   `'\\x1b'` (backslash + `x`, not ESC byte), so no tag is needed there.

2. No `ast.FunctionDef` named `_strip_ansi` or `strip_ansi` outside `_ansi.py`.
   One-line delegating aliases (`_strip_ansi = strip_ansi`) are `ast.Assign`
   nodes, not `FunctionDef` nodes, so they are naturally excluded.
   Tag: `# il-ansi-1-exempt` allowed on any `FunctionDef` that must be exempted
   (none expected after migration).

## 7. Risks

Low. Both strippers operate on strings with no I/O side effects.

The one behaviour change: call sites previously using `widgets._strip_ansi` (the
weaker `_ANSI_RE`-only variant) will now also strip orphan fragments via
`_STRIP_ORPHAN_RE`. This is the intended fix per
`project_strip_ansi_bg_fg_corruption_fix.md`. No rollback risk — orphan
stripping is strictly additive on strings that contain no legitimate
`;NN m`-shaped content outside an ANSI context.

`_NORM_ORPHAN_RE`'s stricter lookbehind (`(?<![\x1b0-9;])`) vs
`_STRIP_ORPHAN_RE`'s looser one (`(?<!\x1b)`) is intentional: the normaliser
must not strip `;37m` inside `\x1b[1;37m`. Moving both to `_ansi.py`
preserves this difference; they are not merged.

## 8. Cache invalidation

After landing, `rm -rf ~/.cache/hermes/tte` (per memory `feedback_delete_startup_cache.md`).

## 9. Acceptance

- 7 new tests pass (A1, A2, A2b, A3, A4, A5, A6).
- ILANSI-1 invariant gate passes.
- `git grep -n "_ANSI_STRIP_RE\|_STRIP_ORPHAN_RE\|_NORM_ORPHAN_RE\|_ORPHANED_CSI_RE" hermes_cli/tui/` returns hits only inside `_ansi.py`. (`_ANSI_STRIP_RE` is unified into `_ANSI_RE` and not re-exported; `response_flow.py` imports `_ANSI_RE`, not `_ANSI_STRIP_RE`.)
- `git grep -rn "def _strip_ansi\|def strip_ansi" hermes_cli/tui/` returns only the canonical `def strip_ansi` in `_ansi.py`. The `utils.py` compat alias is an assignment (`_strip_ansi = strip_ansi`), not a `def`, so it does not appear — this is expected and correct.

## 10. Implementation order

1. Create `_ansi.py` with all five regexes + `strip_ansi` + `normalize_ansi_for_render`.
2. Update `widgets/utils.py` — replace `_ANSI_RE` definition with import; replace `_strip_ansi` body with delegation.
3. Update `response_flow.py` — remove local regex/function definitions; add imports from `_ansi`.
4. Add `TestILANSI1` gate to `test_invariants.py`.
5. Add `tests/tui/test_ansi_unified.py`.

## 11. Test file layout

```python
# tests/tui/test_ansi_unified.py

class TestStripAnsi:          # A1, A2, A2b, A3 — 4 tests
    ...

class TestImportContract:     # A4, A5 — 2 tests
    ...

class TestNormalizeAnsi:      # A6 — 1 test
    ...

# Total: 7 tests
```

All tests use direct function calls on pure strings. No full app runs or DOM
required.
