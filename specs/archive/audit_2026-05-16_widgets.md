# Widget / OutputPanel / Media subsystem audit — 2026-05-16

Fresh audit. Scope: `hermes_cli/tui/widgets/{output_panel,inline_media,image_bar,thinking,renderers,prose,message_panel,media}.py`,
`hermes_cli/tui/pane_manager.py`, and the three concept docs (`project_output_pane_spec.md`,
`reference_output_panel_mount_order.md`, `spec_thinking_chroma_gradient.md`).

Verdict: subsystem is mostly stable. **2 HIGH** counter/state-tracking leaks, **6 MED**
behaviour / spec-drift issues, **5 LOW** doc/log polish items. None block the freeze.

---

## HIGH

### H-1 — `MediaWidget.on_unmount` does not decrement `_active_media_count`
- File: `hermes_cli/tui/widgets/media.py:275-281`
- Problem: `_start_playback` increments `app._active_media_count`; the matching
  decrement lives only on `_on_end` (natural playback end). If the widget is
  unmounted while `state == "playing"` — pane swap, turn eviction, app shutdown,
  user removing the URL chip — the counter leaks. After enough leaked widgets the
  `max_concurrent` gate at `media.py:230` permanently rejects new playback even
  though no controller is alive.
- Fix: in `on_unmount`, if `self.state == "playing"` and `self._ctrl is not None`,
  call `app._dec_active_media()` (or fall back to the inline `max(0, …-1)` form
  used at `media.py:268`) before stopping the controller. Mirror the test in
  `_on_end` — the two paths must be the only places that decrement.

### H-2 — Outgoing `AttachmentBar` tracking structures desynchronise with the DOM
- File: `hermes_cli/tui/widgets/inline_media.py:600-609`, `hermes_cli/tui/widgets/image_bar.py:126-149`
- Problem: `AttachmentBar.add_image` (`inline_media.py:573-598`) populates
  `self._chips_by_key`, `self._chip_order`, and `self._paths` for both
  directions. The outgoing-only mutation paths skip them:
  - `AttachmentBar.remove_image` (line 600-609) deletes the DOM chip via
    `.remove()` but never pops the entry from `_chips_by_key` / `_chip_order` /
    `_paths`.
  - `ImageBar.update_images` (image_bar.py:126-149) is the primary outgoing
    entry point per the class comment ("primary entry point for
    watchers.py:234"); it diff-mounts `AttachmentChip` directly and never
    touches `_chips_by_key` / `_chip_order` / `_paths` at all.
  Result: outgoing `_chips_by_key` only ever grows (or is wiped by `clear()`),
  and `_dedupe_key()` lookups against it return stale state. The dedupe check at
  `inline_media.py:578` therefore misfires for outgoing — a path re-added after
  removal is silently treated as a duplicate. `_paths` and `_chip_order` carry
  the same drift.
- Fix: either (a) make `remove_image` and `update_images` maintain the three
  structures in lockstep with the DOM, or (b) gate `_chips_by_key`/`_chip_order`/
  `_paths` mutations on `self._direction == "inbound"` in `add_image` and remove
  the unused `direction == "outgoing"` paths; document the chosen invariant.

---

## MEDIUM

### M-1 — `InlineImage.watch_image(None)` does not delete the prior TGP image
- File: `hermes_cli/tui/widgets/inline_media.py:213-235`
- Problem: when `new_image` is `None` (or fails to load), the reset branch
  clears `_tgp_seq`, `_tgp_placeholder_strips`, `_sixel_seq`, `_halfblock_strips`
  and resizes to 1 row, but never emits the TGP delete escape for the previously
  transmitted image. `self._image_id` stays non-None, and the actual image
  remains rendered by the terminal until `on_unmount` finally fires. Setting
  `image = None` mid-session therefore looks broken (image stays on screen).
- Fix: at the top of the reset branch, mirror `_prepare_tgp`'s cleanup —
  `if self._image_id is not None: self._emit_raw(_get_renderer().delete_sequence(self._image_id)); self._image_id = None`.

### M-2 — `OutputPanel.action_jump_to_abandoned` does not set `ScrollState.JUMPED`
- File: `hermes_cli/tui/widgets/output_panel.py:159-168`
- Problem: the action scrolls to the abandoned block but only via
  `self.screen.scroll_to_widget`, which mutates `scroll_y` and triggers
  `watch_scroll_y`. That watcher sets `ScrollState.PINNED` if the new position is
  within 1 line of `max_scroll_y` and otherwise leaves the state alone. The
  ANCHORED state already in effect persists; the JUMPED badge
  ("↑ jump · End to latest", render at line 744-745) is never shown. The
  tri-state enum's third value is effectively dead via this entry point.
- Fix: set `self.scroll_state = ScrollState.JUMPED` (and
  `self._last_scroll_origin = "jump_to_abandoned"`) before or after the
  `scroll_to_widget` call. Mirror any other programmatic-jump call site.

### M-3 — `_mount_inline_media_widget` ignores the canonical anchor helper
- File: `hermes_cli/tui/app.py:1624-1639`
- Problem: the mount-order reference doc (`docs/reference_output_panel_mount_order.md`
  table line 22) and `OutputPanel._live_anchor` (`output_panel.py:362-376`) are
  the canonical anchor surface — first present of (LiveLineWidget,
  ThinkingWidget). `_mount_inline_media_widget` hardcodes
  `before=output.query_one(ThinkingWidget)` and swallows NoMatches into a
  silent return. If ThinkingWidget hasn't composed yet (early-turn races,
  test contexts), no media widget mounts at all even though LiveLineWidget
  is already present and would be a valid anchor.
- Fix: replace the hardcoded query with
  `anchor = output._live_anchor(); if anchor is not None: output.mount(widget, before=anchor)`,
  matching the new_message fallback at `output_panel.py:427-438`.

### M-4 — `spec_thinking_chroma_gradient.md` contradicts shipped `_render_gradient_line`
- Files: `docs/spec_thinking_chroma_gradient.md:35-51`, `hermes_cli/tui/widgets/thinking.py:306-325`
- Problem: TW-CHROMA-1 contains both (a) a divergence note at line 36 stating
  "Shipped implementation: per-character sine sweep with row phase offset;
  OkLab interpolation between `_chroma_a_hex` and `_chroma_b_hex`; **dim prefix
  dropped**", and (b) the prose at line 51 stating "The `dim` prefix is
  intentional ... keep it." Shipped code (`thinking.py:323`) builds
  `Style(color=hex_color, bgcolor=bgcolor_str)` with no `dim` attribute. The
  spec text is internally inconsistent; readers cannot tell which clause is
  binding.
- Fix: doc-only edit. Remove the "dim prefix is intentional" sentence (line 51)
  to match the divergence note. This is a typo/contradiction fix and is allowed
  during the v3.6 freeze (concept.md is the frozen doc; this spec is separate).

### M-5 — `_LabelLine._effect` swap is unlocked
- File: `hermes_cli/tui/widgets/thinking.py:979-987, 1006-1017`
- Problem: `ThinkingWidget._tick` reassigns `self._label_line._effect` on
  STARTED→WORKING and WORKING→LONG_WAIT transitions without taking
  `self._label_line._lock`. The effect object itself is constructed with the
  lock (line 366) and `_LabelLine.tick_label` reads `self._effect` from any
  caller. Reassignment of a Python attribute is GIL-atomic for the reference,
  but a concurrent `tick_label` (only ever called from the timer; the timer
  itself is single-threaded) plus any future external caller would race. Today
  the race is theoretical because the timer is the sole reader.
- Fix: either (a) document that `_effect` is event-loop-only and add an
  assertion, or (b) do the reassignment under `with self._label_line._lock:`.

### M-6 — `_emit_raw` log message claims "video load failed" inside `InlineImage`
- File: `hermes_cli/tui/widgets/inline_media.py:357-362`
- Problem: `_emit_raw` writes a TGP escape to stdout. Its except block logs
  `"InlineMedia video load failed"`, which is wrong on three counts: this class
  handles still images (not video), the failure is a stdout write error (not a
  load), and the misleading message will confuse anyone debugging a real load
  failure. Same pattern at `inline_media.py:272-273` ("image load failed" for
  what is actually an encoding/`_encode_tgp_placeholder` failure).
- Fix: correct both messages —
  - line 362: `_log.debug("InlineImage._emit_raw stdout write failed", exc_info=True)`
  - line 273: `_log.debug("InlineImage._prepare_tgp_async encode failed", exc_info=True)`

---

## LOW

### L-1 — `MessagePanel._reasoning_engine` has no on_unmount cleanup hook
- File: `hermes_cli/tui/widgets/message_panel.py:90-96`
- Problem: `on_mount` stashes a `ReasoningFlowEngine` referencing back to
  `self` (`engine = ReasoningFlowEngine(panel=self)`). On `evict_old_turns`
  removal the engine is dropped along with the panel, so this is GC-safe in
  practice — but there is no explicit `engine.teardown()` hook, so any
  timers/state the engine acquires later would leak silently. Add a no-op
  `teardown()` placeholder + `on_unmount` call so future engine state is forced
  through a known surface.

### L-2 — `swap_engine` silently freezes the surface on init failure
- File: `hermes_cli/tui/widgets/thinking.py:243-248`
- Problem: `_init_engine` swallows engine-class errors (line 225) and sets
  `self._engine = None`. After a failed swap, `tick_anim` returns early at line
  278-279 and `_frame_lines` holds the stale last frame. No visible recovery.
  Either reset `_frame_lines = []` on swap failure, or fall back to the
  default engine ("dna" per line 217).

### L-3 — `_AnimSurface.render_line` exception swallow has misleading comment
- File: `hermes_cli/tui/widgets/thinking.py:301-303`
- Problem: comment says "thinking content parse failed" — the surrounding
  code is rendering a pre-built frame string, not parsing content. Reword to
  "frame_lines slice/render failed; fall back to blank row".

### L-4 — `OutputPanel._mount_inline_media_widget` NoMatches swallow logs nothing
- File: `hermes_cli/tui/app.py:1636`
- Problem: `il-ex-1-exempt` claims "best-effort DOM query; ThinkingWidget may
  not be mounted yet", but if M-3 is fixed the swallow becomes unreachable.
  Either fix together or add `_log.debug("inline media mount: anchor missing")`
  so silent drops are visible during regression triage.

### L-5 — `docs/project_output_pane_spec.md` is undated and 20 lines
- File: `docs/project_output_pane_spec.md`
- Problem: the doc is described as "living reference" but lacks a changelog or
  version. The TW-CHROMA + W-1..W-9 work landed since the 2026-04-12 write-up
  with no record. Add a brief changelog or convert to a pointer at the
  `reference_output_panel_mount_order.md` doc which is more up-to-date.

---

## Counts
- HIGH: 2
- MEDIUM: 6
- LOW: 5

## Verdict
Two real leaks worth fixing (H-1 media counter on forced unmount, H-2
outgoing AttachmentBar dual-state drift). M-1 is also a visible bug
(zombie TGP image). M-2 / M-3 are correctness gaps in mount/jump
behaviour that hit edge cases. M-4 is a spec self-contradiction that
should be cleaned up in the next doc pass. Nothing here is a freeze
violation against `docs/concept.md` v3.6.

`_visual_row_offsets` and `CopyableRichLog.clear()` invariants per
`reference_tui_facts.md` / `feedback_copyable_rich_log_clear.md` are both
honoured — incremental append in `InlineProseLog.write` (`prose.py:272`),
full rebuild in `on_resize` and `_do_reflow` (`prose.py:318`, `351-361`),
and `clear()` resets `_source_ops` + `_rendered_max_width` + `_plain_lines`
+ `_line_links` (`renderers.py:367-373`).
