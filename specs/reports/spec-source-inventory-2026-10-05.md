# Specification source inventory

Both supplied copies contain specs absent from this checkout. The inventory
preserves their locations and hashes. Contract authority, approval, and runtime
acceptance remain unverified. No behavior contract changes in this task.

## Sources and method

Snapshot time: `2026-10-05T20:09:52Z`.

The [CSV inventory](spec-source-inventory-2026-10-05.csv) records each candidate
with a source label, relative path, byte count, UTC modification time, and
SHA-256 hash. Resolve each source label against this table.

| Source label | Root | Candidate documents |
| --- | --- | --- |
| `copy` | `~/.hermes (copy)/` | 410 |
| `another-copy` | `~/.hermes (another copy)/` | 738 |
| `checkout` | Repository root | 5 |

The scan includes `.md`, `.pdf`, `.rst`, and `.txt` files with a `spec` or
`specs` filename token, plus documents beneath `specs/` and `latestspec/`.
The scan includes nested checkouts, worktrees, and hidden directories.
The scan excludes symlinks, Git internals, dependency environments, and caches.
The scan does not detect contracts under unrelated names outside spec folders.
Candidate counts include index files, reference pointers, and unrelated plugin
specs. They do not measure the number of active Textual contracts.

The checkout snapshot uses revision `f6ca6218b0` and predates this report and
its index entry. Verify the index snapshot against that revision. Content
hashes were compared by exact basename. Different names can describe the same behavior;
matching names can describe different behavior. Hashes detect byte differences,
not semantic contradictions. File copy times cannot establish version authority.

## Coverage and newer material

The snapshot contains 692 distinct filenames and 727 distinct byte contents.
Of those filenames, 687 occur externally and are absent from the checkout.
`another-copy` contains 337 filenames absent from `copy`. `copy` contains two
filenames absent from `another-copy`: `hermes-kanban-v1-spec.pdf` and
`honcho-integration-spec.md`. The CSV retains their nested locations.

Date-prefixed filenames in `copy` reach May 4, 2026. Date-prefixed filenames
in `another-copy` reach May 19, 2026. Undated filenames also contain later
material. A targeted metadata search confirms `Date: 2026-05-20` in
`another-copy/spec_term_8_streaming_callback_registry.md`. Its historical
`IMPLEMENTED` label does not establish acceptance in this checkout.

The newest root-level modification timestamps in `another-copy` include:

| Candidate | Modification time |
| --- | --- |
| `spec_term_8_streaming_callback_registry.md` | `2026-05-20T14:28:14Z` |
| `spec_term_retry_hygiene.md` | `2026-05-20T13:47:41Z` |
| `spec_term_status_markers.md` | `2026-05-20T13:47:37Z` |
| `spec_term_stream_safe_redact.md` | `2026-05-20T13:47:34Z` |
| `spec_term_live_completion_fallback.md` | `2026-05-20T13:47:30Z` |
| `spec_execute_code_live_stream.md` | `2026-05-20T12:46:09Z` |
| `spec_execute_code_output_render.md` | `2026-05-20T10:54:30Z` |
| `spec_tui_async_delegate_helper.md` | `2026-05-20T09:55:01Z` |

These candidates are discovery evidence, not a selected adoption batch.
Searching only `latestspec/` or date-prefixed filenames misses later files.
Keep both copies in the candidate set until contract selection is complete.

## Nested checkout provenance

The nested repositories provide revision evidence for their tracked files.
Their revisions do not version the external root-level specs.

| Source | `hermes-agent/` HEAD | Last commit touching `latestspec/` | Commit time in UTC |
| --- | --- | --- | --- |
| `copy` | `76fedfa100e4e97eb3a57bd3918dafd79487dcd5` | `1f9b87c4309d677758de191626092c3a591738ba` | `2026-05-02T22:21:44Z` |
| `another-copy` | `85d2ec3a0bb62c634467557961c6d7adcdc8ac56` | `4a1e5d1936270c98dc5594871db23c4cf1a7b697` | `2026-05-16T03:43:21Z` |

Both nested repositories report clean `latestspec/` paths. A directory's latest
commit does not date every file in that directory. Compare each selected
contract's own history and declared revisions before choosing its owner.

## Differing versions

The following 33 basenames have different byte contents. The CSV retains every
variant, including root-level and nested copies. The inventory does not merge
variants or resolve behavior conflicts.

- `2026-04-23-plan-panel-p0-fixes-spec.md`
- `2026-04-23-plan-panel-p1-polish-spec.md`
- `2026-04-24-tool-body-compose-spec.md`
- `2026-04-26-tcs-density-footer-budget-spec.md`
- `2026-04-26-tool-call-narrow-hint-hardening-spec.md`
- `2026-04-27-tcs-audit-03-density-cycle-completion-spec.md`
- `2026-04-28-r7-tl1-tte-loop-closed-spec.md`
- `2026-05-01-anim-api-guards-spec.md`
- `2026-05-01-anim-timer-lifecycle-spec.md`
- `2026-05-04-bundled-tte-gradient-stops-spec.md`
- `SPEC-STARTUP-OPT-2-PRELAUNCH-WORKER.md`
- `SPEC-STARTUP-OPT-3-BANNER-GEO-CACHE.md`
- `config-panel-fix-spec.md`
- `project_output_pane_spec.md`
- `spec-ansk-h2-h3-h4-anim-tte-fixes.md`
- `spec-banner-hierarchy-2026-05-01.md`
- `spec-banner-truncation-2026-05-01.md`
- `spec-builtin-skins-migration.md`
- `spec-tb-convergence-sweep.md`
- `spec_anim_persist_defaults.md`
- `spec_anm_animation_safety.md`
- `spec_ass_composer_assist_consolidation.md`
- `spec_css_skin_var_diagnostics.md`
- `spec_mod_modal_arbiter.md`
- `spec_session_overlay_polish.md`
- `spec_str_streaming_hardening.md`
- `spec_svc_service_lifecycle_hardening.md`
- `spec_tbc_concept_drift_fix.md`
- `spec_tbm_tool_block_med_cleanup.md`
- `spec_thinking_chroma_gradient.md`
- `spec_wrk_worker_exception_discipline.md`
- `tui-browse-mode-markers-spec.md`
- `tui_audit_2026-05-02_spec_index.md`

Several root-level audit contracts differ from their nested `latestspec/`
versions. Examples include `spec_mod_modal_arbiter.md`,
`spec_str_streaming_hardening.md`, and `spec_wrk_worker_exception_discipline.md`.
The root-level and nested audit indexes also differ. Before adoption, inspect
all recorded variants for the selected contract. If contract documents
contradict each other, apply the conflict rule in [WORKFLOW.md](../WORKFLOW.md).
If revision evidence cannot settle authority, record the unresolved owner.

## Verification and scope

Verification checks CSV coverage, file sizes, hashes, UTC timestamps, Markdown
links, and whitespace. External source files remain unchanged. No specs are
copied, adopted, reviewed for approval, or implemented. The bounded batch and
review-pass limits remain owned by [WORKFLOW.md](../WORKFLOW.md).

Python and UI suites are skipped because the change contains documentation
and an inventory only. Contract review, Textual runtime checks, and terminal
acceptance are skipped because no implementation or adoption was requested.
No review loop runs. Skill and memory updates are skipped: no qualifying
user-authored skill was found, and this report records the source facts.
