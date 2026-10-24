# Tool Call System — R3-VOCAB Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** R3 audit Cat. 7A (vocabulary leaks in `_header.py`) + Cat. 6 (exception-handling sweep in `services/tools.py`)
**Source audit:** `2026-04-25-tool-call-system-audit-round3.md` §7 + §6
**Test file:** `tests/tui/test_r3_vocab.py`
**Estimated tests:** 15

---

## Summary

Two cleanup workstreams, both mechanical, both unblocked. **VOCAB-1** centralizes the seven hardcoded hex fallbacks in `tool_blocks/_header.py` behind `SkinColors`, adding two missing tokens (`icon_dim`, `separator_dim`) so every skin can reach every color the header paints. **VOCAB-2** brings `services/tools.py` into compliance with the project rule that every `except` re-raises, logs with `exc_info=True`, or carries an explicit comment justifying the swallow — six bare-pass swallows become `logger.debug(..., exc_info=True)`, and eight value-coalesce blocks either drop their unnecessary try/except (when the wrapped call is total) or gain a narrowed exception type plus an inline justification.

Out of scope and explicitly deferred: `_DROP_ORDER` per-tier policy (audit Cat. 2A) and `BodyPane.__init__` initial `phase=STREAMING` choice (audit Cat. 3B). Both are real but neither is a vocabulary concern; both deserve a separate decision pass. R3-NESTED (Cat. 4 — parent→child density propagation) is queued behind a design call and is not folded here.

---

## VOCAB-1 — Centralize hex fallbacks in `SkinColors`

### Problem

`tool_blocks/_header.py` paints the header tail with seven inline hex literals that bypass `SkinColors`. Concept §4 declares `SkinColors + _grammar` the **alphabet**: every renderer, chip, and footer must pull from it. Inline hexes are vocabulary that no skin can reshape.

| File:line | Current literal | Used for |
|-----------|-----------------|----------|
| `_header.py:277` | `icon_dim = "#6e6e6e"` | spinner pulse low end |
| `_header.py:329` | `get_css_variables().get(_ek_var, "#ef4444")` | error-kind chip fallback (inside outer try/except) |
| `_header.py:368` | `style="dim #444444"` | chevron-slot separator (no-affordances branch only) |
| `_header.py:375` | `getattr(self, "_focused_gutter_color", "#5f87d7")` | flash accent fallback |
| `_header.py:396,398` | `"#FFA726"` | stderr-warn fallback (inside try/except for `get_css_variables()`) |
| `_header.py:431` | `style="dim #555555"` | meta separator |

The error and warn fallbacks duplicate values that `SkinColors.error` / `SkinColors.warning` already resolve with full skin-author reach. The two separators (`#444444`, `#555555`) and the spinner low-end (`#6e6e6e`) have no token at all and must be added.

**Excluded from this list:** the literal `"red"` at `_header.py:380` (the `except` branch around `status-error-color`). It is a Rich named color, not a hex literal, and is the deepest-fallback for an already skinnable path (the `dict.get("status-error-color", "red")` at L379 already resolves through `SkinColors.error` via skin override of `status-error-color`). Replacing it adds no skin reach. Out of scope for VOCAB-1.

### Fix

**Step 1.** Extend `body_renderers/_grammar.py::SkinColors` with two fields and matching defaults. Update `from_app` to read them from CSS vars `icon-dim` and `separator-dim`.

```python
@dataclass(frozen=True)
class SkinColors:
    accent:        str
    muted:         str
    success:       str
    error:         str
    warning:       str
    info:          str
    icon_dim:      str  # NEW — spinner low-end / dimmed tool icon
    separator_dim: str  # NEW — header tail separators (chevron slot, meta sep)
    diff_add_bg:   str
    diff_del_bg:   str
    syntax_theme:  str
    syntax_scheme: str

    @classmethod
    def default(cls) -> "SkinColors":
        return cls(
            accent="#0178D4",
            muted="#888888",
            success="#4CAF50",
            error="#E06C75",
            warning="#FEA62B",
            info="#58A6FF",
            icon_dim="#6e6e6e",        # NEW
            separator_dim="#444444",   # NEW
            diff_add_bg="#0e2a16",
            diff_del_bg="#2a0e0e",
            syntax_theme="ansi_dark",
            syntax_scheme="hermes",
        )
```

In `from_app` add the two `_get` calls and pass them to `cls(...)` in field order:

```python
icon_dim     = _get("icon-dim",      d.icon_dim)
separator_dim = _get("separator-dim", d.separator_dim)
return cls(
    accent=accent, muted=muted, success=success, error=error,
    warning=warning, info=info,
    icon_dim=icon_dim, separator_dim=separator_dim,
    diff_add_bg=diff_add_bg, diff_del_bg=diff_del_bg,
    syntax_theme=syntax_theme, syntax_scheme=syntax_scheme,
)
```

`_get` already runs `_hex_re` validation (line 75) and falls back when the var is missing or non-hex; the new fields inherit that path automatically.

**Step 2.** Add a lazy helper to `ToolHeader` so every render reuses the same resolved `SkinColors` for the lifetime of the widget. App context is required, so resolve at first use, not in `__init__` (header is built before mount).

```python
# in ToolHeader
def _colors(self) -> "SkinColors":
    cached = getattr(self, "_skin_colors_cache", None)
    if cached is not None:
        return cached
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    try:
        c = SkinColors.from_app(self.app)
    except Exception:
        # Same recovery surface as `_resolve_max_header_gap` in this module
        # (which catches a redundant `(LookupError, ValueError, TypeError,
        # Exception)` tuple). The deliberate simplification: catch base
        # `Exception` only, since `NoActiveAppError` lives at the private
        # `textual._context.NoActiveAppError` and importing it is brittle.
        # All recovery paths produce `SkinColors.default()`.
        c = SkinColors.default()
    self._skin_colors_cache = c
    return c
```

**Step 3.** Replace each inline literal at the seven sites. For sites L329 and L396/398 the **surrounding try/except is preserved** — it wraps `self.app.get_css_variables()` (which raises pre-mount) plus, at L329, the `_error_kind_display` and `get_tool_icon_mode` imports. Only the trailing literal in the `dict.get(..., literal)` call changes.

```python
# L277 — spinner low-end
icon_dim = self._colors().icon_dim

# L329 — full preserved block. Only `_ek_hex` literal changes (see ▶).
try:
    from hermes_cli.tui.tool_result_parse import _error_kind_display  # unchanged
    from agent.display import get_tool_icon_mode                      # unchanged
    _ek_icon, _, _ek_var = _error_kind_display(                       # unchanged
        self._error_kind, "", get_tool_icon_mode()
    )
    _ek_hex = self.app.get_css_variables().get(_ek_var, self._colors().error)  # ▶
    tail_segments.append(("hero",
        Text(f"  {_ek_icon} {self._primary_hero}",
             style=f"bold {_ek_hex}")))                                # unchanged
except Exception:                                                     # unchanged
    tail_segments.append(("hero",
        Text(f"  {self._primary_hero}", style="bold red")))           # unchanged

# L368 — no-affordances chevron slot ONLY (the affordance branch at L365
# uses `style="dim"` with no color literal and is unchanged)
tail_segments.append(
    ("chevron",
     Text(f"  {GLYPH_META_SEP}",
          style=f"dim {self._colors().separator_dim}"))
)

# L375 — flash accent fallback. Original semantics: literal "#5f87d7" only when
# the attribute is missing. New semantics: skin accent when missing, None, OR
# empty string. The empty-string case is theoretical — `_refresh_gutter_color`
# at L186 always assigns `_GUTTER_FALLBACK` when both CSS vars are absent —
# but the change is intentional: any non-truthy value should yield a skinnable
# fallback rather than paint the literal `#5f87d7`.
accent_color = getattr(self, "_focused_gutter_color", None) or self._colors().accent

# L396/398 — keep outer try/except (wraps get_css_variables); replace both
# literals (the `dict.get` fallback and the `except` branch).
try:
    warn_color = self.app.get_css_variables().get(
        "status-warn-color", self._colors().warning
    )
except Exception:
    # Matches the file-wide pattern: `widget.app.get_css_variables()` can
    # raise NoActiveAppError pre-mount; recover with skin warning.
    warn_color = self._colors().warning

# L431 — meta separator
_sep = Text(
    f" {_glyph(GLYPH_META_SEP)} ",
    style=f"dim {self._colors().separator_dim}",
)
```

**Step 4.** No skin-loader change required. New CSS vars `icon-dim` and `separator-dim` flow through the existing `x-hermes.vars` passthrough at `skin_engine.py:1701` (loop body L1702-1704 forwards every key/value pair). The allowlist at `skin_engine.py:1437` (`_X_HERMES_ALLOWED_KEYS`) gates the **top-level keys** under `x-hermes` (`vars`, `colors`, `semantic`, `component-vars`), not individual var names — adding the two new keys there would be incorrect.

Documentation update (post-merge): add the two new var names to `~/.claude/skills/hermes-skin/skin-reference.md` so skin authors discover them. Bundled skins do not need to set them — the dataclass defaults remain the source of truth when a skin omits them.

### Tests (9)

- `test_skincolors_default_has_icon_dim_and_separator_dim` — both fields present with expected hex defaults
- `test_skincolors_from_app_reads_new_vars` — `app.get_css_variables` returning `{"icon-dim": "#abcdef", "separator-dim": "#123456"}` produces matching field values
- `test_skincolors_from_app_invalid_hex_falls_back` — non-hex input for either new var yields the default (existing `_hex_re` validation path)
- `test_tool_header_colors_cache_lazy` — first `_colors()` call resolves and caches on `_skin_colors_cache`; second call returns the same instance (mock `from_app` and assert call count == 1 across two calls)
- `test_tool_header_colors_no_app_returns_default` — header without mounted app (mock `from_app` to raise) yields `SkinColors.default()`, no exception
- `test_tool_header_chevron_slot_uses_separator_dim` — render with `_has_affordances=False` and a custom skin overriding `separator-dim`; the chevron-slot Text style references the override hex (no `#444444` literal in any span style)
- `test_tool_header_meta_separator_uses_separator_dim` — render with at least two tail segments to force a meta separator; the separator Text style references the override hex (no `#555555` literal)
- `test_tool_header_warn_fallback_uses_skincolors_warning` — render with `status-warn-color` absent in CSS vars and a custom skin warning value; resulting `stderrwarn` Text style references the skin warning, not `#FFA726`. Cover both the dict-get fallback path and the except-branch path (mock `get_css_variables` to raise once).
- `test_tool_header_focus_accent_falls_back_to_skin_accent` — header with `_focused_gutter_color = None` (and a separate parametric case with `""`), custom skin accent; flash render uses skin accent, not `#5f87d7`

---

## VOCAB-2 — Exception-handling sweep on `services/tools.py`

### Problem

`hermes_cli/tui/services/tools.py` has 28 `except Exception` blocks. Spot-verified: 14 already log via `logger.debug/warning/exception(..., exc_info=True)` (compliant); 14 remain non-compliant. The project rule (`.claude/CLAUDE.md` §"Exception handling") requires every swallow to either (a) re-raise, (b) log with `exc_info=True`, or (c) carry an explicit comment.

The 14 non-compliant sites split cleanly into two patterns:

**Pattern A — Bare swallows (best-effort side effects).** These call into DOM / overlay / refresh APIs whose failure is recoverable and silent today. Project rule: must `logger.debug(..., exc_info=True)` instead.

| Line | Operation | Why bare-pass is wrong |
|------|-----------|------------------------|
| `201` | `DrawbrailleOverlay.signal("reasoning")` | overlay races during teardown; no breadcrumb today |
| `219` | `DrawbrailleOverlay.signal("thinking")` | same as above |
| `392` | depth-warning `_Static` mount on ancestor panel | mount can fail on detached ancestors; silent loss |
| `409` | `panel.add_class("--streaming")` | streaming-state CSS class drop is invisible today |
| `418` | `DrawbrailleOverlay.signal("tool")` | same as L201/219 |
| `777` | `header.refresh()` post-arg-wire | refresh failures hide arg redraw bugs |

**Pattern B — Value coalesce (intentional fallback).** These catch broad `Exception` to assign a safe default. Eight sites total.

Five of the eight (`L349`, `L552`, `L762`, `L1001`, `L1130`) wrap `classify_tool(...)` or `_ct(...)`. **`classify_tool` is total** — `tool_category.py:476-478` returns `spec_for(name).category`, and `spec_for` (L435-471) handles every input with sentinel returns (empty/missing name → `ToolCategory.UNKNOWN`; arg/schema misses → `UNKNOWN`; explicit registry → entry). It contains no `raise` paths reachable by the audit's call sites. The `try/except Exception` at these five sites is **dead** — the `except` branch never executes under documented inputs. Fix: **drop the try/except entirely.**

`tool_name` typing per call site:

| Site | `tool_name` source type | `or ""` needed |
|------|--------------------------|-----------------|
| L349 | `str | None` (caller passes raw arg from event) | **yes** |
| L552 | `str` (typed in `set_plan_batch` tuple) | no |
| L762 | `str` (typed parameter) | no |
| L1001 | `str` (typed parameter, same as L552 path) | no |
| L1130 | `str` (typed in `_create_write_fallback`) | no |

Only L349 needs `classify_tool(tool_name or "")`. The other four use `classify_tool(tool_name).value` directly.

**Dead-fallback equivalence (for behavior table below).** The five sites' original `except` branches assigned different fallback literals: `"unknown"` (L349, L552, L762), `view.category` (L1001), `"file_tools"` (L1130). Because `classify_tool` is total under documented inputs, **none of these branches ever executed**. The literals are dead. Specifically:

- L1001's `view.category` was set earlier in the same flow by a `_make_view_category(tool_name)` call (services/tools.py around L837), which itself calls `classify_tool(tool_name).value`. So even if the branch *did* execute, the fallback equals the new direct call.
- L1130's `"file_tools"` does **not** match any `ToolCategory.value` (the registry's value for write/create file tools is `"file"`). It would have produced an inconsistent `_ToolCallRecord.category` if reached. Since the branch is dead, no caller observes it; deletion removes a typo-grade hazard.

A grep gate (in implementation order, step 0) confirms no consumer reads `category == "file_tools"` literal anywhere in the repo before deleting.

The other three sites (`L333`, `L547`, `L915`) catch real exceptions from `query_one`, `json.dumps`, `json.loads` respectively. Fix: **narrow the exception type** + **add a one-line `# vocab-2: <reason>` justification.**

| Line | Call | Real exception types | Fallback |
|------|------|----------------------|----------|
| `333` | `app.query_one(f"#{base_panel_id}")` | `NoMatches` | `panel_id = base_panel_id` |
| `547` | `json.dumps(args, ...)` | `TypeError`, `ValueError` | `preview = ""` |
| `915` | `json.loads(accumulated)` + `int(...)` | `json.JSONDecodeError`, `TypeError`, `ValueError` | skip total update |

Note: L333 `query_one` path is **inverted** — the bare-`except` *expects* `NoMatches` (the panel does **not** already exist) and treats success as the "skip suffix" path. Narrowing must preserve this inversion.

### Fix

**Pattern A** — replace `except Exception: \n pass` with:

```python
except Exception:
    logger.debug("<operation> failed during <context>", exc_info=True)
```

Concrete L201/219/418 example:

```python
try:
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
    self.app.query_one(_DO).signal("reasoning")
except Exception:
    logger.debug("DrawbrailleOverlay.signal('reasoning') failed", exc_info=True)
```

Per-site log message contract:

| Line | Log message |
|------|-------------|
| 201 | `"DrawbrailleOverlay.signal('reasoning') failed"` |
| 219 | `"DrawbrailleOverlay.signal('thinking') failed"` |
| 392 | `"depth-warning _Static mount on ancestor panel failed"` |
| 409 | `"panel.add_class('--streaming') failed"` |
| 418 | `"DrawbrailleOverlay.signal('tool') failed"` |
| 777 | `"header.refresh() post-arg-wire failed"` |

**Pattern B** — three call-out cases, plus five **deletions** for the dead `classify_tool` wrappers.

```python
# L333 — NoMatches means the panel ID is FREE; that is the success-suppress path.
try:
    self.app.query_one(f"#{base_panel_id}")
    panel_id: "str | None" = None  # collision: caller will skip suffix
except NoMatches:  # vocab-2: ID free → use base
    panel_id = base_panel_id

# L349 — `tool_name: str | None` → guard with `or ""`.
cat_enum = classify_tool(tool_name or "")
cat = cat_enum.value

# L552, L762, L1001, L1130 — `tool_name: str` (typed). Direct call.
cat = classify_tool(tool_name).value
# (L1001/L1130 use the imported alias `_ct`; either rename to `classify_tool`
# at the import site or keep `_ct(tool_name).value` — same semantics.)

# L547 — json.dumps on non-serializable args
try:
    raw = _json.dumps(args, ensure_ascii=False)
    preview = raw[:60] + ("…" if len(raw) > 60 else "")
except (TypeError, ValueError):  # vocab-2: non-serializable args → empty preview
    preview = ""

# L915 — split into two narrow try/excepts so non-target exceptions surface
# at the OUTER `except Exception: logger.debug("update_progress failed", ...)`
# at L918, with correct cause attribution rather than misleading "update_progress
# failed" wording.
try:
    parsed = _json.loads(accumulated)
except _json.JSONDecodeError:  # vocab-2: partial JSON during stream → skip total
    logger.debug(
        "partial JSON during stream — skipping total update", exc_info=True,
    )
else:
    if isinstance(parsed, dict):
        try:
            total = int(parsed.get("total_size") or parsed.get("bytes_written") or 0)
        except (TypeError, ValueError):  # vocab-2: non-numeric total → skip
            logger.debug(
                "non-numeric total in stream payload — skipping total update",
                exc_info=True,
            )
```

`NoMatches` is **already imported** at `services/tools.py:10` — no new import required.

### Behavior table — Pattern B narrowing

| Site | Before catch | After catch | Test risk |
|------|--------------|-------------|-----------|
| L333 | `Exception` | `NoMatches` | Other DOM errors now propagate; today none observed |
| L349/552/762/1001/1130 | `Exception` (dead) | none — try/except deleted | Behavior identical under typed inputs (classify_tool is total). Dead fallback literals (`"unknown"`, `view.category`, `"file_tools"`) all unreachable; deletion removes dead code. L1130's `"file_tools"` was a typo-grade hazard; no consumer reads it (gated by grep step 0). |
| L547 | `Exception` | `(TypeError, ValueError)` | dict-mutation-during-iter or weird args raise instead of `""` preview |
| L915 | `Exception` | `(JSONDecodeError, TypeError, ValueError)` | int() coercion → ValueError/TypeError stays caught; non-numeric values still skip |

### Tests (6)

1. `TestExceptionSweepBareSwallows::test_pattern_a_logs_debug_for_each_site` — parameterized over **all six** Pattern A sites (L201, L219, L392, L409, L418, L777). For each site: install `service.app = MagicMock(...)` with the relevant API stubbed to raise — `query_one` (`side_effect=Exception("simulated")`) for L201/219/418, `mount` on a fake ancestor panel for L392, `add_class` on a fake panel for L409, `refresh` on a fake header for L777. Assert: (a) no exception bubbles, (b) `tools.logger.debug` was called once with `exc_info=True`, (c) the log message matches the site's contract from the per-site table.
2. `TestExceptionSweepClassifyToolDead::test_no_try_except_wraps_classify_tool_or_ct` — AST-walk `services/tools.py`; for every `Call` node where `func` is `Name(id in ("classify_tool", "_ct"))` **or** `Attribute(attr="classify_tool")` (covers `tc.classify_tool(...)` style if a future dev imports the module aliased), assert no enclosing `Try` node has a `handlers` list whose `type` includes a bare `Name(id="Exception")`. Encodes the post-fix invariant.
3. `TestExceptionSweepValueCoalesce::test_query_one_panel_id_collision_uses_none` — patch `query_one` to return a stub: capture the `panel_id` kwarg passed to the subsequent `msg.open_streaming_tool_block(...)` via `unittest.mock.MagicMock`; assert `panel_id is None`. Re-patch raising `NoMatches`: assert captured `panel_id == base_panel_id`. Re-patch raising `RuntimeError`: assert it propagates (no longer caught).
4. `TestExceptionSweepValueCoalesce::test_json_dumps_preview_unserializable_returns_empty` — feed `args={"x": {1, 2}}` into `set_plan_batch`; assert resulting `PlannedCall.args_preview == ""`. Patch `json.dumps` raising `RuntimeError`: assert propagation.
5. `TestExceptionSweepValueCoalesce::test_partial_json_stream_skipped_logs_debug` — call `service._apply_gen_arg_delta(block_mock, "write_file", delta="<irrelevant>", accumulated='{"total_size":')` directly, where `block_mock = MagicMock(spec=["feed_delta", "update_progress"])`. Assert `tools.logger.debug` called once with the `"partial JSON during stream"` message and `exc_info=True`; assert `block_mock.update_progress` was called with `total` unchanged (its prior value, typically `0`). Parametric case 2: `accumulated='{"total_size":"garbage"}'` (valid JSON, `int()` raises `ValueError`) → `tools.logger.debug` called once with the `"non-numeric total"` message and `exc_info=True`; same `update_progress` outcome.
6. `TestExceptionSweepLoggerContract::test_pattern_a_loggers_use_exc_info_true` — meta-test using `unittest.mock.patch.object(tools.logger, 'debug')`; trigger each Pattern A site once; collect every recorded `call`; assert every recorded call's `kwargs.get("exc_info") is True`. Distinct from test 1 (which checks per-site behavior) — this is a contract guard against future regressions where someone removes `exc_info=True` from a single site.

---

## Implementation order

0. **Pre-flight grep gates** (run before any code change; results stay in PR description, not in code):
   - `git grep -n '"file_tools"' -- '*.py'` — confirm only the L1130 dead branch references the literal. If any consumer reads it, escalate before deletion.
   - `git grep -nE '_focused_gutter_color\s*=\s*""' tests/` — for each match, manually inspect whether the test enters the `_flash_msg` branch (look for `_flash_msg=` set on the same builder *and* the test triggering a render path that hits L375). If no match enters the flash branch (the empty-string assignment is for unrelated label-suppression in non-flash codepaths — see `tests/tui/test_header_tail_spec_a.py:172,184`), document "no action needed" in the PR body. If any match *does* enter the flash branch, escalate before changing L375 semantics; the falsy-coalesce widening would change observed behavior.
1. **VOCAB-1 step 1–2** (SkinColors fields + ToolHeader `_colors()` helper) before step 3. No-op until call sites migrate.
2. **VOCAB-1 step 3** (call-site migration). Step 4 (skin-reference doc note) lands with the same commit.
3. **VOCAB-2 Pattern A** (bare swallows → logger.debug). Independent of VOCAB-1; can run in parallel branch if desired.
4. **VOCAB-2 Pattern B** (narrow + dead-code removal). After Pattern A — same file, simpler diff review.

All Pattern A/B replacements use the existing module-level `logger` at `services/tools.py:20` (`logger = logging.getLogger(__name__)`). No new logging imports needed.

`_make_view_category` (services/tools.py around L760) reduces to a one-line wrapper after L762 deletion: `return classify_tool(tool_name).value`. **Keep it as a named helper** — both call sites (`L837`, `L1075`) use the named call for readability, and the helper is referenced indirectly via tests; do not inline at the call sites.

VOCAB-1 and VOCAB-2 share no files. They are bundled in this spec because both are mechanical vocabulary/discipline cleanups under the R3 audit; the implementation is two commits in one PR.

---

## What this spec does NOT cover

- **R3 Cat. 2A — `_DROP_ORDER` per-tier policy.** Header subscribing to `view.density` is a feature, not a vocabulary fix. Belongs in a follow-up density-resolver spec.
- **R3 Cat. 3B — `BodyPane.__init__` `phase=STREAMING`.** Changing the initial phase is a renderer-pick semantic question (PENDING vs STREAMING for empty payload). Defer to a renderer-registry follow-up.
- **R3 Cat. 4 — Nested density propagation (R3-NESTED).** Blocked on the design call (clamp vs subscription).
- **R3 Cat. 5 — Modal `collapsed=False` duplicate writers.** LOW; can fold into R3-NESTED when the resolver gains modal-override surface.
- **`ChildPanel`, `SubAgentPanel`, `body_renderers/*`** — no vocabulary leaks found in the audit pass. Out of scope.

---

## Test file layout

```python
# tests/tui/test_r3_vocab.py

class TestSkinColorsNewFields:            # 3 tests — defaults, from_app, invalid hex
class TestToolHeaderColorsCache:          # 2 tests — lazy resolve, no-app default
class TestToolHeaderUsesSkinColors:       # 4 tests — chevron, meta-sep, warn, focus accent
class TestExceptionSweepBareSwallows:     # 1 parameterized test — 6 Pattern A sites
class TestExceptionSweepValueCoalesce:    # 3 tests — query_one, json.dumps, json.loads partial
class TestExceptionSweepClassifyToolDead: # 1 AST meta test — no try/except wraps classify_tool or _ct
class TestExceptionSweepLoggerContract:   # 1 meta test — exc_info=True at every Pattern A site
# Total: 15 tests (3+2+4+1+3+1+1)
```

All tests use `types.SimpleNamespace` / `unittest.mock.patch` / `unittest.mock.MagicMock` —
no full app runs. The four `TestToolHeaderUsesSkinColors` cases instantiate `ToolHeader`
with a mocked `app.get_css_variables()` returning a custom skin, then call `render()`
and walk `Text._spans` for the asserted color hex (see existing pattern in
`tests/tui/test_header_tail_spec_a.py::_spans_covering` and
`feedback_textual_property_mock`).

---

## Post-implementation hygiene

Per project rules (`.claude/CLAUDE.md` §"Skill and memory hygiene"):

- `~/.claude/skills/tui-development/SKILL.md` — dated changelog entry: new `SkinColors.icon_dim` / `SkinColors.separator_dim` fields, lazy `ToolHeader._colors()` helper, exception-handling sweep on `services/tools.py`.
- `~/.claude/skills/hermes-skin/skin-reference.md` — add `icon-dim` and `separator-dim` to the per-component CSS var table so skin authors discover them.
- `~/.claude/projects/-home-xush--hermes-hermes-agent/memory/MEMORY.md` — project entry for the spec; mark `IMPLEMENTED` once tests pass and the branch merges.
- Update spec header `DRAFT` → `APPROVED` after review loop hits zero issues; `APPROVED` → `IMPLEMENTED` after merge.
