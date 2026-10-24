# Streaming — Cumulative-Prefix Delta Collapse Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-10 HIGH-1
**Test file:** `tests/tui/test_stream_cumulative_prefix.py`
**Estimated tests:** 17 (minimum; provider-table edge cases may add 2–4)

---

## Summary

Some upstream model providers stream text as **cumulative snapshots** ("the", "the cat", "the cat sat") rather than **deltas** ("the", " cat", " sat"). The current response-flow pipeline assumes delta-only emits. When a cumulative-snapshot stream lands, every prefix gets appended whole, producing the duplicated-prose bug seen in the 2026-05-10 audit ("one sec fetching fetching the fetching the freshest..."). This spec adds a chunk-mode discriminator at the provider-adapter boundary, normalizes both modes to delta-only before the chunk reaches the renderer, and adds a defensive renderer guard and invariant tests so the bug cannot recur.

---

## SCP-1 — Provider adapter normalizes streaming mode

### Problem

The renderer trusts that each chunk it receives is a **delta** (text not yet committed to the prose log). Anthropic-style `text_delta` events satisfy this contract. Some providers violate it: each chunk is the **full string so far**.

When kimi-k2.6's adapter emits cumulative snapshots:

```
chunk 1: "one sec fetching"
chunk 2: "one sec fetching the"
chunk 3: "one sec fetching the freshest"
chunk 4: "one sec fetching the freshest cope"
…
```

…`_commit_to_log` appends each in full → screen reads `"one sec fetching one sec fetching the one sec fetching the freshest..."`.

R-B1 (`_commit_to_log`, IMPLEMENTED 2026-05-09) only dedups *exact-match* commits, not prefix relationships.

### Fix

**Step 1: Stream-mode lookup table in `hermes_cli/providers.py`**

Add `Literal` to the existing typing import:
```python
from typing import Any, Dict, List, Literal, Optional, Tuple
```

Then add a module-level constant immediately after the `HERMES_OVERLAYS` dict. Include only **canonical overlay keys** that appear as keys in `HERMES_OVERLAYS` — do NOT include alias keys (e.g. `"openai"`, `"ollama"`) since those are resolved to their canonical IDs before reaching `self.provider`. The table must match the 32 keys in `HERMES_OVERLAYS` exactly:

```python
# Maps canonical provider overlay key → whether the provider streams deltas or cumulative
# snapshots. Lookup: STREAM_MODES.get(self.provider, "delta").
# ONLY add canonical keys from HERMES_OVERLAYS — not aliases (aliases are resolved before
# self.provider is set). Mark as "cumulative" only when CONFIRMED.
# When adding a new provider to HERMES_OVERLAYS, add it here too (default: "delta").
STREAM_MODES: Dict[str, Literal["delta", "cumulative"]] = {
    "anthropic":           "delta",
    "openrouter":          "delta",
    "nous":                "delta",
    "openai-codex":        "delta",
    "qwen-oauth":          "delta",
    "google-gemini-cli":   "delta",
    "lmstudio":            "delta",
    "copilot-acp":         "delta",
    "github-copilot":      "delta",
    "zai":                 "delta",
    "kimi-for-coding":     "cumulative",  # confirmed: api.kimi.com/coding endpoint
    "stepfun":             "delta",
    "minimax":             "delta",
    "minimax-oauth":       "delta",
    "minimax-cn":          "delta",
    "deepseek":            "delta",
    "alibaba":             "delta",
    "alibaba-coding-plan": "delta",
    "vercel":              "delta",
    "opencode":            "delta",
    "opencode-go":         "delta",
    "kilo":                "delta",
    "huggingface":         "delta",
    "xai":                 "delta",
    "nvidia":              "delta",
    "xiaomi":              "delta",
    "tencent-tokenhub":    "delta",
    "arcee":               "delta",
    "gmi":                 "delta",
    "ollama-cloud":        "delta",
    "azure-foundry":       "delta",
    "bedrock":             "delta",
}
```

No changes to `HermesOverlay` or `ProviderDef`; the dict is the single source of truth.

**Unknown-provider warning:** In `_get_or_create_collapser` (see Step 2), emit a `_log.warning` whenever `self.provider` is absent from `STREAM_MODES`. This catches both genuine unknowns AND canonical overlays that were added to `HERMES_OVERLAYS` without a corresponding `STREAM_MODES` entry — the latter being the most common operational mistake.

**Step 2: `_CumulativeCollapser` helper in `cli.py`**

**Correct injection point:** Normalize at the **top** of `_stream_delta`, immediately after the `if not text: return` guard and before any buffering, reasoning-suppression, or `_stream_prefilt` accumulation at line ~3622. At that point `text` is the raw provider string. **Do NOT inject at `write_output` call sites** (lines 3809 and 3908) — those operate on post-styled `emit` strings (ANSI-decorated by `_apply_spec_inline_md`), which would break `startswith` comparisons.

Update `cli.py`'s typing import (line 35) to add `Literal`:
```python
from typing import List, Dict, Any, Optional, Literal
```

Use `Optional[...]` notation consistently with the rest of `cli.py` (not `X | None` union syntax).

Add a module-level helper class:

```python
class _CumulativeCollapser:
    """Normalizes cumulative-snapshot streams to delta-only at the raw-text level."""

    def __init__(self, mode: Literal["delta", "cumulative"]) -> None:
        self._mode = mode
        self._last_emit: str = ""

    def normalize(self, raw_chunk: str) -> str:
        if self._mode == "delta":
            return raw_chunk
        # cumulative: emit only the suffix new since last chunk
        if raw_chunk.startswith(self._last_emit):
            delta = raw_chunk[len(self._last_emit):]
            self._last_emit = raw_chunk
            return delta
        # provider broke the cumulative contract mid-stream
        logger.warning(
            "stream_mode=cumulative but chunk does not extend prior emit; "
            "resetting state. prior_len=%d new_len=%d",
            len(self._last_emit), len(raw_chunk),
        )
        self._last_emit = raw_chunk
        return raw_chunk

    def reset(self) -> None:
        """Call at turn boundaries to clear accumulated state."""
        self._last_emit = ""
```

**Instantiation — lazy, on first use:**

```python
def _get_or_create_collapser(self) -> "_CumulativeCollapser":
    if self._collapser is None:
        from hermes_cli.providers import STREAM_MODES  # deferred to avoid circular import at module load
        provider_id = self.provider or ""   # self.provider is the canonical resolved ID
        mode = STREAM_MODES.get(provider_id, "delta")
        if provider_id not in STREAM_MODES:
            logger.warning(
                "Provider %r not in STREAM_MODES; defaulting to delta. "
                "Add it to hermes_cli/providers.py STREAM_MODES.",
                provider_id,
            )
        self._collapser = _CumulativeCollapser(mode)
    return self._collapser
```

Add `self._collapser: Optional[_CumulativeCollapser] = None` in `HermesCLI.__init__`. Line 2516 (`self.provider = self.requested_provider` in setup) is excluded from invalidation because `_collapser` is still `None` at that point — lazy creation handles it automatically.

**Provider switch invalidation:** Three runtime sites assign `self.provider` after `__init__`: lines 4212 (resolved before each agent invocation, before streaming begins — via `_ensure_runtime_credentials()`), 8074, and 8297 (user `/model` switch). Add `self._collapser = None` immediately after each of these three assignments to force re-creation with the new provider's mode. All three must be covered; line 4212 is the most common path.

**`_stream_delta` integration** — show only the new lines to add/change at the top of the method:

```python
# Insert after the `if not text: return` guard (lines 3597-3598) and before
# `self._stream_started = True` (line 3600):
text = self._get_or_create_collapser().normalize(text)
if not text:
    return  # idempotent re-emit or pure prefix; nothing new
```

The `if text is None:` branch and all other existing logic remain **unchanged**. The `_pause_stream_state(intermediate=True)` call at line 3594 is untouched; collapser reset via `_reset_stream_state()` at line 3595 already covers the `None`-branch turn boundary. `_flush_stream` is fire-and-forget; no further `_stream_delta` calls occur between `_flush_stream` and `_reset_stream_state` in the `None` branch, so ordering is safe.

Note on `_stream_started`: any collapser-induced early return fires only on chunk 2+ (the first raw chunk always has non-empty text because empty raw chunks are blocked by the earlier `if not text: return` guard). By the time a collapser-induced early return can happen, chunk 1 has already set `_stream_started = True` on its normal path. No `_stream_started` regression.

**`_reset_stream_state` integration** — handles both normal (via `None` sentinel) and abnormal (exception, user interrupt) turn endings:

```python
def _reset_stream_state(self) -> None:
    # ... existing resets ...
    if self._collapser is not None:
        self._collapser.reset()
```

`collapser.reset()` is called exclusively via `_reset_stream_state()`. Do NOT add a separate `collapser.reset()` call in the `if text is None:` branch — it is already covered by the `_reset_stream_state()` call that follows `_flush_stream`.

### Behavior table

| Input to `_stream_delta` | stream_mode | Passes to buffering pipeline |
|---|---|---|
| `"a"`, `" b"`, `" c"` | delta | `"a"`, `" b"`, `" c"` |
| `"a"`, `"a b"`, `"a b c"` | cumulative | `"a"`, `" b"`, `" c"` |
| `"a"`, `"a b"`, `"x y"` (broken contract) | cumulative | `"a"`, `" b"`, `"x y"` + warning log |
| `""` | either | skipped by `if not text: return` before collapser |
| `"a"`, `"a"` (idempotent re-emit) | cumulative | `"a"`, second call returns `""` → early return |

### Tests (10)

- `test_delta_mode_passthrough` — delta-mode chunks emerge unchanged.
- `test_cumulative_three_chunks_dedup_to_suffixes` — `"a"`, `"a b"`, `"a b c"` → `"a"`, `" b"`, `" c"`.
- `test_cumulative_unicode_codepoint_split` — cumulative chunk splits mid-ZWJ-emoji-sequence (e.g. `"👨‍👩"` then `"👨‍👩‍👧"`); assert `normalize(s2) == s2[len(s1):]`. The collapser operates on codepoints; the suffix may be a ZWJ-orphan at the grapheme level — grapheme rendering is the provider's responsibility, not the collapser's.
- `test_cumulative_idempotent_chunk_emits_empty_delta` — same chunk twice; second `normalize` returns `""`.
- `test_cumulative_contract_break_resets_and_warns` — chunk does not start with prior; warning logged with `caplog`, state reset; subsequent chunk from reset baseline is correct.
- `test_state_resets_on_message_complete` — after `reset()`, next message's first cumulative chunk is emitted in full.
- `test_kimi_adapter_marks_cumulative` — `STREAM_MODES["kimi-for-coding"] == "cumulative"`.
- `test_unknown_provider_defaults_to_delta` — `STREAM_MODES.get("unknown-model-xyz", "delta") == "delta"`.
- `test_unknown_provider_logs_warning` — (a) provider absent from `STREAM_MODES` → `_log.warning` captured with `caplog`; (b) provider present in `STREAM_MODES` → no warning.
- `test_reset_stream_state_resets_collapser` — after accumulating cumulative state, calling `_reset_stream_state()` clears `_collapser._last_emit` to `""`.

**Integration test (wiring):**

- `test_stream_delta_wiring_cumulative` — stub the collapser owner: set `_collapser` to a `cumulative` mode `_CumulativeCollapser`. Call `_stream_delta` with chunks containing `\n` and no reasoning-tag substrings (e.g. `"line one\n"`, `"line one\nline two\n"`). After normalization, the second call produces delta `"\nline two\n"`. Note: `_hermes_app.write_output` receives post-buffer LINES (after `\n`-splitting and possible ANSI decoration in `_emit_stream_text`), not raw delta strings. Chunks are chosen to be short (no overflow flush) and newline-terminated (no partial remainder in `_stream_buf`), so `write_output` fires exactly once per `\n`. Assert `write_output` is called exactly 2 times total; first call receives `"line one"`, second call receives `"line two"`. This verifies the normalization wiring at the injection point immediately after the `if not text: return` guard (lines 3597-3598), before `_stream_started = True`.

---

## SCP-2 — Renderer-side defensive collapse (belt + braces)

### Problem

A misconfigured `STREAM_MODES` table or a new provider lacking an entry will revert to producing the duplicate-prose bug. The renderer should detect and collapse cumulative-prefix artifacts that slip past SCP-1.

**False-positive risk:** Comparing each prose line to the prior line can mis-fire when two consecutive LEGITIMATE lines happen to share a prefix (e.g. "INFO: done" followed by "INFO: done — 3 tasks" as independent deltas). To avoid this, the guard uses a **tracking-mode state machine**: it only activates after observing an ACTUAL prefix extension, and resets when a non-prefix line arrives. A single coincidental prefix match does not enter tracking mode — only the FIRST cumulative chunk slips through; all subsequent ones are caught.

**Key invariant:** `_guard_last_plain` always tracks the **full cumulative string received**, not the delta emitted to the log. This is correct: the next provider chunk must be compared against the full accumulated string, not against the stripped tail that was written to the log.

**Known gap — `_write_prose_inline_emojis`:** Three call sites (`response_flow.py:1342`, `1862`, `1925`) route prose through `_write_prose_inline_emojis` first, which calls `_commit_to_log` directly and bypasses `_write_prose`. SCP-2's guard does not run for these commits. Because emoji-image mode is rare and SCP-1 is the primary fix, this gap is acceptable. To keep `_guard_last_plain` current despite these bypasses, add `self._guard_last_plain = plain` (without touching `_guard_tracking`) **only inside the new-entry branch** (`else` branch, where `_logical_index` is incremented) of `_write_prose_inline_emojis`. Both sub-cases of that `else` branch (no prior prose entry and non-prefix new entry) require the update. Do NOT update in the `_apply_write_to_log` branch (which decorates a prior line without creating a new entry) — updating there would corrupt the guard baseline.

### Fix

In `hermes_cli/tui/response_flow.py`, add a guard inside `_write_prose` (line 843), called before `_commit_to_log`. Add two new instance fields in `ResponseFlowEngine._init_fields()` (approximately line 669), AND reset to these same values in **both** `flush()` (line 1566, turn-end) AND `_reset_log_state()` (line 793, log-widget replacement):

Note: Fields must go in `_init_fields()`, NOT in `ResponseFlowEngine.__init__()` (line ~737). `ReasoningFlowEngine.__init__` calls `_init_fields()` directly and bypasses `ResponseFlowEngine.__init__`, so fields added only to `__init__` would be absent on `ReasoningFlowEngine` instances, causing `AttributeError: '_guard_last_plain'` on the first `_guard_cumulative_prefix` call.

```python
self._guard_last_plain: Optional[str] = None  # None = not yet armed this turn
self._guard_tracking: bool = False             # True once a prefix extension is observed
```

Note: `_reset_log_state` is NOT called at turn boundaries — only `flush()` is; both reset sites are required. `_reset_log_state` CAN fire mid-turn when the log widget is replaced; resetting `_guard_tracking` to `False` mid-turn is correct (no prior baseline applies after a widget replacement). Note also that the existing `_last_prose_plain` field is NOT reset in `_reset_log_state()` (only in `flush()`); that pre-existing asymmetry is intentional — do not "fix" it.

Add a new helper to `ResponseFlowEngine`:

```python
def _guard_cumulative_prefix(self, plain: str) -> Optional[str]:
    """SCP-2 defensive guard. Returns text to commit (possibly stripped), or None to drop.

    Tracking-mode state machine: only collapses after an actual prefix extension
    is observed in this turn, to avoid false positives on independent lines.

    Invariant: _guard_last_plain holds the FULL cumulative string (not the emitted delta).
    """
    last = self._guard_last_plain

    if last is None:
        self._guard_last_plain = plain
        return plain  # first commit this turn; pass through and arm baseline

    if plain.startswith(last) and len(plain) > len(last):
        # Forward extension → enter tracking mode.
        tail = plain[len(last):]
        _log.debug(
            "SCP-2: cumulative extension; prior_len=%d full_len=%d tail_len=%d",
            len(last), len(plain), len(tail),
        )
        self._guard_tracking = True
        self._guard_last_plain = plain   # track full cumulative string, not the tail
        return tail

    if plain == last:
        if self._guard_tracking:
            _log.debug("SCP-2: dropping idempotent re-emit; len=%d", len(plain))
            return None
        self._guard_last_plain = plain
        return plain  # not tracking → independent repeat (e.g. repeated "---" separator);
                      # pass through unconditionally. This is intentional: suppressing exact
                      # repeats when not tracking would cause false-positive drops on lines
                      # like horizontal rules that legitimately recur.

    if last.startswith(plain) and len(plain) < len(last) and self._guard_tracking:
        # Backward slide while tracking → artifact, drop.
        # Do NOT update _guard_last_plain here: the baseline must remain at the
        # prior committed full-length string so subsequent forward extensions are
        # computed correctly.
        _log.debug(
            "SCP-2: dropping backward-prefix slide; committed_len=%d incoming_len=%d",
            len(last), len(plain),
        )
        return None

    # Non-prefix line: exit tracking mode, reset baseline.
    self._guard_tracking = False
    self._guard_last_plain = plain
    return plain
```

Call site in `_write_prose`:

```python
def _write_prose(self, rich_text: "Text", plain: str) -> None:
    guarded = self._guard_cumulative_prefix(plain)
    if guarded is None:
        return
    if guarded is not plain:
        # Prefix-stripped: slice rich_text to preserve style spans.
        # offset = chars stripped; rich.text.Text[n:] preserves all spans.
        # Identity check is correct: _guard_cumulative_prefix returns the exact
        # `plain` argument object (not a copy) in all pass-through cases; it only
        # returns a different object (the tail) when stripping occurred.
        offset = len(plain) - len(guarded)
        rich_text = rich_text[offset:]
        plain = guarded
    # ... existing body unchanged ...
```

Reset in both sites:

```python
# add to flush() at response_flow.py — after `self._last_prose_plain = None` at line 1627
# (the final statement of flush()); these become the last two lines of flush():
self._guard_last_plain = None
self._guard_tracking = False

# add to _reset_log_state() at response_flow.py:793:
self._guard_last_plain = None
self._guard_tracking = False
```

Inserting at the top of `flush()` (before `process_line(pending)`) would clear the baseline before the partial turn content is drained — always insert after `self._last_prose_plain = None`.

Baseline update for the `_write_prose_inline_emojis` bypass — `else` branch only (single block, no inner conditional; lines ~1484-1495). The `else` condition fires when `prev_idx is None`, `prev_plain` is empty, or `plain` does not start with `prev_plain`. Add `self._guard_last_plain = plain` as the last line of that `else` block, after `self._last_prose_idx = self._logical_index - 1` (~line 1495):

```python
# inside _write_prose_inline_emojis, as the last line of the else block:
self._guard_last_plain = plain  # keep baseline current; do NOT touch _guard_tracking
```

Do NOT add this in the `_apply_write_to_log` branch (which decorates a prior line without creating a new entry).

This is a **safety net**, not the primary fix. Logged at `debug` because hitting this path indicates `STREAM_MODES` is misconfigured — the `warning` belongs upstream in `_get_or_create_collapser`. `_log` already exists in `response_flow.py` as a module-level logger; no new import needed.

### Tests (6)

- `test_renderer_cumulative_extension_enters_tracking_mode` — `"abc"` then `"abcdef"` → second call emits `"def"` only; `_guard_tracking` is True; `_guard_last_plain` is `"abcdef"` (not `"def"`).
- `test_renderer_drops_backward_slide_while_tracking` — after tracking is entered, text shorter than prior (and a prefix of it) is dropped; `_guard_last_plain` is NOT updated.
- `test_renderer_drops_idempotent_while_tracking` — same text twice while tracking; second is dropped with debug log.
- `test_renderer_non_prefix_exits_tracking_mode` — unrelated line after tracking sequence exits tracking; next coincidental prefix is NOT collapsed (guard is IDLE).
- `test_renderer_passthrough_when_no_prior_commit` — first commit always passes through; `_guard_last_plain` transitions from `None` → `plain`.
- `test_renderer_exact_repeat_non_tracking_passes_through` — identical text twice when NOT in tracking mode (e.g. two consecutive `"---"` separator lines); both pass through unchanged (guard does not enter tracking mode for exact matches when not already tracking).

---

## Implementation order

1. **SCP-1 first** — root-cause fix at `_stream_delta`. `STREAM_MODES` dict + `_CumulativeCollapser` + tests (10 + 1 integration).
2. **SCP-2 second** — defensive renderer guard in `_write_prose` + `_write_prose_inline_emojis` baseline update. Only goes in after SCP-1 verified working.

---

## Test file layout

```python
# tests/tui/test_stream_cumulative_prefix.py

class TestAdapterNormalization:    # 10 tests + 1 integration (SCP-1)
class TestRendererDefensiveGuard:  # 6 tests (SCP-2)
# Total: 17 tests (minimum)
```

All tests use lightweight fakes: `_FakeCollapser` for provider-side, `_FakeResponseFlow` for renderer-side. No full app runs. Integration test stubs `_hermes_app` with a `MagicMock(spec=HermesApp)`.

---

## Out of scope

- Changing the upstream provider's emit format (not our code).
- Detecting cumulative mode automatically (heuristics fail; the static config table is correct).
- Token-level diffing (chunk-level prefix relation is sufficient for current providers).
- Converting `hermes_cli/providers.py` to a package (not needed; `STREAM_MODES` dict is added to the existing single-file module).
