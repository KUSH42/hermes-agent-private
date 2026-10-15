# Subagent Nested Rendering Spec (C)

**Status:** IMPLEMENTED
**Date:** 2026-05-16 (impl 2026-05-17, worktree `spec-c-subagent-nesting`)
**Branch base:** `feat/textual-migration`
**Depends on:** Spec A (event vocabulary), Spec B (`handle_subagent_event` stub + init field)
**Concept clause:** `docs/concept.md` v3.8 § "SubAgent body content" (added 2026-05-17, user-approved)
**Test file:** `tests/tui/test_subagent_nesting.py`
**Estimated tests:** 28

---

## Summary

Fill in `ToolRenderingService.handle_subagent_event` so that child agent activity renders **nested inside the parent's `SubAgentPanel`** that backs the live `delegate_task` tool call:

1. `subagent.start` swaps the `delegate_task` block's BodyPane content for a `SubAgentPanel`, keyed by `subagent_id`.
2. `subagent.tool` mounts a nested `ChildPanel` in the panel body.
3. `subagent.tool_complete` finishes the `ChildPanel` via `set_result_summary_v4`. The pre-existing `ChildPanel.set_result_summary` path already calls `_parent_subagent._notify_child_complete` (`_child.py:107–112`), so we **do not** call `_notify_child_complete` directly — doing so would double-count.
4. `subagent.reasoning_open / _delta / _close` route to a new `SubAgentReasoningRegion` widget mounted at the top of the panel body.
5. `subagent.response_text` is **not** a separate event (Spec A SAEV-4 dropped); the response surface is rendered on `subagent.complete` from `kwargs["summary"]`, which `delegate_tool.py:1761` already populates.
6. `subagent.complete` finalises the panel with a v4 result-summary derived from kwargs.

The new content surfaces are defined in concept v3.8 § "SubAgent body content".

---

## Duration unit contract

Spec A relays `duration` (float, **seconds**) — same shape `tools/delegate_tool.py` already passes. The current `_notify_child_complete` signature takes `dur_ms: int | None`. Spec C converts at the consumer boundary: `int((kwargs.get("duration") or 0) * 1000)`. Every call site below applies this conversion explicitly. There is no `duration_ms` kwarg in Spec A.

---

## SANR-1 — `subagent.start` mounts a `SubAgentPanel`

### Problem

When `delegate_task` fires, the existing `start_tool_call` path mounts a `StreamingToolBlock` wrapped in a `ToolPanel` (`services/tools.py:520-526`). The `SubAgentPanel` class is never constructed from the live event stream. Without a panel, every subsequent `subagent.*` event has nowhere to mount.

### Fix

In `handle_subagent_event`:

```python
if event_type == "subagent.start":
    try:
        self._on_subagent_start(kwargs)
    except Exception:
        logger.exception("subagent.start handler failed")
    return
```

`_on_subagent_start(kwargs)` (new method on `ToolRenderingService`):

```python
def _on_subagent_start(self, kwargs: dict) -> None:
    parent_tool_call_id = kwargs.get("tool_call_id")
    subagent_id = kwargs.get("subagent_id")
    if not parent_tool_call_id or not subagent_id:
        return  # No identity → cannot route subsequent events; drop silently.

    # Locate the live delegate_task block. May be None if (a) tool_call already
    # closed (race), (b) PT mode, (c) classifier mis-routed delegate_task.
    block = self.app._active_streaming_blocks.get(parent_tool_call_id)
    if block is None:
        # Fallback: mount free-standing under current_message's response block.
        # Preserves nested rendering even if the parent delegate_task block has
        # already transitioned to COMPLETED. MessagePanel composes
        # `_response_rule` + `_response_block` (see message_panel.py:325-327);
        # `_response_block` is the body container that already hosts other
        # nested panels (verified at message_panel.py:642 where existing
        # add_child_panel code targets it). Mounting directly on the
        # MessagePanel widget would land at root level.
        msg = self.current_message_panel()
        if msg is None:
            return
        host = getattr(msg, "_response_block", None) or msg
    else:
        # Replace the block's BodyPane contents. ChildPanel uses ToolPanel
        # whose body is a BodyPane (`_child.py:45`). For a StreamingToolBlock
        # the body container is `_body_container` (see _block.py:209+) — we
        # mount the SubAgentPanel INSIDE that container, after removing the
        # streaming live-tail Static. The Static remains intact when the
        # delegate_task block has no streaming output (the default case).
        panel = getattr(block, "_tool_panel", None)
        body_pane = getattr(panel, "_body_pane", None) if panel is not None else None
        host = body_pane if body_pane is not None else self.current_message_panel()
        if host is None:
            return

    sap = SubAgentPanel(depth=int(kwargs.get("depth", 0) or 0))
    host.mount(sap)
    self._subagent_panels[subagent_id] = sap
```

The fallback path (block already closed) keeps the user-visible behaviour graceful — child activity still renders, just not under the delegate_task header. This satisfies HIGH-7 from review pass 1.

### Mount-before-compose race + `_lookup_ready_panel` helper

`SubAgentPanel._body` is assigned inside `compose()`; Textual processes compose asynchronously after `host.mount(sap)`. A `subagent.tool` event arriving before the event loop schedules compose would AttributeError on `panel._body.children`. To prevent code drift, **all handlers below use a single lookup helper** rather than inlining the guard:

```python
def _lookup_ready_panel(self, kwargs: dict) -> "SubAgentPanel | None":
    """Return the SubAgentPanel for this subagent_id only if it is fully mounted
    and its body container is ready to accept children. Returns None otherwise
    (race-guard: drop the event).

    This single helper is the only sanctioned way to access a SubAgentPanel
    from event-handler bodies; never call self._subagent_panels.get(...) inline.
    """
    panel = self._subagent_panels.get(kwargs.get("subagent_id"))
    if panel is None:
        return None
    if not panel.is_mounted:
        return None
    if getattr(panel, "_body", None) is None:
        return None
    return panel
```

The drop is acceptable: subagent events arrive on the agent thread and are queued via `call_from_thread`, so this race is small but non-zero. A dropped event for an unmounted panel is preferable to a crash. Test in SANR-1 covers it (`test_subagent_tool_before_panel_mounted_dropped`). Every handler in SANR-2..5 uses `panel = self._lookup_ready_panel(kwargs); if panel is None: return` — the bare `self._subagent_panels.get(...)` pattern shown in pseudo-code throughout this document is **replaced** by the helper at implementation time. SANR-1's `_on_subagent_start` is the sole exception (it owns the index entry and does not look up).

### Delegate_task body coexistence

`SubAgentPanel` mounts as a child of `_tool_panel._body_pane`. For `delegate_task` the streaming block has no live tail (no terminal output), so its body container renders as an empty 0-line region; `SubAgentPanel` mounts as its sibling within `_body_pane`. No streaming body is removed or hidden — the empty body is invisible. This is the explicit accepted trade-off: the alternative (unconditional `_body_pane` clear) would complicate the streaming lifecycle for a 0-row gain.

### Init state contract

`ToolRenderingService.__init__` adds (per Spec B SAER-2):

```python
self._nested_child_panels_by_tool_call_id: dict[str, ChildPanel] = {}
# self._subagent_panels already exists at line 249.
```

### Tests (6) — `TestSANR1Mount`

- `test_subagent_start_mounts_panel_under_delegate_block` — pre-seed `_active_streaming_blocks[id]` with a fake block whose `_tool_panel._body_pane` is a real `BodyPane`; drive event; assert `SubAgentPanel` is a child of `_body_pane`.
- `test_subagent_start_indexed_by_subagent_id` — `self._subagent_panels[subagent_id]` returns the panel.
- `test_subagent_start_propagates_depth` — `depth=2` reaches `SubAgentPanel._depth`.
- `test_subagent_start_no_block_falls_back_to_message_panel` — `_active_streaming_blocks` empty; assert `SubAgentPanel` mounted as child of `current_message` (fallback path).
- `test_subagent_start_no_identity_dropped` — `tool_call_id=None` or `subagent_id=None`; no mount, no exception.
- `test_subagent_tool_before_panel_mounted_dropped` — emit `subagent.start` then immediately `subagent.tool` without `pilot.pause()`; assert no exception, no ChildPanel mounted (race-guard).

---

## SANR-2 — Nested `ChildPanel`s on `subagent.tool` / `subagent.tool_complete`

### Problem

`subagent.tool` carries `tool_call_id`, `tool_name`, `preview`, `args`, plus `subagent_id`. `subagent.tool_complete` carries `tool_call_id`, `duration` (seconds), `is_error`, `error_kind`, `subagent_id`. There is no current code to project these onto `ChildPanel` widgets inside the `SubAgentPanel`.

### Fix

```python
if event_type == "subagent.tool":
    try:
        self._on_subagent_tool(tool_name, preview, args, kwargs)
    except Exception:
        logger.exception("subagent.tool handler failed")
    return

if event_type == "subagent.tool_complete":
    try:
        self._on_subagent_tool_complete(kwargs)
    except Exception:
        logger.exception("subagent.tool_complete handler failed")
    return
```

`_on_subagent_tool`:

```python
def _on_subagent_tool(self, tool_name, preview, args, kwargs):
    panel = self._lookup_ready_panel(kwargs)
    if panel is None:
        return
    child_tool_call_id = kwargs.get("tool_call_id")
    if not child_tool_call_id:
        return

    self._close_open_reasoning_region(panel)  # SANR-3 — close any reasoning span

    # Build a minimal StreamingToolBlock to host the ChildPanel.
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
    from hermes_cli.tui.tool_panel._child import ChildPanel

    label = tool_name or "tool"
    block = StreamingToolBlock(
        label=label,
        tool_name=tool_name,
        tool_input=args if isinstance(args, dict) else None,
        tool_call_id=child_tool_call_id,
    )
    # Depth: kwargs["depth"] carries the SubAgentPanel's depth (from
    # delegate_tool _identity_kwargs). ChildPanel sits one level under the
    # panel, so depth = panel.depth + 1, clamped at 3 (per concept v3.7
    # depth cap). Confirmed: delegate_tool does NOT pre-increment.
    child_depth = min(int(kwargs.get("depth", 0) or 0) + 1, 3)
    child = ChildPanel(
        block,
        tool_name=tool_name or "",
        depth=child_depth,
        parent_subagent=panel,
    )
    panel.add_child_panel(child)  # handles gutter glyphs ├─ / └─
    self._nested_child_panels_by_tool_call_id[child_tool_call_id] = child
```

`_on_subagent_tool_complete`:

```python
def _on_subagent_tool_complete(self, kwargs):
    panel = self._lookup_ready_panel(kwargs)
    if panel is None:
        return
    child_tool_call_id = kwargs.get("tool_call_id")
    if not child_tool_call_id:
        return
    self._close_open_reasoning_region(panel)
    child = self._nested_child_panels_by_tool_call_id.pop(child_tool_call_id, None)
    if child is None:
        return
    # Build a v4 result summary from the event kwargs.
    summary = _build_subagent_v4_summary(
        kwargs, duration_key="duration", is_error_from_status=False,
    )
    # set_result_summary_v4 dispatches to set_result_summary (_child.py:117),
    # which itself calls _parent_subagent._notify_child_complete. Do NOT call
    # _notify_child_complete here — would double-count.
    child.set_result_summary_v4(summary)
```

Single result-summary helper (consolidated — used by both SANR-2 and SANR-5):

```python
def _build_subagent_v4_summary(
    kwargs: dict,
    *,
    duration_key: str,           # "duration" for tool_complete; "duration_seconds" for complete
    is_error_from_status: bool,  # SANR-5 derives is_error from status; SANR-2 uses kwargs["is_error"]
) -> "Any":
    """Build a minimal ResultSummary v4 object from a subagent event's kwargs.

    Shape: fields read via getattr by ChildPanel.set_result_summary
    (`_child.py:110-113`) and SubAgentPanel.set_result_summary_v4
    (`sub_agent_panel.py:287-289`). SimpleNamespace suffices.
    """
    from types import SimpleNamespace
    raw_dur = kwargs.get(duration_key) or 0.0
    try:
        dur_ms = int(float(raw_dur) * 1000)
    except (TypeError, ValueError):
        dur_ms = 0
    if is_error_from_status:
        status = kwargs.get("status")
        is_error = status in ("failed", "error", "timeout")
        error_kind = status if is_error else None
    else:
        is_error = bool(kwargs.get("is_error", False))
        error_kind = kwargs.get("error_kind")
    return SimpleNamespace(is_error=is_error, error_kind=error_kind, dur_ms=dur_ms)
```

Callers:

- SANR-2: `_build_subagent_v4_summary(kwargs, duration_key="duration", is_error_from_status=False)`
- SANR-5: `_build_subagent_v4_summary(kwargs, duration_key="duration_seconds", is_error_from_status=True)`

The two emission paths in `tools/delegate_tool.py` use different kwarg names: `subagent.tool_complete` forwards the child's `tool.completed` kwargs verbatim (`duration` from `run_agent.py:11363,11813`), while `subagent.complete` uses `duration_seconds` (`delegate_tool.py:1760`). Both verified by inspection.

### Behavior table

| Sequence                                                                     | Final state                                                              |
|------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| start → tool(A) → tool_complete(A, ok)                                       | 1 child, done, `error_count==0`                                          |
| start → tool(A) → tool(B) → tool_complete(A, ok) → tool_complete(B, err=EACCES) | 2 children, B carries error glyph, `error_count==1`, badge `1 error`     |
| start → tool(A) → (no complete) → subagent.complete                          | 1 child stuck in STREAMING; panel `subtree_done=True` per SANR-5         |
| tool with unknown `subagent_id`                                              | dropped silently                                                         |
| tool_complete with unknown `tool_call_id`                                    | dropped silently                                                         |
| tool with `tool_call_id=None`                                                | dropped silently                                                         |

### Tests (7) — `TestSANR2NestedChildren`

- `test_tool_event_mounts_child_panel` — start + tool → one `ChildPanel` is a child of the `SubAgentPanel`.
- `test_tool_complete_sets_result_summary_with_correct_dur_ms` — emit `duration=1.5` (seconds) → `child._result_summary_v4.dur_ms == 1500`.
- `test_tool_complete_propagates_error_kind` — `is_error=True, error_kind="EACCES"` → summary fields match.
- `test_tool_complete_increments_panel_error_count` — `is_error=True` → `panel.error_count == 1` (via `_notify_child_complete` through `ChildPanel.set_result_summary`).
- `test_two_concurrent_children_no_crosstalk` — start + tool(A) + tool(B) + complete(A) + complete(B) → both rendered, both done.
- `test_unknown_subagent_id_dropped` — tool event with `subagent_id="ghost"` → no mount, no exception.
- `test_tool_complete_does_not_double_count` — single child complete → `panel.error_count == 1` not 2 (regression guard for HIGH-5 from review pass 1).

---

## SANR-3 — Reasoning region

### Problem

Spec A emits `subagent.reasoning_open` / `subagent.reasoning_delta` / `subagent.reasoning_close`. No current code to render child reasoning inside the `SubAgentPanel` body. Spec A also retains the legacy `subagent.thinking` event for gateway compat — Spec C **ignores** it (the `reasoning_*` envelope is the canonical surface; rendering `thinking` would double-display).

### Fix

New file `hermes_cli/tui/sub_agent_reasoning.py`:

```python
"""SubAgentReasoningRegion — body slot inside SubAgentPanel for child reasoning text.

Spec C SANR-3. Defined in concept v3.8 § "SubAgent body content".
"""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

# Cap reasoning buffer length to keep Static.update cost bounded on long
# reasoning bursts. ~500 deltas × ~200 chars = 100 KB upper bound on
# re-render input. Older deltas drop off the head (mirrors a tail-only
# rolling window — child's most recent thought is what the user wants).
_REASONING_BUFFER_CAP = 500


class SubAgentReasoningRegion(Vertical):
    """Hidden-by-default container; one per SubAgentPanel; holds child reasoning text.

    Lifecycle:
      - constructed on subagent.reasoning_open
      - append(text) called on each subagent.reasoning_delta
      - finalize() called on subagent.reasoning_close
    """
    DEFAULT_CSS = "SubAgentReasoningRegion { height: auto; }"

    def __init__(self) -> None:
        super().__init__()
        self._buffer: list[str] = []
        self._static: "Static | None" = None
        self._finalized: bool = False

    def compose(self) -> ComposeResult:
        # Empty Static — populated on first append() via update().
        self._static = Static("", classes="--reasoning-text")
        yield self._static

    def append(self, text: str) -> None:
        """Append a delta; cap buffer; re-render via Static.update.

        TCSS owns visual styling (italic + dim colour) via the .--reasoning-text
        class — do not pass a styled Text here, or styling double-applies.

        Static.update replaces content; we keep the buffer locally and update
        with the joined string each delta. Static does not cache visual Strips
        the way RichLog does (project memory feedback_richlog_strip_caching.md
        applies to RichLog only).
        """
        if not text:
            return
        self._buffer.append(text)
        if len(self._buffer) > _REASONING_BUFFER_CAP:
            self._buffer = self._buffer[-_REASONING_BUFFER_CAP:]
        if self._static is None:
            return  # not mounted yet — append() called before compose()
        self._static.update("".join(self._buffer))

    def finalize(self) -> None:
        """No-op today; placeholder for future collapse-to-summary behaviour."""
        self._finalized = True


class SubAgentResponseRegion(Vertical):
    """Body slot inside SubAgentPanel for the child's final response text.

    Mounted once on subagent.complete from kwargs['summary'] (Spec A retained
    this in complete_kwargs at delegate_tool.py:1761).
    """
    DEFAULT_CSS = "SubAgentResponseRegion { height: auto; }"

    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text or ""

    def compose(self) -> ComposeResult:
        yield Static(self._text, classes="--response-text")
```

In `services/tools.py`:

```python
def _on_subagent_reasoning_open(self, kwargs):
    panel = self._lookup_ready_panel(kwargs)
    if panel is None:
        return
    region = getattr(panel, "_reasoning_region", None)
    if region is not None and region.is_mounted:
        return  # already open; idempotent
    from hermes_cli.tui.sub_agent_reasoning import SubAgentReasoningRegion
    region = SubAgentReasoningRegion()
    panel._reasoning_region = region
    # Mount at the top of the body so reasoning visually precedes nested calls.
    first = panel._body.children[0] if panel._body.children else None
    panel._body.mount(region, before=first) if first is not None else panel._body.mount(region)

def _on_subagent_reasoning_delta(self, kwargs, preview):
    panel = self._lookup_ready_panel(kwargs)
    if panel is None:
        return
    region = getattr(panel, "_reasoning_region", None)
    if region is None:
        return
    region.append(preview or "")

def _on_subagent_reasoning_close(self, kwargs):
    panel = self._lookup_ready_panel(kwargs)
    if panel is None:
        return
    region = getattr(panel, "_reasoning_region", None)
    if region is None:
        return
    region.finalize()
    # Region stays mounted — close marks end-of-span, not removal.

def _close_open_reasoning_region(self, panel) -> None:
    """Helper invoked from tool/tool_complete to defensively close a span."""
    region = getattr(panel, "_reasoning_region", None)
    if region is not None and not region._finalized:
        region.finalize()
```

Wiring in `handle_subagent_event`:

```python
if event_type == "subagent.reasoning_open":
    try: self._on_subagent_reasoning_open(kwargs)
    except Exception: logger.exception("reasoning_open handler failed")
    return
if event_type == "subagent.reasoning_delta":
    try: self._on_subagent_reasoning_delta(kwargs, preview)
    except Exception: logger.exception("reasoning_delta handler failed")
    return
if event_type == "subagent.reasoning_close":
    try: self._on_subagent_reasoning_close(kwargs)
    except Exception: logger.exception("reasoning_close handler failed")
    return
if event_type == "subagent.thinking":
    return  # legacy event — ignored by Spec C; gateway/ACP consume directly
```

### TCSS / DESIGN.md / COMPONENT_VAR_DEFAULTS

Three coordinated edits required so the new classes survive both DESIGN.md round-trip and missing-skin fallback (project memory `feedback_skin_design_md_overrides_tcss.md`, `reference_single_level_css_var.md`). DESIGN.md `component_vars` values must be **bare hex literals**, not `$`-refs (single-level resolution silently falls back to `#00d7ff`).

1. `hermes_cli/skins/hermes/DESIGN.md` — append to the existing `component_vars` block (sits near `sub-agent-border: '#666666'` at line 225):

```yaml
component_vars:
  # ... existing entries ...
  sub-agent-reasoning-text-color: '#888888'   # SubAgentReasoningRegion .--reasoning-text — italic + dim child reasoning
  sub-agent-response-text-color:  '#d8d8d8'   # SubAgentResponseRegion .--response-text — child's final summary
```

2. `hermes_cli/tui/theme_manager.py::COMPONENT_VAR_DEFAULTS` — add fallbacks matching DESIGN.md so a partial skin still resolves:

```python
"sub-agent-reasoning-text-color": VarSpec(default="#888888", optional_in_skin=True,
    description="SubAgent body reasoning row text colour (italic dim).", category="status"),
"sub-agent-response-text-color":  VarSpec(default="#d8d8d8", optional_in_skin=True,
    description="SubAgent body response row text colour.", category="status"),
```

3. `hermes_cli/tui/hermes.tcss` — add component rules referencing the new `$`-vars:

```css
SubAgentReasoningRegion .--reasoning-text { color: $sub-agent-reasoning-text-color; text-style: italic; }
SubAgentResponseRegion  .--response-text  { color: $sub-agent-response-text-color; }
```

The `italic` text-style is applied via TCSS, not via `rich.text.Text(style="italic dim")` in `SubAgentReasoningRegion.append`. **Revise `append` to pass plain text** so TCSS owns the visual treatment (matches project convention; avoids double-styling):

```python
def append(self, text: str) -> None:
    if not text:
        return
    self._buffer.append(text)
    if len(self._buffer) > _REASONING_BUFFER_CAP:  # see "Buffer cap" below
        self._buffer = self._buffer[-_REASONING_BUFFER_CAP:]
    if self._static is None:
        return
    self._static.update("".join(self._buffer))  # plain str; TCSS styles it
```

No raw hex in TCSS or .py source — IL-2 gate compliant.

### Tests (6) — `TestSANR3Reasoning`

- `test_reasoning_open_mounts_region_at_top_of_body` — event → region is `panel._body.children[0]`.
- `test_reasoning_delta_appends_and_renders` — three deltas → static's renderable plain text equals concatenation.
- `test_reasoning_delta_without_open_dropped` — delta with no prior open → no exception, no static.
- `test_reasoning_close_calls_finalize` — region's `_finalized` flag set.
- `test_legacy_thinking_event_ignored` — `subagent.thinking` dispatched → no region mount, no exception.
- `test_reasoning_reopen_after_close_reuses_region` — open, close, open again → second `_on_subagent_reasoning_open` returns early at the `is_mounted` guard; region remains the same instance (no duplicate mount); subsequent deltas append to the same buffer.

---

## SANR-4 — Response region (mounted from `subagent.complete`)

### Problem

Spec A's `subagent.complete` carries `kwargs["summary"]` (`delegate_tool.py:1761`, capped 500 chars). No current rendering surface inside `SubAgentPanel`. (No separate `subagent.response_text` event — see Spec A SAEV-4 dropped note.)

### Fix

In `_on_subagent_complete` (shared with SANR-5):

```python
def _on_subagent_complete(self, kwargs):
    panel = self._lookup_ready_panel(kwargs)
    if panel is None:
        return

    self._close_open_reasoning_region(panel)

    # SANR-4: mount response region if there is a summary and it isn't an error.
    summary_text = kwargs.get("summary") or ""
    status = kwargs.get("status")
    if summary_text and status == "completed":
        from hermes_cli.tui.sub_agent_reasoning import SubAgentResponseRegion
        panel._body.mount(SubAgentResponseRegion(summary_text))

    # SANR-5: finalisation
    rs = _build_subagent_v4_summary(
        kwargs, duration_key="duration_seconds", is_error_from_status=True,
    )
    panel.set_result_summary_v4(rs)
    self._subagent_panels.pop(kwargs.get("subagent_id"), None)
```

### Tests (4) — `TestSANR4Response`

- `test_response_region_mounted_on_complete_with_summary` — complete with `summary="hello"`, `status="completed"` → final body child is `SubAgentResponseRegion` with text "hello".
- `test_no_response_region_on_error_complete` — `status="failed"` → no `SubAgentResponseRegion` mounted.
- `test_no_response_region_on_empty_summary` — `summary=""` → no `SubAgentResponseRegion` mounted.
- `test_response_region_under_panel_index_cleared` — after complete, `subagent_id` no longer in `self._subagent_panels`.

---

## SANR-5 — `subagent.complete` finalisation

### Problem

`SubAgentPanel.subtree_done` is set today only via `_notify_child_complete` when `completed_child_count >= child_count`. If a subagent emits `complete` without firing any nested `tool_complete` (e.g. reasoning-only run), `subtree_done` never flips.

### Fix

Same `_on_subagent_complete` shown in SANR-4. `panel.set_result_summary_v4(rs)` flips `subtree_done = True` inside `SubAgentPanel.set_result_summary_v4` (`sub_agent_panel.py:287`). No need to set the reactive manually.

Uses the consolidated `_build_subagent_v4_summary` helper from SANR-2 with `duration_key="duration_seconds"` and `is_error_from_status=True`. See helper definition under SANR-2.

### Tests (3) — `TestSANR5Complete`

- `test_complete_marks_subtree_done_with_no_children` — start → complete → `panel.subtree_done is True`.
- `test_complete_clears_index` — after complete, `subagent_id` removed from `self._subagent_panels`.
- `test_complete_with_failed_status_sets_panel_error_class` — `status="failed"` → header has `--error` class via `SubAgentHeader.set_error`.

---

## SANR-6 — Concurrent sibling subagents

Test-only validation that `subagent_id`-keyed routing keeps concurrent subagents separate.

### Tests (2) — `TestSANR6Concurrent`

- `test_two_subagents_no_event_crosstalk` — start(A) + start(B) + tool(A) + tool(B) + complete(A) + complete(B) → each panel has exactly one child; neither panel has the other's child.
- `test_two_subagents_mixed_outcomes` — A completes ok, B fails → A panel `--done`, B panel `--error`.

---

## Implementation order

1. **SANR-1** — panel mount. Dependency for SANR-2..5.
2. **SANR-2** — nested ChildPanels.
3. **SANR-5** — completion finalisation (small but unblocks visual demos).
4. **SANR-3** — reasoning region + new file `sub_agent_reasoning.py`.
5. **SANR-4** — response region (shares `_on_subagent_complete` with SANR-5).
6. **SANR-6** — concurrent validation (test-only).

DESIGN.md + TCSS + COMPONENT_VAR_DEFAULTS additions land with SANR-3. The new file `sub_agent_reasoning.py` defines **both** `SubAgentReasoningRegion` (SANR-3) and `SubAgentResponseRegion` (SANR-4); SANR-4 only adds the mount-call wiring in `services/tools.py`. Both classes' styling vars are added in the SANR-3 step.

---

## Test file layout

```python
# tests/tui/test_subagent_nesting.py
class TestSANR1Mount:            ...  # 6 tests
class TestSANR2NestedChildren:   ...  # 7 tests
class TestSANR3Reasoning:        ...  # 6 tests
class TestSANR4Response:         ...  # 4 tests
class TestSANR5Complete:         ...  # 3 tests
class TestSANR6Concurrent:       ...  # 2 tests
# Total: 28 tests
```

Targeted-test list edits in `.claude/CLAUDE.md` Testing section:

1. **Extend** the existing `services/tools.py` row: append `test_subagent_nesting.py` to its test-file list.
2. **Add** a new row: `Changed sub_agent_panel.py / sub_agent_reasoning.py → test_subagent_nesting.py, test_sub_agent_panel.py (existing)`.

Test harness: minimal `HermesApp` subclass with only `OutputPanel` + `MessagePanel`; pre-seed `self.app._active_streaming_blocks` with a synthetic `StreamingToolBlock` wrapped in a `ToolPanel` whose `_body_pane` is a real `BodyPane`. No real subagent spawn. Use `run_test()` for the mount-tree assertions.

---

## Race window contract

Spec C SANR-1 fallback path (mount under `current_message` when delegate_task block already closed) accepts a small visual cost: child activity rendered without a delegate_task header above it. This is the chosen behaviour over either (a) holding the delegate_task block open until `subagent.complete` (would couple state-machine across Specs B/C and Spec A's emission timing) or (b) silently dropping events (would lose the entire subagent tree on a tight race). The fallback is rare in practice — `subagent.start` is emitted at `delegate_tool.py:1446` immediately after the delegate_task tool starts, well before the parent agent can close the block.
