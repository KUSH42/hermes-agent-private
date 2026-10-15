# Body Renderers — AUD2-BR Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-BR-1..3, M-BR-1..10, L-BR-1..7 (20 issues from `/tmp/audit_body_renderers.md`)
**Test file:** `tests/tui/test_aud2_br_body_renderers.py`
**Estimated tests:** 24

---

## Summary

Closes 20 issues across `body_renderers/*` (excluding `streaming.py`,
covered by AUD2-ST). Three HIGH are correctness bugs in
`empty.py` / `json.py` / `browser_console.py`. Mediums close
skin-bypass hex literals, a misleading error verb in
`browser_navigate`, a dead branch in `shell.py`, double-scan in
`log.py`, and an unguarded `app._svc_theme` reach in `diff.py`.

---

## H-BR-1 — `EmptyStateRenderer` renders epoch elapsed when `started_at` missing

### Problem
`body_renderers/empty.py:41-46`.
```python
started_at = getattr(self.payload, "started_at", 0.0) or 0.0
finished_at = getattr(self.payload, "finished_at", None)
...
if started_at is not None and finished_at is not None:
    elapsed = finished_at - started_at  # finished_at - 0.0 = wall-clock
```
After `or 0.0`, `started_at is not None` is always True. Missing
`started_at` yields elapsed = `finished_at` (epoch seconds).

### Fix
Track sentinel separately:
```python
_raw_started = getattr(self.payload, "started_at", None)
_raw_finished = getattr(self.payload, "finished_at", None)
if _raw_started not in (None, 0.0) and _raw_finished is not None:
    elapsed = _raw_finished - _raw_started
```

### Tests (3)
- `test_h_br_1_no_started_at_no_elapsed_suffix` — payload has no `started_at`; assert `_build_message()` result does not contain a float-suffix like `"0.00s"` or epoch-seconds string.
- `test_h_br_1_zero_started_at_no_elapsed_suffix` — payload has `started_at=0.0`; assert no elapsed suffix (zero is treated as sentinel).
- `test_h_br_1_both_present_computes_elapsed` — payload has `started_at=1000.0, finished_at=1002.5`; assert message contains `"2.50s"`.

---

## H-BR-2 — `JsonRenderer` collapse threshold reads non-existent `app.config`

### Problem
`body_renderers/json.py:21`. `cfg = app.config if app else {}`. `HermesApp` has no `.config` — canonical is `app.cli._cfg`. Bare `except` swallows the AttributeError; threshold config is dead.

### Fix
Replace `app.config` with the canonical `app.cli._cfg` access, preserving the existing `tui.json.collapse_threshold` config key path:
```python
cli = getattr(app, "cli", None) if app else None
cfg = (getattr(cli, "_cfg", None) or {}) if cli else {}
threshold = int((cfg.get("tui") or {}).get("json", {}).get("collapse_threshold", _DEFAULT_COLLAPSE_THRESHOLD))
```
The surrounding `try/except Exception` block stays unchanged; it catches any `AttributeError` or `ValueError` from the key traversal and returns `_DEFAULT_COLLAPSE_THRESHOLD`.

### Tests (2)
- `test_h_br_2_reads_cli_cfg_threshold` — mock `app.cli._cfg = {"tui": {"json": {"collapse_threshold": 50}}}`; assert `_get_collapse_threshold(app)` returns `50`.
- `test_h_br_2_default_when_no_cli` — pass `app=None`; assert `_get_collapse_threshold(None)` returns `_DEFAULT_COLLAPSE_THRESHOLD`.

---

## H-BR-3 — `_DEFAULT_LEVEL_STYLE = "default"` (str) in `dict[str, Style]`

### Problem
`body_renderers/browser_console.py:33`. Type contract violated; future `Style(...)` composition breaks.

### Fix
```python
_DEFAULT_LEVEL_STYLE: Style = Style()
```

### Tests (1)
- `test_h_br_3_default_level_style_is_style_instance` — import `_DEFAULT_LEVEL_STYLE` from `browser_console`; assert `isinstance(_DEFAULT_LEVEL_STYLE, Style)` and `not isinstance(_DEFAULT_LEVEL_STYLE, str)`.

---

## M-BR-1..10

| ID | File:line | Fix |
|----|-----------|-----|
| M-BR-1 | `browser_console.py:95` | `SkinColors` has no `surface` or `on_error` field. The `"white"` literal here is badge text on `c.error` background — intentional high-contrast styling. Add `# il-tok-1-exempt: high-contrast badge text on error-colored background; skin-independent` to suppress the lint gate. Do **not** replace with a non-existent `colors.*` field. |
| M-BR-2 | `browser_snapshot.py:46` | The `il-tok-1-exempt` comment already exists with rationale "a11y tree landmark role label; semantic cyan for accessibility output". Widen the rationale to include "skin-independent": change it to `# il-tok-1-exempt: a11y tree landmark role label; semantic cyan for accessibility output; skin-independent`. No token substitution needed — the intent is explicitly semantic and out-of-palette. |
| M-BR-3 | `browser_snapshot.py:148` | Add `# il-glyph-exempt: literal URL marker emoji`. |
| M-BR-4 | `browser_navigate.py:155-157` | `verb` is past-tense ("Clicked", "Typed") so `verb.lower()` produces "Failed to clicked" — grammatically wrong. Derive the infinitive from `tool_name` (already the stripped bare tok at this call site): `action = tool_name.replace("browser_", "")` gives "click", "type", "scroll", "press". Replace both error strings: `f"\n  Failed to {action} {label}: {error_detail}"` and `f"\n  Failed to {action} {label}"`. Add `action = tool_name.replace("browser_", "")` on line 135 (after `verb` is set). |
| M-BR-5 | `shell.py:13,48` | `BodyRenderer.colors` is a property that always returns a `SkinColors` (falls back to `SkinColors._fallback()` when no app). The branch is dead. Fix: change line 48 to `error_color = self.colors.error` and delete the `_ERROR_FG_FALLBACK` constant at line 13. |
| M-BR-6 | `search.py:128,179,189,198` | `_parse_web_hit` / `_parse_extract_hit` accept `link_color` but the call sites at lines 179 and 189 (inside `_parse_search_json`) always use the fallback constant. The color needs to flow from `SearchRenderer.build()`. Fix: add `link_color: str = _LINK_COLOR_FALLBACK` param to `_parse_search_json` (line 128) and `_parse_search_output` (line 198); propagate to the `_parse_web_hit` / `_parse_extract_hit` call sites at 179/189. In `SearchRenderer.build()` (line 464), pass `link_color=self.colors.accent` to `_parse_search_output(raw, link_color=self.colors.accent)`. Same for the other three `_parse_search_output` call sites in the renderer (lines 524, 554, 574). |
| M-BR-7 | `json.py:33-34` | `{{{{` in an f-string renders as `{{` (two braces). The intended visual is `{ 3 keys · ... }` (single brace). Fix: change `{{{{ {n} keys` → `{{ {n} keys` (one pair of `{{` for a single literal `{`). After fix the line reads: `t = RichText(f"{{ {n} keys · {chars_k}k chars collapsed · ")`. |
| M-BR-8 | `log.py:81-128` | Cache the `_TS_RE.match` result for every line from the first pass into a list, then reuse that list in the main pass to avoid running the regex twice. Concretely: replace the `for raw_line in raw.splitlines()` first-pass loop body with `ts_matches = [_TS_RE.match(ln.strip()) for ln in raw.splitlines()]`; find `first_ts_dt` by scanning `ts_matches`; in the main pass iterate `zip(raw.splitlines(), ts_matches)` so `_TS_RE` is called exactly once per line. The two logical passes (find-first-ts, then render) remain; only the regex evaluation is memoised. |
| M-BR-9 | `__init__.py:238` | Add `exc_info=True` to the `_log.debug` call on line 238 for the unhashable category fallback: `_log.debug("pick_renderer: unhashable category %r; falling back to linear walk", payload.category, exc_info=True)`. |
| M-BR-10 | `diff.py:340` | `_svc_theme = getattr(self.app, "_svc_theme", None); if _svc_theme: _svc_theme.copy_text_with_hint(...)`. |

**Tests (10):** one per fix —
- M-BR-1: assert `il-tok-1-exempt` comment is present on the `Style(color="white", ...)` line in `browser_console.py`.
- M-BR-2: assert `browser_snapshot.py:46` comment contains `"skin-independent"`.
- M-BR-3: assert `browser_snapshot.py:148` comment contains `"il-glyph-exempt"`.
- M-BR-4: `BrowserNavigateRenderer._build_action` on a failed browser_type payload; assert error message contains `"Failed to type"` not `"Failed to click"`.
- M-BR-5: assert `ShellOutputRenderer` module has no `_ERROR_FG_FALLBACK` name; assert `_build_body` with stderr produces output using `SkinColors._fallback().error`.
- M-BR-6: construct `SearchRenderer` with a payload containing `{"data": {"web": [{"title": "t", "url": "u"}]}}` and a stub `SkinColors(accent="#aabbcc", ...)`; call `build()`; assert the returned `Text` contains `"#aabbcc"` in its style spans (verifying accent flows through to `_build_web_hit_text`).
- M-BR-7: `_build_summary_text({"a": 1}, "x" * 1000)` returns a `RichText` whose `plain` starts with `"{ "` (one opening brace), not `"{{ "`.
- M-BR-8: `LogRenderer._build_body_with_counts` on a 3-line log; assert `_TS_RE.match` is called exactly 3 times total (mock the regex).
- M-BR-9: assert `exc_info=True` is in the `_log.debug` call (AST or source-text check on `__init__.py`).
- M-BR-10: `_HunkHeader.action_copy_hunk` with `self.app` missing `_svc_theme`; assert no `AttributeError` raised.

---

## L-BR-1..7

- L-BR-1 `hermes_cli/tui/execute_code_block.py:14` — remove unused `import time`. Note: this file is **not** under `body_renderers/`; it lives at `hermes_cli/tui/execute_code_block.py`. Line 14 is `import time` which is imported but never used in that module.
- L-BR-2 `log.py:47` — add `# il-glyph-exempt: pre-DSR literal` on the `kind_icon` line: `kind_icon: ClassVar[str] = "📋"  # il-glyph-exempt: pre-DSR literal`.
- L-BR-3 `shell.py:34` — remove unused `build_rule, glyph` imports from inside `_build_body`. `glyph` is never used in `shell.py`. `build_rule` is re-imported at line 62 inside `build()` so the line 34 import is dead. Delete the entire `from hermes_cli.tui.body_renderers._grammar import build_rule, glyph` line at line 34.
- L-BR-4 `code.py:76-77` — when `fence_lang` is empty and `_detect_lang_from_path` returns `""`, the code falls back to `lexer = "text"`. Use `Syntax.guess_lexer(code, default="text")` as the fallback instead of the hardcoded `"text"` string: `lexer = Syntax.guess_lexer(code, default="text") if code.strip() else "text"`. This keeps the logic in one place without introducing a separate whitelist map.
- L-BR-5 `json.py:44-83` — the file defines `_JsonCollapseWidget` twice: once as a plain class (lines 44-60) and again as a `Widget` subclass inside `try/except ImportError` (lines 63-83). Textual is a hard dep; the plain-class fallback is dead. Delete the plain-class definition at lines 44-60, unwrap the `try/except ImportError` block (keep only the `Widget` subclass body), and remove the `except ImportError: pass` clause at line 82-83.
- L-BR-6 `empty.py:45` — same as H-BR-1 (covered by the H-BR-1 fix).
- L-BR-7 `table.py:111-112` — `TableRenderer.can_render` already gates on `cls_result.kind == ResultKind.TABLE` (line 89), so non-table kinds are never routed here by `pick_renderer`. The internal `FallbackRenderer` fallback at lines 111-112 handles the case where the classifier assigned TABLE kind but the payload text fails `_looks_like_table`. Add a comment documenting this is intentional: `# Classifier assigned TABLE kind but payload does not look like tabular data; degrade gracefully.` No upstream `pick_renderer` guard is needed. Remove the L-BR-7 test for `pick_renderer` routing — instead assert that `TableRenderer.build()` on a non-table payload returns a `FallbackRenderer`-equivalent renderable (i.e. `isinstance(result, Text) and not isinstance(result, Table)`).

**Tests (5):** assert import absence (L-BR-1, L-BR-3), il-glyph token present on `📋` class attr (L-BR-2), unknown-fence content produces a renderable via `Syntax.guess_lexer` not `"text"` literal (L-BR-4), and `TableRenderer.build()` on non-table content returns a non-`Table` renderable (L-BR-7).

---

## Implementation order

1. H-BR-1, H-BR-2, H-BR-3 — independent files, do first.
2. M-BR-1..3 — `browser_*` cluster.
3. M-BR-4..10 — small, independent.
4. L-BR-1..7 — batch.

---

## Test file layout

```python
class TestHBR1EmptyStateElapsed: ...      # 3
class TestHBR2JsonCollapseThreshold: ...  # 2
class TestHBR3BrowserConsoleStyle: ...    # 1
class TestMBRSkinBypass: ...              # 4
class TestMBRRendererCorrectness: ...     # 6
class TestLBRPolish: ...                  # 5
# Total: 21 grouped + 3 standalone = 24
```
