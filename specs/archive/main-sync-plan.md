# Sync `feat/textual-migration` with `origin/main`

**Branch:** feat/textual-migration · **Base:** fce23e8 · **Behind:** 3325 · **Ahead:** 1045
**Backup tag:** `backup/textual-pre-sync` · **Stash:** `stash@{0}` (composer-concept, skill refs, .claude/)
**Strategy:** single merge commit, TUI prevails. Started 2026-05-01.

## Conflict policy (binding)

- `hermes_cli/tui/**` → ours always (main never touched it).
- Bucket A (TUI headline) → ours wins, no thought.
- Bucket B (CLI plumbing) → manual integration, both sides survive.
- Bucket C (upstream domains) → theirs as base, port our edits selectively.
- `pyproject.toml` / `requirements.txt` → union deps, check version pins.
- Tests follow their production file's bucket.

## Execution checklist

### Phase 0 — Prep (DONE)
- [x] Tag `backup/textual-pre-sync` created
- [x] Keepers stashed (`stash@{0}`)
- [x] Dry-run merge — 30 conflicts confirmed

### Phase 1 — Re-open merge
- [ ] `git merge origin/main --no-commit --no-ff`
- [ ] Confirm 30 conflicts present

### Phase 2 — Bucket A (ours wins, 5 files) ✅
- [x] `hermes_cli/banner.py`
- [x] `hermes_cli/skin_engine.py`
- [x] `docs/skins/example-skin.yaml`
- [x] `tests/hermes_cli/test_banner.py`
- [x] `tests/cli/test_cli_status_bar.py`
- [x] Stage all: `git add` each
- [x] **PAUSE for review** — 25 conflicts left

### Phase 3 — Bucket C revised

**Lesson learned:** "theirs base, port our edits" required actually porting. Several files I initially batched as Bucket C carry real TUI integration and were restored to conflict state.

**Bucket C-safe (theirs taken, no TUI relevance on our side):**
- [x] `tests/gateway/test_internal_event_bypass_pairing.py`
- [x] `tests/tools/test_browser_camofox_state.py`
- [x] `tests/tools/test_registry.py`

**Reclassified to Bucket B (manual integration required — TUI hooks discovered):**
- `agent/display.py` — 935 lines ours; skin wiring, syntax highlighting, diff renderer; main has 11 commits incl. "remove dead code 1784 lines" + "skin-aware CLI colors"
- `run_agent.py` — 377 lines ours; SM-01..06 state machine, plan panel plumbing, clipboard wiring; main has 334 commits
- `agent/skill_commands.py` — SNS1 $skill namespace
- `gateway/run.py` — tool icon fallbacks + TUI streaming paint
- `tools/delegate_tool.py` — TUI streaming paint
- `tools/environments/local.py` — InlineProseLog migration, streaming tool output Phase 7
- `tools/file_tools.py` — write-approval diff overlay (M3)
- `tools/registry.py` — tool header polish, icon dispatch
- `tools/terminal_tool.py` — streaming tool output Phase 7

**Original Phase 3 list (for reference, all 12 files):**
For each: `git checkout --theirs <f>`, then inspect `git log fce23e8..backup/textual-pre-sync -- <f>` to decide whether to port.
- [ ] `agent/display.py`
- [ ] `agent/skill_commands.py`
- [ ] `gateway/run.py`
- [ ] `run_agent.py`
- [ ] `tools/delegate_tool.py`
- [ ] `tools/environments/local.py`
- [ ] `tools/file_tools.py`
- [ ] `tools/registry.py`
- [ ] `tools/terminal_tool.py`
- [ ] `tests/gateway/test_internal_event_bypass_pairing.py`
- [ ] `tests/tools/test_browser_camofox_state.py`
- [ ] `tests/tools/test_registry.py`
- [ ] **PAUSE for review**

### Phase 4 — Bucket B (manual integrate, now 20 files)
**Reclassified additions from Phase 3:**
- [ ] `agent/display.py`
- [ ] `agent/skill_commands.py`
- [ ] `gateway/run.py`
- [ ] `run_agent.py`
- [ ] `tools/delegate_tool.py`
- [ ] `tools/environments/local.py`
- [ ] `tools/file_tools.py`
- [ ] `tools/registry.py`
- [ ] `tools/terminal_tool.py`

**Original Bucket B:**
- [ ] `hermes_cli/commands.py`
- [ ] `hermes_cli/config.py`
- [ ] `hermes_cli/main.py`
- [ ] `hermes_cli/plugins_cmd.py`
- [ ] `hermes_cli/skills_hub.py`
- [ ] `cli.py`
- [ ] `tests/hermes_cli/test_commands.py`
- [ ] `tests/hermes_cli/test_api_key_providers.py`
- [ ] `AGENTS.md`
- [ ] `README.md`
- [ ] `.gitignore`
- [ ] `pyproject.toml` (union deps, version pin audit)
- [ ] `requirements.txt` (same)
- [ ] **PAUSE for review**

### Phase 5 — Verification ✅
- [x] `git diff --name-only --diff-filter=U` empty
- [x] Import smoke: `HermesApp` + 14 other touched modules (15/15 OK)
- [x] `tests/tui/test_invariants.py` — **26/26 passed in 3.14s** (IL-1..IL-8 gate green)
- [x] `tests/hermes_cli/test_banner.py` + `test_commands.py` + `test_config.py` — **218/218 passed**
- [x] `tests/tools/test_registry.py` — **33/33 passed** (icon merge verified)
- [x] Pre-existing failure surfaced + fixed: `skin_engine.init_skin_from_config` did not handle `display: null` (added isinstance guard)
- [ ] 6 pre-existing `test_skin_engine.py` failures for `daylight` + `warm-lightmode` skins (skin assets don't exist on this branch — unrelated to merge)
- [ ] Manual TUI launch — composer + tool call + banner

### Phase 5 — Original
- [ ] `git diff --name-only --diff-filter=U` empty
- [ ] Import smoke: `python3 -c "from hermes_cli.tui.app import HermesApp"`
- [ ] Import smoke: a sample of changed Bucket B modules
- [ ] Grep imports against actual file paths (rename detection)
- [ ] Targeted tests: `pytest tests/tui/test_invariants.py` (IL-1..IL-8 gate)
- [ ] Targeted tests: `pytest tests/hermes_cli/test_banner.py`
- [ ] Targeted tests for each Bucket B module touched
- [ ] Manual TUI launch — composer + tool call + banner
- [ ] **PAUSE for sign-off**

### Phase 6 — Land
- [ ] `git commit` — body documents bucket policy
- [ ] Restore stash: `git stash pop stash@{0}`
- [ ] Decide on demo*.gif / demo.cast (27GB — likely delete)

## Rollback
- `git merge --abort` (during merge)
- `git reset --hard backup/textual-pre-sync` (after commit, before push)

## Notes / surprises
- **Cross-file dep:** `gateway/run.py` imports `set_tool_icon_mode` from `agent/display.py`. Function is ours-only — main has only `set_tool_preview_max_len`. Must preserve `set_tool_icon_mode` when resolving `agent/display.py`.
- `gateway/run.py` resolved: union of our `set_tool_icon_mode` call + main's `resolve_display_setting` for tool_preview_length lookup.
- **agent/display.py must preserve:** `set_tool_icon_mode`, `get_tool_icon` (with `GENERIC_NERD_FONT_TOOL_ICON` constant), `get_tool_icon_mode`. Main has `get_tool_emoji` only.
- `tools/delegate_tool.py` resolved: ours (`get_tool_icon`). Theirs was just a reformat + old name.
- `agent/skill_commands.py` resolved: kept both — ours' `normalize_skill_invocation` + theirs' `reload_skills` as adjacent functions.
- `tools/file_tools.py` resolved: kept both write-guards — approval check first, then internal-status check.
- `tools/registry.py` resolved: kept main's lock/shadow-rejection/`_generation` framing, swapped `emoji` field for ours' `icon`+`ascii_icon`. Removed get_emoji method (replaced by get_icon/get_ascii_icon).
- `tests/tools/test_registry.py` resolved: took main's file (15+ new tests for concurrency/get_entry/startup), then deleted `TestEmojiMetadata` class and appended ours' `TestAsciiIconMetadata` + `TestIconMetadata` classes.
- `tools/terminal_tool.py` resolved: typing union (Callable/List both kept). Streaming hooks (set_streaming_callback, execute_streaming) survived auto-merge.
- `tools/environments/local.py` resolved: import union (tempfile from theirs + threading from ours). `execute_streaming` method (ours) survived auto-merge.
- `.gitignore` resolved: union (both sides' new ignore entries).
- `requirements.txt` resolved: deleted (main consolidated to pyproject.toml-only).
- `pyproject.toml` resolved: kept ours' rich>=15 (TUI dep), kept ours' pytest-timeout/rerunfailures + ours' [fun] extra. Took theirs' httpx[socks], vercel/bedrock/termux/google/web extras, dingtalk/feishu newer pins, ty/ruff/uv tool config.
- `AGENTS.md` resolved: kept ours' workflow rules block, prepended theirs' venv probe note before it.
- `README.md` resolved: ours wins ($<skill-name> SNS3 hard cutover canonical).
- `hermes_cli/skills_hub.py` resolved: theirs' enabled_only/title/Status column structure + ours' _col_accent/_col_dim skin helpers.
- `tests/hermes_cli/test_commands.py` resolved: kept both test class blocks (effects+TuiOnly from ours, DiscordSkillCommandsByCategory from theirs).
- `hermes_cli/plugins_cmd.py` resolved: kept _skin (ours) + _plugin_exists (theirs) helpers; dropped ours' orphan duplicate `def cmd_list()` stub. Used ours' skin styling for the columns.
- `tests/hermes_cli/test_api_key_providers.py` resolved: ours' clearer comments + theirs' resolve_copilot_token patch + lambda _pid signature.
- `hermes_cli/main.py` resolved: kept both helpers (_pt_style ours + _add_accept_hooks_flag theirs); kept ours' simple_term_menu skin styling for /provider menu; merged styling+default_idx for model menu.
- `hermes_cli/commands.py` resolved: kept all CommandDef additions from both sides (effects/anim/sessions/etc + indicator + curator/kanban/reload). Kept ours' register_plugin_command + rebuild_lookups + tui_help_lines functions and theirs' _iter_plugin_command_entries.
- `hermes_cli/config.py` resolved: union of all config keys from both sides; took theirs' _config_version=23.
- `agent/display.py` resolved: kept ours' tool_icons import; took ours' diff color helpers (_ansi_*); took theirs' memory action `dur` + `<missing old_text>`; kept ours' Honcho/context_pressure helpers (test_theme_integration depends); deduped redundant _hex_to_ansi_fg.
- `run_agent.py` resolved: merged 11 regions. Kept ours' SM-04 progressive _emit_completion via as_completed AND theirs' contextvars propagation + interrupt handling + heartbeats + 5-tuple parsed_calls + tool_progress_callback + quiet/cute message gating; guarded duplicate tool_complete_callback fire (only fires for guardrail-blocked); fixed Bedrock _on_tool to pass idx; fixed line 9473 5-tuple unpack.
- `cli.py` resolved: 49 conflict regions across the entire CLI surface. Major calls:
  - Kept ours' TUI-aware `_cprint` (routes to Textual queue), `_normalize_ansi_c1`, write-approval helpers, dim_lines.
  - Added theirs' `_strip_markdown_syntax` + `_render_final_assistant_content` for `final_response_markdown` config.
  - Banner: kept ours' rich startup banner with hero animation + capture_width logic; dropped theirs' compact-banner branch (ours handles narrow widths via clamp).
  - Streaming: kept ours' rich pipeline (specstack + block buffer + code highlight) over theirs' simple strip.
  - Final response render: used theirs' `_render_final_assistant_content` Panel rendering with our PT branch's mode plumbing.
  - busy_input_mode: took theirs' "steer" 3rd option + kept ours' rich_reasoning init.
  - Provider auth: took theirs' fallback provider chain.
  - Added `_handle_kanban_command` + `_handle_curator_command` (theirs); kept `_handle_btw_command`, `_handle_effects_command`, `_handle_skills_command` (ours), `$skill` invocation branch (ours, SNS3).
  - Compression: took theirs' `_busy_command` + `_compress_context` rebuild + session_id sync + `summarize_manual_compression`. Routed prints through `_cprint`.
  - Spinner loop: combined ours' title spinner + TUI guard with theirs' idle no-redraw rationale.
  - Paste echo: combined ours' TUI echo + tui_command intercept with theirs' `_expand_paste_references`/`_print_user_message_preview` helper extraction.
  - Stdin validation gate (theirs) added before app launch.
  - All four new function args kept (headless+worktree_session_id from ours, ignore_user_config+ignore_rules from theirs).
