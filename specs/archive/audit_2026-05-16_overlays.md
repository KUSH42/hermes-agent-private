# Overlay / Animation Audit — 2026-05-16

Scope: `hermes_cli/tui/overlays/` (all files), `anim_engines/` (all),
`animation.py`, `anim_orchestrator.py`, `drawbraille_overlay.py`,
`drawbraille_renderer.py`, `context_menu.py`. Thinking widget excluded
(`widgets/thinking.py` — out of scope per task).

## Verdict

**1 HIGH, 5 MED, 4 LOW**. The Esc-binding hoist work (O-4, O-5 from the
previous spec25 audit) is fully landed — every overlay that subclasses
`ModalOverlayMixin` redeclares its Esc binding visibly. The remaining
issues are concentrated in (a) gradient-mode renderer treating fade
state inconsistently, (b) leftover dead defensive guards after the
Premium-filter cleanup, and (c) one cosmetic trailing-newline mismatch
between the two color-render paths in `drawbraille_renderer`.

No skill changelog entries required (no Textual API surprises surfaced).

---

## HIGH

### H-1  Gradient render path discards fade-out / ambient render_color
- File: `hermes_cli/tui/drawbraille_renderer.py:147-162`
- Problem: `_render_color` carefully computes `render_color` to apply
  fade-out, fade-in, and ambient dimming (lines 107-139). The single-color
  branch (line 164-167) uses it. The `_render_multi_color` and `gradient`
  branches (147-162) both bypass `render_color` entirely and read
  `self._resolved_color` / `self._resolved_color_b` directly. Result:
  during fade-out, gradient/multi-color overlays do NOT fade — they stay
  at full chroma until `_fade_step` reaches 0 and the caller hides the
  overlay. The "Fade-out already baked into render_color; rotation
  preserves the dim" comment on line 142 is contradicted by the code.
- Fix: dim `color_a` / `color_b` (and each `stop_rgbs` entry in
  `_render_multi_color`) by the same `self._fade_alpha` / `cfg.ambient_alpha`
  the single-color path applies. Either compute the alpha scalar in the
  fade-state block once and pass it down, or hoist the dim step into a
  helper called from all three branches.

---

## MED

### M-1  Redundant `k != "sdf_morph"` guards after Premium filter
- File: `hermes_cli/tui/anim_orchestrator.py:243, 248`
- Problem: `_carousel_engines` is built at `init_carousel` (line 362-365)
  excluding `category == "Premium"`. Per `anim_engines/registry.py:48`,
  `sdf_morph` is the only Premium entry. The comment in `registry.py:9-12`
  explicitly states the orchestrator no longer needs the `k != "sdf_morph"`
  guard. Both `pick_carousel_candidate` (line 243) and the non-phase-aware
  branch (line 248) still carry it — dead but harmless filter that
  contradicts the documented contract.
- Fix: delete both `and k != "sdf_morph"` clauses; the Premium-category
  filter in `init_carousel` is the single source of truth.

### M-2  Trailing-newline asymmetry between gradient and multi-color paths
- File: `hermes_cli/tui/drawbraille_renderer.py:161` vs `190-191, 225-226`
- Problem: gradient path appends `row + "\n"` for every row, including
  the last (line 161) — yields a trailing newline. The multi-color path
  guards with `if row_idx < len(rows) - 1` (190-191, 225-226) — no
  trailing newline. Same input frame produces a Text with different
  height between the two modes; downstream Rich measure / Static height
  may differ by one cell when callers toggle between gradient and
  multi-color.
- Fix: in the gradient loop, guard the newline append symmetrically:
  `pieces.append((row + ("\n" if i < n - 1 else ""), Style(color=hex_c)))`.

### M-3  Premium category is dead from carousel's perspective
- File: `hermes_cli/tui/anim_engines/registry.py:48` and the comment chain
- Problem: `PHASE_CATEGORIES` (line 116-123) never lists `"Premium"`, and
  `init_carousel` explicitly drops it. The category exists only as a tag
  on `sdf_morph` and is purely informational. Either (a) drop the
  `"Premium"` tag from `_RAW_ENGINE_META` and just exclude `sdf_morph` by
  key, or (b) keep it but document that the category serves no routing
  function (the SKN3-7 comment is close but obscure).
- Fix: prefer (a) — replace `init_carousel`'s category check with an
  explicit key exclusion list (`_NON_CAROUSEL_ENGINES = frozenset({"sdf_morph"})`)
  and drop the Premium category from the metadata. Cleaner than the
  current two-layer indirection.

### M-4  `ContextMenu` ignores `ModalOverlayMixin.on_mount/on_unmount` chain
- File: `hermes_cli/tui/context_menu.py:150-160`
- Problem: comments explicitly say "Intentionally does NOT call
  ModalOverlayMixin.on_mount()", and the methods are `pass`. This is the
  correct pattern for permanent widgets (matches ReferenceModal,
  ConfigOverlay, SessionOverlay, ToolPanelHelpOverlay), BUT
  `ModalOverlayMixin.__init__` (line 63-65) seeds `_focus_caller` via
  `super().__init__`. ContextMenu's `__init__` (line 142-147) calls
  `super().__init__(**kwargs)` so the mixin `__init__` runs — that's
  good. However, ContextMenu's `on_mount` does not call any parent
  on_mount at all, which means if a future Widget subclass (Textual) adds
  meaningful on_mount logic, it is silently dropped. Same gap exists in
  ReferenceModal (`reference.py:80-86`), ConfigOverlay
  (`config.py:197-209`), SessionOverlay (`_legacy.py:165-168`),
  ToolPanelHelpOverlay (`_legacy.py:665-668`).
- Fix: in each of those `on_mount` methods, end with
  `parent_fn = getattr(super(), "on_mount", None); parent_fn() if callable(parent_fn) else None`
  — matching the pattern used in `ModalOverlayMixin.on_mount` line 104-106.
  Don't go through `ModalOverlayMixin.on_mount` (correct), but DO walk
  past it via the MRO to reach `Widget` if it ever gets a real on_mount.

### M-5  Unused `Label` import in skill_picker
- File: `hermes_cli/tui/overlays/skill_picker.py:22`
- Problem: `from textual.widgets import Input, Label, OptionList, Static` —
  grep shows only one occurrence (the import line itself).
- Fix: drop `Label` from the import.

---

## LOW

### L-1  `_render_color` computes `render_color` then ignores it when gradient
- File: `hermes_cli/tui/drawbraille_renderer.py:107-139`
- Problem: when `self._resolved_multi_colors` or `gradient` is true, the
  entire fade-state computation (32 lines) is wasted CPU per frame. Not
  hot enough to matter (one fade frame per overlay) but conceptually dead
  on those paths.
- Fix: short-circuit — if gradient/multi-color and not fade state, skip
  the block. Bundle with H-1 fix (compute alpha scalar, apply in all
  three branches).

### L-2  `_render_color` `hue_delta` computed but unused on multi-color path
- File: `hermes_cli/tui/drawbraille_renderer.py:143` and `_render_multi_color`
- Problem: line 143 computes `hue_delta` for all paths, but
  `_render_multi_color` ignores it and recomputes drift internally
  (line 178). Single computation site fine, but the variable name
  suggests gradient/single-color only — easy to misread.
- Fix: scope `hue_delta` computation inside the gradient/else branches,
  or rename to clarify.

### L-3  `_legacy.py` ToolPanelHelpOverlay `dismiss()` → `action_dismiss()` → `dismiss_overlay()` chain
- File: `hermes_cli/tui/overlays/_legacy.py:755-761`
- Problem: three-level delegation for a 4-line call: `dismiss` →
  `action_dismiss` → `dismiss_overlay`. Same shape exists in
  `ReferenceModal` (line 126-132) and `ConfigOverlay` (line 333-340).
  Not a bug — kept for regression contract per docstrings — but at three
  hops it's heavier than needed. Worth a follow-up doc note that the
  chain is intentional (regression callers test each shim independently).
- Fix: leave code as-is; add a one-line comment in `ModalOverlayMixin`
  documenting the public-API tri-name contract.

### L-4  `MODAL_MIXIN.dismiss_overlay` swallows `self.remove()` Exception broadly
- File: `hermes_cli/tui/overlays/_modal_mixin.py:175-178`
- Problem: `except Exception: _log.debug(...)` — broad catch, debug-level
  log. Per the project exception-handling rule, broad catches need either
  narrowing or a justifying comment. `remove()` can raise `NoMatches` on
  a widget already removed (idempotent dismiss), but `Exception` is wider
  than that.
- Fix: narrow to the actual expected types
  (`from textual.css.query import NoMatches; except (NoMatches, RuntimeError):`)
  or add an explicit comment that `remove()` failure during dismiss is
  recoverable (overlay already detached).

---

## Specific-check answers

1. **Every overlay has its own Esc binding** — YES.
   - `ContextMenu` (context_menu.py:135-140)
   - `InterruptOverlay` (interrupt.py:210-213)
   - `ReferenceModal` base + every subclass: `reference.py:75-77` (base),
     `171-176` (HelpOverlay), `278-286` (UsageOverlay), `566-571`
     (CommandsOverlay), `660-664` (WorkspaceOverlay)
   - `SkillPickerOverlay` (skill_picker.py:102-107) — uses
     `action_dismiss_picker` not `action_dismiss_modal`, with an
     accurate comment explaining why
   - `SessionOverlay` (_legacy.py:135-144)
   - `ToolPanelHelpOverlay` (_legacy.py:659-662)
   - `ConfigOverlay` (config.py:108-113)
   No gap.

2. **ContextMenu Esc binding** — present (context_menu.py:136).

3. **ReferenceModal BINDINGS hoist** — present at base
   (reference.py:75-77) AND redeclared in every concrete subclass —
   correct pattern per feedback_textual_mixin_bindings_invisible
   (`ReferenceModal` is itself a Widget subclass so its BINDINGS are
   visible to subclasses, but each subclass redeclares anyway for
   independence). Comment block lines 70-74 documents the contract.

4. **Braille trailing newline behaviour** — see **M-2**. Asymmetric
   between gradient (always trailing) and multi-color (no trailing) paths.

5. **Dead anim engines / dead overlay categories** — see **M-1, M-3**.
   `Premium` category is dead routing-wise; the SKN3-7 comment in
   `registry.py` even says the defensive guards were supposed to go.

6. **Dead on_key handlers, dead RAW_LABELS** — no `RAW_LABELS` symbol
   exists anywhere in the audited scope (already cleaned up). `on_key`
   handlers remain on `InterruptOverlay` (interrupt.py:779 — used for
   Alt+P unmask + single-char accelerators) and `SkillPickerOverlay`
   (skill_picker.py:322 — Enter/Tab/? handling). Both are live.

7. **`_stream_effect` comments (recent O-3 work)** — no `_stream_effect`
   symbol exists in the audited scope. Either fully removed (matches the
   previous O-3 "dead `_stream_effect` cleanup" memory entry) or never
   present in these files.

8. **Animation lifecycle — cleanup on overlay dismiss?** — YES.
   `DrawbrailleOverlay.on_unmount` (drawbraille_overlay.py:580-581)
   calls `_stop_anim()`. Set-visibility=False paths
   (`drawbraille_overlay.py:595, 685, 785`) also call `_stop_anim()`.
   `PulseMixin.on_unmount` (animation.py:522-528) calls the safety-net
   stop. No leak.

9. **`_push_modal_on_mount=False` for permanent overlays** — YES.
   - `InterruptOverlay` (interrupt.py:157) ✓
   - `ContextMenu` (context_menu.py:119) ✓
   - `ReferenceModal` (reference.py:48) ✓ (inherited by all 4 subclasses)
   - `SessionOverlay` (_legacy.py:103) ✓
   - `ToolPanelHelpOverlay` (_legacy.py:586) ✓
   - `ConfigOverlay` (config.py:74) ✓
   `SkillPickerOverlay` is ephemeral (removed on dismiss) — correctly
   leaves the default `True`.

---

## Counts

| Severity | Count |
|----------|-------|
| HIGH     | 1     |
| MED      | 5     |
| LOW      | 4     |
| **Total**| **10**|

Convergence note: H-1 + M-2 are the renderer-correctness fixes worth
shipping in one patch (both live in `drawbraille_renderer._render_color`
/ `_render_multi_color`). M-1 + M-3 are a paired cleanup of the
Premium-filter dead-code legacy. M-4 + M-5 are independent one-line
hygiene fixes. The LOW set is reviewer-discretion polish.

Frozen-doc impact: zero. None of these issues require concept.md edits;
all are implementation drift below the spec boundary.
