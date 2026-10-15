# Tool body — SWF-1 result-key suppression

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** H3 in `/home/xush/.hermes/2026-05-12-tool-body-ux-audit.md`
**Test file:** `tests/tui/test_result_key_suppression.py` (new) + `tests/tui/test_br_navigate_renderer.py`
**Estimated tests:** 7

---

## Summary

`tools/browser_tool.py:2292` attaches `response["stealth_warning"] = "Running WITHOUT residential proxies — …"` to every navigate result when residential proxies are off. The key is legitimate operator-facing telemetry (logs, API consumers) and must stay on the tool side. The TUI, however, currently has no filter: once a renderer (or fallback JSON-pretty path) walks the parsed dict, the key flows into the visible body, pushing real fields (`url`, `title`) off-screen on every `nav` row. This spec introduces a small, shared, renderer-side suppression list applied **after** the JSON is parsed but **before** the dict is rendered.

---

## SWF-1 — Renderer-side result-key suppression list

### Problem

- `tools/browser_tool.py:2292` — tool injects `stealth_warning` into the result dict; tool MUST keep it (consumed by logs and non-TUI clients).
- `hermes_cli/tui/body_renderers/browser_navigate.py` — `_build_nav` (lines 64-110) and `_build_action` (lines 112-137) pick named fields, so `stealth_warning` is not surfaced today, but the fallback JSON-pretty path (TFB-1's `_maybe_json_pretty`) and any future dict-walk *will* include it.
- `hermes_cli/tui/body_renderers/fallback.py` — `_maybe_json_pretty` parses arbitrary JSON and pretty-prints **all** keys, so `stealth_warning` is rendered verbatim there today.
- No canonical place to declare "this key is operator telemetry, hide from body".

### Fix

1. New module `hermes_cli/tui/body_renderers/_result_filter.py`:

   ```python
   """Canonical list of result keys suppressed from rendered tool bodies.

   Keys here are kept by tools (for logs / API consumers) but stripped by
   renderers before display. Membership decisions are documented inline.
   """
   from __future__ import annotations
   from typing import Any

   # Initial members — extend with a one-line rationale.
   SUPPRESSED_RESULT_KEYS: frozenset[str] = frozenset({
       # browser_tool.py:2292 — operator telemetry, not user content.
       "stealth_warning",
   })

   def filter_result_dict(data: Any) -> Any:
       """Return a shallow copy of `data` with SUPPRESSED_RESULT_KEYS removed.

       Non-dict inputs are returned unchanged (renderer is expected to handle
       the type). Only top-level keys are filtered; nested dicts are left
       alone (the suppression list is for tool-result envelopes only).
       """
       if not isinstance(data, dict):
           return data
       return {k: v for k, v in data.items() if k not in SUPPRESSED_RESULT_KEYS}
   ```

2. `browser_navigate.py` — apply immediately after `json.loads` in `build()` (line 51) and in `summary_line()` (line 143):

   ```python
   from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
   ...
   # in build() after line 51:
   data = json.loads(raw)
   data = filter_result_dict(data)

   # in summary_line() after line 143:
   data = json.loads(raw)
   data = filter_result_dict(data)
   ```

   The navigate renderer reads named fields today, so this is a no-op for the
   *current* rendered output, but it makes the contract local and protects any
   future dict-walk added to this renderer.

3. `fallback.py::_maybe_json_pretty` — apply at the parsed-dict boundary,
   *before* re-serialising to the pretty-printed string. The existing code uses
   `obj` as the variable name (with `raw` as the parameter); insert after the
   `json.loads` call and before the `json.dumps` call:

   ```python
   obj = json.loads(raw)
   obj = filter_result_dict(obj)   # strips suppressed keys; non-dict returned unchanged
   pretty = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
   ```

4. Filtering is JSON-string-aware only via `json.loads` round-trip — **never**
   substring-scrub the raw text. If the body fails to parse, it is passed
   through unchanged (rare-error display is a fallback, not a leak vector).

5. **Out of scope, future extension:** a debug surface (e.g. environment
   `HERMES_DEBUG=1`) that bypasses suppression. Not implemented in this spec;
   noted here so future readers know the seam.

### Behavior table

| Renderer path | Input dict | Rendered body contains |
|---|---|---|
| `BrowserNavigateRenderer` | `{"url": "…", "title": "…", "stealth_warning": "…"}` | `url`, `title`; no `stealth_warning` |
| `FallbackRenderer` JSON-pretty | same as above | pretty JSON missing `stealth_warning` key |
| Any renderer, suppression list empty | any dict | dict unchanged |
| Non-dict result (string, list, None) | any | passed through unchanged |
| Nested dict containing `stealth_warning` | `{"meta": {"stealth_warning": "x"}}` | nested value **preserved** (top-level only) |

### Tests (7)

`tests/tui/test_result_key_suppression.py` (new):

- `test_filter_strips_stealth_warning` — `filter_result_dict({"a": 1, "stealth_warning": "x"})` returns `{"a": 1}`.
- `test_filter_preserves_unrelated_keys` — `url`, `title`, `success` survive.
- `test_filter_non_dict_passthrough` — list / string / `None` returned unchanged.
- `test_filter_nested_dict_untouched` — nested `stealth_warning` (one level deep) preserved (proves top-level-only contract).
- `test_filter_with_empty_suppression_list` — monkey-patch `SUPPRESSED_RESULT_KEYS` to `frozenset()`; dict returned unchanged.
- `test_filter_with_extended_suppression_list` — monkey-patch to include extra key; verify it is also removed (proves the registry is the only source of truth).

`tests/tui/test_br_navigate_renderer.py` (append):

- `test_navigate_body_omits_stealth_warning` — payload includes `stealth_warning`; rendered group text does **not** contain the substring `stealth_warning` or `Running WITHOUT`, and **does** contain `url` + `title`.

---

## Implementation order

1. Add `_result_filter.py` with `SUPPRESSED_RESULT_KEYS` + `filter_result_dict` — pure module, no dependencies.
2. Wire into `browser_navigate.py` — contract-only today, future-proofs the renderer.
3. Wire into `fallback.py::_maybe_json_pretty` — this is the *currently visible* leak path.
4. Tests last.

---

## Test file layout

```python
# tests/tui/test_result_key_suppression.py

class TestFilterResultDict: ...     # 6 tests

# tests/tui/test_br_navigate_renderer.py
class TestNavigateSuppression: ...  # 1 test
# Total: 7 tests
```

All tests use direct function calls + `types.SimpleNamespace` payloads. No
mounted DOM required.
