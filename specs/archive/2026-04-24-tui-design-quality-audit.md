# Hermes Textual TUI Design Quality Audit

Date: 2026-04-24

Scope: `hermes_cli/tui/`, with emphasis on `hermes.tcss`, bottom/status chrome, plan panel, tool panels, interrupt/config overlays, thinking/nameplate animation, input, body renderers, and drawbraille animation.

## Tool Panel And Tool Headers

### TOOL-1 Footer action chips are clickable but most do nothing (CRITICAL)
**Location:** `hermes_cli/tui/tool_panel/_footer.py:L37-L42`, `hermes_cli/tui/tool_panel/_footer.py:L401-L440`
**Symptom:** The footer can render action chips such as `[I] copy invocation`, `[u] copy URLs`, `[p] copy paths`, `[E] edit cmd`, and `[O] open URL`, but clicking those chips silently does nothing. Keyboard shortcuts work because `ToolPanel.BINDINGS` defines them, so mouse users get a false affordance.
**Root cause:** `_IMPLEMENTED_ACTIONS` admits nine action kinds, but `FooterPane.on_button_pressed()` only routes `retry`, `copy_err`, `open_first`, and `copy_body`.
**Fix:** Extend `_CHIP_ACTION_MAP` to include every kind in `_IMPLEMENTED_ACTIONS`: `copy_paths -> action_copy_paths`, `copy_invocation -> action_copy_invocation`, `copy_urls -> action_copy_urls`, `edit_cmd -> action_edit_cmd`, and `open_url -> action_open_url`. Add a guard test that `_IMPLEMENTED_ACTIONS - _CHIP_ACTION_MAP.keys()` is empty.
**Test:** `test_footer_action_chip_routes_every_rendered_action` - render a summary with each implemented action, click each `.--action-chip`, and assert the matching `ToolPanel.action_*` method is called.

### TOOL-2 Collapsed file action strip advertises the wrong `c` action (HIGH)
**Location:** `hermes_cli/tui/tool_panel/_footer.py:L53-L63`, `hermes_cli/tui/tool_panel/_core.py:L70-L88`
**Symptom:** A focused collapsed file tool shows `c diff`, but pressing `c` copies the body. Users trying to inspect a diff get copied text instead, with no path to the promised action.
**Root cause:** `_build_collapsed_actions_map()` hardcodes `("c", "diff")` for `ToolCategory.FILE`, while `ToolPanel.BINDINGS` binds `c` to `copy_body`.
**Fix:** Change the file strip label to `("c", "copy")`, or add a real `action_diff` binding and route it consistently. The lower-risk fix is to make the label match the existing binding.
**Test:** `test_collapsed_file_strip_c_label_matches_binding` - focus a collapsed file `ToolPanel`, refresh the strip, and assert it contains `c copy` and not `c diff`.

### TOOL-3 Header copy/open feedback is dropped first in a common narrow case (MEDIUM)
**Location:** `hermes_cli/tui/tool_blocks/_header.py:L33-L62`, `hermes_cli/tui/tool_blocks/_header.py:L319-L327`
**Symptom:** On a narrow terminal, a user action such as copy/open may produce no visible header feedback when the header has only a hero segment plus a flash segment. The flash is supposed to be the most durable tail segment, but it can disappear before lower-value status text.
**Root cause:** `_trim_tail_segments()` has a special case that removes `flash` when the segment set is `{"hero", "flash"}` before applying `_DROP_ORDER`. This contradicts the intended tail priority where flash is last.
**Fix:** Remove the `names <= {"hero", "flash"}` special case, or drop `hero` before `flash` in that branch. If a dedicated branch remains, it should remove `hero`, not `flash`.
**Test:** `test_tool_header_flash_survives_hero_under_narrow_budget` - build `hero` and `flash` segments with a budget that fits one segment and assert `flash` remains after trimming.

### TOOL-4 Static file code previews ignore the configured syntax theme (MEDIUM)
**Location:** `hermes_cli/tui/tool_blocks/_block.py:L184-L193`
**Symptom:** File previews rendered through `ToolBlock` always use Monokai, even after the user changes syntax theme in ConfigOverlay. The same app can therefore show different syntax palettes in different tool-body paths.
**Root cause:** `_render_body()` calls `Syntax(..., theme="monokai")` directly instead of using the skin/config syntax variable already exposed by the renderer grammar path.
**Fix:** Resolve the syntax theme from `self.app.get_css_variables().get("syntax-theme")` or the same `preview-syntax-theme`/component var used by `body_renderers`, falling back to `monokai`.
**Test:** `test_static_toolblock_file_preview_uses_configured_syntax_theme` - set the app CSS/config syntax theme to `nord`, render a Python file `ToolBlock`, and assert the `Syntax` object was constructed with `theme="nord"`.

## Overlays

### OVERLAY-1 Config options tab presents buttons with no handlers (CRITICAL)
**Location:** `hermes_cli/tui/overlays/config.py:L144-L169`, `hermes_cli/tui/overlays/config.py:L556-L565`
**Symptom:** The Options tab shows controls for bold keywords, cursor colour, animation colour, and spinner style. Clicking any of those buttons has no visible effect and no error feedback.
**Root cause:** `on_button_pressed()` only handles `co-yolo-*` button IDs; every `co-bold-*`, `co-cur-*`, `co-anim-*`, and `co-spin-*` button falls through after `event.stop()`.
**Fix:** Either implement handlers that persist the corresponding config/component vars and flash confirmation, or remove the Options tab/buttons until they are wired. Do not leave stopped no-op buttons in a modal.
**Test:** `test_config_options_buttons_are_all_routed` - collect all `Button` IDs in `co-body-options`, click each, and assert each either mutates config/theme or flashes an explicit "not available" message.

### OVERLAY-2 New-session overlay opens without focusing the branch field (HIGH)
**Location:** `hermes_cli/tui/overlays/interrupt.py:L748-L766`, `hermes_cli/tui/overlays/interrupt.py:L366-L376`
**Symptom:** Opening the new-session interrupt visually presents a `Branch name:` input, but typing does not enter text into it until the user tabs/clicks. Focus stays on the overlay container.
**Root cause:** `_activate()` always focuses `InterruptOverlay`; `_render_new_session()` mounts `#ns-branch-input` but never calls `focus()` on it. SUDO/SECRET do call `self.call_after_refresh(inp.focus)`.
**Fix:** In `_render_new_session()`, store the `Input` instance and call `self.call_after_refresh(inp.focus)` after mounting. Keep overlay Escape binding active via bubbling or add input-level Escape routing if needed.
**Test:** `test_new_session_overlay_focuses_branch_input_on_present` - present an `InterruptKind.NEW_SESSION` payload and assert `app.focused.id == "ns-branch-input"` after refresh.

### OVERLAY-3 SUDO/SECRET reveal shortcut is hidden (MEDIUM)
**Location:** `hermes_cli/tui/overlays/interrupt.py:L640-L652`, `hermes_cli/tui/overlays/interrupt.py:L675-L694`
**Symptom:** Password/secret prompts support `Alt+P` to reveal/hide the masked value, but the overlay gives no hint that the action exists. Users have no discoverable way to verify a pasted secret.
**Root cause:** `_render_masked_input()` mounts only the prompt and input, while `on_key()` implements `alt+p` privately.
**Fix:** Mount a one-line dim hint under the input, for example `Alt+P reveal temporarily - Enter submit - Esc cancel`. Use `color: $text-muted 70%`; no new TCSS var is required.
**Test:** `test_secret_overlay_renders_peek_shortcut_hint` - present a `SECRET` payload and assert the body text contains `Alt+P`.

## Input

### INPUT-1 Ctrl+Shift+Up/Down reports height changes that are immediately undone (CRITICAL)
**Location:** `hermes_cli/tui/input/widget.py:L233-L248`, `hermes_cli/tui/input/widget.py:L433-L452`
**Symptom:** Pressing `Ctrl+Shift+Up` flashes `Input height: 4`, but the input remains capped at 3 rows. The same happens for further increases.
**Root cause:** The key handler updates `_input_height_override` and `styles.max_height`, then calls `_sync_height_to_content()`, which unconditionally resets `self.styles.max_height = 3`.
**Fix:** Change `_sync_height_to_content()` to use `limit = max(1, self._input_height_override)` and set both `max_height` and the row clamp from that limit. Keep the default `_input_height_override = 3`.
**Test:** `test_input_height_override_survives_sync` - press `ctrl+shift+up`, insert text that wraps to 4 rows, and assert `input.styles.max_height == 4` and `input.styles.height == 4`.

### INPUT-2 Compact mode hides the only persistent mode legend (MEDIUM)
**Location:** `hermes_cli/tui/hermes.tcss:L310`, `hermes_cli/tui/widgets/input_legend_bar.py:L28-L34`
**Symptom:** In compact density, the input legend is always hidden, so bash, completion, reverse-search, ghost suggestion, and locked-state affordances lose their only persistent instruction row. This is especially visible for locked/running state, where the user needs `Ctrl+C`.
**Root cause:** `HermesApp.density-compact InputLegendBar { display: none !important; }` suppresses every legend mode instead of hiding only low-priority hints.
**Fix:** Replace the blanket CSS rule with a Python class toggle: keep the legend visible for `locked`, `bash`, `rev_search`, and `completion`; suppress only `ghost` or idle hints in compact mode. Textual 8.x has no sibling combinators, so do this in `InputLegendBar.show_legend()` by adding mode classes such as `--legend-locked`.
**Test:** `test_compact_locked_input_still_shows_interrupt_legend` - enable `density-compact`, set input mode to `LOCKED`, and assert `InputLegendBar` has `--visible` and renders `Ctrl+C`.

## Status, Phase, And Plan Communication

### STATUS-1 Streaming dim state is implemented with unsupported `opacity` (HIGH)
**Location:** `hermes_cli/tui/hermes.tcss:L1072-L1078`, `hermes_cli/tui/widgets/status_bar.py:L422-L435`
**Symptom:** During streaming, `StatusBar` and `HintBar` are intended to dim, but in Textual 8.2.3 the `opacity` property is unsupported. The bars therefore remain visually competitive with live output.
**Root cause:** `_on_streaming_dim()` toggles `--streaming`, but the TCSS rules only set `opacity: 0.55`.
**Fix:** Replace the rules with supported color dimming, for example `StatusBar.--streaming { color: $text-muted 55%; }` and `HintBar.--streaming { color: $text-muted 55%; }`. If background contrast also needs reduction, set `background: $app-bg` explicitly; do not use `opacity`.
**Test:** `test_streaming_status_bars_use_supported_color_dimming` - parse `hermes.tcss` and assert no `opacity:` appears in the `StatusBar.--streaming` or `HintBar.--streaming` blocks; assert those blocks contain `color:`.

### STATUS-2 Bottom status collapses all active phases into "running" (HIGH)
**Location:** `hermes_cli/tui/widgets/status_bar.py:L644-L670`
**Symptom:** The user cannot tell at a glance whether Hermes is thinking, streaming tokens, or executing tools. The right side of the status bar says `running` for all active agent/command states.
**Root cause:** `StatusBar.render()` branches only on `running` and `status_streaming`; it ignores the richer `status_phase` already used by the nameplate.
**Fix:** Read `app.status_phase` and render distinct labels/colors: `thinking` for reasoning/waiting, `streaming` for token output, `tools` or the active tool category for tool execution, and `command` for bash passthrough. Preserve the static dot for streaming to avoid animation noise.
**Test:** `test_status_bar_labels_distinct_agent_phases` - set `status_phase` to reasoning, streaming, and tool execution with `agent_running=True`, render the bar, and assert the labels differ.

### PLAN-1 Completed plan hides cost/tokens while collapsed (MEDIUM)
**Location:** `hermes_cli/tui/widgets/plan_panel.py:L460-L503`, `hermes_cli/tui/widgets/plan_panel.py:L710-L723`
**Symptom:** After a turn completes, a collapsed PlanPanel shows `Plan > all done` and possibly an error count, but it hides non-zero cost/tokens unless `cost_usd > 0`. Token-only turns, free models, or rounded `$0.00` turns lose their budget signal.
**Root cause:** The collapsed `chip-cost` segment is displayed only when `cost_usd > 0`, while `_refresh_budget_visibility()` treats `tokens_in > 0` as meaningful budget data.
**Fix:** Use the same `budget_non_zero = cost_usd > 0 or tokens_in > 0 or tokens_out > 0` predicate in `_show_chip()`. For zero-cost token usage, display compact tokens such as `1.2k/0.4k` instead of hiding the chip.
**Test:** `test_plan_collapsed_chip_shows_token_budget_when_cost_zero` - set completed calls with `turn_cost_usd=0`, `turn_tokens_in>0`, collapsed true, and assert `#chip-cost.display is True`.

## Motion And Animation

### MOTION-1 ThinkingWidget still animates in reduced-motion mode (HIGH)
**Location:** `hermes_cli/tui/widgets/thinking.py:L338-L366`, `hermes_cli/tui/widgets/thinking.py:L431-L463`, `hermes_cli/tui/widgets/thinking.py:L560-L596`
**Symptom:** With `HERMES_REDUCED_MOTION=1` or `tui.reduced_motion=true`, the thinking widget drops to LINE mode but still starts a timer and animates the label effect.
**Root cause:** `_resolve_mode()` returns `ThinkingMode.LINE` for reduced motion, but `activate()` still creates `_LabelLine("flash")`, starts `set_interval()`, and `_tick()` continuously calls `tick_label()`.
**Fix:** In `activate()`, if `self.app.has_class("reduced-motion")`, mount/update a static `_LabelLine` via `update_static("Thinking...")`, add `--active --mode-line`, and return without starting `_timer`.
**Test:** `test_thinking_widget_reduced_motion_has_no_timer_or_effect_tick` - add `reduced-motion` to the app, activate the widget, and assert `_timer is None` and the label text remains static after a simulated tick.

### MOTION-2 Drawbraille overlay ignores reduced-motion entirely (MEDIUM)
**Location:** `hermes_cli/tui/drawbraille_overlay.py:L683-L737`, `hermes_cli/tui/app.py:L774-L780`
**Symptom:** If drawbraille overlay is enabled, it still starts animated braille rendering under reduced-motion mode. Users who explicitly disabled motion still get the most visually intense animation system.
**Root cause:** `DrawbrailleOverlay.show()` checks only `cfg.enabled`; it never checks `self.app.has_class("reduced-motion")`.
**Fix:** Add an early return in `show()`: if the app has `reduced-motion`, call `_do_hide()` if currently visible and return before `_start_anim()`. If a static reduced-motion placeholder is desired, render one static frame without subscribing to the clock.
**Test:** `test_drawbraille_overlay_does_not_start_under_reduced_motion` - add `reduced-motion`, call `show(enabled=True)`, and assert `-visible` is absent and `_anim_handle is None`.

### MOTION-3 Nameplate error state is broken by a missing pulse method (HIGH)
**Location:** `hermes_cli/tui/widgets/__init__.py:L685-L695`, `hermes_cli/tui/widgets/__init__.py:L1068-L1076`
**Symptom:** When an error hook fires, the nameplate does not reliably enter the `--error` visual state. The expected red error styling can be skipped.
**Root cause:** `AssistantNameplate` subclasses `Widget`, not `PulseMixin`, but `_on_error_set()` calls `self._pulse_stop()` before adding `--error`. The resulting `AttributeError` is swallowed by the broad `except`, so the class update is skipped too.
**Fix:** Remove the `_pulse_stop()` call or guard it with `if hasattr(self, "_pulse_stop")`. Add `--error` before any optional cleanup so the state change cannot be skipped by unrelated animation code.
**Test:** `test_nameplate_error_hook_adds_error_class_without_pulsemixin` - instantiate/mount `AssistantNameplate`, call `_on_error_set()`, and assert it has class `--error`.

### MOTION-4 Static/effects-disabled nameplate never registers error hooks (MEDIUM)
**Location:** `hermes_cli/tui/widgets/__init__.py:L740-L784`
**Symptom:** If nameplate effects are disabled, the nameplate renders static text and never receives error-set/error-clear hooks. Error state disappears from that chrome entirely.
**Root cause:** `on_mount()` returns at `if not self._effects_enabled` before registering `on_error_set` and `on_error_clear` hooks.
**Fix:** Move hook registration above the effects-enabled early return. Keep animation setup behind the guard, but always register lifecycle hooks.
**Test:** `test_nameplate_registers_error_hooks_when_effects_disabled` - mount with `effects_enabled=False`, fire `on_error_set`, and assert `--error` is applied.

## Skin, CSS, And Visual Grammar

### CSS-1 Multiple TCSS blocks use unsupported `opacity` for meaningful states (HIGH)
**Location:** `hermes_cli/tui/hermes.tcss:L124-L133`, `hermes_cli/tui/hermes.tcss:L156-L178`, `hermes_cli/tui/hermes.tcss:L227-L254`, `hermes_cli/tui/hermes.tcss:L1072-L1078`
**Symptom:** Several visual states that should dim, fade, or reserve space do not behave as designed under Textual 8.2.3. This affects secondary tool args, write hints, entering/fading messages, reasoning code, pending plan rows, thinking fade-out/reserve, and streaming bars.
**Root cause:** TCSS uses `opacity:`, which is unsupported in Textual 8.2.3.
**Fix:** Replace dimming with supported color alpha syntax (`color: $text-muted 60%`, `background: $accent 8%`) and replace fade transitions with class-driven color/background transitions or timer-delayed display toggles. For invisible reserve rows, render blank content with `color: $app-bg` rather than `opacity: 0`.
**Test:** `test_tcss_does_not_use_unsupported_opacity` - scan `hermes.tcss` and assert `opacity:` is absent.

### CSS-2 MCP category accent is hardcoded outside the skin system (MEDIUM)
**Location:** `hermes_cli/tui/hermes.tcss:L754-L763`
**Symptom:** MCP tool panels stay purple regardless of the active skin. In monochrome or high-contrast skins, this bypasses the visual palette and can become a low-contrast outlier.
**Root cause:** `ToolPanel.category-mcp.tool-panel--accent` uses literal `#9b59b6` instead of a declared TCSS variable or category color from the skin system.
**Fix:** Declare `$tool-mcp-accent` near the other tool vars at parse time, default it to `#9b59b6`, and change the selector to `border-left: vkey $tool-mcp-accent 80%;`. Add it to `COMPONENT_VAR_DEFAULTS` if runtime skin overrides should control it.
**Test:** `test_mcp_tool_accent_uses_declared_skin_variable` - assert `hermes.tcss` contains `$tool-mcp-accent:` and the MCP selector references `$tool-mcp-accent`, not a hex literal.

## Responsive Layout

### RESPONSIVE-1 Drawbraille medium/large overlays can exceed narrow terminal width (MEDIUM)
**Location:** `hermes_cli/tui/drawbraille_overlay.py:L1098-L1158`
**Symptom:** On terminals narrower than the configured overlay width, a medium horizontal drawbraille overlay still requests 50 columns and a large one requests 70. The clamp only adjusts offset; it does not shrink the overlay. The animation can cover or crop content instead of gracefully reducing.
**Root cause:** `_apply_layout()` chooses fixed `(w, h)` from `size_name` and assigns `self.styles.width = w` without clamping `w` to `tw - margins`.
**Fix:** Before assigning width/height, clamp `w = min(w, max(1, tw - 2 * margin))` and `h = min(h, max(1, th - top_safe - bottom_safe))`. Then call `_set_anim_param_cells()` with the clamped values.
**Test:** `test_drawbraille_overlay_clamps_size_to_terminal` - set app size to 40 columns, configure horizontal medium, call `_apply_layout()`, and assert `styles.width <= 36` when margin is 2.

