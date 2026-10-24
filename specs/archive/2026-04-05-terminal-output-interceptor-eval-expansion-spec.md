# Terminal output interceptor eval expansion spec

Date: 2026-04-05
Status: Draft
Depends on:
- `2026-04-05-terminal-output-interceptor-follow-up.md`
- `2026-04-05-terminal-output-interceptor-follow-up` implementation on this
  branch

## Goal

Hermes should expand the terminal output interceptor eval corpus enough to make
the current rollout claim materially stronger:

- summary mode preserves task quality across a broader set of representative
  terminal outputs
- summary mode reduces model-visible payload materially relative to full/raw
- capture policy remains inspectable and benchmarked as the corpus grows

This spec is not about adding new handler families. It is about improving the
evidence quality for the handlers that already exist.

## Problem

The current benchmark and local-model eval are useful, but they are still too
narrow to support a strong general claim.

Current limitations:

- too few fixtures per command family
- too few reasoning tasks per family
- only one repeat in the primary eval path
- only one model in the observed parity run
- synthetic workspace cases are still easier than many realistic outputs
- benchmark coverage is stronger for compression than for task-quality proof

As a result, the current wording should remain cautious. We can say there is
evidence for parity on the present eval run, but we cannot yet treat that as
durable proof.

## Scope

This expansion covers only:

- more fixtures for `git status`, `git diff`, and `pytest`
- more eval tasks over those fixtures
- repeated deterministic eval runs
- optional multi-model comparison support in reporting
- stronger benchmark and eval summaries

This expansion does not cover:

- new interceptor handler families
- model prompt redesign outside eval prompts
- product rollout messaging outside benchmark and eval artifacts
- online or human-annotated production telemetry

## Corpus expansion

The corpus should expand in two layers:

1. fixture-backed terminal outputs
2. task prompts that ask concrete development questions over those outputs

### Fixture design principles

Each fixture family should include:

- one or more easy cases
- one or more noisy cases
- one or more trap cases where the crucial clue is easy to omit
- at least one case where summary mode is expected to help materially
- at least one case where fallback or raw behavior is the correct path

### Git status fixtures

Add at least these categories:

1. staged + unstaged + untracked mix
2. renamed + deleted files
3. ahead/behind branch divergence
4. detached HEAD
5. conflict or merge-state output if reliably capturable
6. large porcelain status with many files across categories
7. small porcelain status where optional capture can be skipped
8. human-readable status variants that should still fall back safely

Target:

- add at least 8 new `git status` fixtures

### Git diff fixtures

Add at least these categories:

1. two-file small diff with one risky file
2. many-file medium diff where the most important file is not first
3. rename-heavy diff
4. diff with a small but critical logic change hidden in noise
5. diff with mostly formatting churn and one real behavior change
6. large diff with enough detail to justify capture
7. small diff where optional capture is skipped
8. ambiguous or unsupported diff-shaped output that must fall back

Target:

- add at least 10 new `git diff` fixtures

### Pytest fixtures

Add at least these categories:

1. simple failing test IDs only
2. assertion mismatch with concrete expected value clues
3. `KeyError` or missing-key clue
4. `TypeError` or argument mismatch clue
5. import or collection failure
6. noisy multi-failure run with red-herring trace lines
7. background-process-like or timeout-adjacent output if it is relevant to
   current handler behavior
8. passing run with noisy warnings
9. case where root cause matters more than exact failure text
10. ambiguous pytest-like output that must fall back

Target:

- add at least 10 new `pytest` fixtures

### Minimum corpus size

After this expansion, the committed fixture corpus should contain at least:

- 13 `git status` fixtures total
- 17 `git diff` fixtures total
- 18 `pytest` fixtures total

If the final composition changes slightly, the acceptance bar is still:

- at least 40 total fixtures
- at least 10 fixtures for each supported family

## Eval task expansion

The task corpus should test real development questions, not only metadata
reading.

### Required task families

Each supported command family should have multiple question shapes.

#### Git status tasks

Add tasks such as:

1. what changed
2. what should be inspected next
3. which file is highest priority and why
4. what branch state matters for the next action

#### Git diff tasks

Add tasks such as:

1. which files look risky
2. what is the likely intent of the change
3. which file should be reviewed first
4. which clue suggests a behavioral change rather than refactor-only churn

#### Pytest tasks

Add tasks such as:

1. which tests failed
2. what is the likely failure cause
3. which clue in the output best explains the failure
4. what should be inspected next in the code

### Task-shape requirements

For primary comparisons, prompts should:

- require exactly one terminal call when that is the intended discipline
- request a one-line answer with a fixed output shape
- request exact identifiers when the evaluation depends on exact identifiers
- avoid open-ended prose that hides whether the model actually used the right
  evidence

If a task intentionally permits more than one tool call, mark that explicitly
in the case metadata instead of treating it as the default.

### Fixture-backed task layer

Add a stronger fixture-backed eval layer in addition to workspace cases.

Reason:

- fixture-backed runs ensure the same terminal output is compared across modes
- they remove workspace drift
- they make regressions easier to localize to serialization quality instead of
  repository state

Target:

- at least 2 scored task prompts per major fixture family
- at least 20 scored fixture-backed eval cases total

## Comparison protocol

### Required modes

Primary comparison:

1. `off`
2. `summary`
3. `full`

Optional later:

4. `medium`
5. `summary` with explicit escalation path to `full`

### Required repeats

Primary deterministic run:

- `temperature=0`
- fixed seed
- at least 3 repeats

If the backend does not honor seeds reliably, use repeated runs and report the
variance explicitly.

### Required model coverage

Minimum:

- 2 models total

Recommended:

- 1 local instruct model currently used for development gating
- 1 stronger comparison model if available through the local endpoint or an
  OpenAI-compatible backend

If only one model is available, the report must say so explicitly.

## Metrics

### Benchmark metrics

Keep the current benchmark metrics and continue to report:

- derived row count
- captured-derived row count
- uncaptured-derived row count
- reduction percentages
- added latency
- serialization mode
- capture mode distribution

### Eval metrics

Each eval run must report at least:

- task success rate by mode
- per-case pass/fail
- total model-visible tool JSON chars
- total terminal output chars
- terminal call count
- derived terminal call count
- captured-derived terminal call count
- serialization mode
- capture modes observed
- duration

### Family-level breakdowns

The aggregate summary should also report:

- success rate by command family
- worst family delta between `summary` and `full`
- count of failures unique to `summary`

## Acceptance criteria

This expansion is complete when all of these are true:

1. the committed fixture corpus reaches the minimum size and family coverage
   targets
2. the eval corpus includes multiple task shapes per supported family
3. primary eval comparisons run across `off`, `summary`, and `full`
4. primary eval comparisons use at least 3 repeats
5. primary reporting includes at least 2 models, or explicitly documents why
   only one model was available
6. benchmark reporting still exposes capture policy and serialization mode
7. eval reporting exposes per-mode success rate, payload size, and capture
   behavior
8. the summary artifact can state whether task-quality parity was achieved on
   the measured runs
9. the final report includes enough detail to identify which family regressed
   if parity is not achieved

## Rollout wording

The report and summary should use careful wording based on the measured data.

Allowed wording examples:

- `Task-quality parity achieved on this eval run.`
- `Summary mode matched full mode across the measured runs in this corpus.`
- `Summary mode reduced model-visible payload by X% on average in this corpus.`

Avoid stronger wording unless the corpus and repeat coverage justify it.

Avoid wording like:

- `proof`
- `guaranteed`
- `no regressions possible`

Recommended wording after this expansion, if the acceptance bar is met:

- `Summary mode preserved task quality across the current eval corpus and
  measured repeats while reducing model-visible payload materially relative to
  full mode.`

## Artifacts

The tooling should produce:

- machine-readable benchmark JSON
- machine-readable eval JSON
- HTML benchmark report
- generated chart bundle
- generated markdown summary
- if multiple models are used, either one combined comparison artifact or one
  artifact set per model plus an aggregate summary

## Implementation order

1. Expand fixture corpus by family.
2. Expand fixture-backed eval tasks.
3. Expand workspace eval tasks only where they still add distinct value.
4. Add repeat-aware aggregate reporting.
5. Add family-level success breakdowns.
6. Add optional multi-model aggregation if the local environment supports it.
7. Regenerate benchmark and eval artifacts.
8. Update summary wording based on the measured results.
9. Run focused tests for benchmark and eval tooling.
