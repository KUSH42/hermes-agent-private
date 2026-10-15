# Agent context — Global AGENTS.md spec

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-15
**Branch base:** `dev`
**Addresses:** Load global Hermes instructions alongside project instructions
**Test files:** `tests/agent/test_prompt_builder.py`,
`tests/run_agent/test_run_agent.py`
**Estimated tests:** 18 test functions, with parameterized cases

## Summary

Load `AGENTS.md` from the active Hermes home when Hermes builds a new system
prompt. Global instructions supply defaults across projects. Project
instructions take precedence when the two instruction sources conflict.
Keep global instructions independent of project-file selection and `SOUL.md`.

This draft assumes that global means the active Hermes home returned by
`hermes_constants.get_hermes_home()`. The default is `~/.hermes/AGENTS.md`.
With a profile or runtime home override, use that home's `AGENTS.md` alone.
Do not also read the default home's file. Confirm this assumption during
review before approving the spec.

## Scope and owners

`agent/prompt_builder.py` owns context-file loading, scanning, truncation,
section labels, and assembly. `hermes_constants.get_hermes_home()` owns home
resolution. `agent/system_prompt.py` owns the `skip_context_files` gate and
the placement of `SOUL.md` in the identity section.

The change affects one subsystem: system-prompt context loading. A separate
concept document is not required for this bounded addition. The existing
prompt assembly and home-resolution owners define the shared behavior.
The TUI concept documents do not own this surface.

This spec adds no file creation, instruction migration, configuration key,
recursive project discovery, gateway-specific behavior, or live reload.
It does not populate the global file from another agent's instruction file.
Creating or syncing that file is a separate configuration action after the
loader supports it.

## GAC-1 — Load global instructions independently of project selection

### Problem

`agent/prompt_builder.py:1456-1497` selects one project context type and
optionally appends `SOUL.md`. It never reads a global `AGENTS.md`.
`_load_agents_md()` at `agent/prompt_builder.py:1394-1408` searches the working
directory only. Global defaults therefore disappear outside a project that
contains a copy of the rules.

### Fix

1. Add `_load_global_agents_md()` in `agent/prompt_builder.py`. Read exactly
   `get_hermes_home() / "AGENTS.md"` as UTF-8. Strip surrounding whitespace.
   Return an empty string for an absent or whitespace-only file. Do not
   create the file or its parent directory. Do not add a global lowercase
   alias or search other agent configuration directories.
2. Pass the full stripped content through `_scan_context_content()` before
   truncation. Identify the source with its global path in scanner output.
   A blocked source contributes the scanner's existing block notice, without
   the original content. Continue loading the project source.
3. Wrap nonempty global output with
   `## Global instructions (<absolute global path>)`. Pass the wrapped
   section through `_truncate_content()`. Reuse `CONTEXT_FILE_MAX_CHARS` and
   the existing truncation ratios; add no second size definition.
4. On a non-missing read failure, including invalid UTF-8 or a directory at
   the file path, log the path and full traceback with the module logger.
   Return an empty global section and continue loading the project source.
   Missing files and blank files produce no warning.
5. In `build_context_files_prompt()`, append global output before project
   output. Keep the project selection order unchanged: `.hermes.md` or
   `HERMES.md`, then `AGENTS.md` or `agents.md`, then `CLAUDE.md` or
   `claude.md`, then Cursor rules. Global output must not participate in
   the expression that selects one project context type.
6. Avoid loading the global file again through project `AGENTS.md` lookup.
   Compare resolved paths, including symlinks. When a project candidate is
   the same global source already loaded, skip that candidate. Continue
   checking other project candidates in the existing order. A block notice
   counts as loaded for this comparison. Do not deduplicate distinct files
   because their text matches. Other project context types keep their
   existing behavior.
7. Keep the existing `# Project Context` envelope for compatibility. When
   global output exists, state inside the envelope that global instructions
   supply defaults and project instructions take precedence on conflicts.
   If global output is absent, preserve the existing envelope and output.
8. Keep `skip_soul` limited to `SOUL.md`. Preserve the direct builder's
   existing `SOUL.md` placement after project context. Preserve the
   `skip_context_files` gate at `agent/system_prompt.py:231-240`: skipping
   context files also skips global instructions. Preserve the separate
   `load_soul_identity` behavior at `agent/system_prompt.py:88-100`.
9. Update the builder's docstring to distinguish global instructions from
   the first-match project selection. Document per-source truncation and
   the home-resolution owner.

The ordering statement guides the model; the loader does not parse or
resolve contradictions within Markdown. Platform and explicit user
instructions retain their existing authority.

### Behavior table

Use `skip_soul=True` for rows without an explicit `SOUL.md` condition.

| Global source | Project source or condition | Expected context |
|---|---|---|
| Valid | None | Global section |
| Valid | Any selected project type | Global section, then project section |
| Missing or blank | Valid project file | Existing project output, unchanged |
| Missing or blank | None | Empty string |
| Valid | `.hermes.md` and project `AGENTS.md` both exist | Global and `.hermes.md`; project `AGENTS.md` remains unselected |
| Blocked | Valid project file | Global block notice, then project section |
| Read failure | Valid project file | Traceback log and project section |
| Valid | Project AGENTS candidate resolves to the global file | Global source once; continue project fallback selection |
| Valid | Distinct project file has identical text | Both sources, with distinct labels |
| Valid | `skip_soul=True` | Global and selected project source; no soul content |
| Valid | Agent has `skip_context_files=True` | No global or project source; existing identity policy applies |
| Active home differs from default home | Both homes have `AGENTS.md` | Active home's global source only |
| Oversized | Oversized project source | Independently scanned and truncated sections |

### Acceptance criteria

- **Discovery and ordering:** Create a temporary active home with a unique
  global marker and a separate working directory with a unique project
  marker. Call `build_context_files_prompt(cwd=..., skip_soul=True)` for each
  project type in the table. Both markers must occur once, in global-then-
  project order. The selected project type must follow the existing priority
  tests. Missing markers, duplicate sources, or reversed order fail.
- **Home isolation:** Put distinct markers in temporary default, environment,
  and runtime-override homes. Call the same builder while varying home
  resolution. Only the file returned by `get_hermes_home()` must contribute
  global instructions. No read or write may reach the real user home.
- **Safe failure:** Inject a scanner-recognized threat in the middle of an
  oversized global file, beyond the retained head. Call the builder with a
  valid project file. The raw global content must be absent; the block
  notice and project marker must remain. For read errors, the project marker
  must remain and `caplog` must contain an exception traceback and source.
- **Source bounds:** Use global and project files above
  `CONTEXT_FILE_MAX_CHARS`, with unique head and tail markers. Call the
  builder. Each section must retain its own markers and truncation notice.
  Neither source may consume the other's truncation allowance.
- **Existing controls:** Build an agent prompt with global, project, and soul
  markers. With `skip_context_files=True`, neither instruction marker may
  appear. With `load_soul_identity=True`, the soul marker must remain in the
  identity section. Separately, direct builder calls with `skip_soul=True`
  must retain global and project markers while omitting the soul marker.

Verify these criteria with isolated temporary files and mocked provider
clients in the named test files. Record the implementation test commands,
results, and commit in this spec before changing acceptance status. No model
API call, running TUI, terminal emulator, or live service is required.

### Tests (18)

Add `TestGlobalAgentsContext` to `tests/agent/test_prompt_builder.py` with
these 16 test functions. Reuse `tests/conftest.py` home isolation; explicitly
isolate `Path.home()` only in the default-home test. Reset any runtime home
override with its token in a `finally` block.

- `test_default_home_rules_apply_outside_projects` — resolve the default home
  through the real home resolver and include its global marker.
- `test_active_home_prevents_cross_profile_rule_leaks` — select the
  environment home and exclude the default home's marker.
- `test_runtime_home_override_controls_global_rules` — select the runtime
  home over a different environment home and restore the override afterward.
- `test_global_rules_survive_each_project_priority_choice` — parameterize
  the four existing project context types; retain global rules and the
  selected project rules while excluding lower-priority project types.
- `test_project_conflicts_have_explicit_precedence` — assert distinct source
  labels, global-first order, and the project-precedence statement.
- `test_absent_global_rules_preserve_existing_output` — parameterize missing
  and blank global files, with and without project rules. Assert the existing
  complete output and no warning or global-file creation.
- `test_lowercase_global_file_does_not_expand_discovery` — keep the working
  directory separate and verify global `agents.md` contributes no content.
- `test_unreadable_global_rules_preserve_project_context` — parameterize
  `PermissionError`, `UnicodeDecodeError`, and a directory at the global
  path. Assert preserved project content and a traceback log.
- `test_global_injection_cannot_hide_in_truncated_middle` — assert the
  scanner blocks the complete source before truncation and preserves project
  output. Use the existing scanner's threat vocabulary.
- `test_source_limits_preserve_both_instruction_layers` — assert independent
  head, tail, and truncation markers using the module's size constant.
- `test_skip_soul_preserves_instruction_layers` — assert global and project
  markers remain while soul content is absent.
- `test_soul_keeps_existing_position_after_context` — direct builder call
  with all three sources; assert global, project, then soul order.
- `test_home_working_directory_does_not_repeat_global_rules` — set the
  working directory to the active home and assert one global source.
- `test_project_symlink_does_not_repeat_global_rules` — point project
  `AGENTS.md` at the global source; assert one source and allow project
  fallback to a distinct lower-priority candidate.
- `test_distinct_equal_files_retain_separate_scopes` — write equal content
  to distinct global and project files; assert both labeled sections remain.
- `test_global_file_reads_follow_prompt_builds_without_new_cache` — call the
  builder twice with changed global content; assert each result reflects
  that call's file. Agent-level prompt caching remains the existing owner.

Add these two tests to `TestBuildSystemPrompt` in
`tests/run_agent/test_run_agent.py`:

- `test_global_defaults_reach_new_agent_prompts` — build a prompt with real
  context loading and temporary global/project sources; assert both markers
  appear in order. Mock provider clients and unrelated services.
- `test_context_skip_excludes_global_rules_but_preserves_requested_identity`
  — assert global/project markers are absent when context loading is skipped,
  while explicitly requested soul identity remains.

Retain the existing project-priority tests and
`tests/agent/test_system_prompt_restore.py::TestStoredPromptReuse` as
regression coverage. Existing sessions reuse stored prompts; adding or
editing global rules takes effect when Hermes builds a fresh prompt. Do not
invalidate stored or cached prompts for this feature.

## Implementation order

1. Review this draft and resolve the active-home assumption before approval.
2. After an explicit implementation instruction, record the full-suite
   baseline with `scripts/run_tests.sh` before changing exercised code.
3. Implement GAC-1 and its tests. Keep production changes in the context
   loader unless the acceptance criteria expose a required caller change.
4. Run one named new test with the wrapper's single-test syntax, then verify
   the relevant context and prompt tests. Run the full suite once after the
   change. Follow the project rules if the environment cannot run it.
5. Record evidence, then update implementation and acceptance fields from
   the results. Keep status transitions consistent with the project rules.

## Change control

This spec remains `DRAFT`; it has not completed a review loop. No production
code or tests are changed while drafting it. A review loop starts only when
the user requests one. If an approved version changes behavior, return its
status to `DRAFT` and mark affected evidence unverified.
