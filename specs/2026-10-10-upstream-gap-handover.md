# Handover: upstream merge gap and dropped-commit recovery

Date: 2026-10-10. Updated 2026-10-11 (consolidated).
Repo: `/home/xush/.hermes/hermes-agent`. Branch: `feat/textual-migration`.
HEAD at update: `e09b3cf6ae6`. Working tree clean. Nothing is pushed.

## Documents (two, not four)

- This file: entry point, decisions, order of work, cautions.
- `2026-10-11-code-recovery-ledger.md`: owner of every per-candidate disposition.
  Part 1: integration commits, stashes, branches, audits. Part 2: the 29
  upstream gap commits. Part 3: verified fixes, verification limits, gateway scan.
- `archive/` holds the merged originals (`2026-10-11-upstream-29-disposition.md`,
  `2026-10-10-upstream-gap-follow-up.md`) and pre-merge copies of these two files.

## Result

Primary focus: consolidate code and recover or adapt dropped commits.
Gateway removal is optional and deferred. This direction does not authorize a
full upstream merge, remote change, or push.

## User decisions

- 2026-10-10: recovery first. Do not discard gateway, cron, kanban, or curator
  commits because removal was proposed.
- 2026-10-11: gateway support is out of scope (`AGENTS.md`, `e09b3cf6ae6`).
  Defer gateway-only gaps: Discord clamp warnings (`5eac6084bc`, `5d5b8912be`)
  and Telegram menu commits (`86e64c1d3b`, `9b2488af2a`).
- 2026-10-11: the default skin is `hermes`. Do not rename it. Fix the 13 failing
  upstream skin tests by changing the expected name, in a separate test-repair
  commit.
- 2026-10-11: banner update checks (`6051fba9dc`, `384ec9684e`, `9fc9c15b4a`)
  are intentionally excluded.

## State

Recovered or adapted (details in ledger Part 1): `f87d1ac301a`, code-only part
of `cb9f23e8db6`, interceptor and timeout gaps of `e07327163b0`, `5400f6ae012`,
`792e190ab2d`, `443cde838fd`, scroll intent from `6522baa6924`, picker rollback
from stash `53bdd662a86`. Already present: `929f93ece8a`, `60180c0e464`.

Unresolved: `eb1050359b0`, `104921b3246`, `7d6bf1764ac`,
`3e55688b501`, `e9898e72220`, `3b27726d195`, renderer-swap accounting,
historical timing hooks, accessibility, stash semantic checks, and seven of the
29 upstream commits (ledger Part 2).

Coverage gaps (verified 2026-10-11, not yet worked):

1. About 25 local branches hold commits that are not in `HEAD`. Largest by
   count: `fix/npm-ci-install` 153, `feat/reasoning-block-rendering` 152, `dev`
   150, `feat/theme-ui-chrome` 86, `feat/markdown-stateful-blocks` 54,
   `pr-4582` 53, `feat/pr5-terminaltexteffects-easteregg` 53,
   `kush42/pr5084-followup` 43, `pr-5084` 42, `pr-4513` 37, and the
   `feat/theme-*` set. Tips date from April 2026. Run `git cherry HEAD <branch>`
   for each and record a disposition in the ledger.
2. The `fork/*` and `remotes/fork/*` refs are not reviewed. `fork/main` currency
   is unverified (`da086a0154f`, 2026-05-09; no fetch ran).
3. Eight stashes exist. The ledger lists them by object ID. DONE 2026-10-12: all eight have a disposition (ledger, "Stash dispositions"); symbol-level check. Two keybinding tests in `74e0d02b4e6a` are unchecked.

## Next actions (order)

1. DONE `5f234d4057` recovered in the commit "fix(skin): ignore invalid skin yaml section types".
2. DONE `4aec25bc44` local.py part recovered ("fix(tools): translate msys cwd paths ..."); tirith dedupe was already present.
3. DONE `054f568578` recovered in commit b370090d9a2 (cli.py modal helpers). The classic CLI lacked them; `/update` raised AttributeError. Textual app has its own modal path (not checked in detail).
4. NOT REPRODUCIBLE 2026-10-11: no test fails on `'hermes' == 'default'`. Replaced by stale-path repairs:
   - DONE 1778e140e04: `test_skin_palette.py` reads `hermes_cli/skins/<name>/DESIGN.md` (old `skins/*.yaml` removed in f35a191971f). 18 pass.
   - DONE 14971d1b71d: `_color_utils` imports repointed to `hermes_cli.tui.color_utils` (shim deleted in 392635a8fb7; `test_color_utils_file_deleted` forbids it). 3 files: 14 failed -> 8 failed.
   - DONE b370090d9a2 also fixed 3 CLI test stubs (`_slash_confirm_state`).
   - DONE d63f5e8edf9: 8 stale skin tests in `test_skin_animation_ii/iii.py` aligned with current contracts (L-4 consumer walk, M-STA-8 no rgb clear, `_CACHE_MAX` 256, DA-D tcss decl). Also `test_animation_carousel_motion_v2.py` (`_mask_to_canvas` now instance method) and `test_hygiene_iii.py` (tag window). 153 pass across the 5 files. Source unchanged.
   - DONE 9dac99d9525 + e5b5dce49aa: remaining 14 `test_*skin*.py` files triaged (all but one case were stale tests). Source fixes: `_actions.py` HTML export read stale `base` key (now `app-bg`, then `background`); `build_skin_vars.py` allowlists (4 Python-only vars, `sub-agent-connector`); 11 bundled skins lost retired `tool-header-gutter-color`; `drawbraille-fg` became `VarSpec`. `_check_drift()` returns `[]`. Verified: 1098 pass in targeted run (test_invariants, tool_panel, density_resolver, all skin files).
   - DONE 2026-10-11 (commit see `git log --grep "remove the YAML skin"`): YAML skin path removed, `feat(skin)!:` with `BREAKING CHANGE:` footer. `skin_engine.py` -198 lines; `load_skin_payload` is DESIGN.md-only. `TestDmK2RemovalGate` and 7 YAML/deprecation tests deleted; new `TestYamlSkinRemovalDmK3` (6 tests). `test_named_skin_load_updates_theme_state` now writes a DESIGN.md. Docs updated: AGENTS.md, CONTRIBUTING.md, website skins.md. 1100 pass in the targeted run; 3 failures are pre-existing (`test_il8_justification_specificity`, 2 `test_theme_integration` pt_style ImportErrors).
     DONE 2026-10-11 (second commit, `git log --grep "remaining YAML leftovers"`): removed `_build_skin_config_from_yaml` and helpers, `_recover_multiline_user_skin_art`, the YAML branches in `build_skin_vars.py`, and YAML parsing in `skin_loader._read_structured`. Deleted 8 tests that only covered them; 4 tests moved from `.yaml` to `.json` fixtures; IL-8 baseline for `build_skin_vars.py` 5 -> 4. 1126 pass in the targeted run; the same 3 pre-existing failures remain. `docs/skins/example-skin.yaml` converted to `docs/skins/example-skin/DESIGN.md` (third commit, `docs(skin)`); loads through `load_design_md_payload`. No YAML skin leftovers remain. Fourth commit `docs(skin)` updated stale docs/docstrings, removed `build_skin_vars --fill-skin`, and trimmed 4 bundled-skin footers. Left on purpose: `RELEASE_v0.2.0.md` and `docs/project_skin_palette_spec.md` (historical), `website/.../skins.md` Hermes Mod section (checked 2026-10-11: the tool writes flat `<name>.yaml` and imports `_BUILTIN_SKINS`; both are gone, so docs now carry an incompatibility warning; a fix needs a PR to the external repo cocktailpeanut/hermes-mod), dashboard themes (separate YAML feature). Pre-existing: 6 failures in `test_css_var_single_source.py`.
5. PARTLY DONE 2026-10-11: `git cherry` scan of all refs recorded in ledger Part 4 (triage only). Per-branch behavior review is open.
   - DONE 2026-10-11: single-commit branches resolved. `fix/output-scroll-lock` = `1a5e9bd4ebb`, `feat/crl-clear` = `6b95bc37f8b`, `fix/v4a-patch-hardening` = `0e939af7c20` (all already in HEAD under new hashes; `git cherry` over-reports rewritten commits).
   - DONE 2026-10-11: build and docs group (user: not excluded, all commits are the user's). `fix/npm-ci-install`: 3 npm ci commits re-implemented as `35aeafce9fc` (reuses `_run_npm_install_deterministic`, new `timeout` argument; sites: root deps in `tools_config.py`, `cmd_whatsapp`, `gateway/platforms/whatsapp.py`, `scripts/install.sh`; `ui-tui` sites left on `npm install` on purpose, Ink). 2 compaction commits OBSOLETE (context-pressure feature removed upstream by `fe12042e50c`). 23 other commits there are Rich/spinner/stream work, dupes by subject; not compared by behavior. Webhook guide: HEAD already had `guides/webhook-github-pr-review.md` (upstream); unique content merged as `57602294d84`. `ce8825c7dbf` (604-file stash snapshot) obsolete. 131 pass in the targeted run; ruff F841/F821/F811 unchanged (4 pre-existing in touched files).
   - DONE 2026-10-11: interceptor branch `fork/feat/terminal-output-interceptor-tier-1` is SUPERSEDED (see ledger Part 4).
   - DONE 2026-10-11: `feat/reasoning-block-rendering` (23 unique-by-patch commits, all 2026-04-01..09, KUSH42) triaged by symbol check, not by behavior. Present in HEAD: `agent/rich_output.py`, `hermes_cli/stream_effects.py`, spinner styles, C1 `\x9b` normalization (`cli.py`, `banner.py`). Moot: `_stream_lock` fix (no `_stream_lock` or `on_line_complete` call in `cli.py`), compaction commits (feature removed upstream). Not compared line by line: stateful-block markdown tests.
   - DONE 2026-10-11: `feat/markdown-stateful-blocks` SUPERSEDED. Branch tests run against HEAD: 28 stale expectations, 0 regressions; 5 `TestFormatResponseResetSuffix` tests ported (see `git log --grep reset-suffix`). Details: `archive/2026-10-11-markdown-branch-triage-handover.md`.
   - DONE 2026-10-11: `pr-4582`, `pr-4513`, `pr-5084`, `kush42/pr5084-followup` SUPERSEDED by the same test-against-HEAD method. 5 passing tests ported (`git log --grep 'fence, diff-path'`). Branch-only failures are stale: classic prompt_toolkit fragments (`test_cli_skin_integration`, 3), `_pt_style` import (`test_theme_integration`, HEAD has 2 pre-existing failures), 3 old `TestMonokaiIntraDiff` tests (HEAD has 18 current ones), skin-colour constants. `pr-5084`/followup `test_display.py` imports `_HIGHLIGHT_MAX_LINES`, removed in HEAD; not compared further. FINDING: `tests/test_rich_output.py` defines `class TestFormatResponse` twice (lines 484 and 819); the first is shadowed and its tests never run. Not changed.
   - DONE 2026-10-11: theme branches SUPERSEDED: `feat/theme-ui-chrome` (8 unique; also `heads/fork/feat/theme-ui-chrome`), `feat/theme-skin-engine`, `feat/theme-syntax`, `feat/theme-markdown-diff`. The three older branches are earlier stages of the same chain; their only unmatched subjects (`wire syntax highlighting to active skin`, `markup.escape`) are in HEAD (`c1cde6b83cd`, `296a6ba033a`). `ui-chrome` tests vs HEAD: `901a02388bd` flush fix already present in `cli.py::_flush_stream`; 8 of 9 `test_cli_stream_flush` failures vanish with a stub fix (`_active_stream_tool_ids = set()`), the 9th expects a bottom box border that HEAD removes on purpose. Other failures are contract drift (removed `_BUILTIN_SKINS`, `_pt_style`, `get_nous_subscription_explainer_lines`, `_collapser`). No code ported. FINDING: HEAD's own `tests/cli/test_reasoning_command.py` has 4 failures (`TestReasoningShownThisTurnFlag` x2, `TestRichReasoningConfig` x2, all `_reset_stream_state`); not checked against baseline.
   - DONE 2026-10-11: reasoning/compaction fork branches triaged by symbol check (all commits 2026-03-09..04-08). CORRECTION: the compressor is NOT removed; only the context-pressure feature was (`fe12042e50c`). Already in HEAD: prune old tool results (`_prune_old_tool_results`), `protect_first_n`/`protect_last_n` (`hermes_cli/config.py`), multimodal content handling, `_supports_reasoning_extra_body` (+tests), handoff-style summary prefix. OBSOLETE: local `fix/compaction-feedback` (2 commits, pressure bar; feature removed). NOT IN HEAD: `fork/feat/custom-compaction-prompt-config` (`32c89fed180`, upstream author; `compression.prompt` config, 5 files) and the "runway before prune-only" commit `a1a90f3f108` (`fork/feat/cache-aware-context-compaction`). Both SKIPPED 2026-10-11: HEAD has no prune-only early exit (Phase 1 always continues to summary; `should_compress` anti-thrash covers the case), and the custom prompt targets the old prompt layout (HEAD uses structured `_template_sections` plus handoff parsing); a port is new design work. `fork/feat/reasoning-rich-rendering`, `fork/streaming-plus-reasoning`, `fork/fix/compression-*`, `fork/fix/compressor-consecutive-role-violation`: 0 unique by patch. 4 failing `test_reasoning_command.py` tests were stale stubs (`_collapser` from `4d90f6cc241`, 2026-05-10); fixed in `ff5c03d8b26`. 79 pass.
   - DONE 2026-10-11: `private/integration/kush42-complete` (12 unique-by-patch, all 2026-10-06, KUSH42) SUPERSEDED, 1 port. In HEAD: output interceptor (`tools/output_interceptor.py`, tests, bench scripts, clues), cached-prompt compaction note (`context_compressor.py:1660`), reasoning prose-below-code (HEAD uses `_mount_reasoning_code_block`; cherry-pick conflicts), HERMES_MARKDOWN=0 kill switch (`widgets/renderers.py`), concurrent batch timeout (HEAD has `agent.tool_call_timeout`; branch's `tools.call_timeout` not ported), AGENTS.md Textual policy. PORTED: test-only edits of `7d6bf1764ac` (see `git log --grep 'reasoning and response-flow tests'`); 4 fewer failures. Still failing, pre-existing: `test_app_reasoning_helpers`, 4 in `test_exactly_once_paragraph_delivery.py` (EOPD2/3), 32 in `test_response_flow.py`/`test_reasoning_collapsed_stub.py`/`test_reasoning_separator_hygiene.py`. Other private refs: `private/feat/textual-migration`, `private/main`, `private/worktree-skin-generator-reconcile` have 0 unique commits; `private/restore` is a 34,636-commit unrelated history, ignored.
   - DONE 2026-10-12: author check of `fork/*` (commits by KUSH42 not in HEAD, about 60). All fall in groups already triaged above (spinner styles, webhook docs, npm ci, timeout, V4A, reasoning/compaction, compaction-feedback). `6f6135f88df` (output-cap vs context_length) is already in HEAD (`parse_available_output_tokens_from_error`, `run_agent.py:138`). Gateway-only `2082ddbd0c1`, `68fe51aa910` deferred (gateway out of scope). Non-KUSH42 refs (atropos, endless-terminals, modal, sid/*, hermes/hermes-*) are Nous/upstream work, not reviewed. `fork/main` verified 2026-10-12 by fetch: `da086a0154f`, ancestor of HEAD, nothing to recover. Spinner-style commits not compared by behavior.
6. Close the unresolved ledger rows. Keep baseline test repairs separate from
   recovery commits. Run no full `tests/tui/` suite.
7. CLOSED 2026-10-12: `HANDOVER.md` records that the nine pre-existing TUI failures pass (not re-run on 2026-10-12).

Build trial patches in a scratch worktree and remove it afterwards.

## Facts

- `docs/concept.md` is v3.9. New clauses and version bumps need user approval.
- `tests/tui/test_invariants.py::test_il8_justification_specificity` fails on
  unchanged code. It is pre-existing.
- `private/main` is `edb2d910577` (upstream, 2026-05-20). The 2026-05-16 merge
  resolution kept our side, so upstream loss came from conflict resolution.
- `origin/main` is 42,003 commits ahead of `HEAD`. Upstream has no Textual UI.
- `cli.py` (measured 2026-10-10): `HEAD` 17,919 lines; upstream `origin/main`
  1,781 lines; 117 lines mention `_tui_app`, `hermes_cli.tui`, or `HermesApp`.
  Blame numbers are approximate. A split is optional and last. Run a
  removed-symbol audit first. Do not delete classic-CLI code until the Textual
  path no longer depends on it.
- Open questions: how much of `cli.py` the Textual path never runs; upstream
  licence terms before a rename or public release; which dev-agent features the
  user wants.

## Cautions

- Do not run `hermes` for a smoke test without a scratch `HERMES_HOME`. It
  rewrites `~/.hermes/skills`.
- Verify the branch before each edit. Never branch-check and commit in one command.
- Keep the Textual path default. Do not use `ui-tui/` or `tui_gateway/`.
- Do not edit `concept.md` clauses without user approval.
- Do trial cherry-picks in a scratch worktree, not with `git reset --hard`.
