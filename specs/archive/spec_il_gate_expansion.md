# IL — Invariant Lint Gate Expansion Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Lock recently-landed migrations against regression. Lift CLAUDE.md exception rule + skin token rule + resize delta rule from prose-only to enforced.
**Test file:** `tests/tui/test_invariants.py` (append, no new file)
**Estimated tests:** ~20 (4 per gate × 5 gates)

---

## Summary

Six recent migrations landed without the static-check tail that earlier ones got (IL-W1, IL-A1, IL-M1, IL-S1, IL-HB-1, IL-CHIP-1). Each migration touched many sites, and each could silently regress in a future PR because the new pattern is enforced only by reviewer discipline. This spec adds five new IL gates — IL-LP-1 (body-indent token), IL-LP-2 (panel rhythm), IL-RZ-1 (resize delta), IL-EX-1 (exception discipline), IL-TOK-1 (no hardcoded colour literals). All five live in `tests/tui/test_invariants.py` alongside the existing gates. No production code changes; no concept doc edits.

The gates follow the existing pattern: regex or AST scan over `hermes_cli/tui/**/*.py`, exempt list, exemption comment (`# il-{name}-exempt: <reason>`), and a self-test asserting the matcher catches the canonical anti-pattern string.

---

## IL-LP-1 — Body-indent token enforcement

### Problem

`SPEC-LP-COL-CANONICAL-BODY-INDENT` (commit landed 2026-05-09) introduced `$body-indent: 2` and `BODY_INDENT_COLUMNS`. The spec dropped literal `padding-left: 6` from CodeSection/OutputSection and left `LP-COL-5` sentinel comments in `hermes.tcss` to mark the contract. Sentinel comments are documentation, not enforcement. A future PR can add `padding-left: 4` to a new section and break the alignment LP-COL was created to fix. The May 9 layout audit found three HIGH issues caused by exactly this kind of drift.

Note: `ToolPanel` and `BodyPane` use the LP-COL-2 split-halves pattern (`padding-left: 1` each, summing to `$body-indent`). They are explicitly excluded from the scanned selector list. The gate only enforces that leaf section widgets (`CodeSection`, `OutputSection`, `ToolBodyContainer`) do not use large literal indents that bypass the token system.

### Fix

Add IL-LP-1 to `tests/tui/test_invariants.py`:

```python
def test_il_lp_1_body_indent_uses_token():
    """IL-LP-1: leaf section widgets must not use padding-left literals >= 2
    in hermes.tcss; $body-indent token or 0 or 1 (LP-COL-2 half) only.
    Note: ToolPanel and BodyPane are excluded — they use the LP-COL-2
    split-halves pattern (each takes 1, not the full $body-indent).
    """
    import re, pathlib
    tcss = pathlib.Path("hermes_cli/tui/hermes.tcss").read_text(encoding="utf-8")
    # Strip CSS comments before parsing to avoid selector-bleed from multi-line
    # comment blocks that span across rule boundaries.
    tcss = re.sub(r"/\*.*?\*/", "", tcss, flags=re.DOTALL)
    # Only leaf section widgets participate in the $body-indent contract.
    # ToolPanel and BodyPane use the LP-COL-2 half-indent (1+1=2) pattern —
    # excluded here because they legitimately use literal 1.
    body_selectors = (
        "CodeSection", "OutputSection", "ToolBodyContainer", "FooterPane",
    )
    violations = []
    for block in tcss.split("}"):
        if "{" not in block:
            continue
        selector, body = block.split("{", 1)
        if not any(s in selector for s in body_selectors):
            continue
        if "il-lp-1-exempt" in body:
            continue
        # Reject literal padding-left numbers >= 2 (0 and 1 are allowed;
        # $body-indent is not a number so won't be matched here).
        for m in re.finditer(r"padding-left:\s*([0-9]+)", body):
            if int(m.group(1)) >= 2:
                violations.append(f"{selector.strip()}: padding-left: {m.group(1)}")
    assert violations == [], (
        f"IL-LP-1: large literal padding-left in leaf section widgets — "
        f"use $body-indent token or 0/1: {violations}"
    )


def test_il_lp_1_self_test():
    """IL-LP-1 self-test: matcher catches literal padding-left >= 2."""
    import re
    sample = "CodeSection { padding-left: 4; }"
    m = re.search(r"padding-left:\s*([0-9]+)", sample)
    assert m is not None and int(m.group(1)) >= 2
```

### Behavior table

| Code in `hermes.tcss` | Verdict |
|---|---|
| `CodeSection { padding-left: $body-indent; }` | PASS (no number match) |
| `CodeSection { padding-left: 0; }` | PASS (0 allowed) |
| `CodeSection { padding-left: 1; }` | PASS (1 allowed — LP-COL-2 half) |
| `CodeSection { padding-left: 2; }` | FAIL (literal `2` is the token's resolved value — use the token) |
| `CodeSection { padding-left: 4; }` | FAIL |
| `ToolPanel { padding-left: 1; }` | PASS (ToolPanel excluded from selector list) |
| `CodeSection { padding-left: 4; /* il-lp-1-exempt: legacy */ }` | PASS |

### Tests (4)

- `test_il_lp_1_body_indent_uses_token` — repo walk asserts no violations.
- `test_il_lp_1_self_test` — matcher catches literal `padding-left: 4` in a leaf section.
- `test_il_lp_1_passes_on_token_usage` — write a temp tcss snippet using `$body-indent`; assert pass (no number match).
- `test_il_lp_1_honors_exemption` — write a temp tcss snippet with `il-lp-1-exempt` comment; assert pass.

---

## IL-LP-2 — Panel rhythm uniformity

### Problem

`SPEC-LP-RHYTHM-VERTICAL-MARGINS` set `margin-bottom: 1` on every top-level message/tool panel (ToolPanel, MessagePanel, UserMessagePanel) to fix the "oscillating gap" issue (May 9 audit H3). The fix is a CSS-only convention — a future PR adding a new top-level panel (e.g. SystemMessagePanel) can omit `margin-bottom` and reintroduce the jitter. The base rule `ToolPanel { margin-bottom: 0; }` was identified as dead in audit M2 because tier classes always shadow it; the same shadowing trap can hide a missing rule from review.

Note: in `hermes.tcss` the three panels share a grouped selector (`ToolPanel,\nMessagePanel,\nUserMessagePanel { margin-bottom: 1; }`). The gate must handle the grouped form — a per-panel `\bPanel\s*\{` regex will not match.

### Fix

Add IL-LP-2:

```python
def test_il_lp_2_top_level_panels_have_uniform_margin_bottom():
    """IL-LP-2: every top-level message/tool panel CSS rule must set margin-bottom: 1.
    Handles grouped selectors (ToolPanel,\\nMessagePanel,\\n... { }).
    """
    import pathlib, re
    tcss = pathlib.Path("hermes_cli/tui/hermes.tcss").read_text(encoding="utf-8")
    # Strip CSS comments to avoid false matches inside comment blocks.
    tcss = re.sub(r"/\*.*?\*/", "", tcss, flags=re.DOTALL)
    required_panels = ("ToolPanel", "MessagePanel", "UserMessagePanel")
    # Split on blocks: each block is (selector_text, body_text).
    blocks = []
    for raw_block in tcss.split("}"):
        if "{" not in raw_block:
            continue
        sel, body = raw_block.split("{", 1)
        blocks.append((sel, body))
    violations = []
    for panel in required_panels:
        # A panel participates in the block if its name appears anywhere in the
        # selector (handles grouped form like "ToolPanel,\nMessagePanel { }").
        found_uniform = False
        for sel, body in blocks:
            if panel not in sel:
                continue
            if "il-lp-2-exempt" in body:
                found_uniform = True
                break
            if re.search(r"margin-bottom:\s*1\b", body):
                found_uniform = True
                break
        if not found_uniform:
            violations.append(panel)
    assert violations == [], (
        f"IL-LP-2: top-level panels missing 'margin-bottom: 1': {violations}"
    )


def test_il_lp_2_self_test():
    """IL-LP-2 self-test: matcher finds margin-bottom:1 and detects its absence."""
    import re
    # PASS path: grouped selector includes the panel and has margin-bottom: 1
    tcss_ok = "ToolPanel,\nMessagePanel { margin-bottom: 1; }"
    assert re.search(r"margin-bottom:\s*1\b", tcss_ok) is not None
    # FAIL path: panel present but margin-bottom absent
    tcss_bad = "MessagePanel { height: auto; }"
    found = re.search(r"margin-bottom:\s*1\b", tcss_bad)
    assert found is None  # confirms missing rule is detectable
```

### Limitation: margin shorthand not scanned

The gate checks only `margin-bottom:\s*1\b` (longhand). The CSS shorthand form
`margin: 0 0 1 0` would not be detected and would give a false violation (the panel
would appear to be missing `margin-bottom: 1` even though the shorthand sets it).
`hermes.tcss` must use `margin-bottom: 1` longhand for the panels in scope — do not
use margin shorthand on `ToolPanel`, `MessagePanel`, or `UserMessagePanel`.

### Tests (4)

- `test_il_lp_2_top_level_panels_have_uniform_margin_bottom` — repo walk passes (grouped selector handled).
- `test_il_lp_2_self_test` — asserts both PASS and FAIL conditions of the detection logic.
- `test_il_lp_2_rejects_missing_rule` — write temp tcss with `MessagePanel { height: auto; }` (no margin-bottom); assert fail.
- `test_il_lp_2_honors_exemption` — write temp tcss with exemption comment; assert pass.

---

## IL-RZ-1 — Resize handler delta gating

### Problem

`SPEC-RZ-MEDIA-PROSE` + `SPEC-RZ-APP-DEBOUNCE` + `SPEC-RZ-OVERLAYS` + `SPEC-RZ-OP` collectively rewrote ~10 `on_resize` handlers to gate work on geometry-delta (`_last_resize_geom`, `crosses_threshold(80)`, width-delta sentinels). Without gating, every micro-resize triggers a full re-render — the original perf bug. A future PR adding a new widget with `on_resize` can omit the gate and re-introduce the perf hit silently.

### Pre-requisite

Before this gate can go green: run a sweep of **all** `on_resize` handlers in `hermes_cli/tui/`. The sweep will discover handlers that use valid delta gates under sentinel names not in the SENTINELS list below (e.g. `_last_render_w`, `_pending_resize`, `_anim_params.width`). For each handler either: (a) add its sentinel name to the SENTINELS list, or (b) add an `# il-rz-1-exempt: <reason>` comment in the handler source, or (c) retrofit the canonical gate pattern. Expect 5–15 handlers to resolve.

### Fix

Add IL-RZ-1 (AST-based, with raw-source comment check for exemptions — `ast.unparse` strips comments):

```python
def test_il_rz_1_on_resize_has_delta_gate():
    """IL-RZ-1: every on_resize method body must reference a delta-gate sentinel
    or carry an `# il-rz-1-exempt: <reason>` comment in its source lines."""
    import ast, pathlib
    root = pathlib.Path("hermes_cli/tui")
    # Canonical sentinel names used by gated on_resize handlers.
    # If a legitimate gate uses a different name, add it here rather than
    # adding an exemption comment on the handler.
    SENTINELS = (
        "_last_resize_geom", "_last_flushed_size", "_last_resize_size",
        "_last_render_w", "_last_w", "_pending_resize",
        "crosses_threshold", "width_changed", "geom_changed",
        "_anim_params",  # DrawbrailleOverlay width check via anim params
    )
    violations = []
    for p in root.rglob("*.py"):
        src = p.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name != "on_resize":
                continue
            body_src = ast.unparse(node)
            # Check sentinel names in the unparsed AST (no comments, but fine
            # for identifiers/attributes).
            has_sentinel = any(s in body_src for s in SENTINELS)
            # Check exemption comment in raw source lines (ast.unparse strips
            # comments, so we must read the raw window).
            # Note: node.lineno points to the `def` keyword line, NOT any decorator
            # lines above it. An exemption comment on a decorator line would not be
            # detected. Place exemption comments on the `def` line or inside the body.
            line_lo = node.lineno - 1
            line_hi = getattr(node, "end_lineno", node.lineno)
            window = "\n".join(src_lines[line_lo:line_hi])
            has_exempt = "il-rz-1-exempt" in window
            if not (has_sentinel or has_exempt):
                violations.append(f"{p}:{node.lineno}")
    assert violations == [], (
        f"IL-RZ-1: on_resize without delta gate (add gate, extend SENTINELS, or "
        f"# il-rz-1-exempt: <reason>): {violations}"
    )


def test_il_rz_1_self_test():
    """IL-RZ-1 self-test: distinguishes gated vs ungated handlers."""
    import ast
    # Ungated: no sentinel
    src_bad = "class F:\n    def on_resize(self, e):\n        self.do_work()\n"
    tree = ast.parse(src_bad)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
    body = ast.unparse(fn)
    # Note: the self-test checks a representative subset of SENTINELS, not the
    # full list. The repo-walk test exercises all 10.
    assert not any(s in body for s in (
        "_last_resize_geom", "_last_flushed_size", "crosses_threshold",
        "_last_render_w", "_pending_resize", "width_changed",
    ))
    # Gated: sentinel present
    src_ok = (
        "class F:\n    def on_resize(self, e):\n"
        "        if self._last_resize_geom == e.size: return\n"
        "        self.do_work()\n"
    )
    tree2 = ast.parse(src_ok)
    fn2 = next(n for n in ast.walk(tree2) if isinstance(n, ast.FunctionDef))
    assert "_last_resize_geom" in ast.unparse(fn2)
```

### Behavior table

| `on_resize` body contains | Verdict |
|---|---|
| `if self._last_resize_geom == event.size: return` | PASS |
| `if not crosses_threshold(self._last_w, event.size.width, 80): return` | PASS |
| `if self._last_render_w == event.size.width: return` | PASS (sentinel in list) |
| `# il-rz-1-exempt: triggers once at mount, no perf risk` | PASS (raw-source window checked) |
| `self._do_full_rerender()` (no gate, no sentinel, no comment) | FAIL |

### Tests (4)

- `test_il_rz_1_on_resize_has_delta_gate` — repo walk passes (after pre-requisite sweep).
- `test_il_rz_1_self_test` — asserts ungated handler lacks sentinel AND gated handler has it.
- `test_il_rz_1_passes_on_gated` — write temp module with `_last_resize_geom` guard; assert pass.
- `test_il_rz_1_honors_exemption` — write temp module source with `# il-rz-1-exempt:` comment; assert pass.

---

## IL-EX-1 — Exception block discipline

### Problem

CLAUDE.md (project + global) states every `except` block must re-raise, log with `exc_info=True`/`_log.exception(...)`, or have an explicit comment explaining why swallowing is correct. The rule has been violated repeatedly — `SVCAUD-H1..H7 app.py swallow sweep` fixed 7 bare excepts in app.py alone. Without an automated gate, new violations accumulate undetected.

### Pre-requisite

Before this gate can go green: run the gate in report-only mode and fix or annotate **every** existing violation in `hermes_cli/tui/`. Expect **O(100+) sites across 20+ files** — this is not a spot-fix but an org-wide sweep. Run the gate once to collect violations, then for each site either:
- Convert bare `except: pass` → `except SomeType: pass  # il-ex-1-exempt: <reason>` (if the swallow is intentional)
- Convert to `_log.exception(...)` or add `exc_info=True` (if the swallow is wrong)
- Add `raise` if the block should propagate

Commit the sweep as a separate commit (`fix(except): annotate or convert silent except blocks for IL-EX-1`) **before** the gate commit. Without the sweep the gate will fail with 100+ violations and block CI.

### Fix

Add IL-EX-1 (AST-based):

```python
def _il_ex1_has_outer_raise(stmts):
    """Return True if any Raise exists at this statement scope or in non-except
    nested scopes. Stops descent at Try.handlers so inner `except: raise` does
    not count as a re-raise for the outer handler.
    Note: ast.walk cannot be pruned — it yields all descendants regardless of
    filtering; this recursive helper replaces ast.walk for the raise check.

    Compound-statement coverage:
    - ast.Try (Python 3.11-): handled explicitly; handlers skipped, body/orelse/finalbody recursed.
    - ast.TryStar (Python 3.11+ `except*`): falls to else branch. TryStar.handlers is a
      list of ExceptHandler nodes, which are NOT ast.stmt subclasses, so the
      isinstance(val[0], ast.stmt) guard inside the else branch correctly skips them.
      TryStar body/orelse/finalbody are ast.stmt lists and ARE recursed. Correct by construction.
    - ast.If / ast.For / ast.While / ast.With and all other compound statements:
      handled by the else branch. The hasattr condition is always True for any AST node;
      the REAL gating condition is isinstance(val[0], ast.stmt) inside the iter_fields loop,
      which limits recursion to statement-list fields only (skipping expr fields like test/iter/target).
    """
    import ast
    for stmt in stmts:
        if isinstance(stmt, ast.Raise):
            return True
        if isinstance(stmt, ast.Try):
            # Descend into try body, else, and finally — but NOT handlers.
            for sub in (stmt.body, stmt.orelse, stmt.finalbody):
                if _il_ex1_has_outer_raise(sub):
                    return True
            # stmt.handlers deliberately skipped: raises there don't count.
        elif hasattr(stmt, "__class__") and hasattr(stmt, "_fields"):
            # hasattr guards are always True for AST nodes; the real filter is the
            # isinstance(val[0], ast.stmt) check below, which admits only statement-list
            # fields (body, orelse, finalbody) and skips expression fields (test, iter, etc.)
            # and ExceptHandler lists (ExceptHandler is not ast.stmt).
            for _, val in ast.iter_fields(stmt):
                if isinstance(val, list) and val and isinstance(val[0], ast.stmt):
                    if _il_ex1_has_outer_raise(val):
                        return True
    return False


def test_il_ex_1_no_silent_swallow():
    """IL-EX-1: every `except` block must do one of:
    1. re-raise (`raise` not inside a nested except handler)
    2. log with .exception( or exc_info= any truthy value (not False/None/0)
    3. carry an inline `# il-ex-1-exempt: <reason>` comment
    """
    import ast, re, pathlib
    root = pathlib.Path("hermes_cli/tui")
    violations = []
    for p in root.rglob("*.py"):
        src = p.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            body_src = ast.unparse(node)
            # Compliance check 1: re-raise at outer scope (not nested except).
            # Uses recursive helper because ast.walk cannot be pruned — the
            # if-filter yields the ExceptHandler node but still descends into
            # its children, so a nested `raise` would produce a false pass.
            has_raise = _il_ex1_has_outer_raise(node.body)
            # Compliance check 2: logging with exc_info or .exception(.
            # Exclude exc_info=False/None/0 which don't attach tracebacks.
            has_log = (
                ".exception(" in body_src
                or bool(re.search(
                    r"exc_info\s*=\s*(?!False\b|None\b|0\b)", body_src
                ))
            )
            # Compliance check 3: exemption comment in raw source window
            # (ast.unparse strips comments; must check raw lines).
            line_lo = node.lineno - 1
            line_hi = getattr(node, "end_lineno", node.lineno)
            window = "\n".join(src_lines[line_lo:line_hi])
            has_exempt = "il-ex-1-exempt" in window
            if not (has_raise or has_log or has_exempt):
                violations.append(f"{p}:{node.lineno}")
    assert violations == [], (
        f"IL-EX-1: silent except blocks — re-raise, log with exc_info, "
        f"or annotate `# il-ex-1-exempt: <reason>`: {violations}"
    )


def test_il_ex_1_self_test():
    """IL-EX-1 self-test: catches bare pass, exc_info=None, nested-except raise;
    accepts exc_info=e."""
    import ast, re
    # Anti-pattern: bare pass
    src = "try:\n    x = 1\nexcept Exception:\n    pass\n"
    tree = ast.parse(src)
    handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler))
    body = ast.unparse(handler)
    assert "raise" not in body and "exception(" not in body

    # Compliant: exc_info=e (truthy variable name)
    src2 = "try:\n    x = 1\nexcept Exception as e:\n    log.warning('x', exc_info=e)\n"
    tree2 = ast.parse(src2)
    h2 = next(n for n in ast.walk(tree2) if isinstance(n, ast.ExceptHandler))
    body2 = ast.unparse(h2)
    assert re.search(r"exc_info\s*=\s*(?!False\b|None\b|0\b)", body2) is not None

    # Non-compliant: exc_info=None must not pass
    src3 = "try:\n    x = 1\nexcept Exception:\n    log.warning('x', exc_info=None)\n"
    tree3 = ast.parse(src3)
    h3 = next(n for n in ast.walk(tree3) if isinstance(n, ast.ExceptHandler))
    body3 = ast.unparse(h3)
    assert not re.search(r"exc_info\s*=\s*(?!False\b|None\b|0\b)", body3)

    # Non-compliant: outer except with inner raise must not count as re-raising
    src4 = (
        "try:\n    x=1\nexcept Exception:\n"
        "    try:\n        cleanup()\n    except ValueError:\n        raise\n"
    )
    tree4 = ast.parse(src4)
    outer = next(
        n for n in ast.walk(tree4)
        if isinstance(n, ast.ExceptHandler)
        and getattr(n.type, "id", "") == "Exception"
    )
    assert not _il_ex1_has_outer_raise(outer.body), (
        "nested except raise must not count as outer re-raise"
    )
```

### Behavior table

| `except` block body | Verdict |
|---|---|
| `raise` | PASS |
| `_log.exception("oops")` | PASS |
| `_log.warning("x", exc_info=True)` | PASS |
| `_log.warning("x", exc_info=e)` | PASS (truthy variable) |
| `pass  # il-ex-1-exempt: best-effort teardown` | PASS |
| `pass` | FAIL |
| `_log.warning("x", exc_info=None)` | FAIL (`None` is falsy, excluded) |
| `_log.warning("x", exc_info=0)` | FAIL (`0` is falsy, excluded) |
| `_log.warning("x")`  (no exc_info, no .exception) | FAIL |
| outer `except` with inner `try/except ValueError: raise` | FAIL (raise only counts at outer scope) |

### Tests (4)

- `test_il_ex_1_no_silent_swallow` — repo walk passes (after pre-requisite sweep).
- `test_il_ex_1_self_test` — catches bare `pass`; rejects `exc_info=None`; validates `exc_info=e`; asserts nested-except raise does not count as outer re-raise.
- `test_il_ex_1_passes_on_logged` — temp module with `_log.exception`; assert pass.
- `test_il_ex_1_honors_exemption` — temp module with exemption comment; assert pass.

---

## IL-TOK-1 — No hardcoded colour literals in widget render code

### Problem

`SPEC-SKINS Per-skin animation tokens + drop hardcoded color literals` (commit 5c91467aa) migrated browser_navigate/console/snapshot renderers from inline colour names ("green", "red", "#fa0") to `Style(color=SkinColors.x)` lookups. The contract: render code never bakes in a colour — every styled output flows through SkinColors / DESIGN.md tokens. Skin authors rely on this contract to retheme without touching Python. A future PR can `Text("ok", style="bold green")` and silently break themability for that one chip.

### Pre-requisite

Before this gate can go green, confirm that the 2026-05-09 skins migration (commit 5c91467aa) is complete across **both** `widgets/` and `body_renderers/`. If the gate fails on first run, treat as a regression discovery — fix the offending render site or annotate with explicit reason before the gate commit.

Known risk sites from audit: `widgets/status_bar.py` (~line 939) and `body_renderers/streaming.py` / `body_renderers/browser_snapshot.py` if the migration was incomplete.

### Fix

Add IL-TOK-1 (regex over `hermes_cli/tui/` — both `widgets/` and `body_renderers/`):

```python
def test_il_tok_1_no_hardcoded_color_literals():
    """IL-TOK-1: widget render code must not pass hex / named colours as style strings.
    Use Style(color=SkinColors.X) or skin CSS vars instead.
    Scans hermes_cli/tui/ (widgets/ and body_renderers/ both).
    - f-strings detected via f? prefix.
    - [^"'\\n]* stops at quotes, newlines, and backslashes (rf-string escaping artifact).
      Triple-quoted multi-line strings and strings with escape sequences are not fully scanned;
      this is acceptable since production style strings rarely contain escape sequences.
    - Lookbehind (?<![a-zA-Z0-9_]) excludes any identifier-suffixed lhs (e.g. _style=,
      render_style=, mystyle=), not just the two examples in the spec description.
    """
    import re, pathlib
    root = pathlib.Path("hermes_cli/tui")
    HEX = r"#[0-9a-fA-F]{3,8}"
    NAMED = r"\b(red|green|blue|yellow|cyan|magenta|orange|purple|grey|gray|white|black)\b"
    # Lookbehind `(?<![a-zA-Z0-9_])` avoids false positives from `_style=` or
    # `render_style=` assignments. f? handles f-strings. [^"'\n]* stops at line
    # boundaries so multi-line / triple-quoted strings are not crossed.
    style_kw = re.compile(
        rf'(?<![a-zA-Z0-9_])style\s*=\s*f?["\']([^"\'\\n]*({HEX}|{NAMED})[^"\'\\n]*)["\']'
    )
    violations = []
    for p in root.rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        for m in style_kw.finditer(text):
            line_no = text[: m.start()].count("\n") + 1
            line = text.splitlines()[line_no - 1]
            if "il-tok-1-exempt" in line:
                continue
            violations.append(f"{p}:{line_no}: {m.group(1)}")
    assert violations == [], (
        f"IL-TOK-1: hardcoded colour literals in render code — use SkinColors / CSS vars "
        f"or annotate `# il-tok-1-exempt: <reason>`: {violations}"
    )


def test_il_tok_1_self_test():
    """IL-TOK-1 self-test: catches hardcoded colour; accepts CSS vars and SkinColors;
    rejects f-strings; ignores _style= assignments."""
    import re
    HEX = r"#[0-9a-fA-F]{3,8}"
    NAMED = r"\b(red|green|blue|yellow|cyan|magenta|orange|purple|grey|gray|white|black)\b"
    pat = re.compile(
        rf'(?<![a-zA-Z0-9_])style\s*=\s*f?["\']([^"\'\\n]*({HEX}|{NAMED})[^"\'\\n]*)["\']'
    )
    # Failures
    assert pat.search('text.append("ok", style="bold green")') is not None
    assert pat.search('text.append("ok", style="#a0ffa0")') is not None
    assert pat.search('text.append("ok", style=f"bold green {extra}")') is not None
    # Passes
    assert pat.search('text.append("ok", style="bold $accent")') is None
    assert pat.search('text.append("ok", style=Style(color=SkinColors.success))') is None
    # False-positive guard: _style= variable assignment must not match
    assert pat.search('self._chip_style = "bold red"') is None
```

### Behavior table

| Code | Verdict |
|---|---|
| `text.append("ok", style="bold green")` | FAIL |
| `text.append("ok", style="#a0ffa0")` | FAIL |
| `text.append("ok", style=f"bold green {extra}")` | FAIL |
| `text.append("ok", style=Style(color=SkinColors.success))` | PASS (no string literal colour match) |
| `text.append("ok", style="bold $success")` | PASS (CSS var) |
| `self._chip_style = "bold red"` | PASS (`_style=` excluded by lookbehind) |
| `text.append("ok", style="bold green")  # il-tok-1-exempt: terminal-only fallback` | PASS |

### Tests (4)

- `test_il_tok_1_no_hardcoded_color_literals` — repo walk over `hermes_cli/tui/` passes.
- `test_il_tok_1_self_test` — catches plain string, f-string, and hex; accepts CSS var and `SkinColors`.
- `test_il_tok_1_passes_on_skin_var` — temp module with `style="bold $accent"`; assert pass.
- `test_il_tok_1_honors_exemption` — temp module with exemption comment; assert pass.

---

## Implementation order

1. **IL-LP-1, IL-LP-2** — pure CSS scans, low risk. CSS comments stripped before parsing; grouped-selector form handled. Should pass on first run against the LP-* merged state.
2. **IL-TOK-1** — should pass after 5c91467aa sweep was complete (check `body_renderers/` too — gate now scans it). If violations found, fix or annotate before gate commit.
3. **IL-RZ-1** — requires a pre-sweep of all `on_resize` handlers (see Pre-requisite). Expect 5–15 handlers to resolve via SENTINELS extension, exemption comment, or canonical gate retrofit. Gate uses raw-source window for exemption detection (not `ast.unparse`).
4. **IL-EX-1** — last. Requires a full sweep of `hermes_cli/tui/**` to fix or annotate O(100+) silent except sites. Commit sweep separately before gate commit.

---

## Test file layout

All tests appended to `tests/tui/test_invariants.py`. Each gate's tests are grouped in a
class for namespace clarity, but the Fix sections above write them as module-level functions
— either form is acceptable to pytest. Choose one form and apply it consistently:

**Option A — class-based (matches existing IL-W1 / IL-A1 pattern in test_invariants.py):**
```python
class TestILLP1: ...     # 4 tests
class TestILLP2: ...     # 4 tests
class TestILRZ1: ...     # 4 tests
class TestILEX1: ...     # 4 tests
class TestILTOK1: ...    # 4 tests
```

**Option B — module-level functions (as written in Fix sections):**
```python
def test_il_lp_1_body_indent_uses_token(): ...
def test_il_lp_1_self_test(): ...
# ... etc.
```

**Critical:** `_il_ex1_has_outer_raise` is a module-level helper function regardless of
which option is chosen. It must NOT be defined inside a class (it would need to be a
staticmethod and references from within the self-test would need `ClassName._il_ex1_has_outer_raise`).
Define it at module scope, before `test_il_ex_1_no_silent_swallow` (or `TestILEX1`).

No new test files. No fixtures beyond `tmp_path` for the temp-module / temp-tcss tests.
Total: 20 tests.

---

## Out of scope (deferred)

- **IL-SKIN-1** (DESIGN.md token completeness across all 11 skins) — needs a manifest of required tokens, currently scattered across multiple specs. Worth a separate spec once the manifest is consolidated.
- **IL-LOG-1** (every module has `_log = logging.getLogger(__name__)`) — useful but most valuable as a precondition for IL-EX-1; folded into IL-EX-1 sweep.
- **IL-CACHE-1** (banner_geo / TTE / banner_data cache invalidation) — too dynamic to enforce statically; better suited to integration tests.
- **IL-DOC-1** (concept doc cross-reference: every IL-N gate has a one-liner in `docs/concept.md` changelog) — concept doc is FROZEN through 2026-05-11; deferrable to v3.7 bump.
