# TUI Audit Spec Set — 2026-05-16

Companion to `2026-05-16-tui-deep-audit.md`. 12 specs grouped by independent-rollback unit per CLAUDE.md split criteria.

## Manifest

| # | Spec file | Title | Pri | Est tests |
|---|---|---|---|---|
| A | `2026-05-16-osc-writer-svc3-8-enforcement-spec.md` | OSC writer SVC3-8 contract enforcement | HIGH | 8 |
| B | `2026-05-16-skin-token-bypass-elimination-spec.md` | Skin-token bypass elimination | HIGH | 12 |
| C | `2026-05-16-app-workspace-service-migration-spec.md` | Workspace tracker → services/watchers migration | HIGH | 10 |
| D | `2026-05-16-output-stream-gate-flush-spec.md` | Response prose streaming gate + LiveLine flush atomicity | HIGH | 9 |
| E | `2026-05-16-composer-rollback-races-spec.md` | Composer §15 drift + suppression-flag leak + rollback races | MED | 14 |
| F | `2026-05-16-tui-lifecycle-timer-hygiene-spec.md` | Lifecycle/timer hand-rolling cleanup | MED | 12 |
| G | `2026-05-16-exception-discipline-pass-spec.md` | Exception-discipline cleanup pass (T3) | MED | 6 + gate test |
| H | `2026-05-16-plan-panel-chokepoint-spec.md` | PlanPanel single-chokepoint + watcher cascade | HIGH | 11 |
| I | `2026-05-16-services-logging-bash-worker-spec.md` | Service lifecycle-hooks logging + bash worker outer guard | MED | 6 |
| J | `2026-05-16-tool-block-v37-drift-fixups-spec.md` | Tool-block v3.7 micro-drift fixups | LOW | 3 |
| K | `2026-05-16-skin-validator-revival-spec.md` | validate_skin_payload dead-gate revival + missing keys | MED | 5 |
| L | `2026-05-16-composer-smell-refactors-spec.md` | Composer smell refactors (helper extraction + dedup) | LOW | 4 |

**Total estimated tests:** ~100 distributed across 12 files. None exceed the 35-test split threshold.

## Implementation order — 3-wave parallel pipeline

Optimized via file-conflict analysis. Original 4-wave linear plan compressed to 3 by moving foundational specs (K, E) into Wave 1 and collapsing H's PP-4 (`except` narrowing) into G's XD-3 (same audit).

### File-hub conflict matrix

| Hub file | Specs touching | Required sequence |
|---|---|---|
| `app.py` | A (small), C (heavy), I (comment) | A → C → I |
| `widgets/plan_panel.py` | G (XD-3 except), H (methods), B (DEFAULT_CSS hex) | G/H parallel → B |
| `input/widget.py` + `_history.py` | E, G (XD-4), L | E → G → L |
| `widgets/inline_media.py` | A (OSC-3), F (LT-5, LT-7) | A → F |
| `widgets/nameplate.py` | B (SK-7), F (LT-2) | B → F |
| `overlays/interrupt.py` | B (SK-1), F (LT-3) | B → F |
| `streaming_microcopy.py` | B (SK-4), D (OS-5) | B → D |
| COMPONENT_VAR_DEFAULTS | K (SKV-1 shape), B (uses new shape) | K → B |
| `tests/tui/test_invariants.py` | A, B, F, G, K, L all widen gates | Additive; serialize merges within each wave |

### Wave 1 — 4 parallel (no conflicts; foundational)
- **A** OSC writer enforcement — `osc52.py`, `kitty_graphics.py`, app.py (`_write_osc` only), `_osc_writer.py`, gates
- **K** Skin validator VarSpec promotion — `theme_manager.py`, COMPONENT_VAR_DEFAULTS shape, adds `slash-cmd-color`
- **J** Tool-block v3.7 drift fixups — `error_taxonomy.py`, `_header.py` (tiny)
- **E** Composer rollback races — `input/widget.py`, `input/_history.py`, `_path_completion.py`, `composer-concept.md`

### Wave 2 — 4 parallel (need Wave 1)
- **C** Workspace → services/watchers migration *(needs A for canonical OSC writer in app.py)* — `app.py`, `services/watchers.py`
- **B** Skin token bypass elimination *(needs K for VarSpec + slash-cmd-color)* — overlays/interrupt, plan_panel DEFAULT_CSS, _legacy, streaming_microcopy, renderers, completion_list, input_legend_bar, nameplate, hermes.tcss, DESIGN.md
- **G** Exception discipline pass *(needs E for input/widget baseline; absorbs H's PP-4)* — `lifecycle_hooks.py`, `keys.py`, `plan_panel.py` except blocks, `input/widget.py`
- **H** PlanPanel chokepoint *(parallel-safe with G — different sections of plan_panel.py)* — `_show_chip`, watcher cascade, query type, on_unmount cleanup

### Wave 3 — 4 parallel (need Wave 2)
- **D** Output stream gate + flush atomicity *(needs B for streaming_microcopy baseline)* — output_panel, renderers, message_panel, prose, response_flow, microcopy-voice.md
- **F** Lifecycle/timer hygiene *(needs A + B for inline_media/nameplate/interrupt baseline)* — tte_widget, nameplate, overlays, turn_warning_banner, thinking, anim_orchestrator
- **I** Services logging + bash worker outer guard *(needs C for app.py comment area)* — bash_service, plan_sync, session_widgets
- **L** Composer smell refactors *(needs E + G for input/widget baseline)* — `_propagate_ghost_status` helper, dedup `_cancel_dym_timer`, placeholder fix

### Throughput
- **12 specs / 3 waves**, ~4 specs per wave. Saved one wave vs. linear ordering.
- **Critical path (3 hops):** K → B → F (skin/lifecycle) and E → G → L (composer).

### Concept-doc impact
- Spec D adds `docs/microcopy-voice.md` §4 (stall microcopy clause) — in scope for D itself.
- Spec E adds clauses to `docs/composer-concept.md` §15 closure and §1.2 successor.
- Spec J touches `docs/concept.md` for casing-only fix; permitted under freeze (typo-class edit). Freeze lifts 2026-05-11 — current date already past, OK to land without sign-off ceremony.

## Cross-spec coordination notes
- **A → C** (Wave 1 → Wave 2): C migrates `app._write_osc` body; A makes the canonical writer the migration target.
- **K → B** (Wave 1 → Wave 2): K promotes COMPONENT_VAR_DEFAULTS to VarSpec dict + adds `slash-cmd-color`; B consumes the new shape and key.
- **E → G, E → L** (Wave 1 → Wave 2/3): E rewrites `input/widget.py` paths that G hardens and L refactors.
- **H absorbs PP-4 deletion (or G absorbs it)**: Both touch plan_panel.py except-block audit. Decide in the H/G review pass which spec owns it; do NOT land both.
- **Gate-widening collision**: A (OSC-5), B (SK-8), F (LT-9), G (XD-6), K (SKV-4), L (CR-5) all add to `tests/tui/test_invariants.py`. Per `feedback_hygiene_pass_silent_deletions.md`, each gate widen MUST enumerate + tag-exempt every newly-flagged site in the SAME commit. Serialize gate-widening merges within each wave.
- **Worktree per spec**: per project CLAUDE.md, every multi-file spec gets its own worktree via `EnterWorktree` to keep `feat/textual-migration` clean.

## Convergence/freeze impact
- Tool-block 14-day clock restarted 2026-05-16. Specs A–L do NOT touch the 6 owner paths except Spec J (`error_taxonomy.py`, `_header.py`). J is typo-class only and does not bump v3.7.
- UX audit specs A–F are all IMPLEMENTED (per CLAUDE.md). These new specs are independent of that wave.

## Out of scope (deliberate)
- Performance tuning (audit found no measurable hot path).
- New features.
- Tool-block subsystem fresh issues — convergence window blocks re-audit until 2026-05-30.
- Concept-doc v3.7 → v3.8 bumps — require explicit user approval per freeze rule.
- Audit gap: `agent/rich_output.py` did not exist (was speculative).
