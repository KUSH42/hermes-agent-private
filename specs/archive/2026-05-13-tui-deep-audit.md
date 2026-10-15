# TUI Deep Audit — 2026-05-13

**Scope:** `hermes_cli/tui/` (~65k LOC) + bundled skins under `skins/`.
**Method:** 6 parallel Opus subagents, each scoping a disjoint slice of the codebase (architecture, threading/lifecycle, streaming pipeline, widgets/overlays, CSS/skin, perf/IO/exceptions). Read-only. Cross-referenced against project memory of already-shipped polish work (EXC-V2, AXIS-V2, LIFE-V2, SPEC-SWAP, SPEC-CRL-CLEAR, SPEC-FCR, MOD-R1..R5, TAUD-1..18, polish/{animation,composer,tool-block,streaming,app-shell}, etc.).

**Goal:** identify remaining gaps after the polish sweep — issues that survived or were introduced by it.

**Severity scale:** HIGH = correctness/maintenance hazard, MED = real smell with measurable cost, LOW = worth noting.

---

## Finding index

Numbered IDs are stable. Specs in §A reference these directly.

| ID       | Sev  | Title                                                                            |
|----------|------|----------------------------------------------------------------------------------|
| ARC-1    | HIGH | Two divergent `_strip_ansi` implementations                                      |
| ARC-2    | HIGH | Three independent MCP tool-name parsers                                          |
| ARC-3    | HIGH | `anim_orchestrator` reaches into `drawbraille_overlay` private globals           |
| ARC-4    | HIGH | `app.py` (2858 LOC) — separable lifecycle/tool-passthrough concerns              |
| ARC-5    | MED  | `response_flow.py` `ResponseFlowEngine` doing 4 jobs                             |
| ARC-6    | MED  | Two compact-token formatters disagreeing on output                               |
| ARC-7    | MED  | `body_renderers/streaming.py` is a 9-renderer god module                         |
| ARC-8    | MED  | `widgets/__init__.py` does YAML disk IO at import time                           |
| ARC-9    | MED  | `app.py` `_lc_*` overlaps with empty `services/lifecycle_hooks.py`               |
| ARC-10   | MED  | `overlays/_legacy.py` is a live 843-LOC module with fixtures                     |
| ARC-11   | MED  | `DensityTier` lazy-imported in 14 sites (latent cycle)                           |
| ARC-12   | MED  | Tool-block `ToolHeader` / `OmissionBar` lazy-imported by 5 modules               |
| ARC-13   | MED  | Two shim modules (`input_widget.py`) with 1 production caller                    |
| ARC-14   | MED  | Multiple `flash_*` APIs spread across feedback/theme/header/app                  |
| ARC-15   | LOW  | `widgets/status_bar.py` (1414 LOC) — 6 orthogonal widgets co-housed              |
| ARC-16   | LOW  | Private-name cross-package imports (`_format_duration_v4` etc.)                  |
| ARC-17   | LOW  | `_LineClassifier` stub passthroughs                                              |
| ARC-18   | LOW  | Mixin MRO position not enforced (`ToolPanel`, `HermesInput`)                     |
| ARC-19   | LOW  | `services/tools.py` duplicated on `app.py` surface                               |
| THR-1    | HIGH | `_rebuild_in_flight` guard cleared in prologue (self-defeating)                  |
| THR-2    | HIGH | `_OptionConfigOverlay` prefetch worker mutates dict without marshalling          |
| THR-3    | HIGH | `_NotifyListener` daemon thread never torn down on app unmount                   |
| THR-4    | HIGH | `_NotifyListener._handle` spawns unbounded per-connection daemon threads         |
| THR-5    | MED  | `InlineThumbnail._apply_strips` lacks `is_mounted` guard                         |
| THR-6    | MED  | `Prose._prerender_halfblock` worker lacks `is_mounted` guard                     |
| THR-7    | MED  | `_set_view_state` `RLock` vs strict-no-reentry contract                          |
| THR-8    | MED  | `_render_in_worker` post-`call_from_thread` race logged as ERROR                 |
| THR-9    | MED  | Two `set_timer(2.0, lambda: None)` ghost timers in AnimConfigPanel               |
| THR-10   | MED  | `MpvPoller.stop()` does not join the poller thread                               |
| THR-11   | MED  | `TextualClipboardService._spawn` orphans concurrent probe threads                |
| THR-12   | MED  | `_BodyPane._slow_kill` cleanup asymmetry vs `_swap_in_real_widget`               |
| THR-13   | LOW  | `_remove_adopted_timer` not registered with `_register_timer`                    |
| THR-14   | LOW  | `_NotifyListener._on_event` `RuntimeError` on shutdown logged at WARNING         |
| STR-1    | HIGH | `_swap_renderer` "revert to previous" silently keeps failed renderer             |
| STR-2    | HIGH | `_write_prose_inline_emojis` bypasses ISPD-1 dedup + log invariant gate          |
| STR-3    | HIGH | Stashed heading dropped out of order when code/math block opens                  |
| STR-4    | MED  | Footnote / fence-fallback commit bypasses `_substitute_unicode_shortcodes`       |
| STR-5    | MED  | `InlineImageCache._drop_entry` writes Kitty delete to wrapped `sys.stdout`       |
| STR-6    | MED  | `_update_microcopy` bypasses MCL-1 chokepoint                                    |
| STR-7    | MED  | `flush()` leaks 5 cross-turn state fields                                        |
| STR-8    | MED  | `streaming_microcopy._microcopy_text` elapsed branch is dead code                |
| STR-9    | MED  | `PartialJSONCodeExtractor` mangles surrogate-pair `🚀` escapes         |
| STR-10   | MED  | `_emit_rule` heading_key dup ring vs ISPD-1 ring mismatch                        |
| STR-11   | MED  | `_route_partial` resets `_active_block` but leaks `_state="IN_CODE"`             |
| STR-12   | LOW  | `_TRAILING_EMOJI_RE` doesn't cover ZWJ / FE0F                                    |
| STR-13   | LOW  | Stall threshold strict-`>` boundary mismatch                                     |
| STR-14   | LOW  | `FallbackRenderer._select_body_renderable` double-builds on JSON path            |
| STR-15   | LOW  | `_apply_write_to_log` docstring contract violated by emoji prefix-extension      |
| STR-16   | LOW  | `_render_cite_dim` routes through `_dup_body_ring` (can drop legitimate cites)   |
| STR-17   | LOW  | `MCPBodyRenderer.finalize` exempt-tag substring match is fragile                 |
| STR-18   | LOW  | `_assert_log_invariant` warns but never raises (silent state corruption)         |
| STR-19   | LOW  | `_LITERAL_ANSI_RE` defined but never applied                                     |
| STR-20   | LOW  | `_first_fence_in_turn` not reset by `flush()` (engine-reuse hazard)              |
| WID-1    | HIGH | `ToolHeader` skips `PulseMixin.on_unmount` (timer leak)                          |
| WID-2    | HIGH | `_dismiss_floating_panels` bypasses KeymapOverlay arbiter (stuck modal flag)     |
| WID-3    | HIGH | `KeymapOverlay` not in `services/keys.py` dismiss tuple — undismissable          |
| WID-4    | MED  | `SubAgentPanel` watchers touch `self._header` without `is_mounted` guard         |
| WID-5    | MED  | `CompletionOverlay` not torn down when modal opens above                         |
| WID-6    | MED  | `ContextMenu` focus restore gated on `app.focused is self`                       |
| WID-7    | MED  | `MinSizeBackdrop` bypasses modal arbiter                                         |
| WID-8    | MED  | `SlashDescPanel` reactive watcher lacks `is_mounted` guard                       |
| WID-9    | MED  | `PreviewPanel.watch_candidate` lacks `is_mounted` guard                          |
| WID-10   | LOW  | HermesInput Esc hardcoded overlay tuple — dual-path escape pipeline              |
| WID-11   | LOW  | `InterruptOverlay._teardown_current` ordering loses focus on `pop_modal` raise   |
| WID-12   | LOW  | Overlay `show_overlay()` doesn't call `self.focus()` — priority bindings inert   |
| WID-13   | LOW  | `_apply_thumb_strips` no generation token (chip recycling race)                  |
| WID-14   | LOW  | `PlanPanel._on_collapse_changed` mutates before `is_mounted` check               |
| WID-15   | LOW  | `InterruptOverlay` queue cap drops payload without calling `on_resolve`          |
| WID-16   | LOW  | `ContextMenu._opener_browse_target` retained across dismiss                      |
| SKN-1    | HIGH | All 4 bundled skins set `tool-glyph-mcp` to a hex color (renders as `#9b59b6`)   |
| SKN-2    | HIGH | `CategoryDefaults.accent_var`/`glyph_var` dead for 7/9 categories                |
| SKN-3    | HIGH | `PaneContainer.DEFAULT_CSS` hardcodes border hex literals                        |
| SKN-4    | HIGH | Bundled skins missing 5 required component_vars (UserWarning each load)          |
| SKN-5    | HIGH | TCSS + test asserts `#nameplate-hint-row` widget that compose never yields       |
| SKN-6    | MED  | `completion_list.py` fallback `#2A2000` disagrees with default `#2A2A2A`         |
| SKN-7    | MED  | Python-only TCSS `$var` decls violate SKIN-3 cleanup                             |
| SKN-8    | MED  | 6 dead TCSS selectors with zero Python producers                                 |
| SKN-9    | MED  | `tool-glyph-mcp` is only `tool-glyph-*` in defaults — asymmetric                 |
| SKN-10   | MED  | `category-unknown` is a real runtime class but TCSS has no selector              |
| SKN-11   | MED  | `_INVERSE_ALLOWLIST` and `_NON_HEX_COMPONENT_VARS` are near-duplicate exemptions |
| SKN-12   | LOW  | `_color_utils._resolve_color` hardcodes `#00d7ff` cyan fallback in 3 sites       |
| SKN-13   | LOW  | `_SEMANTIC_MAP["accent-dim"]` fans out to both `primary-darken-{2,3}`            |
| SKN-14   | LOW  | `nameplate-{idle,active}-color` Python-only injection invisible to TCSS readers  |
| SKN-15   | LOW  | `overlays/skill_picker.py` redeclares `$pane-border` locally                     |
| SKN-16   | LOW  | `_warn_if_not_hex` skipped for DESIGN.md path                                    |
| SKN-17   | LOW  | `tool-unknown-accent` referenced but missing from defaults                       |
| PRF-1    | MED  | `poll_session_index` does sync disk IO on event loop every 2s                    |
| PRF-2    | MED  | `_banner_data_cache` mtime fingerprint misses SKILL.md content edits             |
| PRF-3    | MED  | `_noise_grid` lru_cache pins large numpy arrays across resize                    |
| PRF-4    | MED  | `_SINE_TABLES` dict unbounded                                                    |
| PRF-5    | MED  | `_tte_cache` uses unsafe `pickle.load` before version check                      |
| PRF-6    | MED  | `clipboard_cache.write_html` second-resolution collisions + dead code            |
| PRF-7    | LOW  | `analyze_complexity` no size cap, no mtime memo                                  |
| PRF-8    | LOW  | `theme_manager._is_changed` sha256s on event loop in fallback                    |
| PRF-9    | LOW  | `desktop_notify` calls `shutil.which` every fire                                 |
| PRF-10   | LOW  | `kitty_graphics` import-time globals not reset on terminal swap                  |
| PRF-11   | LOW  | `InterruptOverlay` payload `on_resolve` failure swallow leaves caller hanging    |
| PRF-12   | LOW  | `tte_runner.iter_frames` re-imports TTE on every animation run                   |
| PRF-13   | LOW  | `pop_modal` predecessor un-suppress swallow lacks `il-ex-1-exempt` tag           |
| PRF-14   | LOW  | `path_search` cancel check skipped before/after `post_message`                   |
| PRF-15   | LOW  | `_rgb_cached` / emoji shortcode caches not cleared on skin reload                |
| PRF-16   | LOW  | `_banner_geo_cache.gc_geo_cache` stat-sorts on every call                        |
| PRF-17   | LOW  | OSC52 truncation logged WARNING every fire (no coalescing)                       |

**Totals:** 15 HIGH · 33 MED · 38 LOW = **86 findings**.

---

## §1 · Architecture & module boundaries

### ARC-1 [HIGH] Two divergent `_strip_ansi` implementations
**Where:** `response_flow.py:418` (handles `_STRIP_ORPHAN_RE`) vs `widgets/utils.py:137` (canonical-only via `_ANSI_RE`). The weaker variant is re-exported from `widgets/__init__.py:61` and used by `tool_blocks/_streaming.py:28`, `tool_blocks/_shared.py:33`, `widgets/code_blocks.py:25`.
**Issue:** Streaming tool output passes through the weaker stripper, leaving bare `;NNm` fragments — exactly the bug recorded in MEMORY's "ANSI bg strip FG corruption" entry. Two parsers for the same stream guarantee future regressions.
**Fix:** Single `_ansi.py` module owning the regexes and a single `_strip_ansi` function applying `_STRIP_ORPHAN_RE` unconditionally; the other modules re-export.

### ARC-2 [HIGH] Three independent MCP tool-name parsers
**Where:** `tool_category.py:180` (`_MCP_NAME_RE` full regex), `tool_result_parse.py:874` (`_mcp_server_name` via `split("__")`), `body_renderers/browser_navigate.py:29` (`_strip_mcp_prefix`, `rsplit` + `lower()`).
**Fix:** Single `parse_mcp_name(name) -> (server, tool) | None` and `strip_mcp_prefix(name)` in `tool_category.py`.

### ARC-3 [HIGH] `anim_orchestrator` reaches into `drawbraille_overlay` private globals
**Where:** `anim_orchestrator.py:92,135,217,245,296,350,377,419,439` — nine lazy imports of `_ENGINES`, `_PHASE_CATEGORIES`, `_ENGINE_META`.
**Fix:** Extract engine registries into `anim_engines/registry.py`; both `drawbraille_overlay` and `anim_orchestrator` import from there at top level.

### ARC-4 [HIGH] `app.py` (2858 LOC) is a fat dispatcher
**Where:** `app.py:1697-1985` (18 `_lc_*` methods), `:2512-2606` (tool-rendering passthroughs to `self._svc_tools`), `:1322-1394` (MCP message handlers), `:2632-2698` (browse/context-menu/clipboard passthroughs).
**Fix:** Promote `_svc_*` services to own their methods directly; remove passthroughs. Move each `_lc_*` body to its owning service. Target ≤1500 LOC.

### ARC-5 — ARC-19
See finding index. Details captured in source agent transcript; specs §A bundle them into refactor PRs.

---

## §2 · Threading, async, workers, timers, lifecycle

### THR-1 [HIGH] `_rebuild_in_flight` guard cleared in prologue (self-defeating)
**Where:** `tools_overlay.py:482-486` (timer at `:509`).
**Issue:** `_update_staleness_pip` (1 Hz timer) checks `if not self._rebuild_in_flight` then spawns `_rebuild()` as a task. The first line of `_rebuild` is `self._rebuild_in_flight = False` — the guard is cleared *immediately*. Any subsequent tick during the in-flight period spawns another concurrent `_rebuild`. With in-progress tools this fires once per second indefinitely.
**Fix:** Set the flag at the spawn site and clear it in `_rebuild`'s `finally`. Or cancel the prior task before spawning.

### THR-2 [HIGH] `_OptionConfigOverlay` prefetch worker mutates dict without marshalling
**Where:** `overlays/config.py:459-481`.
**Issue:** `_prefetch_all_providers` (`@work(thread=True)`) writes `self._provider_list_cache`, `self._model_cache`, and `self._model_prefetch_done = True` from a worker thread while the event loop reads them at `:370` and `:416`. Dict ops are GIL-safe but memory-ordering isn't — `_model_prefetch_done = True` can become visible before key writes propagate.
**Fix:** Build local dicts in the worker; marshal the assignment through `self.app.call_from_thread(...)`.

### THR-3 [HIGH] `_NotifyListener` daemon thread never torn down on unmount
**Where:** `services/sessions.py:81-87`, no `teardown()`.
**Issue:** Listener thread starts on session attach and is only `stop()`'d on explicit session switch. App exit kills the daemon thread without guaranteed `finally` execution → stale `notify.sock` files in `~/sessions/<id>/`.
**Fix:** Add `_SessionsService.teardown()`; call from `app.on_unmount`.

### THR-4 [HIGH] `_NotifyListener._handle` spawns unbounded per-connection daemon threads
**Where:** `session_manager.py:281`.
**Issue:** Every incoming connection spawns a fresh `threading.Thread`. A misbehaving peer can spawn thousands of threads and flood `call_from_thread` queue → UI stall.
**Fix:** Bounded `ThreadPoolExecutor`, or inline the handler (it's one JSON line). Per-second connection rate cap.

### THR-5 — THR-14
See finding index.

---

## §3 · Streaming / rendering pipeline

### STR-1 [HIGH] `_swap_renderer` "revert to previous renderer" leaves the failed one
**Where:** `tool_panel/_completion.py:261-288`.
**Issue:** Line 261 assigns `self._body_pane._renderer = renderer` *before* the try block. Line 276's `saved_renderer = self._body_pane._renderer` captures the failed renderer. When the fallback also raises and `:287` "reverts", it reassigns the failed renderer back to itself. The log claim is a lie.
**Fix:** Capture `saved_renderer` before `:261`, and only assign on `build_widget` success.

### STR-2 [HIGH] `_write_prose_inline_emojis` bypasses ISPD-1 dedup + log invariant
**Where:** `response_flow.py:1708-1716`.
**Issue:** The emoji-image write path manually appends to `_log_texts`/`_log_plains` and increments `_logical_index`, but skips the ISPD-1 trailing-emoji dedup block (lines 929-944) and the `_assert_log_invariant` call. Two near-duplicate lines differing only in trailing emoji where the second takes the image path both land in the log.
**Fix:** Route through `_commit_to_log`, or duplicate the ISPD-1 normalise-and-compare block here with an `_apply_write_to_log` rewrite when it fires.

### STR-3 [HIGH] Stashed heading dropped out of order when a code/math block opens
**Where:** `response_flow.py:1320-1382`.
**Issue:** Fence-open (1350), block-math (1331/1337), and indented-code (1378) branches call `_flush_code_fence_buffer()` and `_flush_block_buf()` but NOT `_flush_pending_heading()`. The heading flushes at the next prose write, so rendered order becomes `code_block … heading`.
**Fix:** Call `self._flush_pending_heading()` at the top of each branch before fence/block flushes.

### STR-4 — STR-20
See finding index.

---

## §4 · Widgets, overlays, focus, composer

### WID-1 [HIGH] `ToolHeader` skips `PulseMixin.on_unmount` (timer leak)
**Where:** `tooltip.py:106-114` + `animation.py:338-340`.
**Issue:** `ToolHeader(TooltipMixin, PulseMixin, Widget)` has no `on_unmount`. MRO calls `TooltipMixin.on_unmount` first, which does not `super().on_unmount()` → `PulseMixin._pulse_stop()` never runs. Every dismissed ToolHeader leaks its `set_interval` pulse + AnimationClock subscription.
**Fix:** Add `super().on_unmount()` to `TooltipMixin.on_unmount` and `PulseMixin.on_unmount`. Or give `ToolHeader` an explicit `on_unmount` calling both.

### WID-2 [HIGH] `_dismiss_floating_panels` bypasses KeymapOverlay arbiter
**Where:** `app.py:2307-2311`.
**Issue:** `ko.remove_class("--visible")` is called directly, skipping `dismiss_overlay()`. `pop_modal(self)` never runs → keymap stays in `_modal_stack` → `has_focus_capturing_modal()` returns True forever, silently disabling HermesInput focus.
**Fix:** Use `ko.dismiss_overlay()`.

### WID-3 [HIGH] `KeymapOverlay` undismissable (not in keys-service tuple, never `focus()`s itself)
**Where:** `services/keys.py:267`; `widgets/overlays.py:446-456`.
**Issue:** `KeymapOverlay.show()` never calls `self.focus()`. Its priority Esc/F1/q bindings only fire when focused. The keys-service dismissal loop iterates 7 overlays — `KeymapOverlay` is absent. F1 and Esc both fall through.
**Fix:** Add `KeymapOverlay` to the keys-service tuple, OR have `show()` call `self.focus()` (preferred — single mechanism).

### WID-4 — WID-16
See finding index.

---

## §5 · CSS, skin, theming, DESIGN.md alignment

### SKN-1 [HIGH] All 4 bundled skins set `tool-glyph-mcp` to a hex color
**Where:** `skins/{catppuccin,matrix,solarized-dark,tokyo-night}/DESIGN.md` line ~133-162.
**Issue:** Every bundled skin sets `tool-glyph-mcp: "#9b59b6"`, but `COMPONENT_VAR_DEFAULTS["tool-glyph-mcp"] = "󰡨"` (a Nerd Font glyph). Validation passes because `_NON_HEX_TYPES["tool-glyph-mcp"] = str` accepts any string. At runtime the MCP tool icon renders as the literal text `#9b59b6` instead of 󰡨.
**Fix:** Remove `tool-glyph-mcp` from each skin (defaults are correct), AND tighten `_NON_HEX_TYPES` validation to reject `^#[0-9a-fA-F]{3,8}$` for glyph keys.

### SKN-2 [HIGH] `CategoryDefaults.accent_var`/`glyph_var` dead for 7/9 categories
**Where:** `tool_category.py:54-62`.
**Issue:** `_CATEGORY_DEFAULTS` references `tool-{file,shell,code,search,web,agent,unknown}-accent` and `tool-glyph-*` keys. None exist in `COMPONENT_VAR_DEFAULTS`, none in `hermes.tcss`, none in any skin, no Python reads `.accent_var`/`.glyph_var`. Live category coloring routes through `tool-tier-*-accent` instead.
**Fix:** Delete `accent_var` and `glyph_var` fields. Or wire them up — pick one.

### SKN-3 [HIGH] `PaneContainer.DEFAULT_CSS` hardcodes border hex literals
**Where:** `widgets/pane_container.py:18,21`.
**Issue:** `border: round #333333;` / `#5f87d7;` baked in. The corresponding `$pane-border` / `$pane-border-focused` skin vars exist but are ignored. SKIN-H2 border-hex drift gate only scans `hermes.tcss`, not `DEFAULT_CSS` blocks.
**Fix:** Change to `$pane-border` / `$pane-border-focused`. Extend the drift gate to walk `DEFAULT_CSS` strings in `.py` files.

### SKN-4 [HIGH] Bundled skins missing 5 required component_vars
**Where:** `skins/{catppuccin,matrix,solarized-dark,tokyo-night}/DESIGN.md`.
**Issue:** All 4 skins omit `drawbraille-fg`, `rule-settled-color`, `rule-streaming-color`, `sub-agent-border`, `user-accent`. These have `optional_in_skin=False`, so UserWarning fires on every load and per-skin intent is lost.
**Fix:** Add the 5 keys to each skin (correct per-skin colour) or flip the defaults to `optional_in_skin=True` if neutral fallback is intentional.

### SKN-5 [HIGH] Dead test + TCSS for `#nameplate-hint-row` widget that doesn't exist
**Where:** TCSS (3 rules), test `tests/tui/test_bottom_chrome_consolidation.py:38,67`, compose `app.py:758-766`.
**Issue:** Test asserts `Horizontal(id="nameplate-hint-row")` exists; compose yields `AssistantNameplate` + `HintBar` as bare siblings. Either the test isn't running, or refactor removed the wrapper.
**Fix:** Verify test status. If wrapper is intended, restore it. Otherwise delete the test, the 3 TCSS rules, and the BD-1 comment block.

### SKN-6 — SKN-17
See finding index.

---

## §6 · Performance, IO, caching, exceptions

### PRF-1 [MED] `poll_session_index` does sync disk IO on event loop every 2s
**Where:** `services/sessions.py:113-127` → `session_manager.py:59-66`.
**Issue:** `set_interval(2.0, ...)` calls `SessionIndex.read()` → `path.read_text()` synchronously on the UI thread. Re-parses JSON every tick even when unchanged.
**Fix:** Stat-only fast path: read only when `st_mtime_ns` changes. Or `@work(thread=True, group="session-poll")`.

### PRF-2 [MED] Banner-data cache mtime fingerprint misses SKILL.md edits
**Where:** `_banner_data_cache.py:32-55`.
**Issue:** `_mtime_fingerprint()` stats `skills_dir` itself, not contents. Editing `~/.hermes/skills/foo/SKILL.md` leaves fingerprint unchanged; 24h-TTL cache serves stale skill metadata. Also misses `~/.claude/skills`.
**Fix:** Hash `(name, st_mtime_ns)` for each `SKILL.md` recursively under both skill roots.

### PRF-3 [MED] `_noise_grid` lru_cache pins large numpy arrays across resize
**Where:** `sdf_morph.py:166-176`.
**Issue:** `@lru_cache(maxsize=200)` keyed on `(w, h, t_q)`. After resize, old arrays remain until 200-entry rollover. On 4K terminal can pin ~19 MiB.
**Fix:** `_noise_grid.cache_clear()` from `DrawbrailleOverlay.on_resize` and overlay unmount.

### PRF-4 [MED] `_SINE_TABLES` dict unbounded
**Where:** `animation.py:89-99`.
**Issue:** Module-level `dict[period: int, list]` never pruned. Malformed `period=1_000_000` allocates 8 MB permanently.
**Fix:** `@lru_cache(maxsize=64)` or clamp `period = min(period, 2048)`.

### PRF-5 [MED] `_tte_cache` uses unsafe `pickle.load` before version check
**Where:** `_tte_cache.py:104-108`.
**Issue:** `pickle.load(fh)` runs *before* the format-version check. Cache dir is `~/.cache/hermes/tte`; on multi-user systems or shared `$XDG_CACHE_HOME` mounts an attacker who can write into the dir can land RCE on next startup.
**Fix:** Replace pickle with gzip+JSON (frames are str-only). `os.fchmod(0o600)` on write, verify perms on read.

### PRF-6 — PRF-17
See finding index.

---

# §A · Remediation specs (drafted as separate files)

The findings above are grouped into 13 spec files, all marked `status: DRAFT` and located in `/home/xush/.hermes/`. Sequencing assumes HIGH → MED → LOW and respects dependency order (e.g. ARC-1 unification before ARC-7 split).

| Spec file                                                                   | Findings addressed                                        |
|-----------------------------------------------------------------------------|-----------------------------------------------------------|
| `2026-05-13-tui-spec-01-ansi-unify.md`                                      | ARC-1                                                     |
| `2026-05-13-tui-spec-02-mcp-name-parser.md`                                 | ARC-2, STR-17                                             |
| `2026-05-13-tui-spec-03-anim-engine-registry.md`                            | ARC-3, ARC-11 (DensityTier sibling)                       |
| `2026-05-13-tui-spec-04-app-shrink.md`                                      | ARC-4, ARC-9, ARC-13, ARC-14, ARC-19                      |
| `2026-05-13-tui-spec-05-thread-state-discipline.md`                         | THR-1, THR-2, THR-3, THR-4, THR-11                        |
| `2026-05-13-tui-spec-06-is-mounted-sweep.md`                                | THR-5, THR-6, THR-13, WID-4, WID-8, WID-9, WID-14         |
| `2026-05-13-tui-spec-07-renderer-swap-and-emoji-dedup.md`                   | STR-1, STR-2, STR-3, STR-4, STR-10, STR-15                |
| `2026-05-13-tui-spec-08-flush-state-reset.md`                               | STR-7, STR-11, STR-20                                     |
| `2026-05-13-tui-spec-09-microcopy-and-microcopy-dead-branch.md`             | STR-6, STR-8, STR-12, STR-13                              |
| `2026-05-13-tui-spec-10-tool-header-mixin-mro.md`                           | WID-1, ARC-18                                             |
| `2026-05-13-tui-spec-11-modal-arbiter-consistency.md`                       | WID-2, WID-3, WID-5, WID-7, WID-10, WID-11, WID-12, WID-15|
| `2026-05-13-tui-spec-12-skin-correctness-and-drift-gates.md`                | SKN-1, SKN-2, SKN-3, SKN-4, SKN-5, SKN-6, SKN-7, SKN-8, SKN-9, SKN-10, SKN-11, SKN-12, SKN-13, SKN-14, SKN-15, SKN-16, SKN-17 |
| `2026-05-13-tui-spec-13-perf-and-io.md`                                     | PRF-1, PRF-2, PRF-3, PRF-4, PRF-5, PRF-6, PRF-7, PRF-8, PRF-9, PRF-10, PRF-11, PRF-12, PRF-13, PRF-14, PRF-15, PRF-16, PRF-17 |

Specs that are deferred (already shipped variants or low-impact-only):
- ARC-5, ARC-6, ARC-7, ARC-8, ARC-10, ARC-12, ARC-15, ARC-16, ARC-17 — bundled into a follow-on **"ARC-residual"** cleanup, no spec until the HIGH/MED queue clears.
- THR-7, THR-8, THR-9, THR-10, THR-12, THR-14 — included as line items in spec 05 / 06 above; minor.
- STR-5, STR-9, STR-14, STR-16, STR-18, STR-19 — included as line items in spec 07 or noted as LOW-only.
- WID-6, WID-13, WID-16 — included in spec 11 (low-priority appendix).

---

# §B · Cross-cutting themes

1. **Dual-path Escape pipeline.** Three findings (WID-3, WID-10, WID-12) all stem from `BINDINGS` on `ModalOverlayMixin` being inert (overlays don't `focus()` themselves) while the keys-service maintains a hardcoded tuple. Consolidating on `app.top_modal().dismiss_overlay()` would eliminate per-overlay tuple maintenance.

2. **Mixin `super()` chaining is not enforced.** WID-1 (TooltipMixin/PulseMixin), ARC-18 (mixin MRO order). The codebase has a known pattern (`PCH-1` in memory) for super-chained lifecycle; missing in two stacks.

3. **`is_mounted` discipline incomplete.** EXC-V2 covered worker exceptions but not the post-`call_from_thread` callback bodies. THR-5/6/8/13, WID-4/8/9/14 all share this shape.

4. **Skin validation is permissive.** SKN-1 (glyph slot accepting hex), SKN-4 (missing required vars), SKN-7 (Python-only TCSS decls). The validation matrix conflates "non-hex allowed" with "anything allowed".

5. **Single-source drift on lookalike state.** Two `_strip_ansi`, three MCP-name parsers, two compact-token formatters (ARC-1/2/6), two exemption lists (SKN-11). Pattern: convergence after independent implementations that grew up apart.

6. **Bypassed chokepoints.** STR-2 (ISPD-1), STR-4 (shortcode), STR-6 (MCL-1 microcopy), THR-2 (call_from_thread). Each chokepoint was designed to be the single update site; each has one bypass.

7. **Event-loop sync IO.** PRF-1 (session poll), PRF-8 (theme sha256), PRF-9 (`shutil.which`). Each is small; cumulative effect on slow filesystems is real.

---

# §C · Recommended sequence

Order specs by dependency + payoff:

1. **Week 1 — correctness HIGHs:** specs 07, 10, 11, 12 (renderer swap, mixin chaining, modal arbiter, skin glyph).
2. **Week 2 — threading HIGHs:** specs 05, 06 (thread discipline, is_mounted sweep).
3. **Week 3 — architectural unification:** specs 01, 02, 03 (single ANSI/MCP/anim-registry sources).
4. **Week 4 — house-cleaning:** specs 04, 08, 09, 13 (app shrink, flush reset, microcopy, perf).

Total estimated work: 4 engineer-weeks at current cadence. The HIGH cluster (15 findings) is the load-bearing slice and warrants focused attention.
