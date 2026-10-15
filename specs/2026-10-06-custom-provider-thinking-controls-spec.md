# Agent — Thinking controls for custom providers Spec

**Status:** IMPLEMENTED
**Date:** 2026-10-06
**Branch base:** `feat/textual-migration`
**Addresses:** `hermes-agent/OPEN-WORK.md` OW-1 (dynamic custom-provider thinking controls)
**Test file:** `tests/agent/transports/test_chat_completions_custom_thinking.py`
**Estimated tests:** 22 named tests; parametrized cases increase collected cases
**Depends on:** `2026-10-06-custom-provider-request-params-spec.md` (IMPLEMENTED, commit `a1d97162a84`).

## Summary

Add an opt-in link between the agent's reasoning setting and custom-provider request fields.
The parent spec already supports static `request_params.chat_template_kwargs`.
This spec adds dynamic controls for `thinking_style: qwen_chat_template`.
The `/reasoning` command and its existing config normalization remain unchanged.

Model-card capability claims and server behavior remain unverified. CTC-0 must establish
server support before implementation begins. APPROVED means the design review is complete; approval does not claim server support.
Regardless of header status, CTC-0 NOT RUN blocks implementation.
This review changes specs only; it does not
run requests, change a pod, or implement code. The request assembly scope is the main
agent's chat-completions path. Auxiliary, Anthropic, Bedrock, Gemini, and Codex Responses
paths remain outside scope.

## CTC-0 — Verify server support before implementation

### Problem

`plugins/model-providers/custom/__init__.py:35` emits Ollama's `think` field.
The target server's handling of `chat_template_kwargs` and `reasoning_effort` is unknown.
A single equal or different output length cannot establish support for either field.

### Fix

Run measurements only in a separately authorized implementation or measurement task.
Do not create, restart, or change a pod for the spec review. Record server image digest,
llama.cpp build commit, model artifact identity, chat-template hash, and relevant launch flags.
Record UTC RFC 3339 measurement time, exact synthetic prompt, seed, sampling fields,
output-token limit, and complete request additions. Exclude credentials and private URLs.
Use the same settings for each comparison. Record HTTP status, response validity,
finish reason, truncation, and the measurement unit. Keep raw synthetic responses or
sanitized artifact references with each result.

Use `usage.completion_tokens_details.reasoning_tokens` only when the server reports that
field. Otherwise record the number of Unicode code points in `reasoning_content`.
Label token counts and character counts separately. Total completion tokens are not
reasoning-token counts. Distinguish a missing reasoning field from an empty field.
If a response is capped, invalid, or lacks usable reasoning evidence, classify the
behavioral comparison as INCONCLUSIVE. Never infer disabled thinking from a missing field alone.

| Case | Request addition | Evidence required |
|---|---|---|
| baseline | none | response and named metric under fixed settings |
| disabled | `chat_template_kwargs: {enable_thinking: false}` | server/template trace establishes false reaches the template; response confirms disabled reasoning |
| enabled | `chat_template_kwargs: {enable_thinking: true}` | trace establishes true reaches the template; response confirms enabled reasoning |
| low | `reasoning_effort: low` | server/template trace establishes the emitted value reaches and controls the template |
| medium | `reasoning_effort: medium` | same evidence for medium |
| high | `reasoning_effort: high` | same evidence for high |

A trace means inspectable server code for the pinned build and template, or diagnostic
output that shows the consumed value. HTTP success and output length alone are insufficient.
The proposed client mapping uses low, medium, and high; it does not claim that the server
accepts only those values. Record the two gate outcomes separately:

| Gate | PASS | FAIL | INCONCLUSIVE |
|---|---|---|---|
| template enable/disable | both values reach the template and observed reasoning agrees | pinned code or diagnostics establishes unsupported or conflicting behavior | evidence is absent, invalid, capped, or contradictory |
| effort forwarding | low, medium, and high reach a template control that uses them | pinned code or diagnostics establishes the field is ignored or rejected | field effect cannot be established |

If the template gate is FAIL or INCONCLUSIVE, implementation remains blocked.
If the template gate is PASS and the effort gate is FAIL, mark CTC-2 `WONTFIX (CTC-0)`.
If the effort gate is INCONCLUSIVE, CTC-2 remains blocked; do not silently drop it.
Before any implementation starts, record both outcomes and either retain CTC-2 with PASS
or mark it WONTFIX with FAIL evidence. This resolves the conditional scope in the spec.

**Measurement status:** VERIFIED on 2026-10-10. Template enable/disable: PASS.
Effort forwarding: PASS. Retain CTC-2 with `include_effort=True`.

Evidence owner: `ctc0-measurements/deployment-verification.json`; raw measurements
remain in `ctc0-measurements/ctc0-report.json`, `body-*.json`, and `raw-*.json`.
Authenticated `/props` supplied the actual served template, saved as
`ctc0-measurements/served-chat-template.jinja`. Its SHA-256 is
`9bfdde60e0e4b3d10d920bdd09f95ac19c2a61e41fca20e1efda5b92a87cef1b`.
The earlier `chat_template.jinja` is the model-card template and is not the
served template. Five authenticated `/apply-template` diagnostics are saved as
`template-trace-{disabled,enabled,low,medium,high}.json`. False closes the
thinking prefix; true leaves it open. Low injects the low instruction, high
injects the xhigh instruction, and medium uses the explicit medium default.
These consumed-value traces agree with the saved synthetic response evidence.

The running binary reports version `0.6.0-dev`, build `11515`, commit prefix
`3d65c90d0`, matching all successful measurement fingerprints. The model SHA-256
is `7ce0b67b6a972e4ecc31345055046ccba815608b89610dc3ff531315d4543f8a`.
Relevant active launch flags and sanitized deployment metadata are recorded in
the evidence owner. The historical image digest and complete build commit remain
unknown; the control-plane read exposes a mutable image tag. These identity gaps
limit reproducibility, but the live consumed-value diagnostics establish both
behavioral gates without inferring support from response lengths.

The raw request bodies own the exact prompt and fixed sampling settings. The
worked-example note has a different prompt and an incorrect claim that usage
counts are absent; use raw artifacts instead. Original report timestamps use
`+00:00`; the verification timestamp uses the required UTC `Z` suffix.

### Tests

CTC-0 requires recorded measurements, not offline unit tests. No measurement result is
claimed by the tests below.

## CTC-1 — Wire per-model style and dynamic template controls

### Problem

`hermes_cli/config.py:3471` reads static request parameters but has no thinking-style lookup.
`agent/chat_completion_helpers.py:432` and `:464` forward request overrides without a style.
`plugins/model-providers/custom/__init__.py:35` supports only Ollama's disable field.
Named custom providers have no profile and can pass `is_custom_provider=False`.
The new behavior must not depend on that legacy flag.

Both transport paths apply overrides after profile extras
(`agent/transports/chat_completions.py:400` and `:516`). The parent's shallow merge replaces
nested `chat_template_kwargs` whole. Adding dynamic controls before overrides would lose them.

### Fix

Add `get_custom_provider_thinking_style(model, base_url, custom_providers=None, config=None)`
in `hermes_cli/config.py`. Reuse `_iter_custom_provider_model_cfgs`; do not copy matching rules.
Define allowed styles once in this module: `ollama` and `qwen_chat_template`.
Default to `ollama`. Match model exactly and URL with trailing slashes removed.
Both `providers:` and `custom_providers:` forms use the existing compatible-provider loader.

| Lookup condition | Result |
|---|---|
| empty model or URL, no match, or all matched entries omit style | `ollama`; no warning |
| matched entry has `thinking_style: ollama` or `qwen_chat_template` | first valid explicit value wins |
| matched entry has any other value, including null or non-string | warn with model and key; skip it and try later matches |
| missing or invalid models mapping | shared iterator skips entry; no warning |
| lookup raises | log warning with stack trace; return `ollama` |

Use exact style values without case folding or whitespace trimming. Do not log whole config
objects. A warning names the invalid style key without exposing unrelated config values.

Store style on `agent._config_thinking_style` after the init-time fallback resolves model
and URL, next to `_config_request_params` in `agent/agent_init.py`.
Add `refresh_config_thinking_style(agent, custom_providers=None)` in
`agent/agent_runtime_helpers.py`. The helper calls the lookup once, catches unexpected errors
with a stack-trace warning, and stores `ollama` on failure. Production callers pass `None`
to load live config; tests pass synthetic providers. Call the helper after model and URL
assignments in `switch_model`, `try_activate_fallback`, `restore_primary_runtime`, and
`try_recover_primary_transport`, next to each existing request-parameter refresh.

Use this complete provider entry as a config example. The URL is synthetic.

```yaml
providers:
  example-local:
    base_url: https://example.invalid/v1
    models:
      example-qwen:
        thinking_style: qwen_chat_template
        request_params:
          top_p: 0.95
          chat_template_kwargs:
            preserve_thinking: false
```

Define `qwen_chat_template_extras(reasoning_config, *, include_effort=False)` once in a new,
importable core module `agent/transports/custom_thinking.py`. Return `(extra_body, top_level)`.
The helper reads input without mutation. Both the custom profile and legacy transport import
this owner. Do not import through a filesystem path containing `model-providers`.

Normalize effort only when it is a string, with `strip().lower()`. Other effort types count
as absent. Apply the following rows in order. `enabled` is explicit only for literal booleans.

| Reasoning input | Dynamic template field | Dynamic effort |
|---|---|---|
| non-dict or empty dict | none | none |
| `enabled` is false, or normalized effort is `none` | `enable_thinking: false` | none, even if effort is high or enabled is true |
| effort is minimal, low, medium, high, or xhigh | `enable_thinking: true` | mapped value only when CTC-2 is retained |
| `enabled` is true, with absent or unknown effort | `enable_thinking: true` | none |
| all other dictionaries, including unknown effort alone | none | none |

A result of none means emit no dynamic field and preserve the static value or server default.
`reasoning_config={"effort": "none"}` disables thinking. Explicit false wins over any effort.
A later supported effort enables thinking again. The helper never emits `think`.

In `build_api_kwargs`, forward `thinking_style=getattr(agent, "_config_thinking_style", "ollama")`
and `custom_thinking_eligible` to both chat-completions call sites. Eligibility is true when
`agent.provider` is exactly `custom`, starts with `custom:`, or resolves to the registered
CustomProfile through an existing custom alias. Use the resolved profile's canonical
`name == "custom"`; do not duplicate the alias list. Other providers are ineligible, even
when their model/URL matches a custom config entry. Forward neither field to other transports.

`_build_kwargs_from_profile` forwards the two fields to `build_api_kwargs_extras`.
For eligible Qwen style, CustomProfile preserves existing context-window options and omits
its generated Ollama `think`. The legacy path receives the final Qwen overlay but gains no
new context-window behavior; it currently emits neither `think` nor `options.num_ctx`.
Explicit caller overrides remain unchanged except for the specified dynamic fields. The
shared mapping never generates `think`; a caller-supplied `think` is outside that guarantee.
For ollama or ineligible requests, existing provider behavior remains unchanged.

Apply the shared Qwen mapping at the final assembly stage in both transport paths, after
profile extras, extra-body additions, and request overrides. If the profile uses the mapping
in its hook, the final application uses the same owner and values. Define a single helper
`apply_custom_thinking_overlay(api_kwargs, reasoning_config, *, include_effort=False)` in the
same core module for that final overlay. Both paths call the helper only for eligible Qwen style.

The overlay copies the assembled `extra_body` and its `chat_template_kwargs` before writing.
Static config and per-turn values first follow the parent's existing merge rules: a per-turn
nested template dictionary replaces the config dictionary whole. Then dynamic fields overlay
the surviving template dictionary. Dynamic `enable_thinking` wins over conflicting static or
per-turn values, while other surviving template keys remain. No dynamic template field means
no template write. Treat a surviving non-dict template value as empty only when a dynamic
field must be applied; malformed per-turn template values remain the caller's responsibility.
If CTC-2 is retained, dynamic effort follows the final effort rules in CTC-2.
Do not mutate config, overrides, profile output, or reasoning input.
This narrow final overlay is the sole exception to general shallow override precedence.

### Tests (16 named tests)

Use synthetic config and existing agent-stub conventions. No network or TUI tests.

- `test_style_lookup_matches_shared_provider_rules` — both config shapes, exact model matching, trailing-slash URLs, empty input, and unrelated models give the stated style.
- `test_style_lookup_invalid_entries_warn_and_try_later` — invalid styles warn; missing keys do not hide later valid entries; first valid explicit style wins.
- `test_style_lookup_failure_preserves_ollama_default` — lookup failure returns ollama and logs its stack trace.
- `test_init_style_uses_resolved_fallback_model` — init lookup uses the final model and URL and stores its style.
- `test_switch_model_refreshes_style_to_stop_old_mapping` — switch to a model without an opt-in clears Qwen behavior.
- `test_fallback_refreshes_style_for_new_model` — fallback does not retain primary style.
- `test_restore_refreshes_primary_style` — primary restore restores its style.
- `test_transport_recovery_refreshes_style` — recovery uses the recovered model's style.
- `test_refresh_style_loads_live_config_once` — production refresh loads once; explicit synthetic providers avoid machine config; failure stores ollama with a stack-trace warning.
- `test_disable_wins_over_conflicting_effort` — parameterize false/high, effort none alone, and true/none; all disable thinking and emit no effort.
- `test_supported_effort_reenables_template_thinking` — each supported effort alone emits true.
- `test_unset_or_unknown_reasoning_preserves_defaults` — parameterize non-dict, empty dict, unknown-only effort, invalid effort type, and explicit true without effort; assert the normalization table.
- `test_qwen_style_omits_ollama_think_and_keeps_context` — without explicit think overrides, both paths omit think; only the profile path retains its existing context-window options; legacy adds no context-window behavior.
- `test_ollama_and_non_custom_behavior_stays_unchanged` — default custom style, registered custom aliases, and unrelated provider guards preserve existing behavior.
- `test_dynamic_template_overlay_preserves_surviving_static_keys` — on both transport paths, dynamic enable wins; preserve_thinking survives when present in the surviving static/per-turn dictionary; input objects remain unchanged.
- `test_real_agent_build_forwards_named_custom_style` — real build_api_kwargs for custom:example-local, custom profile, and a registered custom alias carries the opt-in; a missing style attribute defaults to ollama; non-chat transports do not receive style fields.

Lifecycle tests must invoke the real transition functions with mocked external dependencies.
Source-string assertions alone do not prove style refresh. End-to-end tests must assert final
request kwargs, rather than only the profile hook's result.

## CTC-2 — Forward verified reasoning effort

**Status:** RETAINED (CTC-0 effort forwarding PASS).

### Problem

`plugins/model-providers/custom/__init__.py:45` returns an empty top-level extras dictionary.
The custom path therefore does not emit a dynamic top-level reasoning_effort field.
Whether the target server consumes that field remains unknown.

### Fix

Retain this section only after the effort gate passes. Otherwise use CTC-0's explicit
FAIL/WONTFIX or INCONCLUSIVE/blocked procedure before implementation begins.
Define the client effort map once next to `qwen_chat_template_extras`.
The retained mapping emits the following proposed client values:

| Normalized effort | Emitted reasoning_effort |
|---|---|
| minimal, low | low |
| medium | medium |
| high, xhigh | high |
| none, absent, unknown, or explicit enabled false | none |

When CTC-2 is retained, both profile mapping and final overlay pass `include_effort=True`.
If CTC-2 is WONTFIX, both use false and emit no dynamic effort.
Dynamic mapped effort replaces a conflicting per-turn top-level effort for eligible Qwen
style. An explicit disable removes any assembled top-level reasoning_effort, including a
per-turn value, because disabled thinking must not carry a contradictory effort.
Unset or unknown reasoning preserves any assembled effort without a dynamic write.
These rules apply only when CTC-2 is retained. Ollama and ineligible providers remain unchanged.

### Tests (6 named tests; omit only if CTC-2 is WONTFIX)

- `test_effort_low_and_minimal_map_to_low` — both settings emit low.
- `test_effort_medium_reaches_server_kwargs` — medium emits medium.
- `test_effort_high_and_xhigh_map_to_high` — both settings emit high.
- `test_disabled_thinking_removes_conflicting_effort` — none and explicit false remove a per-turn effort.
- `test_effort_mapping_excludes_ollama_and_other_providers` — scope guards emit no new effort field.
- `test_real_agent_build_dynamic_effort_wins` — both profile and named custom legacy paths emit mapped top-level effort after overrides; unset reasoning preserves overrides.

## Implementation order

1. Complete CTC-0 in a separately authorized task. Record results and resolve CTC-2 scope.
2. Implement CTC-1 lookup and lifecycle wiring.
3. Implement the shared mapping and final overlay, including CTC-2 only with PASS evidence.
4. Verify targeted unit and real request-assembly tests on both transport paths.
5. Mark the spec IMPLEMENTED only after the selected scope passes verification.

## Verification after implementation

Run the repository test wrapper with the thinking test file, the parent's request-parameter
tests, and `tests/agent/transports/test_chat_completions.py`. Record baseline and final
results under the project testing rules. Run a named individual changed test between those
passes. These offline tests verify request construction; CTC-0 evidence verifies server support.

## Out of scope

OpenRouter, LM Studio, Kimi, other non-custom providers, auxiliary calls, and non-chat transports
keep existing behavior. The /reasoning command and TUI display remain unchanged.
Runtime preserve_thinking controls and pod changes are outside scope.

## Test file layout

Use classes `TestThinkingStyleLookup` for lookup/init/lifecycle tests,
`TestQwenTemplateMapping` for mapping/precedence/scope tests, and `TestReasoningEffortField`
for the six conditional effort tests. Total: 22 named tests with CTC-2, or 16 without CTC-2.
Parametrize profile and legacy paths without counting each collected case as a named test.


## Implementation verification — 2026-10-10T06:29:11Z

Implemented CTC-1 and retained CTC-2 after both behavioral gates passed.
The new file contains all 22 named tests, collected as 75 cases.
Targeted baseline: 255 passed in 13.67s. Named individual request-construction
test: six passed. New-file discovery: 71 passed and four fixture failures;
all four failed individual tests passed after adding the required synthetic
provider name. Final targeted verification: 330 passed in 15.74s, with no
skips or xfails. Logs: `ctc0-measurements/test-logs/`.

Final command:

```bash
scripts/run_tests.sh \
  tests/agent/transports/test_chat_completions_custom_thinking.py \
  tests/agent/test_custom_request_params.py \
  tests/agent/transports/test_chat_completions.py \
  tests/agent/test_turn_beacon.py \
  tests/run_agent/test_primary_runtime_restore.py \
  tests/run_agent/test_provider_fallback.py \
  tests/run_agent/test_init_fallback_on_exhausted_pool.py \
  tests/run_agent/test_switch_model_fallback_prune.py \
  tests/providers
```

The broad non-TUI baseline (`scripts/run_tests.sh --ignore=tests/tui`)
collected 25,722 tests and showed failures before an orderly host reboot at
2026-10-10T06:13:06Z interrupted it. The volatile log disappeared. The reboot
cause and complete baseline failure list remain unverified. No broad final
run is claimed; targeted verification covers the changed owner paths.
The entire Textual tree was excluded under project instructions.
Existing pass-only exception handlers in edited files remain unchanged; their
locations are recorded in `ctc0-measurements/existing-silent-catches.json`.
Historical image digest and complete build commit remain unknown as recorded
under CTC-0. No pod configuration or TUI behavior changed.

Committed as `ff16fa3aec4`; pushed to `private/feat/textual-migration`.
Authorized unrelated turn-beacon work is committed separately as `e5be2def52f`.
