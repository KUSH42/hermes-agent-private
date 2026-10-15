# Terminal output interceptor follow-up

Date: 2026-04-05
Status: Draft
Depends on: `32ed0920` (`Implement terminal output interceptor tier 1`)

## Goal

Hermes should tighten the post-tier-1 interceptor policy in three places:

1. make raw-capture persistence more economically justified
2. make `git status` support claims match actual parser coverage
3. expand local-model eval from metadata reading to task-quality validation

This follow-up is intentionally narrow. It does not add new handler families.

## Problem

Tier 1 is implemented and working, but three gaps remain:

1. **Recoverability policy is too blunt.** Derived results always persist raw
   output when capture is enabled, even when the raw command can be rerun
   cheaply or the raw payload is tiny.
2. **`git status` is only partly strong.** Porcelain output is the reliable
   path. Human-readable `git status` still falls back in realistic cases, so
   rollout language must stay porcelain-first unless parser coverage improves.
3. **The current local-model eval is still shallow.** It validates that the
   model can read the tool JSON correctly, but that is weaker than validating
   whether summaries help the model answer real development questions.

## Scope

This follow-up covers only:

- raw-capture policy for derived interceptor results
- `git_status` handler scope and rollout policy
- expanded local-model eval tasks and acceptance criteria
- full-suite validation expectations before wider rollout

This follow-up does not cover:

- new command families such as `ruff`, `mypy`, `eslint`, `ls`, `find`, `cat`,
  or `grep_family`
- `execute_code` integration
- prompt redesign outside the minimum eval support needed to compare modes

## Raw-capture policy

Tier 1 made raw recovery universal for derived rows. That is safe, but it is
not always economically justified.

The follow-up should split derived results into two buckets:

1. **must-capture**
2. **may-skip-capture**

### Must-capture

Hermes must persist sanitized raw output and return `raw_output_path` when any
of these are true:

- the derived row omitted details that are expensive to reconstruct
- the raw command output was truncated
- the command is expensive or stateful to rerun
- the output came from a background process that may have already advanced
- the command shape is not guaranteed to be cheaply reproducible from context

Examples:

- large `git diff`
- noisy `pytest`
- background `process(action="wait")` results

### May-skip-capture

Hermes may omit `raw_output_path` for a derived result when all of these are
true:

- the raw output is below a small configured threshold
- the command is cheap and deterministic to rerun
- the command is foreground, not background
- the raw output was not truncated
- the handler did not omit critical detail that would be hard to recover

Examples:

- tiny `git diff`
- small porcelain `git status`

### Config

Add policy knobs:

```yaml
terminal:
  interceptor_force_capture_background: true
  interceptor_force_capture_truncated: true
  interceptor_optional_capture_max_raw_chars: 512
```

Rules:

- background and truncated derived results must still capture by default
- small foreground derived results may skip capture when they clear the policy
- benchmark and eval reporting must include whether a derived row used capture

## `git status` policy

The production support claim should remain porcelain-first.

### Required behavior

- `git status --porcelain=v1 --branch` is the primary supported form
- human-readable `git status` may be parsed opportunistically
- when human-readable parsing is ambiguous, Hermes must fall back safely

### Rollout options

Option A: keep porcelain-first

- narrow the classifier or handler policy so Hermes only claims strong support
  for porcelain status
- leave human-readable status as best-effort fallback-safe behavior

Option B: improve human parsing

- add more real captured fixtures for human-status variants
- only widen the support claim after the benchmark and live eval corpus show
  stable coverage

Default recommendation:

- implement Option A first and treat it as the default path for this follow-up
- treat Option B as a later quality improvement, not a prerequisite for rollout

## Local-model eval expansion

The next eval step should test actual task quality, not only metadata reading.

### Required task types

Add fixed tasks for:

1. `git status`
   - ask what changed
   - ask what to inspect next
2. `git diff`
   - ask for the risky files
   - ask for the likely intent of the change
3. `pytest`
   - ask which tests failed
   - ask for the likely failure cause

### Required mode comparison

Each task set should compare:

1. interceptor `off`
2. interceptor `summary`
3. interceptor `full`

Optional later comparison:

4. interceptor `summary` with explicit model escalation to `full`

### Required deterministic settings

Primary comparison settings:

- fixed seed when supported
- `temperature=0`
- fixed workspace or fixture setup

Optional follow-up:

- nonzero temperature repeated runs to study variance

### Required metrics

Record at least:

- task success rate
- total model-visible tool payload chars
- terminal output chars
- duration
- serialization mode
- whether each derived row used raw capture

### Required artifacts

- machine-readable JSON report
- concise aggregate summary by mode
- per-case details for failures

## Acceptance criteria

This follow-up is complete when all of these are true:

1. derived rows can omit `raw_output_path` only under the explicit optional
   capture policy
2. background and truncated derived rows still capture raw output by default
3. `git_status` rollout language and test coverage are porcelain-first unless
   human parsing materially improves
4. the benchmark reports derived, raw, fallback, and captured-derived counts
5. the benchmark reports serialization mode
6. the local-model eval includes real task-quality comparisons for `off`,
   `summary`, and `full`
7. the local-model eval reports serialization mode and capture usage for
   derived rows
8. the full repository test suite passes on this branch before merge

## Files

Likely modified:

- `tools/output_interceptor.py`
- `hermes_cli/config.py`
- `cli.py`
- `gateway/run.py`
- `scripts/output_interceptor_bench.py`
- `scripts/output_interceptor_llm_eval.py`
- `tests/tools/test_output_interceptor.py`
- `tests/tools/test_output_interceptor_benchmarks.py`
- `tests/tools/test_output_interceptor_llm_eval.py`
- `tests/tools/test_process_registry.py`
- `tests/fixtures/output_interceptor/manifest.json`
- task corpus embedded in `scripts/output_interceptor_llm_eval.py` or moved into
  a dedicated eval-corpus file if it becomes large enough to justify one
- if the eval corpus moves out of the script, add that corpus file to the
  committed surface explicitly

## Implementation order

1. Add optional-capture policy config and env wiring.
2. Implement capture-policy selection inside `tools/output_interceptor.py`.
3. Expose capture decisions in benchmark and eval reporting.
4. Keep `git_status` rollout posture porcelain-first by default.
5. Expand human fixture coverage only if the implementation intentionally tries
   to improve human-readable `git status` support.
6. Expand the local-model eval corpus to real reasoning tasks.
7. Rerun the deterministic benchmark and verify capture and serialization
   reporting.
8. Rerun the local-model eval and verify task-quality and capture reporting.
9. Run focused tests.
10. Run the full repo test suite.
