# Tool panels — Web Markdown acceptance gap spec

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`, after `deb502127a5`
**Addresses:** WR-M1 remaining width-floor gap and native browser receipt
**Test files:** `tests/tui/test_density_resolver.py`,
`tests/tui/test_tool_panel.py`, `tests/tui/test_web_markdown.py`
**Estimated tests:** 10 new functions, with parameter cases

## Summary

Enforce the existing shared tool-panel width floors. Prove that valid web
links reach a native browser. Completed web Markdown already renders safely.
The existing evidence reports 610 passing tests, with no skips. The new
acceptance checks remain unverified until implementation and native checks run.
Clipboard receipt is outside this spec, following the user's scope correction.

## Scope and contract owners

This spec changes shared panel presentation and adds browser acceptance checks.
It does not change Markdown parsing, link policy, or copy behavior.

- `docs/concept.md:422`, “Minimum viable width,” owns the width-floor contract.
  The change implements that clause; it adds no axis value or concept clause.
- `hermes_cli/tui/tool_panel/layout_resolver.py:66–67`, `THRESHOLDS`, owns
  `MIN_BLOCK_COLS` and `MIN_VIEWPORT_COLS`. Tests must import these values.
- `docs/web-renderers-concept.md:102–103`, W-5 and W-5a, owns actionable
  entry URLs and inline Markdown URLs. Exact producer entry targets stay intact.
- `docs/renderers-concept.md:175`, “Swap semantics,” owns renderer replacement.
  Width changes must not create an alternate completion or swap path.
- `docs/reference_output_panel_mount_order.md`, “Dynamic mount order,” owns
  OutputPanel mount placement. `docs/project_output_pane_spec.md` redirects
  there. Floor changes must preserve that placement and existing scroll logic.
- `docs/reports/2026-10-13-web-markdown/README.md:38–43` records the width gap.
  Lines 67–70 record the browser evidence boundary.

All source references describe the checkout after `deb502127a5`. The prior
WR-M1 spec retains its independent lifecycle and acceptance fields. Passing
this spec supplies evidence for its remaining width criterion; merge status
must still be checked separately.

## WG-1 — Enforce width floors without losing panel state

### Problem

At a measured block width of 32 columns, the body remains visible.
The contract instead requires `· <category> · <outcome>` without body or footer.
Below the viewport floor, the contract requires a panel placeholder.

`ToolBlockLayoutResolver.resolve_full`, at `layout_resolver.py:401`, computes
density without checking either floor. `resolve`, at line 379, compares only
tier and reason. A resize can therefore leave presentation unchanged when
density stays constant. `LayoutInputs`, at line 266, has block width but no
viewport column count.

`OutputPanel._resolve_pass`, at `widgets/output_panel.py:725`, supplies measured
block width. `ToolPanel._apply_layout`, at `tool_panel/_core.py:572`, applies
density, header, body, and footer independently. No shared floor presentation
suppresses those surfaces. `ToolPanel.compose`, at line 294, also mounts a
collapsed action strip and focus hints, which must not extend the one-line form.

### Fix

Use the resolver as the single owner of width-floor decisions. Use `ToolPanel`
as the single owner of their visible application. Apply the fix to every
`ToolPanel`, including child panels and non-web renderers.

1. Add `viewport_cols: int | None = None` to `LayoutInputs`. `None` means
   geometry is unknown. A block width of zero also means geometry is unknown.
   Unknown geometry must not activate a floor during pre-mount construction.
2. Add `surface: Literal["normal", "degenerate", "viewport_placeholder"]`
   to `LayoutDecision`, with default `"normal"`. Define this vocabulary only
   in `layout_resolver.py`. The field describes presentation, not a new density.
3. In `resolve_full`, check known viewport width before known block width.
   Import both floors from `THRESHOLDS`. If a floor applies, return before
   `_compute_tier`. Retain the resolver's current tier and previous reason;
   use `"initial"` if no previous decision exists. Set `footer_visible=False`
   and `clamp_rows=0`. Keep the measured width in the decision.
4. In `resolve`, notify subscribers on the first decision and whenever the
   full decision changes. Store the decision and tier before notification.
   Identical repeated inputs must not notify again. Width and surface changes
   must notify even when tier and reason remain constant.
5. In `OutputPanel._resolve_pass`, supply `self.app.screen.size.width` as
   `viewport_cols`. If the screen is unavailable before mount, supply `None`.
   Keep block width separate. After refresh, resolve again when child geometry
   changes, so a decision cannot use the previous resize's width indefinitely.
   Keep the existing bounded pressure passes and scroll-anchor logic.
6. In `ToolPanel.compose`, mount one non-focusable `Static` for floor text.
   In `_apply_layout`, apply the floor surface before density delegation.
   In floor mode, suppress the lifted header, body, footer, collapsed action
   strip, and hint row. Use a panel class whose CSS remains authoritative over
   later reactive watchers and completion updates. Set panel vertical margins,
   padding, and border to zero in floor mode. The panel occupies one row.
7. In degenerate mode, write literal `Text` containing
   `· {panel._category.value} · {view_state.state.value}`. `ToolCategory`, in
   `tool_category.py:23`, owns category values. `ToolCallState`, in
   `services/tools.py:103`, owns outcome values. Do not create a second map.
   If view state is unavailable, defer the floor text until state is wired.
   In viewport-placeholder mode, write literal `viewport too narrow`.
   Use a single named definition for that placeholder in the panel module.
   Crop text to the measured panel cells without wrapping; minimum height is
   one row. At zero width, defer presentation until geometry is known.
8. Refresh floor text after phase changes. Completion and streaming continue
   to update the existing payload and renderer while their surfaces are hidden.
   Do not clear buffered output, dispose the renderer, or change user overrides.
9. On return to normal width, remove the floor class and hide the floor text.
   Apply the normal resolver decision through the existing density path.
   Recompute body rows at the restored width. Restore header, footer, and hint
   visibility from their current owners, rather than forcing every child visible.

Floors take precedence over focus, error recovery, HERO locks, and parent clamps.
Those inputs remain stored and participate in normal resolution after resize.
Group headers and group overflow policy retain their existing behavior. Child
`ToolPanel` surfaces follow this spec. Removed calls retain their removal path.

### Behavior table

The symbolic boundaries below refer to `THRESHOLDS`, not copied constants.

| Viewport columns | Block columns | Expected surface |
| --- | --- | --- |
| Below `MIN_VIEWPORT_COLS` | Any known positive width | One-row `viewport too narrow`; no block surface |
| At least `MIN_VIEWPORT_COLS` | Below `MIN_BLOCK_COLS`, positive | One-row category and outcome; no body, footer, actions, or hints |
| At least `MIN_VIEWPORT_COLS` | At least `MIN_BLOCK_COLS` | Existing density and renderer behavior |
| Unknown | Below `MIN_BLOCK_COLS`, positive | Degenerate form from known block geometry |
| Below `MIN_VIEWPORT_COLS` | Unknown | Defer drawing until panel geometry exists |
| Unknown | Unknown | Existing pre-mount decision; resolve after geometry exists |

### Acceptance criteria

Use real `ToolRenderingService.complete_tool_call` dispatch and mounted panels.
Record evidence in `docs/reports/2026-10-13-web-markdown-acceptance-gap/`.

1. Complete search and extraction fixtures with headings, links, and 20 numbered
   sections. Resize through measured block widths at each floor minus one,
   exactly the floor, and floor plus one. Measure viewport width separately.
   The table must hold for every boundary. A visible hidden surface, wrapped
   floor text, or body row below the block floor fails. Use mounted assertions
   and SVG screenshots; record actual panel dimensions.
2. Start a call at normal width, shrink below each floor, then complete the
   call while narrow. Include DONE, ERROR, and CANCELLED cases. Expand again.
   The restored renderer must show the current result in producer order.
   A lost section, stale outcome, stale streaming line, or changed payload fails.
   Use mounted service dispatch and existing swap lifecycle assertions.
3. Focus the panel, select HERO, and resize normal → degenerate → placeholder
   → normal. Repeat with a child panel and a non-web text panel. Focus remains
   on the panel; the stored user override remains unchanged. Restored HERO
   exposes all sections through physical scrolling. For a user-scrolled output
   pane, preserve its logical anchor under the existing anchor contract. For a
   live-bottom pane, preserve live-bottom behavior. Lost focus, forced scrolling
   against user intent, or an override reset fails. Use mounted assertions plus
   a real terminal check; Pilot alone cannot prove terminal resize behavior.
4. Run the resize sequence through tmux in a real pseudoterminal. Record OS,
   terminal name and version, `$TERM`, tmux version, skin, dimensions, pane
   captures, and `pipe-pane` bytes. The settled floor captures must contain one
   visible row per panel and no body or footer. Restoration must show the final
   section after scroll-end. Missing native evidence leaves acceptance partial.

### Tests — 10 new functions

Parameterize boundary cases from imported thresholds and relevant state enums.
Put the first four tests in `test_density_resolver.py`, the next five in
`test_tool_panel.py`, and the final test in `test_web_markdown.py`.

- `test_width_floors_override_density_to_keep_narrow_panels_readable` — assert
  both floor boundaries, precedence, unknown geometry, and suppressed footer.
- `test_floor_short_circuit_preserves_density_for_resize_recovery` — assert
  `_compute_tier` is bypassed, including focused, error, and user-HERO inputs.
- `test_surface_changes_notify_panels_without_a_density_change` — assert
  first notification, both floor transitions, and restoration at the same tier.
- `test_identical_layout_decisions_do_not_repeat_panel_work` — assert no second
  callback for unchanged inputs, while changed width reaches subscribers.
- `test_floor_panel_hides_all_auxiliary_rows_for_one_line_reading` — assert
  measured height, literal text, and hidden header, body, footer, strip, and hints.
- `test_floor_outcome_tracks_completion_so_narrow_status_stays_truthful` —
  assert terminal phase updates and no body reappearance after completion.
- `test_child_and_non_web_panels_share_the_floor_contract` — assert measured
  child widths and non-web content use the shared presentation path.
- `test_floor_resize_preserves_focus_and_user_intent` — assert panel focus,
  user overrides, user-scroll anchor, and live-bottom behavior separately.
- `test_first_measured_layout_replaces_unknown_geometry` — assert initial
  narrow mount and deferred resize use settled block and viewport geometry.
- `test_web_markdown_returns_complete_after_width_floor_recovery` — assert
  both tools retain source order, final section, and renderer state after resize.

Strengthen the existing
`test_markdown_density_counts_visible_rows_to_preserve_identity` narrow-layout section
in `test_web_markdown.py:273–281`: replace the gap-only observation with floor
assertions. Keep the evidence capture and existing focus and scroll assertions.

## WG-2 — Prove native browser receipt

### Problem

`docs/reports/2026-10-13-web-markdown/README.md:67–70` verifies opener dispatch
and safe OSC 8 targets. Neither check proves native browser receipt.
`ToolPanel.action_open_url`, at `tool_panel/_actions.py:296`, calls
`safe_open_url`. That function, at `io_boundary.py:370`, dispatches the platform
opener. A successful dispatch does not establish browser navigation.

### Fix

Add acceptance fixtures and evidence only. Preserve production URL policy and
opener behavior unless a separate failure establishes a scoped bug.

Use a local HTTP server and a native browser on the same desktop as the terminal.
Bind the server to loopback. Use synthetic pages with distinct paths, query
values, and fragments for search entry, extraction entry, and inline links.
The server must log each request path and query with UTC RFC 3339 timestamps.
Each page must display its path, query, and `location.hash` for browser evidence.
Do not use personal browser sessions or external services for the fixture.

Complete synthetic payloads through the existing capture fixture's real service
dispatch. Permit fixture URL injection in `scripts/capture_web_markdown.py:16`
without changing its default fixture. Validate fixture URLs under the existing
web link policy. Keep unsafe relative and control-character destinations in
the fixture so negative evidence remains available.

### Behavior table

Run each positive action for both `web_search` and `web_extract` at normal width.

| Action | Required evidence |
| --- | --- |
| Activate the visible footer Open action | Native browser reaches the exact producer entry destination |
| Activate the terminal identity hyperlink | Native browser reaches that entry destination |
| Activate the safe inline Markdown hyperlink | Native browser reaches the distinct inline destination |
| Inspect relative or control-character destinations | Literal text; no actionable OSC 8 destination |

### Acceptance criteria

Store browser evidence alongside WG-1 evidence, with a separate result per action.

1. At a 100×35 terminal size, complete each tool with the synthetic URLs.
   Activate the footer Open action and both native hyperlinks through real
   user input. For all six positive cases, record the exact fixture target,
   terminal capture, browser screenshot, and matching server request. Browser
   page path, query, and fragment must match the expected URL components.
   Account for browser address-bar normalization by comparing parsed components;
   the emitted OSC 8 target and opener argument must still match source exactly.
   Missing receipt, wrong destination, or a fragment mismatch fails the case.
2. Capture terminal bytes with unsafe relative and control-character links.
   Inspect OSC 8 targets under W-5 and W-5a. Unsafe destinations must remain
   literal and absent from actionable targets. Any unsafe target fails.
   Do not execute unsafe destinations to prove the negative case.
3. Record OS, desktop session, terminal version, browser version, tmux version,
   skin, fixture command, server command, activation gesture, and timestamps.
   Use a native browser without mocked openers or substitute handlers.
   If the environment lacks a browser or desktop, mark each affected case
   unverified and keep overall acceptance partial.

### Tests — no new production unit tests

Existing link-policy and opener-dispatch tests continue to protect routing.
Those tests do not substitute for native receipt. Any fixture code added during
implementation must receive a targeted check for injected URL preservation.

## Implementation order

Complete the shared fix before collecting new browser and resize evidence.

1. Record the targeted baseline with `scripts/run_tests.sh` for
   `test_density_resolver.py`, `test_tool_panel.py`, `test_tool_blocks.py`,
   `test_invariants.py`, `test_web_markdown.py`, `test_web_integration.py`,
   `test_tool_body_renderer_regression.py`, and
   `test_renderer_registry_streaming.py`, all under `tests/tui/`.
2. Implement WG-1 in the shared resolver and panel path. Verify each new or
   changed test through the wrapper's single-test node syntax.
3. Run one targeted verification pass with the same files. Report skipped,
   xfailed, pre-existing failing, or unavailable tests separately.
4. Run WG-1 native resize checks, then WG-2 browser checks. Record independent
   results so a missing desktop cannot hide width-floor evidence.
5. Update the evidence report and TUI skill during implementation. Set
   acceptance from recorded results. Check merge evidence before setting
   lifecycle status to IMPLEMENTED.

The full repository suite and the whole TUI directory are outside this targeted
verification. No dependency change is required. Drafting this spec runs no tests
and changes no production code.

## Change control

The spec remains DRAFT until review reaches zero remaining issues. Implementation
requires explicit user instruction. A behavior change after approval returns
the spec to DRAFT and marks affected acceptance checks unverified.
