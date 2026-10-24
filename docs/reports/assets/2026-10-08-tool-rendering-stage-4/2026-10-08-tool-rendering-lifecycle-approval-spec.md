# Tool rendering — Pending-write preview and key precedence spec

**Status:** DRAFT
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** blocked L-A1, L-A2
**Test file:** `tests/tui/test_apv_open_proposed.py`,
`tests/tui/test_interrupt_hardening.py`
**Estimated tests:** Blocked until the installed-body contract is defined

## Summary

This draft records the observed approval-preview defect and the missing
installed-body contract. No implementation fix is included. The preview key
policy and body ownership require explicit decisions and bounded investigation.
Production code and tests remain unchanged.

## Scope and evidence

Stage 2 opens direct and generated write approval overlays through real CLI
callbacks. Preview does not open; o selects once and returns allow. Runtime
requests remain zero. The Stage 2 note owns those observed traces. Physical
appearance and successful preview remain unverified. Source references use
repository HEAD `10bfb2a8546`; later review findings are source-only.

The concept and instruction files stay unchanged. The concept's renderer API
reference differs from the exercised `build_widget` API. Retain that conflict.
The remediation restriction remains active. This draft changes no axis values,
resolver policy, retention rule, or runtime permissions.

## L-A1 — Pending preview lacks a trustworthy installed-body owner

### Problem

`services/tools.py:1796–1812` sets awaiting input without initializing preview
eligibility. Generated adoption lacks its parent panel reference. The association
proposal is L-R1 in
[the retry spec](2026-10-08-tool-rendering-lifecycle-retry-spec.md).
That spec owns panel/view binding, arguments, watchers, and layout replay.

`cli.py:13669–13675` publishes approval_state before marking the view awaiting
input. `services/watchers.py:on_approval_state` can silently skip a missing
overlay. Ordering alone does not guarantee a displayed prompt or a safe answer.

`tool_panel/_completion.py:330–332` publishes candidate previewability before
renderer installation. Lines 339–344 can remove streaming children before
building candidates; lines 355/371 assign renderer references before replacing
the body at lines 391–394. A dual build failure can retain a reference to a
removed body. A replacement failure can leave reference and widget mismatched.

`tool_panel/_footer.py:382–390` can mount fallback content while retaining the
prior renderer reference. Density rebuild, `_slow_kill`, and worker fallback
paths also affect body installation. Reading `_body_pane._renderer` alone cannot
prove which renderer owns the attached body. A service flag refresh alone is
therefore insufficient. No exact installation contract is approved here.

### Missing fix and bounded investigation

Before specifying implementation, trace these named roots: service
start/adoption/mark-awaiting/completion/denial, ToolPanel.on_mount,
`_completion._swap_renderer`, BodyPane initial renderer/density rebuild/
`_slow_kill`/worker fallback, ToolBlock.replace_body_widget, approval-state
publication/watchers, InterruptOverlay.action_open_proposed, and
ProposedPreviewModal._extract_proposed_content.

Produce an installation table for initial mount, late mount, candidate build,
streaming clear, dual build failure, body replacement, density fallback,
slow-renderer placeholder, worker fallback, and failed fallback build. Each row
must name the renderer reference, attached body widget, mutation order, async
mount boundary, failure cleanup, eligibility source, and source lines.
Use synthetic mounted probes for each distinct timing/failure path that a fix
would change. Record unverified paths explicitly; do not infer success from
picker output, build success, or a field assignment.

Name one installed-body owner and one preview-eligibility owner after the
inventory. Specify how every observed body mutation publishes or invalidates
that ownership. Preserve body replacement and slow-worker behavior outside
the required preview fix. If safe ownership needs a separate renderer change,
split that change into its own spec before writing implementation.

Only then specify callback publication order, absent-overlay denial and cleanup,
association/late-mount refresh, and completion/denial eligibility clearing.
Failure must log a full traceback, deny the same request, and leave no pending
worker waiting for an overlay that does not exist. No new permission answer
may follow from opening or closing a preview.

### Payload boundary and deferred acceptance

ProposedPreviewModal._extract_proposed_content currently selects the first
nonempty string under content, new_content, patch, or diff in view.args.
Empty or unsupported arguments show the current no-preview placeholder.
The approval callback's separate new_content/diff is not that payload source.
Preserve those facts during investigation; broader payload transfer is a policy
choice, not an approved API. Cite the extractor instead of copying its key rule.

The following are candidate assertions for the later implementable fix.
All use real callbacks/UI handlers, recording runtime, temporary synthetic paths,
and pending-callback teardown. Counts depend on the final fix and are not set.

| Proposed test in test_apv_open_proposed.py | Expected assertion |
| --- | --- |
| test_pending_write_preview_keeps_permission_pending | Direct/generated supported writes open exact proposed content; callback stays pending; zero dispatch |
| test_preview_payload_limits_preserve_pending_approval | Empty/unsupported payload shows the owner's placeholder and never answers permission |
| test_late_mount_enables_inspection_without_answering_approval | Late mounted body has trustworthy eligibility; preview leaves permission pending |
| test_effective_renderer_controls_preview_after_swap_failure | Installed fallback, dual-build failure, and failed replacement cannot publish an uninstalled candidate |
| test_dual_build_failure_after_streaming_clear_disables_preview | Removed old previewable body cannot open a modal or answer permission |
| test_density_fallback_uses_attached_renderer_for_preview | Eligibility follows the effective attached renderer after density fallback |
| test_worker_fallback_invalidates_preview_during_placeholder | Placeholder and worker fallback never use a stale previewable reference |
| test_failed_overlay_publication_denies_without_leaving_a_waiter | Raised publication and absent overlay deny with traceback and same-request cleanup |
| test_terminal_cleanup_removes_preview_eligibility | Denied/completed views clear awaiting and eligibility through one owner |

No row claims the current branch satisfies these assertions.

## L-A2 — Preview and once share o

### Problem

`overlays/interrupt.py:238` binds o to preview. Its choice handler at
lines 920–934 treats o as once. Stage 2 observes allow without a preview.
`test_interrupt_hardening.py::TestPhaseC::test_C03_o_on_approval_dismisses_once`
enforces the competing accelerator behavior.

### User decision and blocked fix

Recommend reserving o for preview while APPROVAL is active, including when
preview is unavailable. Once remains selectable through navigation and Enter.
UNDO and CLARIFY keep their existing accelerator behavior. This changes key
precedence and requires user approval. Do not rewrite the existing accelerator
test until the user approves that decision.

After approval, place keyboard assertions in a new
`TestApprovalPreviewKeyPolicy` class in test_interrupt_hardening.py:
`test_preview_key_never_authorizes_a_write` (direct/generated),
`test_unavailable_preview_key_leaves_approval_pending`, and
`test_explicit_once_choice_still_resolves_after_preview`.
Assert o never writes the permission queue, while a separate explicit once
choice retains its current allow result. Preserve nonapproval accelerators.
These are four proposed collected cases, not current passing tests.

## Implementation order, verification, and approval blockers

Investigate installed-body ownership first, then draft a precise implementation
spec or split renderer ownership work. Complete the shared association design
once. Obtain key precedence and any expanded payload decision from the user.
Review the resulting fix before approval. Do not implement this blocker record.

Future baseline/verification must use scripts/run_tests.sh with
`tests/tui/test_apv_open_proposed.py`, `test_interrupt_overlay.py`,
`test_interrupt_hardening.py`, `test_tool_call_lifecycle_regression.py`,
`test_tool_call_state_machine.py`, `test_tool_panel.py`,
`test_density_resolver.py`, `test_tool_body_renderer_regression.py`,
`test_renderer_registry_streaming.py`, and `test_invariants.py`.
All abbreviated names refer to tests/tui/. Adjust that owner set only when the
later fix names its exact paths. Run a changed test separately between baseline
and verification. Never run the entire TUI directory. No tests run for this draft.

Approval blockers: installed-body ownership and all required failure/timing
probes, a precise fix and collected test count, key precedence, and any expanded
payload policy. The linked retry spec remains independently DRAFT. No reviewer
may choose policy or infer implementation authorization from this draft.

## Review record

Pass 1: three HIGH findings (overlay ordering, effective renderer ownership,
payload limits) and two MEDIUM findings (test owners and exact case count).
All five were fixed in the concrete proposal. Rejected findings: none.

Pass 2: one HIGH finding (absent-overlay publication) and one MEDIUM finding
(direct completion/denial cleanup). Both were fixed. Rejected findings: none.

Pass 3: one HIGH finding (renderer reference published before body installation).
Added guarded publication and failure acceptance. Rejected findings: none.

Pass 4: two HIGH findings (streaming clear invalidates dual-build restoration;
density/worker fallbacks bypass installed ownership). Both are accepted.
The replacement proposal is withdrawn because the missing ownership contract
requires evidence before a precise fix. The draft now records the exact missing
investigation and acceptance; all implementation scope is blocked.
Rejected findings: none.

Pass 5: fresh reviewer reports zero HIGH, MEDIUM, or LOW findings in the
blocker record. Loop ends after five passes. Installed-body investigation,
precise fix/test count, key/payload policy, and the association dependency
remain approval blockers. Status remains DRAFT.
