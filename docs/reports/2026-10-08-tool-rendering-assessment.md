# Textual tool-rendering assessment

The three-axis frame remains useful, but the documented pipeline differs from
the current pipeline. Envelope interpretation, renderer dispatch, density
rules, and theme requirements need reconciliation before visual redesign.
The targeted run records **745 passed, 20 failed, and 4 warnings**. Physical
terminal appearance, performance budgets, and the complete CLI callback path
remain unverified. No redesign or implementation is approved by this report.

## Evidence boundary

This report covers representative content and lifecycle paths across Textual.
It does not audit every renderer or historical spec.

| Item | Inspected value |
| --- | --- |
| Date | 2026-10-08 |
| Source revision | `a718f747facb8c7b0067363ed5bb082327c305c8` |
| Branch | `feat/textual-migration` |
| Pre-existing dirty paths | `agent/chat_completion_helpers.py`, `agent/conversation_loop.py`, `cli.py` |
| Environment | Linux; `venv/bin/python`; Python 3.11.13; Textual 8.2.8; Rich 14.3.3; pytest 9.0.2; pytest-xdist 3.8.0 |
| Scope | Source traces, direct classifier/resolver probes, owner tests, headless Textual exports |

Line numbers below refer to that revision. CLI observations refer to the dirty
working copy. Those changes remain outside the assessment commit. The tests
also exercise the working copy; no clean-checkout comparison was performed.

**Observed** means executed by a probe or test. **Source** means inspected
without executing the complete path. **Contract** means a document requirement.
**Historical** means a prior status or finding. **Provisional** marks a design
judgment. A passing test establishes its assertions, not every concept clause.

## Source owners and flow

The pipeline has separate result-summary and body-content paths. Both paths
consume tool output, but neither shares a complete normalized result model.

| Responsibility | Owner and stable symbol | Evidence location |
| --- | --- | --- |
| File/search result wire shapes | `ReadResult.to_dict`, `SearchResult.to_dict` | `tools/file_operations.py:113,188` |
| File/search producers | `read_file_tool`, `search_tool` | `tools/file_tools.py:471,997`; return paths at 678,1061 |
| CLI callback boundary | Result parsing, live-output detection, `call_from_thread` completion | Dirty `cli.py:12525,12734,12778` |
| Textual application | `HermesApp`, tool service facades | `hermes_cli/tui/app.py:463,2092` |
| Tool category and display metadata | `spec_for`, `classify_tool`, seed `ToolSpec` entries | `hermes_cli/tui/tool_category.py:484,528,547` |
| Payload and KIND vocabulary | `ToolPayload`, `ResultKind`, `ClassificationResult` | `hermes_cli/tui/tool_payload.py:14,27,34` |
| Summary parsing | `parse`, category parsers, recovery actions | `hermes_cli/tui/tool_result_parse.py:1238,302,648` |
| Body classification | `classify_content`, `_classify_uncached`, confidence `THRESHOLDS` | `hermes_cli/tui/content_classifier.py:185,80,34` |
| PHASE and axis publication | `ToolRenderingService`, `ToolCallViewState`, `set_axis` | `hermes_cli/tui/services/tools.py:405,145,253` |
| Renderer selection | `pick_renderer`, `REGISTRY`, streaming category lookup | `hermes_cli/tui/body_renderers/__init__.py:202,138,155` |
| Renderer API | `BodyRenderer.build_widget`, streaming hooks, clamp helpers | `hermes_cli/tui/body_renderers/base.py:206,242,149` |
| Completion and swaps | `_update_kind_from_classifier`, `_maybe_swap_renderer`, `_swap_renderer` | `hermes_cli/tui/tool_panel/_completion.py:223,438,285` |
| Live output and omission windows | `StreamingToolBlock.append_line`, `_flush_pending`, `complete` | `hermes_cli/tui/tool_blocks/_streaming.py:356,860,549` |
| Density decisions | `ToolBlockLayoutResolver`, `LayoutInputs`, `THRESHOLDS` | `hermes_cli/tui/tool_panel/layout_resolver.py:355,266,33` |
| Density application and body rebuilding | `ToolPanel._apply_layout`, `BodyPane._mount_body_with_deadline` | `hermes_cli/tui/tool_panel/_core.py:544`; `_footer.py:347` |
| Shared body style | `BodyFrame`, `SkinColors`, `glyph`, path/rule builders | `hermes_cli/tui/body_renderers/_frame.py:23`; `_grammar.py:107,61,242,275` |
| Theme values and validation | `ThemeManager`, `COMPONENT_VAR_DEFAULTS`, `validate_skin_payload` | `hermes_cli/tui/theme_manager.py:505,300,189`; `app.py:2599` |
| Border, spacing, and category styling | Tool-panel rules | `hermes_cli/tui/hermes.tcss:867,907` |
| Feedback and motion admission | `FeedbackService.flash`, `MotionService.should_animate`, `set_reduced_motion` | `hermes_cli/tui/services/feedback.py:404`; `services/motion.py:45,80` |
| Plan mirroring and group aggregation | `PlanSyncBroker.on_view_state`, `_recompute_group_state` | `hermes_cli/tui/services/plan_sync.py:36`; `tool_group.py:161` |
| Approval state | `mark_awaiting_user_input`, `mark_tool_denied` | `hermes_cli/tui/services/tools.py:1796,1814` |

The observed service path is:

```text
producer result string
  ├─ CLI → ParseContext → parse → ResultSummaryV4 → header/footer/actions
  └─ CLI live chunks or result_lines → StreamingToolBlock buffers
       → completion cache → ToolPayload → classify_content
       → view.kind → pick_renderer → _maybe_swap_renderer
            ├─ TEXT/EMPTY/SHELL without override: retain existing body renderer
            ├─ block owns rendering: retain block-managed body
            └─ eligible structured result: _swap_renderer → body-only replacement
                 ├─ build failure: tag class → FallbackRenderer
                 └─ fallback failure: restore renderer reference
       → density resolver/application → header/body/footer and TCSS
```

The lifecycle branches differ from the concept in important details:

| Event | Source behavior |
| --- | --- |
| Generated arguments | Pending generation views use `gen_index`; adoption prefers an exact index before a name-based fallback (`_pop_pending_gen_for:1347`) |
| Start | Adopt a generated view or create a STARTED view; copy arguments and prior overrides (`start_tool_call:1483`) |
| First output | STARTED becomes STREAMING; orphan, terminal, and unexpected-phase chunks are dropped (`append_tool_output:1290`) |
| Completion | Enter COMPLETING; flush/close body; parse summary and classify; archive as DONE or ERROR (`complete_tool_call:1593`) |
| Cancel | Archive as CANCELLED without running the completion classifier (`cancel_tool_call:1673`) |
| Preemption | Archive the prior view as REMOVED before creating the replacement; not CANCELLED (`start_tool_call:1491`) |
| History | Remove terminal view from the live index; retain at most ten views per ID (`_terminalize_tool_view:1732`) |
| Retry | Header action calls `retry_tool_call`; the service searches only the live index (`_actions.py:385`; `tools.py:1745`) |
| Approval | Store awaiting/denied flags beside the axes; propagate to the block; completion clears awaiting (`tools.py:1616,1796,1814`) |

The retry path has a source-level gap: ERROR completion removes the view from
the live index, but `retry_tool_call` requires a live, nonterminal view. The
normal errored-block action therefore lacks an eligible view. No runtime tool
was re-invoked during this assessment. The smallest follow-up is one synthetic
ERROR completion followed by the block's retry action, with runtime dispatch
replaced by a recording stub.

## Representative content traces

The fixtures select recognition boundaries rather than every possible cube
cell. File, shell, search, JSON, diff, and fallback cover different dispatch
rules. Empty and truncated results test envelope boundaries. Error, cancel,
approval, and density probes cover independent lifecycle and layout branches.

All completion exports use DEFAULT density. The script records the bound
renderer after completion, rather than assuming the picker determines the DOM.
STARTED selections below come from direct picker probes. KIND remains
unresolved on the live axis until completion.

| Tool and synthetic input | Resolved KIND | STARTED picker | DONE picker | Observed completed body / evidence |
| --- | --- | --- | --- | --- |
| `read_file`, `path=sample.py`; envelope containing two numbered Python lines | JSON, 0.95 | `FileRenderer` | `JsonRenderer` | JSON `BodyFrame` with `Syntax`; file text remains inside an escaped envelope string |
| `search_files`; one `matches` entry for `needle` | SEARCH, 0.9 | `StreamingSearchRenderer` | `SearchRenderer` | Direct classification/selection only; structured search cases are exercised by the regression file |
| `search_files`; `total_count=55`, one synthetic displayed hit, `truncated=true`, trailing hint | TEXT, 1.0 | `StreamingSearchRenderer` | `FallbackRenderer` | Completion retains `StreamingSearchRenderer`; raw JSON/trailer stays in the body |
| `search_files`, file mode; `files=[sample.py]`, `total_count=1` | JSON, 0.95 | `StreamingSearchRenderer` | `JsonRenderer` | Direct probe only; summary incorrectly reports zero matches and no file action |
| `search_files`, count mode; `counts={sample.py:2}`, `total_count=2` | JSON, 0.95 | `StreamingSearchRenderer` | `JsonRenderer` | Direct probe only; summary reports zero matches |
| `search_files`; exact empty wire shape `{"total_count": 0}` | TEXT, 1.0 | `StreamingSearchRenderer` | `FallbackRenderer` | Completion retains raw empty envelope; summary reports zero matches |
| `terminal`; `ready` stdout | TEXT, 1.0 | `ShellRenderer` | `ShellOutputRenderer` | Completion retains `ShellRenderer`; live output is supplied once |
| Synthetic unknown JSON tool; `alpha=1`, `beta=[2,3]` | JSON, 0.95 | `TextRenderer` | `JsonRenderer` | Completion installs `JsonRenderer` with a `Syntax` body |
| `terminal`; unified diff of one changed line | DIFF, 0.9 | `ShellRenderer` | `DiffRenderer` | Completion retains `ShellRenderer` because the panel skips SHELL swaps |
| Synthetic unknown text tool; `plain synthetic text` | TEXT, 1.0 | `TextRenderer` | `FallbackRenderer` | Completion retains `TextRenderer` |
| `terminal`; empty stdout | EMPTY, 1.0 | `ShellRenderer` | `EmptyStateRenderer` | Direct probe only; panel early-return means the picker alone cannot establish body suppression |

The October 6 envelope draft remains DRAFT. Its proposed test file is absent.
The read, truncated-search, and file/count classification findings reproduce.
Its exact empty-search claim does **not** reproduce: the 18-character envelope
fails the classifier's `len(text) > 20 or newline` gate at line 119. The current
verdict is TEXT, not JSON. A larger empty envelope can take the JSON branch.

The summary parser strips the search trailer at `parse:1241` before dispatch.
`search_result_v4` then cannot recover the next offset from that trailer.
The direct truncated probe produces `55 matches` but no load-next action or
truncation chip. Body classification receives the trailer and rejects JSON.
These two paths disagree about one result.

The file and search envelopes match inspected producer shapes. The captures
inject result lines at the service boundary; they do not execute producers or
the complete CLI callback. In the dirty CLI, FILE is excluded from the generic
result-line category branch (`cli.py:12743`). Verbose read previews have a
separate path (`cli.py:12669`). Therefore the file capture proves behavior when
the renderer receives the envelope, not every live CLI read-file display.

Supporting owner tests include `TestRendererBodySwapContract` and
`TestSearchWebClassification` in `test_tool_body_renderer_regression.py`,
`test_cli_completion_search_web_passes_result_lines` in
`test_tool_call_lifecycle_regression.py`, and the search-overhaul file.
The latter contains seven failing mounted-list tests; see the test record.

## Concept-to-code comparison

The table separates retained structure from clauses that need a decision.
It does not rewrite the owning documents.

| Contract clause | Owner / evidence | Result or unresolved gap |
| --- | --- | --- |
| Three independent axes | `ToolCallViewState`, `set_axis`; state-machine and invariant files pass | Keep the frame provisionally; approval, failure tags, and override flags remain adjacent state |
| KIND resolves at COMPLETING | `complete_tool_call:1639`; `_update_kind_from_classifier:223` | Completion enters COMPLETING before classification; cancellation keeps KIND unresolved in the headless trace |
| PHASE vocabulary | `ToolCallState:101` | No PENDING member; code uses ERROR/CANCELLED names. Concept includes PENDING and ERR/CANCEL. Reconcile vocabulary and display labels separately |
| KIND vocabulary | `ResultKind:14`; registry tuples | Code has no shell or browser KIND enum members; category/name routing supplies those renderers. A dedicated `BinaryRenderer` also differs from the concept's header-only description |
| Renderer purity and `render(payload, phase, density)` | `BodyRenderer:24`; renderer contract instance/API sections | Current API is `build`/`build_widget` plus streaming hooks. Constructors accept app, decision, and view state; the concept's no-app/no-view-state rule differs |
| Same registry, phase-aware selection | `pick_renderer:202`; registry tests pass | Keep the registry. `phase` also selects a dispatch tier at post-stream callers; selection is not the same as mounting |
| Clear raw lines around a nonstreaming swap | `_swap_renderer:344,428`; body-swap tests pass | Source has pre-clear, late-chunk guard, and post-clear. JSON's custom `BodyFrame` is not a body log; zero logs does not mean missing content |
| Renderer failure falls back once | `_swap_renderer:357`; regression failure fixture passes | Build failures tag the class; failed fallback restores the reference. Constructor failure is outside the inner fallback block; injected constructor failure remains untested |
| Default clamping marks omissions | `BodyRenderer._apply_clamp:149`; `_clamp_for_tier:325` | Head/tail/priority/hunk helpers exist. Hunk helper keeps trailing whole hunks; concept says first whole hunks. Renderer-specific mounted behavior needs a separate fixture |
| HERO requires minimum rows and pressure/height gates | `_compute_tier:438`; direct probes | Two-row JSON auto-promotes at width 120. A focused five-row JSON user override reaches HERO at pressure 0.9 or viewport height 10. Those results contradict the concept gates |
| COMPACT/TRACE footer hidden | `resolve_full:401`; density tests pass | Resolver uses content and user-collapse gates, not tier alone. A COMPACT decision can retain footer visibility; an old test name alone does not prove the current clause |
| Errors restore evidence and recovery | `complete_tool_call:1653`; error-recovery tests | Source stores stderr/category before ERROR. Two recovery/header assertions fail. Error capture proves a mounted path, not all parent-clamp combinations |
| History append-only; preemption cancels | `_terminalize_tool_view:1696`; `start_tool_call:1491` | Code caps history at ten and preempts to REMOVED. Rewrite the stale clauses after choosing intended retention and retry behavior |
| Terminal group states absorb late events | `tool_group._recompute_group_state:161` | Only ERR is sticky; DONE/CANCELLED can rederive after retry. Broker mirrors plan rows; group aggregation remains a different owner |
| One shared stall timer; motion owned by feedback | `_streaming.on_mount:291`; `MotionService`; feedback source search | Per-block flush/duration timers and widget skeleton pulses exist. Motion admission and feedback scheduling have separate owners. Exact timing and ownership need reconciliation |
| Closed semantic palette; missing roles rejected | `SkinColors:107`; `validate_skin_payload:189` | Current color fields differ from the ten-role concept set. Missing component keys warn and use defaults |
| SkinColors enforces contrast | `_grammar.from_app:161`; validator probe | Black-on-black values are accepted; missing keys emit one warning. No contrast calculation exists in the inspected resolution/validation functions |
| ASCII and reduced motion preserve signals | `glyph:61`; `MotionService.set_reduced_motion:80`; captures | Existing mechanisms execute. Three old motion API tests fail. No screen-reader or full signal-equivalence acceptance was performed |
| Perception budgets are enforced | Concept budget section; source search | Benchmark files and trace-flag implementation were not found in inspected TUI/tests paths. No latency or fan-out budget was measured |
| Approval preview | `mark_awaiting_user_input:1796`; approval-state tests pass | Awaiting/denied flags execute. Direct write start reports `previewable_renderer=False`; no approval overlay was opened. Preview eligibility remains a bounded integration gap |

The confidence thresholds belong to `content_classifier.THRESHOLDS`; layout
thresholds belong to `layout_resolver.THRESHOLDS`. Keep those code owners for
numeric tuning. Prose must cite the owners rather than duplicate their values.

## Visual evidence

Seven headless SVG exports record the same synthetic fixtures at the inspected
source revision. The exports establish captured geometry and text, not a
physical-terminal appearance guarantee.

| Capture | Terminal cells | Contents |
| --- | --- | --- |
| [Wide top](assets/2026-10-08-tool-rendering/wide-top.svg) | 100 × 40 | File envelope, truncated search, structured JSON, and nearby blocks |
| [Wide tail](assets/2026-10-08-tool-rendering/wide.svg) | 100 × 40 | Later completed blocks, empty search, error |
| [Narrow ASCII top](assets/2026-10-08-tool-rendering/narrow-ascii-top.svg) | 40 × 24 | Same early content with `HERMES_NO_UNICODE=1` |
| [Narrow ASCII tail](assets/2026-10-08-tool-rendering/narrow-ascii.svg) | 40 × 24 | Same later content at narrow width |
| [Live shell](assets/2026-10-08-tool-rendering/live-shell.svg) | 100 × 40 | STREAMING shell output before completion |
| [Cancelled call](assets/2026-10-08-tool-rendering/cancel.svg) | 100 × 40 | Partial shell output after service cancellation |
| [Approval pending](assets/2026-10-08-tool-rendering/approval-pending.svg) | 100 × 40 | Write call after setting awaiting state; not the approval overlay |

The [capture script](assets/2026-10-08-tool-rendering/capture.py) owns the exact
fixtures and configuration. It uses a temporary `HERMES_HOME`, synthetic CLI
metadata, Textual's default theme plus `ThemeManager` component defaults,
layout v1, reduced motion, and deterministic completion. No named Hermes skin
is loaded. Visible cap is explicitly 30; line cap is 2000; JSON collapse
threshold is 200. Both CLI `config` and `_cfg` contain the same explicit data.

Replay from the repository root:

```bash
PYTHONPATH=. TZ=UTC LANG=C.UTF-8 venv/bin/python docs/reports/assets/2026-10-08-tool-rendering/capture.py
```

The script invokes no tool runtime or model provider. Shell/diff chunks are
injected once; other fixtures arrive as completion result lines. The truncated
search fixture intentionally abbreviates displayed hits while retaining total
count and trailer. It tests envelope boundaries, not search pagination truth.

Appearance claims remain open for named skins, physical fonts, color-depth
fallbacks, screen readers, full-motion cadence, and hot reload. SVG text was
checked, but the exports received no physical-terminal or image-viewer review.
The captures do not establish complete ASCII substitution: existing glyph
helpers cover only their mapped glyphs. Below-40 and below-24 widths, viewport
pressure, group overflow, and interactive density changes are not captured.

## Test record

The owner run checks 15 existing test files through the required wrapper.
No production code or tests changed, so no full-suite before/after runs or
changed-test single run apply. The whole TUI suite and npm checks were not run.

```bash
scripts/run_tests.sh \
  tests/tui/test_tool_blocks.py \
  tests/tui/test_tool_panel.py \
  tests/tui/test_density_resolver.py \
  tests/tui/test_invariants.py \
  tests/tui/test_tool_body_renderer_regression.py \
  tests/tui/test_renderer_registry_streaming.py \
  tests/tui/test_tool_call_state_machine.py \
  tests/tui/test_tool_call_lifecycle_regression.py \
  tests/tui/test_render_visual_grammar.py \
  tests/tui/test_render_search_overhaul.py \
  tests/tui/test_tool_result_parse.py \
  tests/tui/test_tool_error_recovery_contract.py \
  tests/tui/test_tool_block_approval_state.py \
  tests/tui/test_reduced_motion_gate.py \
  tests/tui/test_theme_manager.py -q
```

Result: **20 failed, 745 passed, 4 warnings in 310.64 seconds**, exit status 1.
Pytest reports no skips or expected failures. Four warnings concern missing
theme component keys using defaults. The wrapper pins four workers, UTC,
locale, and hash seed, and clears credential-shaped environment variables.
Existing registry tests internally launch two pytest subprocesses; this report
does not claim that those subprocesses use the wrapper environment settings.

An initial command used nonexistent `test_motion_intensity.py` and exited 5
with `no tests ran`. The corrected command replaces that path with
`test_reduced_motion_gate.py` and adds theme checks. No suite rerun followed.

The [failure record](assets/2026-10-08-tool-rendering/test-results.txt) retains
all 20 exact node IDs. Grouped failure evidence follows.

| File / failed count | Observed failure | Interpretation |
| --- | --- | --- |
| `test_render_search_overhaul.py` / 7 | `VirtualSearchList` missing during queries; Textual filter raises `AttributeError: 'NoneType' object has no attribute 'color'` | Mounted list baseline is broken in this environment. The root cause is unresolved; do not bless the virtualized search surface |
| `test_tool_result_parse.py` / 1 | Expected `open_url`; actual action set contains `copy_body` | URL artifact/action interpretation needs a bounded trace |
| `test_tool_error_recovery_contract.py` / 2 | Remediation segment remains; retry hint remains beside visible footer actions | Conflicting recovery expectations remain; the frozen remediation surface requires separate reconciliation |
| `test_reduced_motion_gate.py` / 3 | Missing `HermesApp._resolve_reduced_motion` and `HermesApp.set_reduced_motion` | Source now exposes motion service methods. Stale API expectations are likely; behavioral equivalence is unverified |
| `test_theme_manager.py` / 7 | Missing `skin_loader.load_skin`; invalid `#gold`, `#abc`, `#aaa`, `#bbb`; load/hot-reload assertions fail | Several fixtures conflict with current strict hex validation. Keep the failures visible until acceptance intent is reconciled |

All failures exist before any production change in this task. Their age is
unknown; the dirty working copy prevents attribution to committed HEAD alone.
No failures were repaired or retried, and no flakes were claimed.

## Conflicts, duplicates, and stale references

The assessment preserves the owning documents and status headers. Instruction
restrictions remain in force while their conflicts are reported.

| Conflict | Evidence and chosen reading |
| --- | --- |
| Concept version/freeze | `AGENTS.md` still names v3.6; concept header names active v3.9. Last tracked commits are `442f56408ae` at `2026-10-08T20:04:19Z` and `ef3524f7d8c` at `2026-05-19T18:32:18Z`. Follow the later instruction file's restrictions; report v3.9 as the inspected document |
| Concept versus renderer API | Renderer contract commit `e5721ac67f8` is `2026-05-19T08:02:29Z`; concept's tracked commit is later. The general requirement and specific author API remain inconsistent. Source supports the build API; the concept's `render` method is absent |
| Affordance freeze | Spec C source header says IMPLEMENTED; instruction file says DRAFT. Current `_header.py:92,169` contains the remediation map/field. Header tests include a failing removal expectation. Keep the instruction restriction; the header alone does not prove complete acceptance |
| Palette pointer | Repo memory note says DRAFT; source spec says SUPERSEDED and points to `2026-04-24-design-md-skin-rework-spec.md`, whose header says IMPLEMENTED. Follow that explicit replacement pointer for discovery. Current `resolve_syntax_palette` exists; the memory note is stale |
| Convergence | Plan Step 5 requires simultaneous 14-day stability. Inspected checkboxes and status claims do not provide that series. This run contains 20 failures; no closure claim is made |
| TUI entry point | `main.py:_launch_tui:1175` still targets `ui-tui`; dirty `cli.py:16991` constructs `HermesApp`. Use direct `HermesApp.run_test` for these captures. No `hermes --tui` acceptance run was made |

The source duplicates that matter for later work are:

- Result parsing and classification independently interpret JSON and search
  shapes. `parse` owns summary normalization; `classify_content` owns body KIND.
  The trailer disagreement requires a shared boundary decision, not another
  renderer-local workaround.
- Default caps occur in `hermes_cli/config.py:1167` and
  `tool_blocks/_shared.py:120`. `_VISIBLE_CAP` is named in 11 TUI test files;
  `tool_visible_cap` is named in two. Use the tested streaming constant owner
  for baseline evidence; report the config copy for later consolidation.
- Theme component defaults explicitly mirror TCSS values, and `SkinColors`
  keeps its own fallback palette. Runtime `ThemeManager` owns component
  defaults; fallback palette equality is not established by this assessment.
- API test search finds `build_widget` calls in 24 TUI test files. No TUI test file
  references `BodyRenderer.render` or `render(payload`. Use the
  exercised build API for source traces; retain the documentation conflict.

These counts measure references, not coverage strength. No competing code
pattern was merged or refactored. No duplicate definitions were changed.

## Provisional decisions and bounded next work

Keep the three-axis vocabulary and central registry provisionally. Source and
tests establish useful ownership boundaries. A new visual design cannot fix
envelope interpretation or the retry/live-index mismatch.

Recommend implementation fixes for envelope normalization only after the exact
CLI boundary is reproduced. Recommend contract reconciliation for API purity,
history, group terminal semantics, motion ownership, density gates, and palette
validation. The evidence does not justify discarding the entire frame.

The later design stage has the following ordered work list.

1. **Close the input-boundary gap.** Replay dirty CLI completion callbacks for
   read-file, truncated search, files/count search, and empty search. Record
   result lines, selected renderer, mounted body, summary, and actions. Use a
   synthetic CLI/runtime stub. Decide whether raw-result normalization belongs
   before the summary/body split.
2. **Close the lifecycle gap.** Exercise ERROR → retry, ID reuse, and approval
   preview through their real UI actions with a recording runtime stub. Decide
   archive retention and terminal behavior before changing the concept.
3. **Resolve the failing baseline.** Separate stale API/hex fixtures from
   behavior defects in the 20 recorded node IDs. Reproduce one virtual-list
   filter failure before changing search rendering. Keep remediation work
   within its instruction restriction.
4. **Choose density policy.** Compare the three direct HERO counterexamples
   with intended user override, pressure, and minimum-height behavior. Capture
   one interactive density cycle, one parent-clamped error, and width floors.
5. **Choose visual obligations.** Capture one named skin with full and reduced
   motion. Measure contrast from resolved values. Decide which contrast,
   announcement, and timing claims are current requirements versus future work.
6. **Draft the reference split.** Propose a short system concept, renderer
   author contract, and visual-style guide. Assign one owner per rule. Keep
   historical patches in dated evidence and change specs. Review the split
   before moving files or approving implementation.

Steps 1–3 block precise implementation specs. The current report is sufficient
for bounded design planning, not for asserting whole-system conformance.
No additional broad audit is required before those checks.

## Verification and hygiene

The report, replay fixture, and exports are the only task-owned deliverables.
Production code, tests, instruction files, concept files, historical specs,
and lifecycle headers remain unchanged. The three pre-existing dirty files
are excluded from the assessment commit. No push is performed.

Skill updates are skipped: this task implements no TUI behavior and identifies
no qualifying user-authored domain skill in the checked skill locations.
Memory updates are skipped: the new evidence and gaps are recorded here and
in version control. No additional durable fact requires a memory copy.
Physical-terminal acceptance, complete CLI execution, latency benchmarks,
named-skin comparison, and a full suite remain explicitly outside this check.
