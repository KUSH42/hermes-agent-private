# TUI — TLW-1 Tool-Loop Warning Banner Spec

**Status:** IMPLEMENTED (2026-05-12)
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** H5 from `/home/xush/.hermes/2026-05-12-tool-body-ux-audit.md`
**Test files:** `tests/tui/test_guardrail_banner.py` (new), `tests/tui/test_tool_call_state_machine.py`, `tests/tui/test_tool_call_lifecycle_regression.py`, `tests/tui/test_invariants.py`
**Estimated tests:** 12

---

## Summary

`agent/tool_guardrails.py:394 append_toolguard_guidance` appends guardrail
warnings/halts as text suffixes (`"[Tool loop warning: …]"` or
`"[Tool loop hard stop: …]"`) onto tool-result content. The orchestrator
injects this into the next-turn tool-result message; the TUI has no handler
and the suffix renders as dim wrapping prose at the tail of the *previous*
tool body — easy to miss. This spec routes guardrail decisions through a
typed signal to a `TurnWarningBanner` variant anchored to the offending
tool block, with body suppression and a per-turn coalesce/dismiss
lifecycle. Same channel rule as TH-1 (Redundant-signal rule, `concept.md`
§ "The four channels → Redundant-signal rule": a warning may appear on
banner OR body, not both).

---

## TLW-1 — Typed guardrail-warning signal + banner

### Problem

`run_agent.py:9879` mutates the tool result string inside
`_append_guardrail_observation`:

```python
if decision.action in {"warn", "halt"}:
    function_result = append_toolguard_guidance(function_result, decision)
```

For `block` decisions (from `before_call`), `_guardrail_block_result`
at `run_agent.py:9884` produces a synthetic JSON result via
`toolguard_synthetic_result`, which includes a `"guardrail"` metadata
key but no human-readable banner.

The TUI receives both cases as opaque strings through
`cli.py:_on_tool_complete` and renders them through the body renderer.
The `warn`/`halt` suffix (`"\n\n[Tool loop warning: …]"`) becomes dim
wrapping prose; the `block` JSON `"error"` field is shown as raw output.
No structured signal reaches the TUI banner layer.

Known guardrail decision codes from `agent/tool_guardrails.py:260-375`:

| Code | Action | Source | Trigger |
|------|--------|--------|---------|
| `idempotent_no_progress_warning` | warn | `after_call` | idempotent tool returned identical result ≥ `no_progress_warn_after` times |
| `idempotent_no_progress_block` | block | `before_call` | idempotent tool returned identical result ≥ `no_progress_block_after` times |
| `repeated_exact_failure_warning` | warn | `after_call` | same args failed ≥ `exact_failure_warn_after` times |
| `same_tool_failure_warning` | warn | `after_call` | same tool (any args) failed ≥ `same_tool_failure_warn_after` times |
| `same_tool_failure_halt` | halt | `after_call` | same tool failed ≥ `same_tool_failure_halt_after` times |

### Fix

**1. Detect guardrail decisions in `cli.py:_on_tool_complete` and emit a typed signal.**

`run_agent.py` has no TUI reference; the correct detection site is
`cli.py:_on_tool_complete`, which receives `tool_call_id`, the
already-modified `function_result`, and has `tui = _hermes_app` in scope.

`ToolGuardrailWarning` is defined in `hermes_cli/tui/guardrail_signal.py`:

```python
@dataclass(frozen=True)
class ToolGuardrailWarning:
    code: str              # decision.code
    action: str            # "warn" | "halt" | "block"
    count: int             # decision.count
    tool_name: str
    tool_call_id: str
```

Detection in `_on_tool_complete` (after computing `function_result`):

- **warn/halt path**: match `_GUARDRAIL_SUFFIX_RE` against `function_result`;
  if matched, extract `code` and `count` via a secondary pattern:

  ```python
  _GW_META_RE = re.compile(
      r"\[Tool loop (?:warning|hard stop): ([^;]+); count=(\d+);"
  )
  ```

  `tool_name` is `function_name`; `action` is `"halt"` if the label is
  `"Tool loop hard stop"`, else `"warn"`.

- **block path**: `toolguard_synthetic_result` produces
  `{"error": "…", "guardrail": {"action": "block", "code": "…", "count": N,
  "tool_name": "…", …}}`. Parse the JSON; if `"guardrail"` key is present,
  construct `ToolGuardrailWarning` from its fields.

After constructing the `ToolGuardrailWarning`, emit via:

```python
tui.call_from_thread(tui.show_guardrail_banner, warning)
```

No changes to `run_agent.py` are required.

**2. `HermesApp.show_guardrail_banner` routes the signal to a banner.**

New public method on `HermesApp` (parallel to `_show_turn_warning_banner`
at `app.py:1621`). Called on the event-loop thread via `call_from_thread`.
The method:

- Checks `_emitted_guardrail_keys`: if `(warning.code, warning.tool_call_id)`
  is already in the set, return (dedupe).
- Looks up the tool view by `tool_call_id` via
  `self._svc_tools.live_by_id(warning.tool_call_id)` (tools.py:1096).
- Constructs `TurnWarningBanner(title=…, body=…)` from the behavior table.
- Mounts the banner into `OutputPanel` via `op.mount_turn_warning_banner(banner)`
  (same mount point as TH-1; banners are associated with the OutputPanel
  message context, not embedded inside the tool block widget).
- Stores the banner in `_guardrail_banners: dict[tuple, TurnWarningBanner]`
  keyed by `(code, tool_call_id)` for coalesce updates.
- Adds `(warning.code, warning.tool_call_id)` to `_emitted_guardrail_keys`.

**3. `TurnWarningBanner` gains a constructor variant.**

```python
class TurnWarningBanner(Static):
    DEFAULT_CSS = """..."""  # unchanged

    def __init__(
        self,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> None:
        if title is None and body is None:
            super().__init__(self.DEFAULT_CONTENT)
        else:
            super().__init__(f"⚠ {title} — {body}")
```

`title` ∈ {`"Tool loop warning"`, `"Tool loop blocked"`}. `body` is the
short sentence (see behavior table). Existing TH-1 default-constructor
callsite at `app.py:1626` is unchanged.

**4. Body suppression (channel rule).**

When a banner is shown for a `tool_call_id`, the renderer must strip the
`"\n\n[Tool loop …]"` suffix from that call's body before writing. The
strip happens in `services/tools.py:append_tool_output` at the point where
tool-result content is normalized for display. Use a precise regex:

```python
_GUARDRAIL_SUFFIX_RE = re.compile(
    r"\n\n\[Tool loop (?:warning|hard stop): [^\]]+\]\s*\Z"
)
```

Strip is unconditional — the banner is the canonical surface; the suffix
is for the model only. The `block` JSON result has no suffix to strip (the
body renderer already handles JSON errors separately).

**5. Coalesce.**

If multiple warnings fire in one turn for the same `(code, tool_call_id)`
key (count escalations), `show_guardrail_banner` updates the existing
banner's content in place (via `_guardrail_banners[key].update(new_text)`)
rather than stacking. Different `tool_call_id`s yield separate banners;
this is rare in practice (≤2 per turn) and stacking is fine.

**6. Dismiss lifecycle.**

`_lc_dismiss_turn_warning_banner` is registered on `"on_turn_end_any"`
(app.py:1523) and fires at the end of each turn. It is extended to also
clear all active guardrail banners by iterating `_guardrail_banners` and
calling `.remove()` on each, then clearing `_guardrail_banners` and
`_emitted_guardrail_keys`. Within a turn, `_emitted_guardrail_keys`
prevents re-emission for an already-shown key; after the turn-end hook
clears the set, the same key may re-emit on the following turn.

### Behavior table

| `decision.action` | `decision.code` | Title | Body |
|-------------------|-----------------|-------|------|
| `warn` | `idempotent_no_progress_warning` | `Tool loop warning` | `<tool_name> returned same result <count> times — agent may be stuck` |
| `warn` | `repeated_exact_failure_warning` | `Tool loop warning` | `<tool_name> failed <count> times with same args — agent may be stuck` |
| `warn` | `same_tool_failure_warning` | `Tool loop warning` | `<tool_name> failed <count> times this turn — agent may be stuck` |
| `block` | `idempotent_no_progress_block` | `Tool loop blocked` | `<tool_name> blocked after <count> identical results` |
| `halt` | `same_tool_failure_halt` | `Tool loop blocked` | `<tool_name> halted after <count> failures` |

Body text uses `tool_name` and `count` from the dataclass; no model
message text is rendered in the banner (the orchestrator's message is
verbose and meant for the model).

### Invariant — ILWARN-1

For every guardrail decision emitted in a turn, the warning string
appears on **at most one** rendered surface: banner XOR body. Concretely:

- If `show_guardrail_banner` was called for `(code, tool_call_id)`, the
  body for that call must not contain a substring matching
  `_GUARDRAIL_SUFFIX_RE`.
- If no banner was shown (e.g. `tui` is None in headless tests), the body
  may contain the suffix; this is acceptable in the no-TUI path.

Gate lives in `tests/tui/test_invariants.py` keyed `il-warn-1`. Exempt
raw blocks carrying the literal token `il-warn-1-exempt` (consistent
with existing IL gate exemption pattern; see
`feedback_il_gate_raw_block_exemption.md`).

### Tests (12)

`tests/tui/test_guardrail_banner.py` (8 tests):

- `test_warn_emits_banner_with_warning_title` — `idempotent_no_progress_warning` → banner title `Tool loop warning`.
- `test_block_emits_banner_with_blocked_title` — `idempotent_no_progress_block` → banner title `Tool loop blocked`.
- `test_banner_anchors_to_correct_tool_block` — two parallel calls, only the one matching `tool_call_id` gets the banner attached.
- `test_body_suppression_strips_suffix` — body renderer receives result with `[Tool loop warning: …]` suffix; after banner emission, body text contains no match for `_GUARDRAIL_SUFFIX_RE`.
- `test_multi_warning_coalesces_by_code_and_call_id` — same `(code, tool_call_id)` fired twice with `count=2` then `count=3` → single banner instance, text updated to `count=3`.
- `test_dismiss_on_turn_end` — banner present → `_lc_dismiss_turn_warning_banner(...)` invoked (on `on_turn_end_any`) → banner removed; `_emitted_guardrail_keys` and `_guardrail_banners` cleared.
- `test_no_reemit_within_turn_same_key` — within the same turn, a second `show_guardrail_banner` call with the same `(code, tool_call_id)` key is dropped by `_emitted_guardrail_keys` dedupe; after `_lc_dismiss_turn_warning_banner` clears the set, the same key emits a fresh banner.
- `test_different_call_ids_yield_separate_banners` — two distinct `tool_call_id`s with same `code` produce two banners.

`tests/tui/test_tool_call_state_machine.py` (1 test):

- `test_guardrail_signal_does_not_mutate_state_machine` — emitting `ToolGuardrailWarning` does not change the `ToolCallState` of the underlying view (banner is orthogonal to phase).

`tests/tui/test_tool_call_lifecycle_regression.py` (2 tests):

- `test_guardrail_banner_does_not_break_close_streaming_tool_block` — banner attached, then `close_streaming_tool_block` runs; banner stays, no exception, block transitions normally.
- `test_guardrail_banner_cleared_on_turn_end` — `_lc_dismiss_turn_warning_banner` invoked at turn-end clears any active guardrail banner and resets `_emitted_guardrail_keys` and `_guardrail_banners`.

`tests/tui/test_invariants.py` (1 test):

- `test_il_warn_1_banner_xor_body` — for a fixture that emits a guardrail warning and renders a tool body, scan the rendered body for `_GUARDRAIL_SUFFIX_RE`; assert no match when banner was shown. Honor `il-warn-1-exempt` token on raw blocks.

---

## Files changed

**New:**
- `hermes_cli/tui/guardrail_signal.py` — `ToolGuardrailWarning` dataclass + `_GUARDRAIL_SUFFIX_RE` + `_GW_META_RE`
- `tests/tui/test_guardrail_banner.py` — 8 new tests

**Modified:**
- `cli.py` — `_on_tool_complete`: detect suffix/JSON, call `tui.call_from_thread(tui.show_guardrail_banner, warning)`
- `hermes_cli/tui/app.py` — `show_guardrail_banner`, `_lc_dismiss_turn_warning_banner` (extended), `_guardrail_banners: dict`, `_emitted_guardrail_keys: set`
- `hermes_cli/tui/widgets/turn_warning_banner.py` — add `title`/`body` constructor variant
- `hermes_cli/tui/services/tools.py` — `append_tool_output`: strip `_GUARDRAIL_SUFFIX_RE` before display
- `tests/tui/test_tool_call_state_machine.py` — 1 new test
- `tests/tui/test_tool_call_lifecycle_regression.py` — 2 new tests
- `tests/tui/test_invariants.py` — 1 new test (ILWARN-1 gate)

---

## Implementation order

1. **Signal dataclass** — `hermes_cli/tui/guardrail_signal.py` with `ToolGuardrailWarning`,
   `_GUARDRAIL_SUFFIX_RE`, `_GW_META_RE`. No runtime changes yet.
2. **Detection + emit in `cli.py`** — `_on_tool_complete`: detect warn/halt suffix and
   block JSON; call `tui.call_from_thread(tui.show_guardrail_banner, warning)`.
   Verify with state-machine test that the signal constructs correctly.
3. **`show_guardrail_banner` + `TurnWarningBanner` variant** — wire the new app method
   and constructor. Verify with anchor/coalesce/dismiss tests.
4. **Body suppression** — strip in `append_tool_output`. Verify with suppression test.
5. **ILWARN-1 gate** — add to `test_invariants.py`. Must be last so it has both
   surfaces to compare.

Independent of MNAV-1 and JEU-1; may ship in parallel.

---

## Test file layout

```python
# tests/tui/test_guardrail_banner.py

class TestGuardrailBannerEmission: ...    # 3 tests (warn, block, anchor)
class TestGuardrailBannerSuppression: ... # 1 test
class TestGuardrailBannerCoalesce: ...    # 2 tests (coalesce, distinct ids)
class TestGuardrailBannerDismiss: ...     # 2 tests (dismiss, no-reemit)
# Total: 8 tests in new file; +4 across existing files = 12 total
```

All tests use targeted mocks; no full-app pilot runs. Banner widget
tests follow the TH-1 pattern (mount onto a stub OutputPanel, assert
`TurnWarningBanner` instance in DOM).
