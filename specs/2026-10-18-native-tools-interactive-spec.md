# Native tools — Interactive viewers and selection evaluation

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, PICKER and candidate
adoption evidence, NT-I2, NT-I3; `docs/composer-concept.md`, MODE and ASSIST
ownership
**Addresses:** NT-V; mdcat, mdless, Glow, less, moor, lf, Yazi, mdpick;
interactive fzf
**Test file:** `tests/native_tools/test_interactive.py` (proposed)
**Estimated tests:** 7

## Summary

Evaluate external pagers and pickers under one explicit terminal handoff,
without selecting a backend before evidence exists.

## Scope and owners

Own evaluation of mdcat, the mdless implementations, Glow, less, moor, lf, Yazi,
mdpick, and interactive fzf. Depend on registry identity, install evidence, and
bench records. Reuse clipboard and composer owners. This is an evaluation spec;
actual adoption needs its named consumer and approved concept mapping.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-V — Interactive viewers and selection evaluation

### Problem

`docs/native-tools-concept.md:166` records an archived mdcat upstream and `:171`
distinguishes mdless implementations. `docs/native-tools-concept.md:202`
requires classic CLI or App.suspend for interactive tools. No launcher contract,
chosen consumer, or measured terminal recovery is recorded.

### Fix

Create one evidence row per executable/upstream pair, including all three mdless
identities: ttscoff/mdless, raykrueger/mdless, and mdcat invoked as mdless. Keep
mdcat's archived original explicit. A proposed maintained fork requires its own
identity, maintenance check, version, assets, and license evidence. Use the
bench spec's candidate record schema; do not infer support from a shared command
name.

Propose a shared interactive launcher below the existing CLI/TUI owner. Classic
CLI runs the child only from an explicit user action. Textual uses App.suspend
only when terminal suspension is supported; otherwise report unavailable and
keep the internal viewer/picker. Permit one interactive child at a time. Refuse
nested launches. Suspend input publication before handoff, retain draft
text/cursor/focus, and restore them after child exit, cancellation, launch
failure, or signal. Restore terminal modes and repaint before accepting another
composer action. Keep ordinary noninteractive caps out of interactive wait time;
user cancellation terminates and reaps the child. Backend output never becomes a
transcript transport.

Evaluate Markdown viewers on headings, nested lists, tables, links, code,
Unicode, and terminal-specific images. Evaluate less and moor on long text,
search, UTF-8, pipe input, exit status, and screen restoration. Evaluate lf,
Yazi, and fzf with single-selection path fixtures, selected-output protocol, and
cancellation. Use direct argv and identity-safe output; if a tool cannot return
newline filenames safely, record unsupported selection and block adoption.
Evaluate mdpick on both code blocks and links. The proposed action copies
through the clipboard owner; composer insertion, if later selected, must be an
explicit user action through the existing composer owner. No selection
auto-submits a prompt or executes shell text. Clipboard mutation on cancellation
must be tested and disclosed.

For every candidate, record startup timings as observations and feature gaps
without claiming parity between different jobs. A candidate passes evaluation
only with its dependency pins, exit/cancel behavior, and terminal evidence
recorded. Passing evaluation does not install it or alter the capability table.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| No selected backend, missing tool, or unsupported suspension | Keep internal behavior; record evaluation blocker. |
| User cancels viewer/picker | Restore draft, cursor, focus, and terminal modes; no submission. |
| Selection succeeds | Return one typed selection to the named consumer; no auto-execution. |
| Child fails or receives signal | Reap child; restore terminal; report failure. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-V-AC1:** Run each viewer through the proposed launcher on the fixed
  document corpus. Exercise quit, Ctrl+C, launch failure, signal, and resize in
  a real PTY. Assert terminal restoration and unchanged draft/cursor/focus. Save
  OS, terminal type, dimensions, commands, exit codes, and captures. Missing PTY
  evidence leaves the candidate blocked. Evidence:
  `specs/native-tools-verification/interactive/`.
- **NT-V-AC2:** Through explicit file/snippet selection actions, test spaces,
  tabs, newlines, duplicate labels, code blocks, links, and cancellation. Assert
  typed identity and no automatic submit or shell execution. Verify launcher
  tests and real-terminal selection traces for each proposed backend. Evidence:
  `specs/native-tools-verification/interactive/`.
- **NT-V-AC3:** Generate the family evidence matrix for every named tool and
  mdless implementation. Assert distinct identities, mdcat maintenance
  disposition, exact pin proposals, fallback, and one adoption disposition per
  row. Verify against the bench record schema; incomplete rows remain blocked or
  unverified. Evidence: `specs/native-tools-verification/interactive/`.

### Tests (7)

The proposed test file exercises public adapters and consumer entry points.

- `test_interactive_child_restores_screen_after_every_exit` — Success,
  cancellation, launch failure, and signals restore the parent screen.
- `test_picker_cancellation_preserves_composer` — Cancellation cannot replace or
  submit draft text.
- `test_selected_path_roundtrips_without_shell_parsing` — Whitespace and newline
  paths keep their identity.
- `test_mdless_identity_includes_upstream` — Different mdless implementations
  cannot share a probe or pin identity.
- `test_viewer_never_replaces_primary_transcript` — An external viewer returns
  to the supported Textual surface.
- `test_snippet_selection_never_submits_automatically` — Selected code cannot
  become an unintended command.
- `test_mdcat_maintenance_block_is_explicit` — The archived original cannot
  appear as a maintained adoption choice.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-V-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_interactive.py` plus the criterion procedure | `specs/native-tools-verification/interactive/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-V-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_interactive.py` plus the criterion procedure | `specs/native-tools-verification/interactive/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-V-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_interactive.py` plus the criterion procedure | `specs/native-tools-verification/interactive/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Keep all candidates disabled during evaluation. Enable one selected consumer
only after a later adoption decision. Stop on screen damage, changed draft text,
or unsafe path decoding. Recover by disabling the launcher route and using the
internal Textual surface. No primary transcript, composer, or terminal
replacement is permitted.

## Open decisions

Before adding a native execution consumer, obtain approval to add that owner to
the native-tools concept authority table. Execute through the registry; this
evaluation does not authorize a new native subprocess call site.

Name the concrete existing user action for each viewer/picker before adoption.
Choose a maintained mdcat identity or an explicit support plan. Choose one
mdless implementation only after comparison. Confirm selected-path protocols and
mdpick clipboard side effects. The concept needs an approved capability mapping
for any job beyond the current PICKER result.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 7 proposed cases in `tests/native_tools/test_interactive.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.