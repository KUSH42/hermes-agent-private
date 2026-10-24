---
title: Output Pane + Streaming Pipeline Deep Audit
date: 2026-05-03
auditor: claude-opus-4-7
scope:
  - hermes_cli/tui/widgets/output_panel.py
  - hermes_cli/tui/response_flow.py
  - hermes_cli/tui/inline_prose.py
  - hermes_cli/tui/io_boundary.py
  - hermes_cli/tui/character_pacer.py
  - hermes_cli/tui/content_classifier.py
  - hermes_cli/tui/streaming_microcopy.py
  - hermes_cli/tui/sub_agent_panel.py
  - hermes_cli/tui/preview_panel.py
  - hermes_cli/tui/execute_code_block.py
  - hermes_cli/tui/write_file_block.py
concept_docs:
  - docs/project_output_pane_spec.md
  - reference_output_panel_mount_order.md
  - reference_textual_mount_order.md
status: DRAFT
totals:
  HIGH: 4
  MED:  7
  LOW:  6
---

# Top-line summary

The streaming pipeline is in good shape after the multi-week hardening waves
(Spec A streaming exception sweep, SR-1..SR-8 reveal unification, STR-1..STR-13,
ER-1..ER-5, plus the Apr-28 SF-1..SF-4 cadence work). The classifier deadline,
character pacer correctness, fence-state reset, and IO-boundary worker dispatch
are all sound.

The biggest issue surfaced by this audit is **doc/contract drift**: the
canonical mount-order references (`reference_output_panel_mount_order.md` and
`docs/project_output_pane_spec.md`) describe a `ToolPendingLine` that is no
longer composed by `OutputPanel.compose()`. One real call site
(`HermesApp._mount_inline_media`, app.py:1417–1426) still queries it as the
mount anchor, so it falls into the `NoMatches` branch and mounts at the very
end of OutputPanel — after `LiveLineWidget`/`ThinkingWidget` — violating the
suffix invariant the spec was written to protect.

Most other findings are MED/LOW: a few silent swallows that bypass the
exception-handling rules in `.claude/CLAUDE.md`, one accumulating failure
counter that never resets on success, and several places where contract drift
should be reflected in the spec text.

# Findings

---

## OS-H1 — `_mount_inline_media` mounts after live-anchor when ToolPendingLine missing
**Severity:** HIGH
**Contract cited:** `reference_output_panel_mount_order.md` ("All dynamic
content mounts use `before=output.tool_pending` as anchor"); spec freeze of
the suffix invariant `[LiveLineWidget, ThinkingWidget]`.
**File:** `hermes_cli/tui/app.py:1417–1426`

### Problem
`HermesApp._mount_inline_media` does:
```python
try:
    tool_pending = output.query_one(ToolPendingLine)
    output.mount(widget, before=tool_pending)
except NoMatches:
    output.mount(widget)            # <-- mounts AT END
except Exception:
    pass
```
But `OutputPanel.compose()` (widgets/output_panel.py:254-260) only yields
`StartupBannerWidget`, `LiveLineWidget`, `ThinkingWidget` — there is no
`ToolPendingLine`. Every call therefore takes the `NoMatches` path and
appends the InlineMediaWidget *after* `LiveLineWidget` and `ThinkingWidget`,
breaking the suffix invariant called out in
`reference_output_panel_mount_order.md`. After the next turn, the widget is
stranded below the new turn's content (the exact bug the doc warns about).

The outer `except Exception: pass` additionally swallows every other failure
silently (no `_log.exception`), against the §"Exception handling" rule in
`.claude/CLAUDE.md`.

### Fix
Replace the `ToolPendingLine` query with `output._live_anchor()`, the helper
that already exists for this purpose (used by `new_message`, `echo_user_message`,
`open_streaming_tool_block`, `mount_tool_block`):
```python
try:
    output = self.query_one(OutputPanel)
    widget = InlineMediaWidget(url=url, kind=kind)
    anchor = output._live_anchor()
    if anchor is not None:
        output.mount(widget, before=anchor)
    else:
        output.mount(widget)
except NoMatches:
    _log.debug("_mount_inline_media: OutputPanel not mounted", exc_info=True)
except Exception:
    _log.exception("_mount_inline_media: failed to mount InlineMediaWidget")
```
Also drop the now-unused `ToolPendingLine` import.

---

## OS-H2 — Mount-order spec drift: ToolPendingLine no longer in compose
**Severity:** HIGH
**Contract cited:** `docs/project_output_pane_spec.md` line 14 ("trio
`[ToolPendingLine, ThinkingWidget, LiveLineWidget]` must be last");
`reference_output_panel_mount_order.md` lines 7–13 ("OutputPanel compose
order (fixed, always at bottom): … ToolPendingLine, ThinkingWidget,
LiveLineWidget").
**File:** `hermes_cli/tui/widgets/output_panel.py:254-260`

### Problem
The reference docs are authoritative for any agent reading the codebase, but
the actual `compose()` is:
```python
yield StartupBannerWidget(id="startup-banner")
yield LiveLineWidget(id="live-line")
yield ThinkingWidget(id="thinking")
```
(note the order is also `LiveLineWidget` before `ThinkingWidget`, not the
opposite as stated in the spec). `_live_anchor()` walks the pair correctly,
but the public spec is wrong. This causes confusion in any audit/spec
referencing the trio (e.g. body of OS-H1 above), and produces dead/cargo-cult
code (OS-H1's `query_one(ToolPendingLine)`).

### Fix
Edit `docs/project_output_pane_spec.md` and
`reference_output_panel_mount_order.md` to:
- Remove `ToolPendingLine` from the canonical trio (it was deleted in some
  earlier sweep; spec was not updated).
- Document the actual suffix as `[LiveLineWidget, ThinkingWidget]`.
- Document that the canonical anchor is `OutputPanel._live_anchor()`, which
  prefers `LiveLineWidget` then falls back to `ThinkingWidget`.
- Add a one-line changelog entry noting the drift was closed on 2026-05-03.

---

## OS-H3 — `OutputPanel.on_mount` silently drops banner-width signal
**Severity:** HIGH
**Contract cited:** `.claude/CLAUDE.md` §"Exception handling" rule 1; banner
race remediation tracked in `project_r4_th1_tte_banner_race.md`
(STARTUP_BANNER_READY event + 2 s wait gate).
**File:** `hermes_cli/tui/widgets/output_panel.py:201-212`, also lines 398-408.

### Problem
```python
def on_mount(self) -> None:
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
            OUTPUT_PANEL_WIDTH_READY.set()
    except Exception:
        # best-effort UI update; widget may not be mounted
        pass
```
The startup-banner daemon thread blocks on `OUTPUT_PANEL_WIDTH_READY` (see
the spec note that the width is signalled here). If anything in this block
raises (e.g. `_startup_output_panel_width` setattr, a future watcher), the
event never fires and the banner thread hangs the full 2-second
`STARTUP_BANNER_READY.wait` timeout, producing the same blank-screen race
the R4-T-H1 fix was meant to close. The comment "best-effort" is wrong here
— the event must be set or the banner falls back, but there is no fallback
path either.

The same pattern repeats at lines 398-408 in `on_resize` (recovers via
`on_resize` re-entry only).

### Fix
Replace bare `except Exception: pass` with `_log.exception(...)` and ensure
the event is set unconditionally if width > 0:
```python
def on_mount(self) -> None:
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
    except Exception:
        _log.exception("OutputPanel.on_mount: failed to publish width")
    finally:
        # if width still not published, on_resize will retry
        if getattr(self.app, "_startup_output_panel_width", 0) > 0:
            OUTPUT_PANEL_WIDTH_READY.set()
    ...
```

---

## OS-H4 — `_user_scrolled_up` setter cannot exit JUMPED state
**Severity:** HIGH
**Contract cited:** Focus/Nav Spec H, W-11 tri-state ScrollState; documented
behaviour in `project_focus_nav_concept.md` (ScrollState tri-state).
**File:** `hermes_cli/tui/widgets/output_panel.py:84-92`

### Problem
```python
@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    """W-11: writing True → ANCHORED; writing False → PINNED."""
    self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
```
Many sites still write `panel._user_scrolled_up = False` (echo_user_message at
app.py:1460, watch_scroll_y at line 140, and others). When current state is
`JUMPED`, writing `True` clobbers it to `ANCHORED` (correct), but writing
`False` jumps straight to `PINNED` — *bypassing* the ANCHORED state that
`on_scroll_down` deliberately routes JUMPED→ANCHORED through. Net effect:
programmatic browse-jump (JUMPED) followed by a single user echo silently
dismisses the jump-hint badge instead of preserving it until the user
manually scrolls.

### Fix
Either (a) drop the legacy bool setter and migrate writers to the explicit
`scroll_state = ...` enum, or (b) make the setter idempotent for JUMPED:
```python
@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    if not v and self.scroll_state == ScrollState.JUMPED:
        return  # JUMPED→PINNED only via watch_scroll_y reaching live edge
    self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
```
Add a regression test pinning the JUMPED→user-echo→still-JUMPED behaviour.

---

## OS-M1 — `CharacterPacer._reveal_failure_count` never resets on success
**Severity:** MED
**Contract cited:** `project_wrk_worker_exception_discipline.md` (WRK-10x,
`_reveal_failure_count` documented as bounded retry counter).
**File:** `hermes_cli/tui/character_pacer.py:42, 121-129`

### Problem
The pacer increments `_reveal_failure_count` on every `on_reveal` exception
and self-disables after 3 consecutive failures. But there is no reset path:
a single transient error months apart accumulates until the third one
permanently disables the pacer for the rest of the session.

### Fix
Reset to zero after a successful emit:
```python
if batch:
    try:
        self._on_reveal("".join(batch))
        self._reveal_failure_count = 0   # success — clear backlog
    except Exception:
        self._reveal_failure_count += 1
        ...
```

---

## OS-M2 — `safe_run` swallows TimeoutExpired when caller passes no `on_timeout`
**Severity:** MED
**Contract cited:** `.claude/CLAUDE.md` §"Exception handling" rule 1
("Never silently swallow exceptions").
**File:** `hermes_cli/tui/io_boundary.py:308-312`

### Problem
```python
except subprocess.TimeoutExpired as exc_te:
    elapsed = float(timeout)
    if on_timeout is not None:
        _safe_callback(app, on_timeout, elapsed)
    return
```
When `on_timeout=None` (the default for `safe_open_url`/`safe_edit_cmd`), a
timeout is dropped on the floor with no log entry and no `on_error` fallback.
Caller has no way to know the subprocess timed out; the worker simply
disappears.

### Fix
Always log; if no `on_timeout` callback, route through `on_error` so the
caller's existing error path fires:
```python
except subprocess.TimeoutExpired as exc_te:
    elapsed = float(timeout)
    _log.warning("safe_run: %r timed out after %.1fs", cmd[0], elapsed)
    if on_timeout is not None:
        _safe_callback(app, on_timeout, elapsed)
    elif on_error is not None:
        _safe_callback(app, on_error, exc_te, "")
    return
```

---

## OS-M3 — `OutputPanel.on_resize` swallows width-publish failure silently
**Severity:** MED
**Contract cited:** `.claude/CLAUDE.md` §"Exception handling" rule 1.
**File:** `hermes_cli/tui/widgets/output_panel.py:398-408`

### Problem
```python
if not OUTPUT_PANEL_WIDTH_READY.is_set():
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
            OUTPUT_PANEL_WIDTH_READY.set()
    except Exception:
        pass
```
Same anti-pattern as OS-H3 in a recovery path. If the on_mount path failed
and on_resize also fails silently, the banner thread hangs to its 2-second
timeout with no diagnostic.

### Fix
`_log.exception(...)` instead of bare `pass`; same fix as OS-H3.

---

## OS-M4 — `_mount_inline_media` outer swallow loses every error
**Severity:** MED (folded into OS-H1 above; tracked separately for changelog)
**Contract cited:** `.claude/CLAUDE.md` §"Exception handling".
**File:** `hermes_cli/tui/app.py:1425-1426`

### Problem
The outermost `except Exception: pass` masks not only NoMatches (already
handled) but also any failure inside `InlineMediaWidget.__init__` or
`output.mount`. Errors here are user-visible (no media player ever appears)
but invisible to logs.

### Fix
See OS-H1 fix block.

---

## OS-M5 — Spec status header missing (DRAFT/APPROVED/IMPLEMENTED)
**Severity:** MED
**Contract cited:** `.claude/CLAUDE.md` §"Specs / Status lifecycle"
("Every spec header must have `**Status:** DRAFT | APPROVED | IMPLEMENTED`").
**File:** `docs/project_output_pane_spec.md`

### Problem
The spec is older than the current lifecycle convention; its frontmatter
has `name`, `description`, `type`, but no `Status:` line. Other specs in
`docs/` and `~/.hermes/` carry it.

### Fix
Add `**Status:** IMPLEMENTED` (or whatever lifecycle stage applies) at the
top of the body, plus a note that the doc has been kept in sync with the
2026-05-03 audit.

---

## OS-M6 — `flush_live` re-acquires `current_message` instead of caching
**Severity:** MED
**Contract cited:** PHASE×KIND×DENSITY frame, concept.md (single
write-site discipline).
**File:** `hermes_cli/tui/widgets/output_panel.py:354-396`

### Problem
`flush_live` resolves `self.current_message` twice (lines 372 and 392) with
an inline comment "(re-acquire msg independently)". Between those two
resolutions, no operation can change which MessagePanel is current — the
only mutation in between (`engine.process_line(live._buf)`) does not mount
new panels. The `msg2 = self.current_message` re-query is dead defence
that obscures intent.

### Fix
Reuse `msg` from the first resolution; if `msg is None` after the first
branch, fall through. Simplifies the function to one resolution.

---

## OS-M7 — `_route_partial` clears active block on transient feed_partial errors
**Severity:** MED
**Contract cited:** `project_str_streaming_hardening.md` (STR-13, partial-detach guard).
**File:** `hermes_cli/tui/response_flow.py:727-738`

### Problem
```python
except Exception:
    _log.exception("_route_partial: feed_partial raised (block likely unmounted); clearing")
    self._reset_fence_state()
    self._active_block = None
```
A single transient `feed_partial` failure (e.g. a brief CSI-parse glitch)
drops the active block. Subsequent code lines arriving while still in
`IN_CODE` state will land in `_dispatch_non_normal_state` with
`_active_block is None` — which transitions back to NORMAL but
re-classifies them as prose, scattering the rest of the in-progress fence
across prose lines.

### Fix
Distinguish "block unmounted" (set `_active_block=None`, drop state) from
"feed_partial transient error" (log and continue):
```python
except RuntimeError:
    _log.exception("...; clearing")
    self._reset_fence_state()
    self._active_block = None
except Exception:
    _log.exception("_route_partial: transient feed_partial error; preserving block")
```

---

## OS-L1 — `OutputPanel._update_active_file_offscreen` swallows app lookup
**Severity:** LOW
**File:** `hermes_cli/tui/widgets/output_panel.py:153-165`

### Problem
`except Exception: # widget absent or unmounted` returns early without
logging. Comment explains intent so this is on the edge of compliant per
.claude/CLAUDE.md, but a `_log.debug(..., exc_info=True)` would make
diagnosing real bugs (e.g. a typo on the reactive name) much faster.

### Fix
Add `_log.debug(..., exc_info=True)` before the `return`.

---

## OS-L2 — `OutputPanel._update_scroll_badge` redundantly clears anchored count
**Severity:** LOW
**File:** `hermes_cli/tui/widgets/output_panel.py:237-248`

### Problem
`_update_scroll_badge` resets `_anchored_pending_count = 0` whenever
`scroll_state == ScrollState.PINNED`. But that counter is also reset by
`scroll_end_if_pinned`. Two write sites for the same state field is a
minor drift from the "single write site" pattern.

### Fix
Move the reset into `watch_scroll_state` (transition PINNED→...→PINNED is
the only legal reset).

---

## OS-L3 — `OutputPanel.action_cancel_streaming` checks both `cli` and `agent`
**Severity:** LOW
**File:** `hermes_cli/tui/widgets/output_panel.py:105-115`

### Problem
The two-step `getattr(self.app, "cli", None)` then `getattr(cli, "agent")`
pattern is verbose and the bare `except Exception` is overly broad. After
SVC-1..14 hardening the cli/agent objects are reliably available during
streaming.

### Fix
Tighten to `AttributeError`:
```python
try:
    self.app.cli.agent.interrupt()
except AttributeError:
    _log.debug("cancel_streaming: cli/agent not available")
except Exception:
    _log.exception("cancel_streaming: agent.interrupt() failed")
```

---

## OS-L4 — `_emoji_mounts` cap not reset between turns of same panel
**Severity:** LOW
**File:** `hermes_cli/tui/response_flow.py:1314, 1199-1219`

### Problem
`_emoji_mounts` is reset in `flush()` (per-turn), but the cap-check at
1213 silently skips emojis after 50. Per-turn that is fine, but `flush()`
also resets at end-of-turn — there is no per-message visible signal that
50 emojis got dropped. Per `project_spec_e_buffer_caps_perf.md` (M1/M4/M9/M10),
buffer-cap drops should surface a UI hint or footer chip, not just a debug
log.

### Fix
Track dropped count and surface as a `+N more` footer chip when nonzero,
mirroring the citation/footnote drop-cap pattern already in the code.

---

## OS-L5 — `WriteFileBlock.complete` swallows pacer flush failure
**Severity:** LOW
**File:** `hermes_cli/tui/write_file_block.py:250-252`

### Problem
```python
if self._pacer is not None:
    self._pacer.flush()
    self._pacer.stop()
```
No try/except. `CharacterPacer.flush()` itself catches inside `_stop_timer`,
but if `on_reveal` (i.e. `append_content_chars`) raises during the final
drain, the rest of `complete()` (re-highlight, `_completed=True`, header
finalization) is skipped — leaving the block in a half-finalized state with
streaming-state CSS classes still applied.

### Fix
Wrap the flush in a try/except that logs and proceeds:
```python
if self._pacer is not None:
    try:
        self._pacer.flush()
    except Exception:
        _log.exception("WriteFileBlock.complete: pacer flush failed")
    finally:
        self._pacer.stop()
```

---

## OS-L6 — `ExecuteCodeBlock._flush_pending` panel-id query path
**Severity:** LOW
**File:** `hermes_cli/tui/execute_code_block.py:439-449`

### Problem
`self.app.query_one("#output-panel")._user_scrolled_up` — querying by
hard-coded id is fragile if the panel id ever changes. `OutputPanel` is a
unique class so `query_one(OutputPanel)` would be stronger.

### Fix
`from hermes_cli.tui.widgets.output_panel import OutputPanel; ... self.app.query_one(OutputPanel)._user_scrolled_up`

---

# Out of scope / verified-good

The following surfaces were checked and look healthy:

- `content_classifier.py` — STR-7 cap, 50 ms deadline, `lru_cache` size 32,
  truncates before caching. Clean.
- `inline_prose.py` — InlineImageCache LRU+refcount+resize-invalidate;
  Kitty delete on eviction; SIXEL fallback warning gated by once-flag.
- `streaming_microcopy.py` — pure rendering, no IO, MCC-1 invariant
  preserved.
- `sub_agent_panel.py` — exception swallows are all `_log.debug(..., exc_info=True)`
  with explicit comments.
- `preview_panel.py` — worker cancellation checked before/after blocking
  read; OSError narrowed; PreviewReady/PlainReady messages routed via
  post_message (thread-safe).
- `response_flow.py` — fence-state reset (`_reset_fence_state`) called from
  every state-transition path; `_partial` cleared on `_clear_partial_preview`;
  buffer caps `_MAX_FOOTNOTES`, `_MAX_CITATIONS`, `_MAX_MATH_LINES`,
  `_MAX_CODE_FENCE_BUFFER` all enforced with WARNING logs.

# Recommended order of fix

1. OS-H1 + OS-H2 + OS-M4 together (single doc + single call site).
2. OS-H3 + OS-M3 (banner-width race recovery).
3. OS-H4 (ScrollState JUMPED preservation) — needs a small regression test.
4. OS-M1, OS-M2, OS-M7 (worker-discipline + IO-boundary hygiene).
5. The remaining MED/LOW items can ride a sweep PR.
