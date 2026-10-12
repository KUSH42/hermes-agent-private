# Handover index

Updated: 2026-10-11
Repo: `/home/xush/.hermes/hermes-agent`. Branch: `feat/textual-migration`. Start here. Open a deep document only for its workstream.

Local state: unpushed commits exist on `feat/textual-migration`; list them with `git log @{u}..` (latest see `git log -1`). Push only when the user asks.

## Maintenance rule (every session must follow)

After each milestone, update this file before you report. A milestone is a commit, a verification run, a decision by the user, a push, or a closed or new open item. Update these items in the same turn:

1. The "Updated" date, the unpushed-commit list, and the workstream status table.
2. The open items and the verification line of the affected workstream. Delete finished items. Do not keep history here.
3. Every reference to the changed fact: the memory file for the workstream (none is open for test cleanup), the owner document of the workstream, and `docs/` pages or `MEMORY.md` lines that cite it. Search with grep for the old value, then fix each hit.
4. If a workstream finishes, move its detail to `archive/` and leave a 3-line summary here. Do not create a new dated handover file.

Report in the final message which of these you updated and which you skipped.

## Workstreams

| Workstream | Status | Owner document |
|---|---|---|
| Stale TUI test cleanup | Done; detail archived | `archive/2026-10-11-stale-tui-test-cleanup-handover.md` |
| Markdown branch triage | Done; detail archived | `archive/2026-10-11-markdown-branch-triage-handover.md` |
| Stale branch cleanup | Done 2026-10-11; 8 local branches deleted | Section below |
| Upstream gap and dropped-commit recovery | Active; hard fork, no upstream merge | `2026-10-10-upstream-gap-handover.md` and `2026-10-11-code-recovery-ledger.md` |
| Textual pipeline (stream isolation A, Frame B, animation workers C1a/C1b/C2) | A, B, C1a implemented and pushed. C1b amendment P implemented at `98c76ed3650` (not pushed); acceptance failed on the direct render gate (I6r); adapters disabled; C2 DRAFT. Open: user decision on reducing I6r | `2026-10-10-textual-pipeline-handover.md` |
| Tool rendering remediation | All specs IMPLEMENTED 2026-10-11: L-A1 `970ae9a38f0`, L-A2 `3cf1e1fa2b6`, callback failures (2 tests). No open items; acceptance on a live terminal is unverified | `2026-10-08-tool-rendering-lifecycle-approval-spec.md`; `2026-10-11-tool-rendering-lifecycle-approval-callback-spec.md`; report `2026-10-11-approval-preview-investigation.md`; handover `2026-10-09-tool-rendering-handover.md` |

## Stale TUI test cleanup

Done 2026-10-11. All listed stale tests fixed (io, arc2, streaming, aud2, minimap, nav markers, flush cadence, panel order); `docs/concept.md` binary wording corrected. ruff count 39 under the pin of 46.
Stop rules: do not run `python -m pytest tests/tui/`. Do not raise `_APP_INLINE_IMPORT_LIMIT` without a reason. Detail: `archive/2026-10-11-stale-tui-test-cleanup-handover.md`.

## Markdown branch triage

Done 2026-10-11. Five branches triaged (`feat/markdown-stateful-blocks`, `pr-4582`, `pr-5084`, `kush42/pr5084-followup`, `pr-4513`). No real regression. Two ports: `TestFormatResponseResetSuffix` tests and the `/markdown` toggle (`003ae370729`).
Do not port stale tests. Do not change `agent/rich_output.py`. Detail: `archive/2026-10-11-markdown-branch-triage-handover.md`.

## Stale branch cleanup

Done 2026-10-11. Deleted: `feat/crl-clear`, `fix/output-scroll-lock`, `feat/reasoning-block-rendering`, `fix/npm-ci-install`, `feat/markdown-block-rendering-v2`, `feat/theme-markdown-diff`, `feat/theme-skin-engine`, `feat/theme-syntax`. All content is in HEAD, superseded, or obsolete (context-pressure bar removed by `fe12042e50c`). The CRL gate `TestCRLClearContract` already exists in `tests/tui/test_invariants.py`.
Kept: `docs/webhook-github-guide` (wording not diffed against `website/docs/guides/webhook-github-pr-review.md`) and `feat/textual-migration-v3-archive` (archive; fork remote exists).
Restore a branch with `git branch <name> <tip>` while the reflog or objects exist. Tips: crl-clear `60180c0e464`, output-scroll-lock `6522baa6924`, reasoning-block-rendering `1d458995b2a`, npm-ci-install `4ddfc3a0a96`, markdown-block-rendering-v2 `af30bb7dc5c`, theme-markdown-diff `739c07197be`, theme-skin-engine `9a6f24a415e`, theme-syntax `2c37e76d1bb`.

## Upstream gap: next open ledger items

Closed 2026-10-11: `e9898e72220` (gutter, timing hooks; high-contrast dropped), `eb1050359b0`, `104921b3246`, `3e55688b501`, `7d6bf1764ac`, picker rollback, `3b27726d195`. Batch 1 of the 29 (messaging menus) closed 2026-10-11 (one new test, `test_picker_command_enter_submit.py`). `test_slash_command_overlays.py` repaired (all pass; Esc double-handling fixed in `HermesInput.on_key`). `5f234d4057` skin hardening closed as moot 2026-10-11 (YAML skins removed). Non-UI (`4aec25bc44` done in `645b10a949c`) and `cli.py` (`054f568578` classic CLI present) re-checked; destructive slash confirm for the Textual app closed as deferred (spec kept as is, not tracked here). `ebf2ea584a` docker_extra_args recovered 2026-10-11 (`5528c001073`). `display.timestamps` recovered (user echo bullet; assistant header already timed). Remaining batches: skin (`test_skin_engine.py` user-skin tests rewritten for DESIGN.md skins, 3 of 4 failures fixed; the stale charizard completion-menu test (`50158a60f9`) was deleted: no `completion_menu_*` tokens exist in DESIGN.md skins or the Textual TUI, only classic prompt_toolkit; all other skin test files pass; `6b09df39be` closed as moot, 2 stale `_pt_style` tests deleted). Skin batch done, banner (update-check commits excluded by user; YOLO banner line `b6e07417c5` recovered). Stash checks all closed. Of the 29 upstream candidates, the 7 classic-CLI "moot (candidate)" commits were verified 2026-10-11 (see ledger): all moot for Textual; `7696ddc59e` (paste TOCTOU) ported 2026-10-11. All `tests/tui/*banner*.py` tests pass (13 stale tests repaired 2026-10-11).  `test_renderer_swap.py` and `test_feedback_service.py` repaired 2026-10-11 (all pass).

Pre-existing test failures: none known. The nine in the old memory pass; `test_io_boundary.py` and `test_sdf_morph.py` repaired 2026-10-11. Flaky: `test_reasoning_panel.py::test_reasoning_prose_and_code_keep_stream_order_across_multiple_fences` (passed 5 of 5 alone on 2026-10-11; fails only under load or order, cause unknown).
