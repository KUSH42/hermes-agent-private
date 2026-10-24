# AUD7-ARG — Args-row restate suppression Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-ARG-3 (browser_scroll `direction: down` restated alongside body `✓ Scrolled down`)
**Test file:** `tests/tui/test_aud7_arg_row_restate.py`
**Estimated tests:** ~8

---

## Summary

AUD6-ARG M-ARG-1 introduced `_BODY_RESTATES_ARG` in
`hermes_cli/tui/tool_panel/_completion.py:20-31` to suppress arg-preview
keys when the body already restates that information. The map correctly
contains `"browser_scroll": {"direction"}` and is consumed by
`_arg_summary_skip_keys()` (lines 34-36) and `_format_arg_summary` (lines
~206-222) — but `_format_arg_summary` is only used by
`action_copy_input()` for clipboard copy of the invocation.

The actual on-screen args-row is built by
`_build_args_row_text()` in `hermes_cli/tui/tool_blocks/_shared.py:98-111`,
which iterates all non-primary keys and emits every one, **never consulting
`_BODY_RESTATES_ARG`**. The user sees `direction: down` above a body that
already says `✓ Scrolled down`.

The fix wires `_build_args_row_text` to consult the same suppression map.

---

## M-ARG-3 — Args-row ignores `_BODY_RESTATES_ARG`

### Problem

Screenshot at 2026-05-18 20:18:03 shows scroll block:

```
▸ ⊕ scroll ✓ browser_scroll · 1.3s
  direction: down
  ✓ Scrolled  down
```

`direction: down` is a redundant restatement of the body line `Scrolled down`.

`hermes_cli/tui/tool_blocks/_shared.py:98-111`:

```python
def _build_args_row_text(tool_name: str, args: dict, primary_key: str | None) -> Text:
    out = Text()
    for k, v in args.items():
        if k == primary_key:
            continue
        if not out.plain:
            out.append(f"{k}: ", style="dim")
        else:
            out.append(f"  {k}: ", style="dim")
        out.append(_format_arg_value(v))
    return out
```

`_BODY_RESTATES_ARG` is in `_completion.py:20-31` (not importable from
`_shared.py` without a cycle risk) and is never consulted here.

### Fix

1. **Move `_BODY_RESTATES_ARG` and `_arg_summary_skip_keys`** from
   `hermes_cli/tui/tool_panel/_completion.py` to a new neutral location:
   `hermes_cli/tui/tool_blocks/_arg_restate.py`. Update the existing
   `_completion.py` consumers to import from the new location. Do not
   leave a re-export shim — change the imports.

2. **Update `_build_args_row_text`** in `_shared.py` to consult the map.
   Actual signature is `(spec: "object", tool_input: "dict | None") -> "str | None"`;
   `primary_key` comes from `getattr(spec, "primary_arg", None)` and
   `tool_name` from `getattr(spec, "name", None) or ""`:

```python
from hermes_cli.tui.tool_blocks._arg_restate import _arg_summary_skip_keys

def _build_args_row_text(spec: "object", tool_input: "dict | None") -> "str | None":
    """Format non-primary tool args as a dim 'key: value' row string."""
    if not tool_input:
        return None
    primary_key = getattr(spec, "primary_arg", None)
    tool_name = getattr(spec, "name", None) or ""
    skip = _arg_summary_skip_keys(tool_name)
    parts: list[str] = []
    for k, v in tool_input.items():
        if k == primary_key:
            continue
        if k in skip:
            continue
        v_str = str(v)
        if len(v_str) > 60:
            v_str = v_str[:59] + "…"
        parts.append(f"{k}: {v_str}")
    return "  ".join(parts) if parts else None
```

3. **Verify `_BODY_RESTATES_ARG`** completeness. Current map already contains
   all seven entries below — no new entries needed. Confirm each entry still
   matches its renderer's body output after any changes:

   ```python
   "browser_scroll":   frozenset({"direction"}),   # body: "✓ Scrolled down"
   "browser_click":    frozenset({"ref"}),           # body: chip shows element text
   "browser_type":     frozenset({"ref", "text"}),   # body: shows typed text
   "browser_press":    frozenset({"key"}),            # body: shows key pressed
   "browser_navigate": frozenset({"url"}),            # header chip shows url
   "browser_snapshot": frozenset({"full"}),           # body: snapshot tree
   "skill":            frozenset({"skill", "name"}),  # body: skill description
   ```

   **Do not add entries speculatively.** Only the above entries have been
   verified against renderer body output sites.

### Behavior table

| tool_name          | arg key(s)         | body restates? | result |
|--------------------|--------------------|----------------|--------|
| `browser_scroll`   | `direction`        | yes (`Scrolled down`) | suppress |
| `browser_scroll`   | `amount`           | no             | show |
| `browser_click`    | `ref`              | yes (element text in body) | suppress |
| `browser_type`     | `ref`, `text`      | yes (typed text in body) | suppress |
| `browser_press`    | `key`              | yes (key name in body) | suppress |
| `browser_navigate` | `url`              | yes (header chip) | suppress |
| `browser_snapshot` | `full`             | yes (snapshot tree) | suppress |
| `skill`            | `skill`, `name`    | yes (description in body) | suppress |
| `bash`             | any                | no (body shows output, not args) | show |
| any tool           | `primary_key`      | n/a (already skipped above) | already suppressed |

### Tests (8)

- `test_browser_scroll_direction_arg_suppressed` — args dict
  `{"direction": "down"}` → args-row Text is empty
- `test_browser_scroll_amount_arg_shown` — args dict
  `{"direction": "down", "amount": 3}` → row shows `amount: 3` only
- `test_arg_restate_module_relocation_imports_resolve` — pin the new
  module path `hermes_cli.tui.tool_blocks._arg_restate` exists and
  exposes `_BODY_RESTATES_ARG` and `_arg_summary_skip_keys`
- `test_completion_module_still_imports_from_new_location` — pin
  `_format_arg_summary` calls `_arg_summary_skip_keys` from new location
- `test_build_args_row_consults_skip_set_for_known_tools` — parametrised
  over each entry in `_BODY_RESTATES_ARG`
- `test_build_args_row_does_not_consult_skip_for_unknown_tools` — fake
  tool name not in map → all non-primary keys shown
- `test_primary_key_still_takes_precedence` — primary key suppressed even
  if not in `_BODY_RESTATES_ARG`
- `test_regression_m_arg_3_scroll_direction_not_in_rendered_text` — full
  tool-block integration; render a scroll block, assert
  `"direction:"` not in `console.export_text()`

Plus 1 invariant gate in `tests/tui/test_invariants.py`:

- `test_arg_restate_map_consumed_by_both_paths` — AST/grep gate verifying
  both `_shared.py:_build_args_row_text` and `_completion.py:_format_arg_summary`
  reference `_arg_summary_skip_keys`. Prevents one-path-wired regression
  recurring (root cause of M-ARG-3 was that AUD6-ARG only wired one path).

---

## Implementation order

1. Create `_arg_restate.py` and move the map + helper there.
2. Update `_completion.py` imports.
3. Update `_shared.py:_build_args_row_text` to consult the map.
4. Audit other kinds (only add entries that have a verified body-restatement site).
5. Add tests + invariant gate.

## Test file layout

```python
# tests/tui/test_aud7_arg_row_restate.py

class TestArgRestateRelocation: ...   # 2 tests
class TestBuildArgsRowSuppression: ... # 5 tests
class TestRegression: ...              # 1 test
# Total: 8 tests
```
