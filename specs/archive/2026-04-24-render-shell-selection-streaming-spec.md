# Shell · Selection · Streaming · Truncation — Renderer Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** R-S1, R-S2, R-F1, R-E1, R-E2, R-X1, R-X2, R-X3, R-P1, R-P2, R-P3, R-G5
**Test file:** `tests/tui/test_render_shell_selection_streaming.py`
**Estimated tests:** 35
**Depends on:** `render-visual-grammar-spec` (uses `SkinColors`, `build_rule`, `build_path_header`).

---

## Summary

Four loosely related concerns, packaged so each piece is small and verifiable:

1. **Shell / Empty / Fallback cosmetics** — CWD rule, exit+stderr in body, fallback footer,
   empty-state as a diagnostic.
2. **Streaming → final continuity** — don't reformat streamed content without warning; teach the
   streaming search and diff renderers to emit the same layout their post-hoc counterparts do.
3. **`pick_renderer` selection logic** — drop unconditional SHELL override; add low-confidence
   disclosure; reorder registry by specificity.
4. **Universal truncation contract (R-G5)** — one line, one wording, emitted by every renderer that
   hides content.

---

## R-S1 — ShellOutputRenderer: CWD rule, not trailing footer

### Problem

`shell.py:38-43` appends `cwd: {cwd}` at the end of the body. Easy to miss, unrelated to output
flow, and the same information exists in the ToolPanel header breadcrumb.

### Fix

Remove the body-level CWD emit from `ShellOutputRenderer.build()`. `refresh_incremental` already
never writes CWD — no change needed there (test is a regression guard). Keep `strip_cwd` unchanged.

If the ToolPanel header breadcrumb is somehow unavailable for a given tool, emit a single leading
rule line via `build_rule(f"cwd: {cwd}")` before the body — never a trailing line.

Strategy: `ShellOutputRenderer` accepts a `header_breadcrumb_available: bool` that `pick_renderer`
fills via `getattr(payload, "header_has_cwd", False)`. Default False → emit the leading rule.
Default True → no CWD in body.

**`ToolPayload` change required:** Add `header_has_cwd: bool = False` to the frozen dataclass
(frozen dataclasses allow new fields with defaults). `ToolRenderingService` sets it to `True` when
the panel header's breadcrumb includes CWD. `pick_renderer` reads it via
`getattr(payload, "header_has_cwd", False)` — safe even before the field lands.

### Tests (3)

- `test_shell_no_trailing_cwd_when_header_has_it` — `payload.header_has_cwd=True` → rendered text does not contain `"cwd:"`.
- `test_shell_leading_cwd_rule_when_absent` — `header_has_cwd=False, cwd="/a"` → first line is `"── cwd: /a ──"`.
- `test_shell_refresh_incremental_no_cwd_emit` — regression guard: `refresh_incremental("line\n")` never writes a `"cwd:"` string (was never present; test prevents future regressions).

---

## R-S2 — ShellOutputRenderer: exit code and stderr in body

### Problem

`ShellOutputRenderer` only consumes `payload.output_raw`. `stderr_raw` and `exit_code` (declared at
`tool_payload.py:39-40`) are ignored. Failed commands look identical to successful ones inside the
body.

### Fix

Append after the stdout body:

- If `exit_code not in (None, 0)`: emit a rule `build_rule(f"exit {exit_code}", colors=self.colors)`
  with the label span coloured `Style(color=self.colors.error)`.
- If `stderr_raw`: emit each stderr line prefixed with a 2-col gutter `"! "` in `colors.error`:
  ```
  !  Traceback (most recent call last):
  !    File "foo.py", line 12, in bar
  ```
  `"! "` not copyable (meta `{"copyable": False}`, same contract as DiffRenderer gutter).

Exit 0 with stderr: stderr still emitted (shells often write warnings to stderr even on success).

### Tests (4)

- `test_exit_zero_no_rule` — `exit_code=0, stderr=None` → no `"exit"` rule line.
- `test_exit_nonzero_rule_present` — `exit_code=1` → rule line containing `"exit 1"`.
- `test_exit_rule_uses_error_color` — the `"exit 1"` span has `Style(color=colors.error)`.
- `test_stderr_gutter` — stderr `"boom"` → line starts with `"! "` + `"boom"`. `exit_code=0` to confirm stderr renders regardless.

---

## R-F1 — FallbackRenderer: footer when classification uncertain

### Problem

`fallback.py` output is indistinguishable from `ShellOutputRenderer` minus CWD. User can't tell
whether the system understood the tool output or gave up.

### Fix

At the end of `build()` only (not `build_widget()` — the base `build_widget()` calls `build()`,
so adding footer in both would double-emit), if `self.cls_result.confidence < 0.5` or
`self.cls_result.kind == ResultKind.TEXT`, append a single dim footer line:

```
── unclassified · plain text ──
```

(uses `build_rule("unclassified · plain text")`). Suppressed when confidence ≥ 0.5 and kind is
anything other than `TEXT` (in which case FallbackRenderer was selected for non-confidence reasons).

### Tests (3)

- `test_low_confidence_shows_footer` — `confidence=0.3` → last rendered line contains `"unclassified"`.
- `test_text_kind_shows_footer` — `kind=TEXT, confidence=0.9` → footer still shown.
- `test_high_confidence_non_text_no_footer` — construct `FallbackRenderer` directly with `confidence=0.9, kind=ResultKind.SEARCH` (bypassing `pick_renderer`, which would never select FallbackRenderer in this case) → `build()` output does not contain `"unclassified"`. Tests the condition logic in isolation.

---

## R-E1 / R-E2 — EmptyStateRenderer: diagnostic line, consistent copy

### Problem

`empty.py` — partial sentence case: SHELL/CODE use `"(no output)"` and AGENT/MCP use `"(no result)"` (parens, lowercase); no exit or duration context.

### Fix

1. Update the existing `_get_empty_message` map (already in place from Audit 2 B10) — change only the two inconsistent entries:

   ```python
   {
       ToolCategory.SHELL:  "No output",   # was "(no output)"
       ToolCategory.SEARCH: "No matches",  # unchanged
       ToolCategory.FILE:   "Empty file",  # unchanged
       ToolCategory.WEB:    "No content",  # unchanged
       ToolCategory.CODE:   "No output",   # was "(no output)"
       ToolCategory.AGENT:  "No result",   # was "(no result)"
       ToolCategory.MCP:    "No result",   # was "(no result)"
   }
   ```

2. Extract a `_build_message(self) -> str` private helper that returns the full string (with
   diagnostic suffix). Both `build()` and `build_widget()` call `_build_message()` — the current
   `build_widget()` override constructs `Static(msg)` directly (bypasses `build()`), so both must
   be updated to use the shared helper.
   Suffix: `f"{msg} · {elapsed:.2f}s · exit {exit_code}"` using `colors.muted`. When
   `exit_code is None`, drop the exit suffix; when `elapsed is None`, drop the elapsed suffix.
   `elapsed` comes from `payload.finished_at - payload.started_at` when both are non-zero;
   `exit_code` from `payload.exit_code`.

3. Widget body is a single-line `Static`, same as today but with the longer text.

### Tests (4)

- `test_empty_text_sentence_case` — `SHELL` payload → output is `"No output"` not `"(no output)"`.
- `test_empty_diagnostic_suffix_full` — `exit_code=0, elapsed=0.34, category=SEARCH` → output ends with `"No matches · 0.34s · exit 0"`.
- `test_empty_diagnostic_partial` — `exit_code=None, elapsed=0.5` → `"No output · 0.50s"` (no exit).
- `test_empty_category_fallback` — unknown category → `"No output"`.

---

## R-X1 — Streaming → final continuity: skip or notify reformat

### Problem

`body_renderers/streaming.py` `ShellRenderer.finalize`, `CodeRenderer.finalize`,
`FileRenderer.finalize` swap plain ANSI for a full Monokai `Syntax` block on completion. User
watches lines stream, then the entire panel changes colour scheme and background.

### Fix

1. **Detect already-ANSI stream**: if `all_plain` contains any ESC `\x1b[` sequences, skip the
   Syntax swap and keep the streamed Text. (Tool emitted its own formatting; double-formatting
   destroys it.)
2. **When swap still happens**: emit a 1-line leading notice via `build_rule` BEFORE the Syntax
   block:
   ```
   ── ↻ rendered as json ──
   ```
   Uses the same `colors.muted` as elsewhere, same theme as streaming path (via the grammar's
   skin-driven `syntax_theme`, killed the Monokai hard-code already in the code-json-table-log spec
   — this spec depends on that landing first).
3. **Config gate**: `tui.render.swap_on_complete` (default `true`). When `false`, streaming output is
   never replaced with a Syntax block — even on completion.

**Colors and config access in streaming renderers:** `StreamingBodyRenderer` instances are stateless
singletons with no `app` reference. To access `SkinColors` and config in `finalize()`:
- The call site (`ToolRenderingService._maybe_swap_renderer`) already accepts `**kwargs`; it must
  pass `app=self.app` when calling `renderer.finalize(all_plain, app=self.app)`.
- `finalize()` reads `colors = SkinColors.from_app(kwargs.get("app"))` (falls back to
  `SkinColors.default()` when absent).
- Config: `app.config.get("tui", {}).get("render", {}).get("swap_on_complete", True)` — guard with
  `app is not None`.

### Tests (4)

- `test_stream_with_ansi_no_swap` — `all_plain` contains `"\x1b[31mfoo"` → `finalize(all_plain, app=None)` returns None (keep streamed).
- `test_stream_no_ansi_has_notice` — plain JSON stream → `finalize(all_plain, app=None)` produces a renderable whose first line contains `"↻ rendered as json"`.
- `test_config_disables_swap` — pass mock `app` with `config={"tui": {"render": {"swap_on_complete": False}}}` → `finalize` returns None.
- `test_file_renderer_rule_before_syntax` — `FileRenderer.finalize` for a rehighlight → same leading rule before the `Syntax`. (`test_finalize_respects_skin_theme` is covered by the code-json-table-log spec.)

---

## R-X2 — Streaming SearchRenderer emits path headers

### Problem

`_LegacySearchRenderer` in `streaming.py` streams per-line ANSI. Post-hoc `SearchRenderer`
regroups into `▸ path · N hits` headers. Visual language jumps on completion.

### Fix

Give `_LegacySearchRenderer` a `_last_emitted_path: str | None = None`. In
`render_stream_line(raw, plain)`, before writing the content line:

1. Try to parse a rg-style path prefix via `re.match(r"^([^:]+):(\d+):", plain)`.
2. If path changed vs `_last_emitted_path`: emit `build_path_header(path, right_meta="", colors=None)` — hit count unknown at stream time; `right_meta=""` suppresses the `· N` suffix (already the default).
3. Update `_last_emitted_path`.

Colors: streaming renderers have no `app`; pass `colors=None` to `build_path_header()` to use
`SkinColors.default()` (same default path as the grammar builder already follows).

The post-hoc `SearchRenderer` layout becomes a strict superset — headers exist in both, only the
`N hits` count + virtual-scrolling differ.

### Tests (3)

- `test_stream_emits_header_on_path_change` — emit `"foo.py:1:x"` then `"bar.py:1:y"` → two `build_path_header` lines.
- `test_stream_no_duplicate_header` — emit `"foo.py:1:x"` then `"foo.py:2:y"` → one header line, two hit lines.
- `test_stream_header_matches_posthoc_format` — stream-emitted header and post-hoc header for the same path render equal plain text (minus the `· N hits` tail).

---

## R-X3 — Streaming diff: same +/- gutter during stream

### Problem

Streaming path uses `FileRenderer.render_diff_line` which styles only header paths. Streamed diff
lines are plain `+` / `-`. Post-hoc DiffRenderer replaces them with gutter-styled, word-diffed,
background-tinted lines.

### Fix

Extend `FileRenderer.render_diff_line` to:

1. Detect line kind (header, hunk header, `+`, `-`, context) by first character.
2. Apply the same 2-col fixed gutter (`"+ "` / `"- "` / `"  "`) with the same skin colours as the
   post-hoc diff (R-D5): `colors.success` for `+`, `colors.error` for `-`, `colors.muted` for context.
3. Apply the same skin-derived bg tints (`diff_add_bg` / `diff_del_bg`) to the full line.

Do NOT run word-diff during streaming — it requires both sides of the pair, which the stream doesn't
have in line order. Word-diff is applied post-hoc as before.

Colors: resolve via `SkinColors.from_app(app)` if `app` is passed in `**kwargs` (same pattern as
R-X1 — call site passes `app=self.app`); otherwise `SkinColors.default()`. `FileRenderer` is not a
singleton cache entry so it can store `self._colors = None` and resolve lazily.

### Tests (3)

- `test_stream_diff_add_has_gutter` — `render_diff_line("+added")` → first two visible chars `"+ "`.
- `test_stream_diff_uses_skin_bg` — added line bg is `colors.diff_add_bg`.
- `test_stream_diff_no_word_diff_highlight` — consecutive `"-foo"` then `"+bar"` streamed — neither line carries bold-underline style.

---

## R-P1 — pick_renderer: drop SHELL unconditional override

### Problem

`__init__.py:71` — `if payload.category == SHELL and kind != EMPTY: return ShellOutputRenderer`.
A `bash -c "git diff"` returns kind=DIFF but renders plain. `rg --json` likewise.

### Fix

Replace the unconditional override with a confidence+kind gate:

```python
# Rule 1 (was SHELL override): SHELL category → ShellOutputRenderer unless specialized or EMPTY.
# TEXT kind always goes to ShellOutputRenderer (shell tools emit plain text by design).
# Non-TEXT, high-confidence (≥0.8) → fall through to specialized REGISTRY.
if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
    if cls_result.kind == ResultKind.TEXT or cls_result.confidence < 0.8:
        return ShellOutputRenderer
```

High-confidence (`>= 0.8`) non-TEXT classification of shell output as DIFF/JSON/SEARCH/etc. still
picks the specialized renderer.

### Behavior table

| Category | Kind | Confidence | Picked |
|---|---|---|---|
| SHELL | TEXT | any | ShellOutputRenderer (TEXT always stays) |
| SHELL | DIFF | 0.9 | DiffRenderer ✓ new behaviour |
| SHELL | DIFF | 0.7 | ShellOutputRenderer (low confidence wins) |
| SHELL | EMPTY | any | EmptyStateRenderer |
| FILE | CODE | 0.9 | CodeRenderer (unchanged) |

### Tests (4)

- `test_shell_high_conf_diff_uses_diff_renderer` — SHELL + DIFF + 0.9 → DiffRenderer.
- `test_shell_low_conf_diff_uses_shell` — SHELL + DIFF + 0.7 → ShellOutputRenderer.
- `test_non_shell_category_unchanged` — FILE + CODE + 0.9 → CodeRenderer.
- `test_shell_empty_still_empty_state` — SHELL + EMPTY → EmptyStateRenderer.

---

## R-P2 — Low-confidence disclosure

### Problem

A 0.65-confidence SEARCH result falls silently to FallbackRenderer. User can't tell whether the
classifier was uncertain or the data really didn't match.

### Fix

In `pick_renderer`, lower the Rule 2 threshold from `> 0.7` to `> 0.5` and stamp a disclosure flag
on the `ClassificationResult` for the 0.5–0.7 band:

```python
# Rule 2: confidence > 0.5 AND non-TEXT/EMPTY → try specialized renderer.
# 0.5–0.7 band: stamp disclosure flag so renderer can prepend the notice.
if cls_result.confidence > 0.5 and cls_result.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
    if cls_result.confidence < 0.7:
        # ClassificationResult is frozen=True; object.__setattr__ bypasses the freeze
        # (standard Python technique for frozen dataclasses — no metaclass workaround needed)
        object.__setattr__(cls_result, "_low_confidence_disclosed", True)
    for r in REGISTRY:
        if r.can_render(cls_result, payload):
            return r

# Rule 3: TEXT, low-confidence (≤0.5), or no match → FallbackRenderer
return FallbackRenderer
```

No duplicate REGISTRY loop — the flag is stamped inline before the same loop. Each specialized
renderer checks `getattr(self.cls_result, "_low_confidence_disclosed", False)` in `build()` and
prepends a single dim header via `build_rule`:

```
── detected: search · low confidence ──
```

Category names are fetched from `ResultKind.name.lower()`.

### Tests (3)

- `test_low_conf_search_picked` — SEARCH + 0.6 → SearchRenderer is returned (not Fallback).
- `test_low_conf_disclosure_header` — SearchRenderer with the flag → first rendered line contains `"low confidence"`.
- `test_high_conf_no_disclosure` — SearchRenderer with confidence 0.9 → no disclosure header.

---

## R-P3 — Registry order by specificity

### Problem

`REGISTRY` today: `SEARCH, DIFF, JSON, TABLE, CODE, LOG, SHELL, EMPTY, FALLBACK`. `TABLE` before
`CODE` means a classifier mis-identification lets pipe-heavy code lose to tables.

### Fix

Reorder to specificity-of-evidence: `DIFF, JSON, SEARCH, TABLE, CODE, LOG, SHELL, EMPTY, FALLBACK`.
Each `can_render` is single-kind anyway, so the order matters only under classifier error — but the
new order makes the wrong call land on CODE, not TABLE.

Also update the module docstring in `body_renderers/__init__.py` to reflect the new order (it
currently documents the old `SEARCH, DIFF, JSON, ...` sequence).

### Tests (1)

- `test_registry_order` — `REGISTRY` equals the exact list above.

---

## R-G5 — Universal truncation contract

### Problem

DiffRenderer hides hunks silently; JsonRenderer renders 50K lines; SearchRenderer silently switches
widget when hit_count > 100. Users develop quiet distrust.

### Fix

Single helper in `_grammar.py`:

```python
def truncation_footer(
    *, hidden_n: int, unit: str = "lines", action: str = "expand",
    colors: "SkinColors | None" = None,
) -> "Text":
    """'── 47 lines hidden · expand ──' — single wording, dim muted."""
    label = f"{hidden_n} {unit} hidden · {action}"
    return build_rule(label, colors=colors)
```

`colors=None` falls back to `SkinColors.default()` via the same path as `build_rule`. Callers that
have `self.colors` should pass it; callers without (streaming path) may pass `None`.

Every renderer that hides or elides emits this at the end of the hidden region:

- DiffRenderer: after each collapsed hunk (R-D1 already uses similar — standardise to this helper).
- JsonRenderer: when collapse is active (R-J3).
- SearchRenderer: **deferred** — `build_widget()` uses `VirtualSearchList` for >100 hits and
  `CopyableRichLog` (via `super().build_widget()`) for ≤100 hits. When ≤100 hits are rendered, no
  truncation exists. SearchRenderer truncation footer belongs in a future VirtualSearchList
  header-widget addition; it is out of scope here.
- CodeRenderer when a file exceeds `max_lines` threshold (not used today but reserve for future).

Policy test: grep for inline `"hidden"` / `"collapsed"` strings in renderer modules **other than
SearchRenderer**; they must either call `truncation_footer` or appear on a line that imports from
`_grammar`.

### Tests (3)

- `test_truncation_footer_wording` — `truncation_footer(hidden_n=47).plain` equals `"── 47 lines hidden · expand ──"`. (`colors=None` uses default; `.plain` strips styles.)
- `test_truncation_footer_muted_style` — construct `colors = SkinColors(muted="#aabbcc", ...)` and pass it; assert `"#aabbcc" in str(result._spans[0].style.color)` (use `in` not `==` — Rich Color `__str__` returns full repr, not bare hex).
- `test_all_renderers_use_helper` — grep policy: renderer files that emit a truncation-like message contain a `truncation_footer` call.

---

## Implementation order

1. **R-P3** — registry reorder; trivial; no test interactions.
2. **R-P1** — SHELL override relaxation; unlocks high-confidence specialized picks.
3. **R-P2** — low-confidence disclosure; needs the renderer classes to read the flag.
4. **R-S1 / R-S2** — shell body changes; independent.
5. **R-F1 / R-E1 / R-E2** — fallback/empty cosmetics; independent.
6. **R-X1 / R-X2 / R-X3** — streaming continuity; needs grammar helpers from the visual-grammar spec.
7. **R-G5** — truncation helper; extract and rewire call sites.

---

## Test file layout

```python
# tests/tui/test_render_shell_selection_streaming.py

class TestShellCwd: ...              # 3  (R-S1)
class TestShellExitAndStderr: ...    # 4  (R-S2; test_stderr_success_still_emitted merged into test_stderr_gutter)
class TestFallbackFooter: ...        # 3  (R-F1)
class TestEmptyState: ...            # 4  (R-E1/R-E2)
class TestStreamingSwap: ...         # 4  (R-X1; test_finalize_respects_skin_theme covered by code-json-table-log spec)
class TestStreamingSearchHeaders: ...# 3  (R-X2)
class TestStreamingDiffGutter: ...   # 3  (R-X3)
class TestPickRendererShell: ...     # 4  (R-P1)
class TestPickRendererLowConf: ...   # 3  (R-P2)
class TestRegistryOrder: ...         # 1  (R-P3)
class TestTruncationFooter: ...      # 3  (R-G5)
# Total: 35 tests
```

All pure-unit: streaming renderers are plain Python classes; no run_test or async needed. Post-hoc
renderers tested by constructing with a `ToolPayload` + `ClassificationResult` directly.
