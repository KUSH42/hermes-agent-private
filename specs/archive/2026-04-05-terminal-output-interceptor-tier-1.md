# Terminal output interceptor tier 1

Date: 2026-04-05
Status: Draft

## Goal

Hermes should reduce token waste from shell and process output by adding a
deterministic output-interception layer that summarizes common command classes,
preserves raw-output escape hatches, and remains safe for local models.

## Problem

Hermes already does some output hygiene, but it does not yet have a
command-aware interception layer.

Current behavior is spread across several modules:

- `tools/terminal_tool.py` runs commands, strips ANSI, redacts secrets, and
  truncates large foreground output with a head-and-tail policy.
- `tools/process_registry.py` returns small previews and paginated raw log
  slices for background processes.
- `tools/code_execution_tool.py` applies similar truncation and sanitation to
  sandboxed script output.
- `tools/file_tools.py` already does targeted token-efficiency work for file
  reads, including dedup, size limits, pagination hints, and loop blocking.

The missing layer is command-aware shaping. Today, a large `git diff`,
`git status`, `pytest`, or `ruff` invocation mostly comes back as sanitized raw
output. That creates four concrete problems:

1. Shell output remains one of the highest-volume sources of low-value tokens.
2. Repetitive tool-heavy sessions pay that cost repeatedly.
3. Smaller or local models are more vulnerable to context degradation from
   noisy terminal output.
4. Output-handling policy is currently distributed across execution sites
   instead of centralized in one deterministic module.

Relevant current code paths:

- [tools/terminal_tool.py](/home/xush/.hermes/hermes-agent/tools/terminal_tool.py#L1170)
- [tools/process_registry.py](/home/xush/.hermes/hermes-agent/tools/process_registry.py#L426)
- [tools/code_execution_tool.py](/home/xush/.hermes/hermes-agent/tools/code_execution_tool.py#L1105)
- [tools/file_tools.py](/home/xush/.hermes/hermes-agent/tools/file_tools.py#L279)

## Goals

1. Add a single deterministic interception layer for terminal and background
   process output.
2. Keep raw output recoverable for every intercepted command.
3. Support explicit verbosity tiers: `summary`, `medium`, and `full`.
4. Provide structured summaries for the highest-ROI command families in the
   first rollout.
5. Keep the design viable for local models by using rule-based parsing rather
   than LLM summarization.
6. Preserve backward compatibility for unrecognized commands through a sanitized
   raw-output fallback.
7. Make `structured` payloads tier-aware so the model-visible JSON contract
   shrinks along with the rendered `output`.

## Non-goals

This tier intentionally does not try to solve every shell problem.

- It does not use an LLM to summarize subprocess output.
- It does not deeply understand arbitrary pipelines or shell metaprogramming.
- It does not silently rewrite arbitrary commands into different commands.
- It does not replace file tools such as `read_file` or `search_files`.
- It does not attempt cross-turn cache invalidation in the first iteration.

## Design principles

The design should preserve the guarantees discussed during scoping:

1. **Deterministic first.** All shaping logic in Tier 1 is rule-based and
   testable.
2. **Raw output is recoverable.** Interception never becomes a lossy dead end.
3. **Unknown commands stay safe.** If classification fails, Hermes falls back
   to the existing sanitized raw-output path.
4. **Derived output is labeled.** Summaries are clearly identified as derived
   rather than literal command output.
5. **Model-facing and UI-facing concerns stay separate.** The interceptor
   shapes model-facing tool results; CLI presentation can remain independent.
6. **Prefer additive integration.** Existing sanitization, redaction, and
   truncation logic should move behind the interceptor rather than being
   duplicated.
7. **Derived output must earn its keep.** Hermes should only replace sanitized
   raw output when the model-visible payload is meaningfully smaller or
   otherwise safer than the raw fallback.
8. **Verbosity must apply to both text and structure.** A compact `output`
   string is not enough if `structured` still carries the full parser dump.

## High-level architecture

Add a new module:

- `tools/output_interceptor.py`

This module becomes the centralized shaping layer for command output. Execution
still happens in `terminal_tool.py` and `process_registry.py`, but those modules
stop making ad hoc formatting decisions themselves.

### Pipeline

The Tier 1 pipeline is:

1. Execute command.
2. Normalize raw output.
3. Classify the command.
4. Apply a deterministic handler when available.
5. Compare the model-visible size of the derived payload against the sanitized
   raw fallback.
6. Prefer derived output only when it clears the configured savings threshold.
7. Fall back to sanitized raw output when classification fails, parsing is
   ambiguous, or the derived payload is not meaningfully cheaper.
8. Return a structured envelope with summary metadata plus a raw-output escape
   hatch.

### Integration points

The interceptor should be called from:

1. Foreground command results in `tools/terminal_tool.py`
2. Background previews and wait results in `tools/process_registry.py`

The first implementation should not change `tools/code_execution_tool.py`.
`execute_code` already has separate constraints and can adopt the shared
normalization utilities later.

## New API surface

### Terminal tool input

Add an optional `verbosity` parameter to the `terminal` tool schema:

- `summary`
- `medium`
- `full`

Default: `summary`

Behavior:

- `summary`: cheapest output that still preserves key facts
- `medium`: summary plus targeted details
- `full`: sanitized raw output, with existing safety caps and persistence rules

### Process tool input

Add an optional `verbosity` parameter to the `process` tool schema for `poll`
and `wait` actions.

Default behavior:

- `poll`: use `summary`
- `wait`: use the configured terminal default verbosity unless explicitly set

`process(action="log")` should ignore `verbosity` and remain the explicit raw
log access path.

### Interceptor input model

Suggested internal model:

```python
@dataclass
class CommandExecutionResult:
    command: str
    cwd: str | None
    exit_code: int
    stdout: str
    stderr: str
    combined_output: str
    duration_seconds: float | None = None
    source: str = "terminal"
```

```python
@dataclass
class InterceptorRequest:
    execution: CommandExecutionResult
    verbosity: Literal["summary", "medium", "full"] = "summary"
    task_id: str | None = None
    background_context: bool = False
```

### Interceptor output model

Suggested internal result:

```python
@dataclass
class InterceptorResult:
    output: str
    summary: str | None
    structured: dict[str, Any] | None
    raw_available: bool
    interceptor_kind: str | None
    derived: bool
    truncated: bool
    confidence: Literal["high", "raw", "fallback"] | None = None
    raw_output_path: str | None = None
    exit_code_meaning: str | None = None
    fallback_reason: str | None = None
    notes: list[str] | None = None
```

### Tool JSON envelope

Foreground `terminal` should return a superset of the current envelope:

```json
{
  "output": "...",
  "exit_code": 0,
  "error": null,
  "summary": "3 files modified, 1 untracked",
  "structured": {
    "branch": "main",
    "counts": {
      "modified": 3,
      "untracked": 1
    }
  },
  "verbosity": "summary",
  "raw_available": true,
  "derived_output": true,
  "interceptor_kind": "git_status",
  "confidence": "high",
  "raw_output_path": "/tmp/hermes-terminal/...optional...",
  "exit_code_meaning": "Exit code 1 means no matches were found"
}
```

If no handler matches, Hermes returns:

- existing sanitized `output`
- `derived_output: false`
- `interceptor_kind: null`
- `confidence: "raw"` or `confidence: "fallback"`
- optional `fallback_reason`

### Tier-aware structured payloads

The follow-up design should stop treating `structured` as a parser dump. The
model-visible `structured` payload must follow the selected verbosity tier.

Rules:

1. `summary` exposes the minimum machine-helpful facts needed to reason about
   the command result.
2. `medium` may expose bounded extra detail, but it must remain intentionally
   smaller than sanitized raw output for the cases where Hermes chooses a
   derived payload.
3. `full` normally does not return a derived `structured` payload. Full mode is
   the explicit raw-output path.
4. Handlers may omit `structured` entirely when the best compact representation
   is the `output` text plus top-level metadata.
5. Size-gating must compare the actual model-visible payload after the
   tier-specific `structured` shape is chosen.

## Normalization layer

Before any command-specific logic runs, Hermes should normalize output using a
shared helper. This should absorb logic currently duplicated in
`terminal_tool.py` and `code_execution_tool.py`.

Normalization must do the following:

1. Strip ANSI escape sequences.
2. Redact secrets with `redact_sensitive_text`.
3. Normalize mixed line endings.
4. Optionally preserve separate `stdout` and `stderr` if the backend provides
   them.
5. Apply a bounded raw-output cap for model safety.
6. Record whether the raw content was truncated.

For terminal backends that only return merged output, `stderr` remains empty and
`combined_output` carries the content.

## Classification strategy

Tier 1 should use a lightweight classifier based on the leading command and a
small amount of argument inspection.

Suggested handler families:

1. `git_status`
2. `git_diff`
3. `pytest`
4. `python_pytest`
5. `ruff`
6. `mypy`
7. `eslint`
8. `ls`
9. `find`
10. `cat`
11. `grep_family`

Commands outside this set fall back to sanitized raw output.

### Classification rules

- Match the primary executable after environment-variable prefixes.
- For simple chains and pipelines, only classify when the entire command shape
  is recognized confidently.
- If the command is too complex to classify safely, use fallback behavior.

This is intentionally more conservative than the permission parser. The
interceptor must prefer correctness over broad coverage.

## Handler behavior

### Git status

This is the highest-priority handler because it is common, stable, and easy to
parse deterministically.

Implementation notes:

- Internally prefer `git status --porcelain=v1 --branch` for summary mode.
- If the user already invoked porcelain output, parse that directly.
- The parser may collect:
  - branch name
  - ahead/behind info
  - lists for modified, added, deleted, renamed, and untracked files
- Model-visible `structured` output does not need to expose the full parser
  shape at `summary` verbosity.

Summary examples:

- `Working tree clean on main`
- `4 modified, 2 untracked on feat/output-interceptor`

Parser-internal normalized shape example:

```json
{
  "branch": "feat/output-interceptor",
  "ahead": 1,
  "behind": 0,
  "modified": ["tools/terminal_tool.py"],
  "added": [],
  "deleted": [],
  "renamed": [],
  "untracked": ["scripts/demo_diff.py"]
}
```

Tier-aware policy:

- `summary`
  - include branch, ahead/behind counts, and per-state counts
  - optionally include a very small bounded filename sample only when it is
    still cheaper than sanitized raw output
  - default `structured` shape:

```json
{
  "branch": "feat/output-interceptor",
  "ahead": 1,
  "behind": 0,
  "counts": {
    "modified": 1,
    "added": 0,
    "deleted": 0,
    "renamed": 0,
    "untracked": 1
  }
}
```

- `medium`
  - include the summary fields plus bounded file lists by state
  - add omission notes when any list is truncated

- `full`
  - sanitized raw output
  - no derived `structured` payload

Rollout note:

- The production support claim should remain porcelain-first until the
  benchmark and live eval corpus show stable coverage for human `git status`
  output variants.

### Git diff

This handler should summarize changes without hiding access to actual hunks.

Summary mode:

- Prefer file stats and affected file names
- Include insertions, deletions, and changed-file count
- If the diff summary is not materially smaller than sanitized raw output,
  return sanitized raw output instead

Medium mode:

- Include stats plus bounded file lists and other compact metadata
- Do not include raw-style hunk excerpts by default in `medium`
- If more than a configured number of files or lines changed, omit full hunks
  and state that raw output is available

Full mode:

- Return sanitized raw diff

Tier-aware structured payload:

- `summary`
  - `file_count`, `insertions`, `deletions`
  - optionally first few changed file names when they fit cheaply
- `medium`
  - summary fields plus a bounded changed-file list
  - optional compact per-file stats only when they remain materially smaller
    than sanitized raw output
- `full`
  - no derived `structured` payload

The first iteration should only summarize existing user-requested diffs. It
should not rewrite arbitrary `git diff` invocations into alternate git commands
without surfacing that behavior in notes.

### Pytest

Summary mode:

- passed / failed / skipped / xfailed counts
- failing test names only
- If parsing is ambiguous or the derived payload is not materially smaller than
  sanitized raw output, return sanitized raw output instead

Medium mode:

- add short excerpts from each failing traceback

Full mode:

- sanitized raw output

Tier-aware structured payload:

- `summary`
  - pass, fail, skip, xfail, xpass, and error counts
  - failing test names
- `medium`
  - summary fields plus bounded failure excerpts or excerpt identifiers
- `full`
  - no derived `structured` payload

### Ruff, mypy, eslint

These handlers are part of Phase 2, not the first merge.

Summary mode:

- total diagnostics
- files affected

Medium mode:

- first few diagnostics grouped by file

Full mode:

- sanitized raw output

### Filesystem safety-net handlers

These handlers are part of Phase 2, not the first merge.

These handlers are defensive, not replacements for dedicated file tools.

- `ls`: count files and directories, include a bounded list
- `find`: report count plus first N matches
- `cat`: if content is large, summarize size and instruct the model to use
  `read_file` for targeted access
- `grep_family`: summarize match count and first N matches

## Raw-output guarantees

These guarantees are required for rollout approval:

1. Every intercepted response includes `raw_available`.
2. Full verbosity always returns sanitized raw output.
3. Intercepted results must never claim to be verbatim output when they are not.
4. If a summary omits detail, the result must say so plainly.
5. If Hermes returns derived output instead of sanitized raw output, it must
   retain a machine-readable path to the sanitized raw output for later
   inspection.
6. Recognized commands are not required to use derived output. Hermes may
   choose sanitized raw output when the derived payload is ambiguous or not
   meaningfully smaller.

## Persistence policy

Hermes should borrow the best part of Claude Code's approach: persist oversized
tool output instead of only truncating it.

Tier 1 should add a minimal persistence helper for terminal results:

- Store large raw outputs in a Hermes-controlled temp or profile-scoped path.
- Return `raw_output_path` in the tool result.
- Use a short preview in `summary` or `output` when needed.

Tier 1 also needs a second persistence mode for recoverability:

- If an intercepted response returns derived output and the sanitized raw output
  is not returned inline, Hermes must store the sanitized raw output in a
  short-lived capture file and return `raw_output_path`.
- This applies even when the raw output is not "large" by size.

This should be simpler than Claude Code's transcript-stable replacement system.
Hermes does not need cross-resume replacement reconstruction in the first
iteration.

## Background process integration

The background-process API should use the same interceptor primitives.

### Poll

`process(action="poll")` should return:

- short derived status summary when recognized
- bounded preview for unknown commands

Compatibility requirement:

- preserve the existing `output_preview` field so gateway watcher code and any
  existing consumers do not break
- new fields such as `summary`, `structured`, `raw_available`, and
  `interceptor_kind` should be additive

### Wait

`process(action="wait")` should return:

- final summary at `summary` verbosity
- more detail at `medium`
- sanitized raw tail or persisted output at `full`

Compatibility requirement:

- preserve the existing `status`, `exit_code`, and `output` fields
- add new interception metadata without removing current keys

### Read log

`process(action="log")` remains the explicit raw-log retrieval path.
Tier 1 should keep it mostly raw and paginated.

## Configuration

Add new config keys in `hermes_cli/config.py`:

```yaml
terminal:
  output_interceptor_enabled: true
  output_default_verbosity: summary
  interceptor_persist_large_output: true
  interceptor_capture_summarized_raw: true
  interceptor_persist_threshold_chars: 50000
  interceptor_medium_diff_max_files: 5
  interceptor_medium_diff_max_lines: 200
```

Rules:

- If `output_interceptor_enabled` is `false`, Hermes uses current behavior.
- If a request explicitly sets `verbosity`, that overrides the default.
- A separate savings policy should control when derived output is used for
  recognized commands. Suggested keys:

```yaml
terminal:
  interceptor_min_savings_chars: 32
  interceptor_min_savings_ratio: 0.10
  interceptor_include_fallback_reason: false
```

- Hermes should prefer sanitized raw output when the derived payload does not
  beat raw output by at least one configured threshold.
- `confidence` remains model-visible by default.
- `fallback_reason` should default to `false` for model-facing payloads and
  remain available in benchmark reports, debug runs, and logs.
- Because these are persisted config keys, `hermes_cli/config.py` must also
  bump `_config_version` and migrate missing keys for existing users.

## Backward compatibility

Backward compatibility must remain simple:

1. Unknown commands keep current sanitized raw behavior.
2. Existing callers that do not pass `verbosity` continue to work.
3. Existing JSON keys `output`, `exit_code`, and `error` remain present.
4. New keys are additive.

This allows incremental rollout in CLI and gateway contexts.

## Local-model viability

Tier 1 is explicitly designed for local-model compatibility.

Reasons:

- all summarization is deterministic
- no extra model calls are required
- structured outputs reduce prompt burden
- fallback behavior stays predictable

This remains true only if the structured payloads are intentionally small.
Tier-aware shaping is therefore a local-model requirement, not just a cleanup.

This design is safer for local models than LLM-based summarization because it
does not depend on a weaker model accurately compressing arbitrary stderr.

## Benchmarking and success criteria

The implementation should ship with a before-and-after benchmark plan. The
feature is justified by net token and latency savings, so it should be measured
directly rather than assumed.

### Primary success metrics

Measure these metrics on a fixed command corpus before interception and after
Tier 1 interception:

1. model-visible output characters
2. estimated model-visible tokens
3. median tool-call latency added by interception
4. P95 tool-call latency added by interception
5. handler hit rate by command family
6. fallback rate for unclassified commands
7. raw-output recovery success rate

### Benchmark corpus

Use a deterministic fixture set covering:

1. `git status` on:
   - clean repo
   - small dirty repo
   - large dirty repo
2. `git diff` on:
   - single-file small diff
   - multi-file medium diff
   - large diff with many hunks
3. `pytest` on:
   - all pass
   - few failures
   - noisy traceback output
4. optional Phase 2 extension: `ruff` or `mypy` on:
   - no issues
   - few issues
   - many issues across files
5. unknown commands:
   - `bash -lc "echo hello"`
   - complex pipeline
   - command that should fall back safely

Where possible, check in or generate fixture outputs under `tests/fixtures/`
instead of relying on live command execution for the benchmark itself.

### Token estimation method

Hermes is model-agnostic, so benchmarking should use a stable approximation.

Recommended approach:

- record raw character count
- record derived payload character count
- estimate tokens with the same heuristic used elsewhere in Hermes, or use a
  simple fixed divisor for comparison consistency

Important: the benchmark should compare the actual model-visible payload in
each mode, not only the `output` field. A compact summary can still lose if
the surrounding JSON metadata makes the full tool result larger than sanitized
raw output.

The absolute token count does not need to be perfect. Relative before-and-after
comparisons are the important signal.

### Required benchmark outputs

Add a benchmark script or test helper that produces a table like this:

| Command class | Raw chars | Intercepted chars | Reduction | Raw est. tokens | Intercepted est. tokens | Delta latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `git status` | 1800 | 220 | 87.8% | 450 | 55 | +2 ms |
| `git diff` | 12000 | 900 | 92.5% | 3000 | 225 | +6 ms |
| `pytest` | 9000 | 700 | 92.2% | 2250 | 175 | +4 ms |

Also include aggregate rows:

- median reduction across derived fixture rows
- P95 reduction across derived fixture rows
- median added latency
- P95 added latency
- derived row count
- raw row count
- fallback row count

Also include breakdowns:

- by handler family
- by verbosity tier
- by confidence class
- by serialization mode when debug-only fields differ from production defaults

### Minimum acceptance targets

Tier 1 should meet these targets on the benchmark corpus:

1. At least 60% median reduction across derived fixture rows
2. At least 75% reduction for large `git diff` and noisy `pytest` fixtures
3. No more than 10 ms median added processing latency per intercepted result in
   local benchmark runs
4. Each Tier 1 handler family (`git_status`, `git_diff`, and `pytest`) must
   have at least one derived fixture row under default production
   serialization
5. No regression in fallback behavior for unknown commands
6. 100% raw-output recovery for persisted or summarized intercepted results in
   test scenarios
7. No regression where a recognized command sends a larger model-visible
   payload than sanitized raw output when the savings policy is enabled
8. Benchmark reporting must state whether payload accounting used production
   serialization defaults or debug serialization with extra observability
   fields enabled

If the implementation misses these targets, it should not be rolled out as the
default behavior without another design pass.

### Local-model eval

Because the feature is explicitly justified as local-model-safe, the benchmark
is not enough on its own. Add a small live eval harness that runs the same
command families against at least one local model with deterministic settings.

Requirements:

1. Run a fixed eval corpus with interceptor `off`, `summary`, and `full`.
2. Use deterministic settings for the primary comparison:
   - fixed seed when the server supports it
   - `temperature=0`
3. Record at least:
   - task success rate
   - total model-visible tool payload chars
   - terminal output chars
   - duration
4. Include at least:
   - one `git status` reasoning task
   - one `git diff` reasoning task
   - one `pytest` failure-diagnosis task
5. Report whether the eval used production serialization defaults or debug
   serialization.

This eval does not need to block every CI run, but it must be runnable locally
and should be used before widening default rollout for smaller models.

### Benchmark implementation

Planned supporting files:

- `tests/tools/test_output_interceptor_benchmarks.py`
- `tests/fixtures/output_interceptor/`
- `scripts/output_interceptor_bench.py`
- `scripts/output_interceptor_llm_eval.py`
- non-committed demo helper: `../demo-interceptor.py`

The benchmark suite does not need to be a microbenchmark in CI. It can run as a
deterministic regression test over canned outputs, with scripts for local
measurement on real repos and local-model endpoints.

### Human-readable demo helper

Add a small local demo script for manual inspection:

- `../demo-interceptor.py`

Requirements:

1. Place it one directory above the repo root so it is not tracked by git.
2. Make it easy to run against canned fixture outputs or pasted raw command
   output.
3. Print a side-by-side or sequential before-and-after view showing:
   - command
   - raw output size
   - intercepted summary
   - structured payload
   - whether raw output remains available
4. Support at least:
   - `git status`
   - `git diff`
   - `pytest`
   - fallback unknown command examples

This helper is for human review only. It is not a production dependency, not a
test artifact, and not part of the committed repo surface.

### Before-and-after reporting

The final implementation PR should include:

1. a short benchmark summary in the PR description
2. before-and-after examples for `git status`, `git diff`, and `pytest`
3. measured latency overhead from the local benchmark script
4. a short local-model eval summary, including serialization mode and success
   rate deltas for `off`, `summary`, and `full`
5. any cases where the interceptor intentionally falls back to sanitized raw
   output

This keeps the project honest about whether the added complexity is paying for
itself.

## Files changed

Planned new files:

- `tools/output_interceptor.py`
- `tests/tools/test_output_interceptor.py`
- `tests/tools/test_output_interceptor_benchmarks.py`
- `scripts/output_interceptor_bench.py`
- `scripts/output_interceptor_llm_eval.py`
- `tests/tools/test_output_interceptor_llm_eval.py`

Planned modified files:

- `tools/terminal_tool.py`
- `tools/process_registry.py`
- `hermes_cli/config.py`
- `gateway/run.py`
- `tests/tools/test_process_registry.py`
- `tests/tools/test_terminal_exit_semantics.py`
- `tests/tools/test_terminal_timeout_output.py`

Possible later follow-up files:

- `tools/code_execution_tool.py`
- `tests/tools/test_code_execution.py`
- `../demo-interceptor.py` (local only, do not commit)

## Implementation plan

1. Add config scaffolding for interceptor enablement and default verbosity.
2. Create `tools/output_interceptor.py` with shared normalization helpers.
3. Implement the `InterceptorRequest` and `InterceptorResult` models.
4. Move ANSI stripping and redaction behind the new normalization helper.
5. Add a conservative command classifier with safe fallback behavior.
6. Implement the `git status` handler.
7. Implement the `git diff` handler.
8. Implement the `pytest` and `python -m pytest` handlers.
9. Add `verbosity` to the terminal schema and handler.
10. Wire foreground terminal results through the interceptor.
11. Add minimal persistence for oversized raw outputs.
12. Add short-lived raw capture persistence for summarized foreground command
    results so `raw_output_path` is always available when `derived_output` is
    `true`.
13. Add integration tests for intercepted and fallback command classes.
14. Validate that disabled mode preserves current behavior.
15. Wire `process(action="poll")` and `process(action="wait")` through the
    interceptor.
16. Add `verbosity` to the `process` schema for `poll` and `wait`.
17. Preserve `output_preview` compatibility for poll responses and `output`
    compatibility for wait responses.
18. Keep `process(action="log")` as the explicit raw-output path.
19. Add the deterministic benchmark harness and fixture corpus.
20. Add the local-model eval harness and its focused tests.
21. Phase 2: add linter and filesystem safety-net handlers.

## Error conditions

| Condition | Behavior |
| --- | --- |
| Classifier cannot recognize command safely | Return sanitized raw output |
| Handler parse failure | Log debug information and return sanitized raw output |
| Handler parse is ambiguous | Return sanitized raw output with `confidence="fallback"` and a gated `fallback_reason` |
| Derived payload is not smaller enough | Return sanitized raw output with `confidence="raw"` or `confidence="fallback"` |
| Raw-output persistence fails | Return sanitized raw output with `raw_available: false` or inline truncated raw content |
| Background process output unavailable after recovery | Preserve current detached-process note |
| Command exits non-zero but handler knows semantics | Return structured summary plus `exit_code_meaning` |
| Command exits non-zero and handler does not know semantics | Preserve current raw-error behavior |

## Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Summary hides an important detail | Medium | High | Keep raw fallback, `verbosity=full`, and explicit omission notes |
| Handler logic becomes too broad and misclassifies pipelines | Medium | Medium | Only classify commands with high-confidence shapes |
| Complexity spreads across modules again | Medium | Medium | Keep shaping logic centralized in `tools/output_interceptor.py` |
| Persistence paths leak across profiles | Low | Medium | Use `get_hermes_home()` or a scoped temp strategy |
| Local-model behavior regresses due to format changes | Low | Medium | Keep additive JSON schema and deterministic outputs |

## Test plan

### Unit tests

- `tests/tools/test_output_interceptor.py`

Cover:

- normalization
- fallback behavior
- `git status` parsing
- `git diff` summaries
- `pytest` summaries
- persistence metadata
- verbosity handling

Phase 2 adds:

- linter summaries

### Integration tests

Extend terminal tests to cover:

- `verbosity=summary`
- `verbosity=medium`
- `verbosity=full`
- unknown-command fallback
- disabled interceptor mode
- process `poll` / `wait` compatibility paths

Also cover:

- background poll/wait summaries
- gateway watcher compatibility with `output_preview`

### Regression checks

Preserve current behavior for:

- timeout handling
- interrupt handling
- dangerous-command approval
- exit-code semantic notes

### Local-model eval checks

Add focused coverage for the eval harness and its fixture/task loaders:

- `tests/tools/test_output_interceptor_llm_eval.py`
- loader coverage for manifest-backed eval cases
- serialization-mode reporting coverage
- deterministic request-setting coverage

## Rollout recommendation

Roll out in two phases.

### Phase 1

- foreground terminal
- background process `poll` / `wait`
- `git status`
- `git diff`
- `pytest`
- fallback-safe persistence

### Phase 2

- linter handlers
- filesystem safety-net handlers

This keeps the first merge small enough to validate the contract before the
interceptor becomes widely relied upon.
