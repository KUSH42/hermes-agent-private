# Web extraction — Bound summary requests and classify failures

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-10
**Branch base:** `feat/textual-migration`
**Commit base:** `437c263ea6948b85d438e1b9138ef40fd77e47af`
**Addresses:** Oversized extraction requests, unchanged permanent-error retries,
and incorrect timeout advice in the supplied October 9–10 logs.
**Test file:** `tests/tools/test_web_tools_summarization.py`
**Estimated tests:** 21 new tests
**Owning reference:** `tools/web_tools.py`; metadata contracts belong to
`agent/model_metadata.py`; error categories belong to
`agent/error_classifier.py`; transport and provider recovery belong to
`agent/auxiliary_client.py`.

## Summary

Hermes must plan every extraction summary request against an input budget.
The budget must include prompts, page metadata, and reserved output.
Chunks and synthesis must pass the same check. Permanent request failures
must reach the content fallback without an unchanged retry. Fallback advice
must describe the actual failure category.

## Scope and dependencies

Change only summarization helpers in `tools/web_tools.py` and their tests.
Preserve public tool arguments, JSON result fields, raw-content preservation,
the existing minimum processing length, and the existing content refusal limit.
Use the current auxiliary client and its provider recovery. Add no dependency,
configuration key, tokenizer, metadata cache, or shared retry framework.

This spec does not change stream recovery, Runpod infrastructure, terminal
parsing, or tool-result classification. Other two proposed specs are independent.
The review loop is complete. The user authorized implementation on 2026-10-11.

## WEB1 — Budget every request before sending

### Problem

`tools/web_tools.py:357–360` chooses chunking by character count.
`tools/web_tools.py:385–395` sends any page below 500,001 characters in one call.
`tools/web_tools.py:512` reserves 20,000 output tokens without checking context.
The supplied log reports 282,281 requested tokens against a 196,608-token limit.
The log does not establish the page length or provider tokenizer.

`agent/model_metadata.py:1429` owns `get_model_context_length()`.
The resolver can return metadata, a configured limit, or its fallback.
The integer return value has no source indicator.
`estimate_request_tokens_rough()` at line 1806 uses an approximate character
ratio. It cannot guarantee a custom model's token count.

### Fix

Make `tools/web_tools.py` the sole owner of these extraction planning constants:

| Constant | Value | Purpose |
|---|---:|---|
| `_WEB_SUMMARY_CONTEXT_CEILING` | 32,768 tokens | Limit planning when metadata is large or unknown |
| `_WEB_SUMMARY_MARGIN_MIN` | 256 tokens | Reserve uncounted chat framing |
| `_WEB_SUMMARY_MARGIN_DIVISOR` | 20 | Reserve five percent of the planning context |
| `_WEB_SUMMARY_OUTPUT_CEILING` | 4,096 tokens | Bound requested summary output |
| `_WEB_SUMMARY_MAX_CHUNKS` | 128 | Bound work when a context budget is small |

Keep the existing content and final-output limits; name their definitions at
module scope so every summary path imports or references the same owner.
Remove `CHUNK_THRESHOLD` and `CHUNK_SIZE`; planning replaces those rules.
Keep `_call_summarizer_llm()`'s existing arguments for caller compatibility.
Allow private helpers to receive a request-local budget.

Resolve the auxiliary client, effective model, and extra body before planning.
Reuse `_resolve_web_extract_auxiliary()`. Keep the selected model fixed for
that page's planning and calls. Preserve the existing fresh resolution behavior
when an earlier availability check found no client.

Read `auxiliary.web_extract.provider` and `custom_providers` through the existing
`hermes_cli.config.load_config()` interface. Do not inherit the main model's
context limit. Pass the effective model, resolved client's `base_url`, selected
provider, and `custom_providers` to `get_model_context_length()`. Pass an empty
provider for `auto`; do not substitute the main provider. Pass the client's API
key only when the value is a string. Pass an empty key for callable credentials.
Run the synchronous metadata resolver through `asyncio.to_thread()` so metadata
probes do not block the event loop. Resolve once per page; share the result
across page chunks and synthesis. Never log credentials.
Log the resolved context and capped planning context as estimated capacity
for every valid lookup. Add no JSON field or successful-summary notice for
this label.

Reject a non-integer, boolean, or nonpositive resolved context before computing
the budget. Use the budget fallback without calling the model in that case.
Use the following deterministic budget for each requested output limit `R`:

1. Set `C = min(resolved_context, _WEB_SUMMARY_CONTEXT_CEILING)`.
2. Set `O = min(R, _WEB_SUMMARY_OUTPUT_CEILING, C // 8)`.
3. Set `M = max(_WEB_SUMMARY_MARGIN_MIN,
   ceil(C / _WEB_SUMMARY_MARGIN_DIVISOR))`.
4. Set `B = C - O - M`.
5. If `O < 1` or `B < 1`, use the budget fallback without calling the model.
   Do not invent another context fallback.

Add `_estimate_web_summary_request_tokens(messages)`. Return the maximum of
`estimate_request_tokens_rough(messages)` and the total UTF-8 byte lengths of
the message content strings. Restrict these private requests to text content.
This byte-based allowance is deliberately conservative. The helper estimates
tokens; it does not claim universal tokenizer accuracy.

Build the complete messages before estimating. Include system instructions,
title, URL, section labels, synthesis instructions, and separators. Send only
when the estimate is at most `B`; send `max_tokens=O`. Apply this guard in the
common request helper so direct private callers cannot bypass the check.
Do not truncate title or URL silently. If metadata and fixed instructions leave
no room for one content character, use the budget fallback.

If context lookup raises, log the exception with its stack trace and use the
budget fallback. Metadata from the shared resolver remains an estimate of
capacity. Its unknown-model fallback is capped by the local ceiling.
The transport can choose another provider during existing auxiliary recovery.
That provider's tokenizer and capacity are not guaranteed by this preflight.
If that provider rejects the context, WEB3 must stop local unchanged retries.
Do not widen this spec into a shared transport redesign.

### Behavior table

| Input or condition | Expected behavior |
|---|---|
| Page below minimum length | Preserve `None`; make no metadata or model call |
| Page above existing refusal limit | Preserve refusal response; make no model call |
| Complete messages fit `B` | Send one request with reserved output `O` |
| Page below old character threshold exceeds `B` | Partition under WEB2 |
| Resolver returns a large unknown-model fallback | Use the local context ceiling; label capacity as estimated |
| Invalid context or fixed prompt does not fit | Return raw-content budget fallback; make no model call |
| UTF-8 content exceeds the rough character estimate | Use the larger byte-based estimate |

### Tests (8)

Use synthetic page text and mocked metadata; never make provider probes.

- `test_short_page_avoids_summary_calls_to_preserve_raw_content` — assert
  `None`, zero metadata calls, and zero model calls.
- `test_refused_page_avoids_summary_calls_to_bound_processing` — assert the
  existing refusal result and zero model calls.
- `test_output_reservation_prevents_context_overcommit` — assert the formula
  for `C`, `O`, `M`, and `B`, and the actual `max_tokens` argument.
- `test_full_prompt_accounting_prevents_metadata_overcommit` — assert system,
  title, URL, and labels contribute to the request estimate.
- `test_utf8_allowance_protects_dense_source_content` — assert non-ASCII content
  uses the larger estimate and triggers partitioning below the old threshold.
- `test_small_model_budget_prevents_using_main_model_capacity` — assert the
  resolver receives the effective auxiliary model and its client's endpoint.
- `test_unknown_metadata_ceiling_limits_unverified_capacity` — mock a large
  resolver fallback; assert the local ceiling, the estimated-capacity log label,
  and no second fallback rule.
- `test_invalid_budget_avoids_impossible_provider_request` — cover
  invalid contexts, lookup failure, and oversized metadata; assert no API call,
  accurate fallback advice, and traceback logging for lookup failure.

## WEB2 — Bound chunks and synthesis

### Problem

`tools/web_tools.py:569–573` partitions by a fixed character size.
`tools/web_tools.py:632–665` joins all summaries into an unchecked request.
Output clipping after the call does not bound synthesis input.
`tools/web_tools.py:616–618` discards usable source content when every chunk
fails. Chunk and synthesis catch blocks omit stack traces.

### Fix

Before starting chunk requests, partition the page into contiguous slices.
Use Python character boundaries; do not split encoded UTF-8 bytes.
For each remaining suffix, use binary search to select the largest nonempty
prefix whose complete chunk messages fit `B`. Estimate messages with a
placeholder chunk label using `_WEB_SUMMARY_MAX_CHUNKS` for both numbers.
Those numbers have at least as many digits as any accepted actual label.
After planning, rebuild actual labels and check each request again.
Use requested chunk output `R=10,000`; WEB1 defines the actual reservation.

If any character cannot fit, or planning requires more than the maximum chunk
count, return the raw-content budget fallback before starting model calls.
Preserve current parallel chunk execution and source ordering.
Each failed chunk must retain its section number for fallback diagnostics.

Keep successful summaries in source order with section headings. If every
chunk fails, return bounded raw content with the highest-priority failure
advice from WEB3. If only one succeeds, return that summary with a notice of
missing section numbers when failures occurred. If multiple succeed, build
the synthesis request from the successful summaries.

To bound synthesis without recursive model calls, shorten summary text fairly:

1. Build synthesis messages containing fixed instructions, context, all section
   headings, separators, and empty section text. If those messages exceed `B`,
   return concatenated successful summaries with budget advice.
2. Binary-search the largest integer character allowance `A` for which all
   section prefixes of length `min(A, len(section_text))` fit together. During
   planning, reserve `[Section summary shortened for request budget.]` after
   every section, including complete sections. This keeps estimates monotonic.
3. Add that marker after each shortened section in the actual messages.
   Omit the reserved marker for complete sections; recheck actual messages.
4. If no positive `A` fits, return concatenated successful summaries with
   budget advice. Otherwise use the constructed messages and the common guard.
5. Use requested synthesis output `R=20,000`. Do not send the unchecked
   `combined_summaries` through a separate `async_call_llm()` path.

For every final result, preserve the current 5,000-character content allowance.
An explanatory notice can follow that allowance, as current fallback notices
do. Define one clipping helper for this behavior. Include missing section
numbers in an appended notice. If synthesis input was shortened, append its
notice even when synthesis succeeds. Do not claim complete page coverage.
If synthesis fails or returns empty on the final allowed attempt, clip
concatenated successful summaries and append WEB3 advice. Preserve usable
summaries.

### Behavior table

| Condition | Expected behavior |
|---|---|
| Page does not fit one request | Plan every chunk before starting calls |
| More than maximum chunks required | Raw-content budget fallback; zero calls |
| Chunks finish out of order | Keep summaries in source order |
| A chunk fails | Preserve other summaries; report missing sections |
| Every chunk fails | Return bounded raw content with classified advice |
| Joined summaries exceed input budget | Fairly shorten section prefixes and report shortening |
| Fixed synthesis metadata exceeds input budget | Clip successful summaries; skip synthesis call |
| Synthesis fails | Preserve successful summaries with accurate advice |

### Tests (6)

Mock summary responses with synthetic content and capture every outgoing call.

- `test_chunk_partition_preserves_source_without_overbudget_calls` — assert
  slices join to the original page and every complete request fits its budget.
- `test_chunk_limit_prevents_unbounded_small_context_work` — assert excessive
  planned chunks cause zero calls and a budget fallback.
- `test_partial_chunk_failure_preserves_usable_sections` — complete calls out
  of order; assert source ordering and explicit missing section numbers.
- `test_all_chunk_failures_preserve_source_for_user_recovery` — assert raw
  prefix preservation and classified failure advice.
- `test_synthesis_shortening_prevents_secondary_context_overflow` — assert
  every successful section contributes a prefix, markers are counted, and
  the final synthesis request fits `B`.
- `test_impossible_synthesis_preserves_completed_summary_work` — cover
  fixed-prompt overflow, empty responses, and exceptions; assert bounded
  concatenation, accurate notices, and no unchecked synthesis call.

## WEB3 — Retry transient failures and explain permanent failures

### Problem

`tools/web_tools.py:533–541` catches every `RuntimeError` as unavailable and
retries other exceptions without classifying them.
`tools/web_tools.py:409–428` labels every final exception as a timeout.
`agent/error_classifier.py:345` already owns structured API classification.
Its context and payload categories require a changed request; retryable does
not mean an unchanged extraction retry can fix those categories.

### Fix

Use `classify_api_error()` and `FailoverReason` from the shared classifier.
Do not add local error-message matching or duplicate context-error strings.
Pass effective model, selected provider, planned context, and request estimate.
Use one private summary-call retry helper for chunks, whole pages, and synthesis.

Keep a maximum of two total local attempts per request. Empty responses and
transient exceptions share this limit; changing the outcome never resets it.
Retry an unchanged request only for
`rate_limit`, `overloaded`, `server_error`, or `timeout` when `retryable=True`.
Sleep two seconds before the second attempt. Keep one retry for an empty
response. Empty content on the final allowed attempt must raise a private,
explicit empty-response failure, regardless of the first outcome. A final
exception determines the terminal classified failure, regardless of the first
outcome. Use the terminal failure for fallback advice.
Treat every other category as a local permanent failure, regardless of a
shared hint to compress, rotate credentials, or change models.
Re-raise after the first attempt for permanent failures. After a second
transient failure, re-raise. The existing auxiliary transport keeps ownership
of its internal authentication and provider recovery.

Remove the broad `except RuntimeError` unavailable shortcut. A resolved missing
client or model is an explicit availability condition; unrelated runtime errors
use the general failure path. Do not catch cancellation or `BaseException`
in the call helper. During gather result inspection, propagate cancellation;
retain only ordinary failed-task exceptions as partial chunk failures.

Use one private fallback advice mapper for logs and returned content.
Do not include provider exception text in returned content. Use these exact
category messages, appended to the existing truncation or incomplete summary
notice:

| Category | Local retry | Advice |
|---|---|---|
| Budget preflight, `context_overflow`, `payload_too_large` | None | `Summary request exceeds the planning budget or provider limit. Use a smaller source or an auxiliary model with a larger context limit.` |
| `timeout` | Once when retryable | `Summary request timed out. Increase auxiliary.web_extract.timeout in config.yaml or use a faster auxiliary model.` |
| `auth`, `auth_permanent` | None | `Summary authentication failed. Check the auxiliary provider credentials.` |
| `billing` | None | `Summary provider billing limit reached. Check the auxiliary provider account.` |
| `model_not_found` | None | `Summary model is unavailable. Check auxiliary.web_extract.model and provider settings.` |
| `rate_limit`, `overloaded`, `server_error` | Once when retryable | `Summary provider is temporarily unavailable. Try extraction again later.` |
| `format_error` or other unlisted classifier reason | None | `Summary request failed. Check the auxiliary model settings and logs.` |
| Missing client or model | None | `Summary model is not configured. Configure an auxiliary web_extract model.` |
| Empty response on the final allowed attempt | Once within the shared attempt limit | `Summary model returned no usable content. Try another auxiliary model.` |

When all chunks fail with different categories, choose advice in this order:
context/payload, authentication, billing, model unavailable, format/unlisted,
timeout, temporary provider failure, empty response, missing configuration.
Use source order to break ties. Report a count of failed sections.

Every exception catch changed by this spec must re-raise, log with
`exc_info=True`, or explain its deliberate fallback in an explicit comment.
Use the existing module `logger`. Expected recoverable failures use warning
with a stack trace. Unexpected failures use `logger.exception()`.
Gathered ordinary exception objects must log their actual traceback through
an explicit `(type(error), error, error.__traceback__)` `exc_info` tuple.
Returned fallback content and logs must use the same selected advice.
Do not modify unrelated exception paths.

### Tests (7)

Construct fake exceptions with structured status and bodies. Mock sleeps.

- `test_context_rejection_avoids_identical_retry_and_timeout_advice` — simulate
  the logged 400 context rejection; assert one call, no sleep, and budget advice.
- `test_permanent_failure_avoids_wasted_summary_retries` — cover
  authentication, billing, unknown 400, model missing, and 413; assert one call.
- `test_transient_failure_retains_one_bounded_recovery_attempt` — cover
  timeout, 429, 500, and 503; assert two calls and one two-second sleep.
- `test_unknown_runtime_failure_is_not_reported_as_missing_configuration` —
  assert generic advice, zero retries, and traceback logging.
- `test_empty_response_fallback_explains_missing_summary` — assert exactly
  two calls and empty-response advice while preserving source or summaries.
  Cover timeout then empty and empty then timeout; assert two total calls,
  one sleep, and advice from the final outcome.
- `test_failure_advice_preserves_the_actual_recovery_action` — cover
  every advice row and mixed chunk failures; assert selected category and
  absence of timeout advice outside the timeout row.
- `test_cancellation_stops_summary_work_instead_of_returning_fallback` — assert
  cancellation propagates through direct calls and chunk collection.

## Implementation order

Implement the shared planning and request boundaries before changing callers.

1. Implement WEB1 constants, metadata lookup, request estimate, and budget guard.
2. Implement WEB3 classification, bounded retries, advice, and clipping helper.
3. Implement WEB2 partitioning and synthesis through the shared guarded call.
4. Add the 21 tests and run the verification described below.

## Test file layout and verification

Place eight tests in `TestSummaryBudget`, six in `TestSummaryChunks`, and seven
in `TestSummaryFailures` within `tests/tools/test_web_tools_summarization.py`.
Exercise the listed parameter rows with table-driven assertions inside each
named test, for 21 collected tests. Use `AsyncMock`, fake responses, and
synthetic exceptions. Test intent appears in each test name.

At implementation time, run the project's default `scripts/run_tests.sh`
once before code changes and once after changes, with a timeout of at least
1,200,000 milliseconds. Run one added test between those passes using:
`scripts/run_tests.sh tests/tools/test_web_tools_summarization.py::TestSummaryFailures::test_context_rejection_avoids_identical_retry_and_timeout_advice`.
Preserve `test_summarizer_re_resolves_backend_after_initial_unavailable_state`
in `tests/tools/test_web_tools_config.py:178`, and the extraction/crawl result
contracts exercised by `tests/tools/test_web_tools_tavily.py`.
Report environment failures and any unavailable tests explicitly.

Drafting runs no tests and changes no production code. The planning estimator
does not prove compliance with an unknown provider tokenizer or runtime limit.
The permanent-error path provides the safe fallback when provider validation
rejects an estimate.

## Review record

The independent review loop completed on 2026-10-11.

- Pass 1: fixed one HIGH and two MEDIUM issues. Defined mixed retry outcomes,
  added lifecycle fields, and specified the estimated-capacity log label.
  No findings were rejected.
- Pass 2: zero HIGH, MEDIUM, or LOW issues remain.

Review approval alone does not verify implementation. The implementation
record below owns the subsequent acceptance evidence.

## Implementation record

WEB1–WEB3 are implemented on 2026-10-11 in commit `ff3a6b293e7`
(`fix(web): bound extraction summary requests and retries`). The commit adds
all 21 named tests and preserves the backend re-resolution regression.
Only the three existing summarization functions change; public tool functions
and result fields remain unchanged.

Automated acceptance passes. All 85 web tests pass in the verification run,
with zero skips. The 21 specified tests also pass individually after one fixture
correction. The shared classifier treats a generic large-request 400 as context
overflow; the synthesis-exception fixture now uses explicit authentication
failure to verify its intended fallback.

The default suite includes the prohibited whole-TUI run. Both broad runs use
`scripts/run_tests.sh --ignore=tests/tui` with a 1,200-second outer limit.
The wrapper also excludes integration, end-to-end, and integration-marked tests.
Hermes terminal tools are unavailable in this session, so the process tool
tracks both runs without shell backgrounding.

| Run | Passed | Failed | Errors | Skipped | Duration |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 25,630 | 162 | 13 | 73 | 657.53 seconds |
| Verification | 25,654 | 159 | 13 | 73 | 462.74 seconds |

The comparison finds 171 shared failing or erroring test IDs, four baseline
failures that clear, and one new failure:
`tests/tools/test_vision_tools.py::TestVisionRequirements::test_check_requirements_accepts_codex_auth`.
That test passes on its first isolated rerun: `1 passed in 1.28s`. Record the
vision result as flaky; no new deterministic failure remains. No third broad
run occurs. Existing failures remain outside this spec's scope.

Evidence lives in `~/.hermes/web-budget-verification/`: `baseline.log`,
`baseline.xml`, `final.log`, `final.xml`, `comparison.json`, `single.log`,
`individual-checks.log`, `corrective-single.log`, `vision-flake-single-1.log`,
and `lint.log`. Compilation, scoped Ruff, diff checks, and the 21-name catalogue
check pass.

Live provider calls are skipped. The estimator does not prove an unknown
provider's tokenizer or runtime limit. Existing silent fallbacks remain in
`_load_web_config()`, `_is_backend_available()`, `_ddgs_package_importable()`,
and `web_search_tool()` limit coercion. Those paths do not change.

Skill and memory updates are skipped: no matching user-authored Codex domain
skill qualifies, and reusable facts already have code, spec, and handover owners.
TUI skill updates do not apply because no TUI code changes. Repository npm
formatting does not apply to these external Markdown files. No push occurs.
