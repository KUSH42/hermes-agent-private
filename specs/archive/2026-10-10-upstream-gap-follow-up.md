# Upstream gap follow-up

Date: 2026-10-10
Branch: `feat/textual-migration`

## Verified fixes

The Markdown-disabled response fix from `f87d1ac301a` is applied with a new
behavior test. Raw lines remain visible and copyable without replay buffering.

The code-only reasoning reuse bug from `cb9f23e8db6` is reproduced by a new
single test. The test fails before the fix and passes after the fix.
`MessagePanel.open_thinking_block()` now requires one `_reasoning_logs` section
before reusing an empty block.

The current implementation already preserves prose order across reasoning code
blocks. Its existing multiple-fence test passes, including resize and collapse.
Do not replace that implementation with the older branch implementation.

## Verification limits

The paragraph-delivery and invariant baseline has 282 passes and six failures.
The verification has 284 passes and five failures. The stale allowlist assertion
is fixed. These five failures remain unchanged:

- `TestEOPD3Ratchet.test_ratchet_skips_non_prose_tail`
- `TestEOPD2GlobalRing.test_ring_allows_shortcode_repeats`
- `TestEOPD2GlobalRing.test_ring_allows_section_rule_repeats`
- `TestEOPD2GlobalRing.test_ring_allows_dot_runs`
- `test_il8_justification_specificity`

The reasoning baseline has 36 passes and four failures. Verification has
37 passes and the same four failures:

- `test_app_reasoning_helpers`
- `test_titled_rule_shows_response_metrics_before_timestamp`
- `test_titled_rule_uses_brand_glyph_color_with_leading_space_label`
- `test_heading_in_reasoning`

Both new single tests pass. The complete repository suite and full TUI suite
were not run; project instructions require targeted Textual tests.
No manual application smoke test ran.

`docs/streaming-concept.md` I-1 permits explicit write-path exceptions. Its
seven-entry allowlist table is stale relative to the test-owned allowlist.
No concept clauses were edited. Existing fallback catches in `renderers.py`
remain unchanged; examples are selection-style and palette lookup failures.

## Gateway coupling scan

This is a text import scan, not a complete dependency graph or deletion plan.
`gateway/` contains 64 files, `cron/` contains three files, and
`plugins/kanban/` contains five files according to `rg --files`.

Gateway imports exist outside `gateway/` in agent initialization, compression,
prompt construction, approvals, terminal execution, process tracking, browser
and MCP tools, skills, profiles, setup, status, and command dispatch.
Cron imports exist in CLI, curator, gateway, tools, and Textual commands and
its cron overlay. Kanban or curator references occur in ten files across
`cli.py`, `run_agent.py`, `model_tools.py`, `toolsets.py`, and Textual.

Inference: deleting these directories first can break development-agent paths.
If gateway removal becomes an explicit task, its spec must name new owners
for shared utilities, exposure changes, and targeted regression tests.
Gateway removal is optional and deferred; recovery does not depend on it.
No gateway removal, upstream merge, remote change, or push ran.

## Remaining work

The user confirms on 2026-10-10 that code consolidation and dropped-commit
recovery are the primary focus. Recover missing work or port/adapt its behavior.
Do not discard gateway, cron, kanban, or curator commits based on proposed
removal. A complete gateway inventory and removal spec are deferred.

Use the handover's recovery order and record a disposition for each candidate.
Inspect the interceptor, compaction, and timeout commits separately; they
remain unverified. Review remaining branches, archived commits, and stashes.
Review the nine pre-existing test failures as a separate task.

## Recovery audit update: 2026-10-11

The ledger is `/home/xush/.hermes/2026-10-11-code-recovery-ledger.md`.
Compaction production fixes already exist. Interceptor and timeout behavior
have partial equivalents with concrete unresolved differences. Current targeted
audit checks pass: 464 passed, no skips. No code changes ran.
The current stash scan finds eight entries. Preserve their object IDs.
