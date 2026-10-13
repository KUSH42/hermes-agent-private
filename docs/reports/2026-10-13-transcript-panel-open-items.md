# Transcript panel open items

The implementation adds paragraph spacing and one archive recovery-text owner.
Archive and legacy HTML-copy tests require output instead of skipping.
Final verification has 564 passes and 32 opt-in benchmark skips.
The original missing-view cause remains unknown. The 39 existing lint
diagnostics remain. U2 is closed by the user correction recorded below.

## Scope and contract owners

The source revision is `ddd847290d4e4b82181e83612f539a64d6093d3c`.
Changes integrate into `feat/textual-migration`. The approved spec is
`~/.hermes/2026-10-13-transcript-panel-open-items-spec.md`.

`docs/streaming-concept.md`, I-1 and I-2, preserve passive archive painting and
exactly-once paragraphs. `docs/reference_output_panel_mount_order.md`, Dynamic
mount order and Archive mode, preserve turn ownership and `entry_seq` order.
`docs/output-history-c.md`, Contract owners, preserves bounded reads, frozen
copies, source locators, and failed-read viewport state. `docs/concept.md`,
Persistence and scrollback semantics, keeps historical tools passive.
No PHASE, KIND, or DENSITY resolver changes. No concept clauses change.

`_order_children` recalculates displayed sibling adjacency after ordering.
`HistoricalEntry.history-paragraph-gap` owns one margin row. The root reasoning
boundary uses its final nonempty segment. Hidden siblings preserve adjacency;
displayed controls, continued labels, different identities, empty content,
unavailable content, and collapsed content exclude the gap. Final paragraphs
receive no trailing margin. Archive bytes and widget charges remain unchanged.

A cached standalone seek skips reconciliation. A new regression reproduces
its retained gap after removing the predecessor. The seek now recalculates
adjacency before restoring its anchor. The same cached widget remains mounted.

`transcript/resources.py::HISTORY_UNAVAILABLE_TEXT` owns the recovery wording.
Window, body, copy, detail, navigation, manual replay, service hints, and export
import the owner. The AST test found the additional export-dialog copy.
`services/transcript.py::FAILURE_TEXT` retains its separate storage-pause meaning.

## Test evidence

Use the same command for baseline and verification:

```bash
scripts/run_tests.sh \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_replay.py \
  tests/tui/test_transcript_live.py \
  tests/tui/test_transcript_rollout.py \
  tests/tui/test_transcript_capture.py \
  tests/tui/test_transcript_lifecycle.py \
  tests/tui/test_transcript_panel_integration.py \
  tests/tui/test_transcript_anchor.py \
  tests/tui/test_transcript_copy.py \
  tests/tui/test_transcript_navigation.py \
  tests/tui/test_transcript_resources.py \
  tests/tui/test_tool_panel.py \
  tests/tui/test_invariants.py -rs
```

| Pass | Result | Duration | Log |
| --- | --- | --- | --- |
| Baseline | 531 passed, 33 skipped; zero failures | 111.73 s | `/tmp/transcript-open-baseline.txt` |
| Initial verification | 563 passed, 32 skipped; zero failures | 122.13 s | `/tmp/transcript-open-final.txt` |
| Authorized cache verification | 564 passed, 32 skipped; zero failures | 120.27 s | `/tmp/transcript-open-final-cache.txt` |

The user authorized the third combined run after the cached-page finding.
Baseline skips: 32 opt-in latency/allocation cases at
`tests/tui/test_transcript_resources.py:599`, plus the replaced HTML-copy test.
Verification retains only the 32 benchmark skips. Performance benchmarks are
outside this spec. The full TUI directory is prohibited by project rules;
the full repository suite is omitted for this TUI-only change.

Run each new node with `scripts/run_tests.sh NODE_ID -q` between combined passes.
The following individual results are verified:

| Node ID | Passing cases |
| --- | --- |
| `tests/tui/test_transcript_panel_integration.py::test_paragraph_gap_restores_readable_boundaries_without_empty_entries` | 2 |
| `tests/tui/test_transcript_panel_integration.py::test_paragraph_gap_survives_replay_without_spacing_other_blocks` | 24; replay case corrected and verified individually |
| `tests/tui/test_transcript_panel_integration.py::test_paragraph_gap_recomputes_at_page_edges_without_anchor_drift[False]` | 1; verified individually and in the final pass |
| `tests/tui/test_transcript_panel_integration.py::test_paragraph_gap_recomputes_at_page_edges_without_anchor_drift[True]` | 1; fails before cached-seek correction, passes afterward |
| `tests/tui/test_transcript_panel_integration.py::test_paragraph_gap_does_not_change_snapshot_copy_text` | 1 |
| `tests/tui/test_transcript_window.py::test_history_recovery_surfaces_share_text_without_changing_retry` | 1 |
| `tests/tui/test_transcript_copy.py::test_history_recovery_text_has_one_owner_to_prevent_wording_drift` | 1 |
| `tests/tui/test_transcript_panel_integration.py::test_archive_html_copy_returns_content_so_windowed_mode_cannot_skip` | 1, 4.12 s |
| `tests/tui/test_transcript_panel_integration.py::test_legacy_html_copy_returns_content_after_archive_fixture_repair` | 1, 2.56 s |

Fixture corrections retain exact assertions. Collapsing reasoning removes
nested views. Reveal disposes old views and clears their descriptors; re-query
before inspecting. Repeated identical tail lines cannot supply scroll height
because exactly-once paragraph delivery removes duplicates. Use distinct lines.
Waiting for all application workers times out; await only `history-copy`.
Source-copy expectations must cover the same entry selection as the action.

The tests check one visual row at both sizes, no empty entries or widgets,
all adjacency exclusions, stale-gap removal, repeated reconciliation charges,
live/cold/resumed ownership, source identity and resize displacement, and frozen
copy equality. Recovery injection checks retained descriptor viewport, body
retry, clipboard preservation, detail retry, and released reservations.

## Terminal evidence

The supported `HermesApp` runs in real tmux pseudo-terminals at 80×24 and 160×48.
The terminal is `tmux-256color`. The OS is
`Linux-6.8.0-146-generic-x86_64-with-glibc2.39`. Standard input is a TTY, and
terminal output remains attached. Synthetic producers and a fake CLI backend
require no model request.

Run `python /tmp/transcript-open-pty/control.py`. The controller launches
`venv/bin/python /tmp/transcript-open-pty/run.py WIDTH HEIGHT` in tmux with
`HERMES_REDUCED_MOTION=1`, a temporary `HERMES_HOME`, and the repository on
`PYTHONPATH`. The driver uses real application producers and the live attempt
for completion. It records streaming, completion, collapse, expansion, automatic
unload, cold reload, and resume. The controller sends SGR wheel input and
PageUp/PageDown with output focus.

Artifacts in `/tmp/transcript-open-pty/` include the driver, controller, JSON
records, SVG screenshots, and terminal captures. Cold and resumed captures
show one row between reasoning paragraphs and assistant paragraphs. Each
scroll record stores source anchors before and after reconciliation. Every
movement preserves entry, source, byte offset, ownership, and visible views.
Paging can change the numeric scroll origin when residency changes.

Two failed harness attempts remain in `attempt1/` and `attempt2/`. The first
fixture paged the reasoning root out. The second used multiple line commits
but expected only one nested paragraph. Both are fixture failures, not
acceptance evidence. `initial-passing-captures/` retains the first successful
run. The final run also records the complete source-anchor values.

Final lifecycle evidence spans `2026-10-13T02:23:49Z` through `2026-10-13T02:24:09Z`.
At 80×24, wheel up/down move 278→275 and 278→281. PageUp/PageDown move
278→259 and 278→286. At 160×48, wheel up/down move 254→251 and 254→257.
PageUp/PageDown move 254→230 and 255→262. Every recorded source anchor
matches after reconciliation. The resize test limits displacement to one row.

## U2 disposition

On 2026-10-13, the user confirmed: "upstream did not contribute to the repair".
This correction closes U2. The original missing-view cause, U1, remains unknown.
The local-history investigation below is historical evidence; it does not
independently establish the user's conclusion.

At implementation time, the upstream recovery link was **not established within the inspected local
candidates**. No object is missing. Ancestor membership does not establish
causality. The original missing-view cause also remains unknown.

Inspected owner paths: `hermes_cli/tui/services/transcript.py`,
`hermes_cli/tui/transcript/window.py`, and `hermes_cli/tui/transcript/replay.py`.
Inspected callers: `widgets/message_panel.py`, `widgets/output_panel.py`,
`services/io.py`, `services/tools.py`, `response_flow.py`, and
`widgets/renderers.py`, under `hermes_cli/tui/`.

Use these exact evidence commands, replacing `CANDIDATE` with each table ID:

```bash
git log --oneline --all -- hermes_cli/tui/services/transcript.py hermes_cli/tui/transcript/window.py hermes_cli/tui/transcript/replay.py hermes_cli/tui/widgets/message_panel.py hermes_cli/tui/widgets/output_panel.py
git show --format= --unified=3 CANDIDATE -- hermes_cli/tui/services/transcript.py hermes_cli/tui/transcript/window.py hermes_cli/tui/transcript/replay.py hermes_cli/tui/widgets/message_panel.py hermes_cli/tui/widgets/output_panel.py hermes_cli/tui/services/io.py hermes_cli/tui/services/tools.py hermes_cli/tui/response_flow.py hermes_cli/tui/widgets/renderers.py
git show --format=%H --name-only CANDIDATE
git merge-base --is-ancestor CANDIDATE ddd847290d4
git blame -L 140,217 ddd847290d4 -- hermes_cli/tui/transcript/window.py
```

The executed ancestry commands used `HEAD`, which was `ddd847290d4`.
Blame attributes `host_for`, turn registration, composed-body resolution, and
`_entry_order` to `ddd847290d4`. The prior repair diffs change attachment,
unload, labels, and paging; they do not identify an upstream cause.
Raw bounded evidence remains in `/tmp/transcript-provenance.json`,
`/tmp/transcript-ownership-blame.txt`, and `/tmp/transcript-local-history.txt`.

| Candidate | Changed ownership lines or related surface | Ancestor | Semantic comparison and disposition |
| --- | --- | --- | --- |
| `decceae048f` | `window.py`: reconcile detached views and body hosts; prune nested views; `output_panel.py`: user-origin scroll gate | Yes | Attachment/unload repair; no demonstrated causal recovery link |
| `031bc188350` | `replay.py`: header count and reasoning toggle; `window.py`: page controls and empty-range guard | Yes | Controls/scroll repair; no demonstrated causal recovery link |
| `f87d1ac301a` | `widgets/renderers.py`: `_write_raw_line` and kill-switch branch in `_commit_lines` | No | Legacy prose-log delivery; no archive body-host change; link unknown |
| `cb9f23e8db6` | `widgets/message_panel.py`: current prose-log refresh and code-section reuse guard | No | Legacy reasoning sections; no archive body-host change; link unknown |
| `929f93ece8a` | No inspected ownership lines | No | Compaction candidate; no ownership link demonstrated |
| `792e190ab2d` | No inspected ownership lines | No | Timeout candidate; no ownership link demonstrated |
| `e07327163b0` | No inspected ownership lines | No | Interceptor/timeout candidate; no ownership link demonstrated |
| `5400f6ae012` | No inspected ownership lines | No | Interceptor candidate; no ownership link demonstrated |
| `443cde838fd` | No inspected ownership lines | No | Fixture whitespace candidate; no ownership link demonstrated |
| `5b1aff9f642` | No inspected ownership lines | No | Historical documentation; no ownership link demonstrated |
| `eb1050359b0` | No inspected ownership lines | No | Instructions candidate; no ownership link demonstrated |
| `104921b3246` | `response_flow.py`: reasoning log routing; `message_panel.py`: section mounts and collapse | No | Legacy code/prose ordering; no archive body-host change; link unknown |
| `7d6bf1764ac` | No production ownership lines; reasoning tests only | No | Test adaptation; no ownership link demonstrated |
| `3e55688b501` | No inspected ownership lines; skill references | No | Skill notes; no ownership link demonstrated |

The bounded check uses local history only. No fetch, remote-ref change,
upstream merge, push, gateway repair, or Ink work runs.

## Lint inventory

Run `ruff check --select=F841,F821,F811 hermes_cli/tui/ --output-format=json`
before implementation and after the final production changes. Sorted file,
code, and message tuples match: 39 before and 39 after. No new tuple exists.
No diagnostic intersects a changed line. Lint remains non-green.

The table gives exact baseline and final locations. Every row is pre-existing
and retained. Repair requires a separate spec because these diagnostics span
animation, renderers, services, tools, and widgets. The changed transcript
files retain the `encoded_size` re-import, unused cancellation result,
undefined `CapacityError`, and unused `width`/`tail_more` diagnostics.
No error-handling block changes; existing cancellation catches log or explain
the released obsolete result. No unexplained silent catch was found in changed
production files. The unchanged tool-action fallback has a silent catch with
an explicit missing-widget explanation; no production copy behavior changes.

| File | Baseline → final line | Code | Message | Disposition |
| --- | --- | --- | --- | --- |
| `hermes_cli/tui/anim_engines/_geometric.py` | 342 → 342 | F841 | Local variable `ease` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/app.py` | 1370 → 1370 | F811 | Redefinition of unused `ThinkingWidget` from line 126: `ThinkingWidget` redefined here | Retain; separate lint repair |
| `hermes_cli/tui/body_renderers/__init__.py` | 208 → 208 | F821 | Undefined name `ResultKind` | Retain; separate lint repair |
| `hermes_cli/tui/body_renderers/__init__.py` | 171 → 171 | F841 | Local variable `exc` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/body_renderers/diff.py` | 390 → 390 | F821 | Undefined name `ConsoleRenderable` | Retain; separate lint repair |
| `hermes_cli/tui/io_boundary.py` | 338 → 338 | F841 | Local variable `exc_te` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/overlays/skill_picker.py` | 434 → 434 | F841 | Local variable `prefix` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/sdf_morph.py` | 283 → 283 | F821 | Undefined name `BrailleCanvas` | Retain; separate lint repair |
| `hermes_cli/tui/services/bash_service.py` | 32 → 32 | F821 | Undefined name `HermesApp` | Retain; separate lint repair |
| `hermes_cli/tui/services/clipboard.py` | 181 → 181 | F821 | Undefined name `Any` | Retain; separate lint repair |
| `hermes_cli/tui/services/clipboard.py` | 202 → 202 | F821 | Undefined name `asyncio` | Retain; separate lint repair |
| `hermes_cli/tui/services/sessions.py` | 347 → 347 | F841 | Local variable `exc` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/services/tools.py` | 833 → 833 | F821 | Undefined name `Widget` | Retain; separate lint repair |
| `hermes_cli/tui/services/tools.py` | 904 → 904 | F841 | Local variable `e` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/services/tools.py` | 928 → 928 | F841 | Local variable `e` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/services/transcript.py` | 254 → 254 | F811 | Redefinition of unused `encoded_size` from line 19: `encoded_size` redefined here | Retain; separate lint repair |
| `hermes_cli/tui/streaming_microcopy.py` | 69 → 69 | F841 | Local variable `exc` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/sub_agent_panel.py` | 110 → 110 | F821 | Undefined name `Text` | Retain; separate lint repair |
| `hermes_cli/tui/theme_manager.py` | 871 → 871 | F841 | Local variable `cur_digest` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_blocks/_shared.py` | 122 → 122 | F811 | Redefinition of unused `THRESHOLD_NARROW` from line 28: `THRESHOLD_NARROW` redefined here | Retain; separate lint repair |
| `hermes_cli/tui/tool_blocks/_shared.py` | 659 → 659 | F841 | Local variable `vs` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_group.py` | 1095 → 1095 | F841 | Local variable `first` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_panel/_completion.py` | 763 → 763 | F841 | Local variable `did_collapse` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_panel/_completion.py` | 405 → 405 | F841 | Local variable `fell_back` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_panel/_completion.py` | 652 → 652 | F841 | Local variable `final_state` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_panel/_completion.py` | 350 → 350 | F841 | Local variable `phase` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/tool_result_parse.py` | 123 → 123 | F821 | Undefined name `Any` | Retain; separate lint repair |
| `hermes_cli/tui/transcript/copy.py` | 148 → 148 | F841 | Local variable `discarded` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/transcript/replay.py` | 361 → 364 | F821 | Undefined name `CapacityError` | Retain; separate lint repair |
| `hermes_cli/tui/transcript/window.py` | 708 → 741 | F841 | Local variable `tail_more` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/transcript/window.py` | 357 → 390 | F841 | Local variable `width` is assigned to but never used | Retain; separate lint repair |
| `hermes_cli/tui/widgets/code_blocks.py` | 196 → 196 | F821 | Undefined name `COMPLETE` | Retain; separate lint repair |
| `hermes_cli/tui/widgets/code_blocks.py` | 196 → 196 | F821 | Undefined name `FLUSHED` | Retain; separate lint repair |
| `hermes_cli/tui/widgets/code_blocks.py` | 196 → 196 | F821 | Undefined name `Literal` | Retain; separate lint repair |
| `hermes_cli/tui/widgets/code_blocks.py` | 196 → 196 | F821 | Undefined name `STREAMING` | Retain; separate lint repair |
| `hermes_cli/tui/widgets/media.py` | 56 → 56 | F821 | Undefined name `Callable` | Retain; separate lint repair |
| `hermes_cli/tui/widgets/media.py` | 57 → 57 | F821 | Undefined name `Callable` | Retain; separate lint repair |
| `hermes_cli/tui/widgets/renderers.py` | 478 → 478 | F811 | Redefinition of unused `InlineProseLog` from line 1267: `InlineProseLog` redefined here | Retain; separate lint repair |
| `hermes_cli/tui/widgets/thinking.py` | 1016 → 1016 | F841 | Local variable `n` is assigned to but never used | Retain; separate lint repair |

The changed test files add no F841, F821, or F811 diagnostics. The window test
file retains seven F841 findings at lines 138, 171, 193, 205, 225, 254, and 330.
Raw inventories remain in `/tmp/transcript-lint-before.json` and
`/tmp/transcript-lint-after.json`.

## Completion checks

The TUI skill and output-history reference record the adjacency owner,
cached-seek rule, recovery-text owner, and worker-group test pattern. Memory
indexes point to this report and the external spec. No dependency changes,
new project fact beyond tracked evidence, or user-preference memory is needed.
The full suite and opt-in benchmarks remain omitted for the reasons above.
No matching user-authored Codex TUI skill exists; that skill update is skipped.
The required repository TUI skill and reference are updated. Project-fact and
user-preference memory writes are skipped because tracked evidence contains
the facts and the task adds no preference. Reference and feedback memories
are updated, with synchronized project-memory indexes.

Report updated at `2026-10-13T02:27:22Z`.
All TOP-1 through TOP-5 acceptance criteria pass.
U2 is closed by the user correction above. Lint and performance are not
claimed green.

Log completion times (UTC file modification times):

- `transcript-open-baseline.txt`: `2026-10-13T02:11:00Z`.
- `transcript-open-final.txt`: `2026-10-13T02:19:44Z`.
- `transcript-open-final-cache.txt`: `2026-10-13T02:23:40Z`.
