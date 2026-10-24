# Hygiene + Test Coverage Spec

**Status:** IMPLEMENTED  
**Date:** 2026-05-18  
**Branch base:** `feat/textual-migration`  
**Addresses:** H-HY-1, H-HY-2, H-HY-3, M-HY-5, M-HY-6  
**Test file:** `tests/tui/test_aud_f_hygiene.py` + additions to `test_invariants.py` + new test files  
**Estimated tests:** 19  

---

## Summary

One production bug embedded in a lint comment inside a triple-quoted string causes 33 `DeprecationWarning` per test run and corrupts user-visible help overlay text. Two critical test coverage gaps: `partial_json.py` surrogate-pair/escape logic is entirely untested (only `reset()` covered), and `WatchersService` compaction threshold state machine is tested only by string substitution, not behaviour. Two invariant gate gaps: no gate detects `il-*-exempt` tokens inside string literals, and a dead `_GW_META_RE` regex flagged by `test_dead_code_sweep.py:274` remains in production.

---

## H-HY-1 — Lint comment inside triple-quoted string: 33 DeprecationWarnings + help-overlay corruption

### Problem

`overlays/_legacy.py:635`:

```python
_HEADER_CHIPS = """\  # il-glyph-exempt: pre-DSR literal
```

`\` followed by a space inside a triple-quoted string is an invalid escape sequence — NOT a comment. Python 3.12 emits `DeprecationWarning: invalid escape sequence '\ '`; Python 3.14 makes this a `SyntaxError`. Additionally, `_HEADER_CHIPS` literally begins with `  # il-glyph-exempt: pre-DSR literal\n` — this lint-comment text is rendered as part of the user-visible "Header chips" section in `ToolPanelHelpOverlay._build_table()`.

### Fix

Move the lint comment above the string:

```python
# il-glyph-exempt: pre-DSR literal
_HEADER_CHIPS = """\
[bold]Header chips[/bold]
...
```

The `\` immediately after `"""` is a valid line-continuation that removes the leading newline — no invalid escape.

Add a `filterwarnings` policy to `pyproject.toml` (bonus: prevents regression):

```toml
[tool.pytest.ini_options]
filterwarnings = [
    "error::DeprecationWarning:hermes_cli.*",
]
```

### Behavior table

| Before | After |
|--------|-------|
| `_HEADER_CHIPS` begins with `  # il-glyph-exempt:...` | `_HEADER_CHIPS` begins with `[bold]Header chips[/bold]` |
| 33 DeprecationWarnings per `test_invariants.py` run | 0 DeprecationWarnings |
| Python 3.14: SyntaxError at import | Python 3.14: clean import |

### Tests (3)

New tests in `tests/tui/test_aud_f_hygiene.py`:

- `test_header_chips_no_lint_comment` — `assert "il-glyph-exempt" not in ToolPanelHelpOverlay._HEADER_CHIPS`
- `test_header_chips_starts_with_markup` — `assert _HEADER_CHIPS.startswith("[bold]")` (not a comment or whitespace)
- `test_no_deprecation_warnings_from_legacy_overlay` — use `warnings.catch_warnings()` + `simplefilter("error", DeprecationWarning)` + `importlib.reload(overlays._legacy)` (or `subprocess.run([sys.executable, "-W", "error::DeprecationWarning", "-c", "import hermes_cli.tui.overlays._legacy"])`) to guarantee a fresh import context; assert no `DeprecationWarning` raised

New invariant gate in `tests/tui/test_invariants.py`:

- `test_no_invalid_escape_in_multiline_strings` — AST raw-source approach: for every `*.py` under `hermes_cli/tui/`, run `subprocess.run([sys.executable, "-W", "error::SyntaxWarning", "-W", "error::DeprecationWarning", "-c", f"import ast; ast.parse(open({str(path)!r}).read())"])` and assert returncode == 0. This catches invalid escape sequences at parse time without relying on the `len(repr(value))` heuristic (which is not a correct invalid-escape detector — a string with no escapes satisfies it trivially, and a string with valid escapes like `\n` also satisfies it).

---

## H-HY-2 — `partial_json.py` surrogate-pair and escape logic entirely untested

### Problem

`tests/tui/test_partial_json.py` has 58 lines covering only `PartialJSONCodeExtractor.reset()`. The module (`partial_json.py`, 258 lines) has a 5-state machine with:

- Surrogate-pair handling (`_pending_high`, lines 213-248): `😀` → 😀, lone surrogates → U+FFFD
- JSON escape decoding: `\n`, `\t`, `\b`, `\f`, `\/`, `\\`
- Malformed `\u` fallback (e.g. `\uGGGG`) at lines 199-210
- State suspension across chunk boundaries (chunk split mid-`\uXXXX`)
- Cross-chunk needle matching (`{"code"` split across two chunks, lines 84-87)

A regression here silently breaks emoji rendering in streaming `write_file` tool arguments.

### Fix

Add a comprehensive test file:

```python
# tests/tui/test_partial_json_comprehensive.py
```

### Tests (9 new — in `test_partial_json_comprehensive.py`)

- `test_surrogate_pair_emoji_decoded` — feed `'\\uD83D\\uDE00'` across one chunk; assert output `"😀"`
- `test_lone_high_surrogate_replaced` — feed `'\\uD83D' + 'X'`; assert U+FFFD before `'X'`
- `test_lone_low_surrogate_replaced` — feed `'\\uDE00'` (no preceding high); assert U+FFFD
- `test_two_consecutive_high_surrogates` — `'\\uD83D\\uD83E'`; first emits U+FFFD, second begins new pair
- `test_malformed_u_fallback` — feed `'\\uGGGG'`; assert literal `'\\uGGGG'` emitted (code appends `"\\u" + self._unicode_buf` on `ValueError`), no crash
- `test_escape_sequences_decoded` — `'\\n\\t\\b\\f\\/'`; assert decoded to `'\n\t\b\f/'`
- `test_chunk_split_mid_unicode_escape` — feed `'\\u00'` then `'41'`; assert `'A'` emitted (state suspended correctly)
- `test_cross_chunk_needle_match` — feed `'{"co'` then `'de": "print()"}'`; assert full code extracted
- `test_large_chunk_position_index_correct` — 10KB chunk with needle near end; assert position index correct (STR2-4)

---

## H-HY-3 — `WatchersService.on_status_compaction_progress` threshold logic untested behaviourally

### Problem

`services/watchers.py:346-382`: the `_compact_warn_flashed` and `_compaction_warn_99` flag state machine (warn-and-reset, crit-priority-override, badge-threshold). Existing pilot tests in `test_ux_gaps.py` exercise the integration path through the Textual event loop, but no unit-level tests isolate the flag transitions from event-loop timing or mock-vs-real-pilot variance. New unit tests using `_FakeFeedback` and direct method invocation will give a deterministic gate on the state machine.

### Fix

New test file exercising the state machine with a `_FakeFeedback` recorder:

```python
# tests/tui/test_watchers_compaction_flash.py
```

### Tests (6 new — in `test_watchers_compaction_flash.py`)

- `test_warn_flashes_on_crossing_threshold` — drive from 0.0 to 0.86 (above `compact_warn_threshold=0.85`); assert warn-priority flash emitted once
- `test_warn_flag_prevents_double_flash` — cross threshold; drive higher without dipping below; assert flash emitted exactly once (no double-flash)
- `test_warn_flag_resets_below_threshold` — cross threshold; dip below; cross again; assert flash emitted twice (flag reset)
- `test_crit_flash_higher_priority` — drive to 0.96 (above `compact_badge_threshold=0.95`); assert crit-priority (8) flash; warn-priority (5) flash NOT emitted for same step
- `test_crit_gated_by_compaction_warn_99_flag` — drive to crit level with `_compaction_warn_99=False`; assert crit flash fires once and sets `app._compaction_warn_99=True`; drive to crit level again without resetting the flag; assert flash is NOT re-emitted (gate `not getattr(self.app, "_compaction_warn_99", False)` blocks the second fire)
- `test_badge_threshold_from_config` — use `compact_badge_threshold=0.90` from config; assert crit fires at 0.91, not 0.96

---

## M-HY-5 — No gate detects `il-*-exempt` tokens inside string literals

### Problem

H-HY-1 showed that `# il-glyph-exempt:` can be embedded inside a triple-quoted string literal, becoming user-visible text and triggering DeprecationWarning. No invariant gate catches this pattern. The same mistake could recur in any module that builds help/banner text.

### Fix

Add to `tests/tui/test_invariants.py`:

```python
class TestILExemptInsideStringLiteral:
    def test_no_il_exempt_inside_string_literal(self):
        """Gate: il-*-exempt tokens must not appear inside string literals."""
        import ast
        violations = []
        for path in _TUI_ROOT.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if re.search(r'\bil-\w+-exempt:', node.value):
                        violations.append(f"{path}:{node.lineno}")
        assert not violations, (
            "il-*-exempt token inside string literal (will appear in UI or cause DeprecationWarning):\n"
            + "\n".join(violations)
        )
```

### Tests (1 new in `test_invariants.py`)

- `test_no_il_exempt_inside_string_literal` — as above

---

## M-HY-6 — `guardrail_signal._GW_META_RE` is dead code; existing CORE-15 gate is currently RED

### Problem

`hermes_cli/tui/guardrail_signal.py:23`: `_GW_META_RE` exists but is never used. `test_dead_code_sweep.py:272-279` already has `TestCORE15GwMetaRe.test_gw_meta_re_removed` asserting `not hasattr(guardrail_signal, "_GW_META_RE")`. The gate is not missing — it is currently **FAILING** because `_GW_META_RE` still exists at line 23. No usages of `_GW_META_RE` exist anywhere in the codebase.

### Fix

Delete `_GW_META_RE` and its surrounding comment from `guardrail_signal.py:23`. No other file changes required; the gate at `test_dead_code_sweep.py:272-279` already asserts the correct postcondition and will go GREEN automatically.

```python
# DELETE these lines from guardrail_signal.py:
# _GW_META_RE matches the metadata suffix appended by append_toolguard_guidance
_GW_META_RE: re.Pattern = re.compile(r"\[(?:warning|hard stop) #(\d+)/(\d+)\]$")
```

No additional round-trip test is needed. `append_toolguard_guidance` does not exist in the codebase (only referenced in a comment at `guardrail_signal.py:17`); the function that emits guardrail text is `app.py:show_guardrail_banner`. The existing CORE-15 gate at `test_dead_code_sweep.py:272-279` already asserts the correct postcondition and will go GREEN automatically when `_GW_META_RE` is deleted.

### Tests (0 net new — existing CORE-15 gate becomes green when `_GW_META_RE` is deleted)

---

## Implementation order

1. **H-HY-1** first — fixes 33 DeprecationWarnings immediately; add `filterwarnings` policy to `pyproject.toml`
2. **M-HY-5** — add `test_no_il_exempt_inside_string_literal` gate immediately after H-HY-1 (so the fixed code passes the new gate)
3. **M-HY-6** — delete `_GW_META_RE`; existing CORE-15 gate turns GREEN automatically (no gate edits needed)
4. **H-HY-2** — new `test_partial_json_comprehensive.py`; no production code change
5. **H-HY-3** — new `test_watchers_compaction_flash.py`; no production code change

---

## Test file layout

```python
# tests/tui/test_aud_f_hygiene.py (new)
class TestLegacyOverlayLintLeak:     # 3 tests  (H-HY-1)
# Total in this file: 3 tests

# tests/tui/test_partial_json_comprehensive.py (new)
class TestEscapes:         # 2 tests
class TestSurrogates:      # 4 tests
class TestCrossChunk:      # 2 tests
class TestLargeChunk:      # 1 test
# Total: 9 tests  (H-HY-2)

# tests/tui/test_watchers_compaction_flash.py (new)
class TestCompactionFlashStateMachine: # 6 tests  (H-HY-3)

# tests/tui/test_invariants.py (additions)
class TestILExemptInsideStringLiteral: # 1 test  (M-HY-5)

# Grand total: 3 + 9 + 6 + 1 = 19 new tests
# (3 H-HY-1 + 9 H-HY-2 + 6 H-HY-3 + 1 M-HY-5 + 0 M-HY-6 — CORE-15 gate already exists, goes GREEN on deletion)
```
