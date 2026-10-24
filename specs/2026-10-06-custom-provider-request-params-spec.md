# Agent — Per-model request parameters for custom providers Spec

**Status:** IMPLEMENTED
**Date:** 2026-10-06
**Branch base:** `feat/textual-migration`
**Addresses:** `hermes-agent/OPEN-WORK.md` OW-1 (sampling values do not reach the model)
**Test file:** `tests/agent/test_custom_request_params.py` (all tests, including CRP-3)
**Estimated tests:** 24
**Depends on:** none. Spec `2026-10-06-custom-provider-thinking-controls-spec.md` depends on this spec.

---

## Summary

This spec records implementation commit `a1d97162a84`. The historical problem statements
describe the behavior before that commit. `OPEN-WORK.md` still calls both specs unreviewed;
that tracker entry is stale and is outside this spec-only review.


Hermes sends no sampling values (`top_p`, `top_k`, `min_p`, penalties) to a custom
OpenAI-compatible provider. The server default applies. This spec adds an opt-in
`request_params` block for each custom-provider model in `config.yaml`. The block feeds the
existing `request_overrides` path for the chat-completions transport. The spec also fixes one
defect in that path: the legacy branch replaces `extra_body` instead of merging into it.

Scope: the main agent chat-completions call only. Auxiliary calls (`agent/auxiliary_client.py`),
the Codex Responses path, and the Anthropic and Bedrock paths are out of scope.

---

## CRP-1 — Config lookup helper

### Problem

`config.yaml` has no key for request parameters. The per-model context-length override
already has a lookup: `get_custom_provider_context_length` (`hermes_cli/config.py:3426`).
It matches `base_url`, reads `models.<model>`, and serves startup, `/model` switch and display.
A second lookup with a different match rule would split one fact across two definitions
(one-definition rule, rule 15 in the user's global instructions).

### Fix

Extract the inline match loop of `get_custom_provider_context_length` (`hermes_cli/config.py`)
into a private generator `_iter_custom_provider_model_cfgs(model, base_url, custom_providers, config)`.
It yields each `models.<model>` dict whose entry `base_url` equals `base_url` (trailing-slash
insensitive), in config order. It keeps the current guards and the current config fallback
(`get_compatible_custom_providers`, which loads the real config when both arguments are `None`).
`get_custom_provider_context_length` iterates the generator; its behavior does not change.

Add `get_custom_provider_request_params(model, base_url, custom_providers=None, config=None)`
next to it. It iterates the same generator and returns the validated `request_params` of the
first yielded dict that has a `request_params` key. It returns `{}` if `model` or `base_url`
is empty.

Add a commented `request_params` example, with the note that auxiliary calls keep the server
default, to `cli-config.yaml.example` next to the existing per-model `models:` timeout example (`timeout_seconds`) in the `providers:` block.

Config shape (works in both `providers:` and `custom_providers:` form):

```yaml
providers:
  runpod-a40:
    base_url: https://example.invalid/v1
    models:
      qwen3.8-27b:
        context_length: 262144
        request_params:
          temperature: 1.0
          top_p: 0.95
          top_k: 20
          min_p: 0.0
          presence_penalty: 0.0
          repetition_penalty: 1.0
```

Module constants (one owner, in `hermes_cli/config.py`):

```python
_REQUEST_PARAMS_TOP_LEVEL = {"temperature", "top_p", "presence_penalty", "frequency_penalty"}
_REQUEST_PARAMS_EXTRA_BODY = {"top_k", "min_p", "repetition_penalty", "chat_template_kwargs"}
```

The helper returns a dict in request-override shape: standard keys at top level, the rest
under `"extra_body"`. The `"extra_body"` key is omitted when it would be empty. The OpenAI SDK rejects unknown top-level keyword arguments. llama.cpp
and vLLM read the non-standard keys from the JSON body.

### Behavior table

| Config value | Condition | Result |
|---|---|---|
| numeric key in `_REQUEST_PARAMS_TOP_LEVEL` or `_REQUEST_PARAMS_EXTRA_BODY` (all keys except `chat_template_kwargs`) | finite `int` or `float`, not `bool` | kept |
| numeric key | `bool`, string, `None`, `nan`, or `inf` | dropped; `logger.warning` names the key and value |
| any numeric key | finite number of any sign or size | kept as is; no range or type check beyond the row above (the server validates) |
| `chat_template_kwargs` | `dict` | kept under `extra_body`; JSON serialization remains the caller's responsibility |
| `chat_template_kwargs` | not a `dict` | dropped; `logger.warning` |
| key in neither set | any | dropped; `logger.warning` names the key |
| `request_params` | not a `dict` | this entry is skipped; `logger.warning`; later matching entries are tried; `{}` if none is valid |
| `models` missing, or `models.<model>` not a `dict` | any | entry skipped; no warning |
| several entries match `base_url` | first one whose `request_params` key holds a `dict` wins, even if the validated result is `{}` | its validated params |
| matched dict has no `request_params` key | later entries are tried | `{}` if none has the key |
| `request_params` is `{}` or has only invalid keys | counts as a win; later entries are not tried | `{}` |
| no matching entry | any | `{}` |

The implemented lookup does not recursively validate `chat_template_kwargs`. Users must supply
JSON-compatible values: string keys and JSON scalar, list, or object values. YAML dates, sets,
non-string keys, and nested non-finite numbers are outside the supported config contract.
Such values can fail during SDK serialization before a request is sent. Recursive validation
is outside this implemented spec; do not add production changes during this review.

Warnings come only from the matched `models.<model>` dict, never from entries for other models
that share the `base_url`. The helper runs at init, `/model` switch and fallback, so a broken
entry warns once per call; this repeat is accepted. The helper must not raise. It uses the
existing module logger `logger` in `hermes_cli/config.py`. The model key is matched exactly. The
helper must use the shared generator and must not copy the match code.

### Tests (9)

- `test_context_length_lookup_unchanged_after_extraction` — the extraction must not change the context-length result for match, no match, invalid values, and `custom_providers` given explicitly (the test must not depend on the machine's config file).
- `test_request_params_invalid_values_dropped_with_warning` — also asserts that an invalid entry for another model on the same `base_url` gives no warning. Parametrized over: non-`dict` `chat_template_kwargs`, non-`dict` `request_params`, `nan`, `inf`, missing `models`, non-`dict` `models.<model>`; each table row must give the stated result, with a warning only where the table says so.
- `test_request_params_first_entry_with_key_wins` — two entries share a `base_url`; the first without `request_params` must not hide the second.
- `test_request_params_split_top_level_and_extra_body` — `top_p` lands top level, `top_k` lands in `extra_body`; the OpenAI SDK breaks on unknown top-level keys.
- `test_request_params_match_ignores_trailing_slash` — same match rule as the context-length lookup; a mismatch would silently drop tuning.
- `test_request_params_unknown_key_dropped_with_warning` — a typo must be visible in the log, not sent to the server.
- `test_request_params_bool_rejected` — `True` is an `int` in Python; it would be sent as `1`.
- `test_request_params_both_config_shapes` — `providers:` and `custom_providers:` give equal results.
- `test_request_params_no_entry_returns_empty` — absent config must leave current behavior unchanged.

---

## CRP-2 — Merge point and precedence

### Problem

The agent constructor receives `request_overrides=` from `turn_route` (callers in `cli.py` and
`gateway/run.py`). The implemented merge owner is
`agent/chat_completion_helpers.py:233`. `gateway/run.py` also assigns `agent.request_overrides` after construction,
and `tui_gateway/server.py` does the same. Fast mode (`_resolve_turn_agent_config` in `cli.py`) puts its value in `turn_route["request_overrides"]`, which reaches the agent by either path. A merge done once at init is lost at those assignments.

### Fix

Compute the config params once per model, store them on the agent as
`agent._config_request_params`, and merge them at the single place where the chat-completions
transport receives overrides.

1. **Init.** In `agent/agent_init.py`, set `agent._config_request_params` from
   `get_custom_provider_request_params(model=agent.model, base_url=agent.base_url, custom_providers=_custom_providers)`
   directly after `agent._custom_providers` is set. The call must come after `_agent_cfg` and
   `_custom_providers` are defined and after the init-time fallback has set the model.
2. **Refresh.** Add `refresh_config_request_params(agent, custom_providers=None)` in
   `agent/agent_runtime_helpers.py`. It sets `agent._config_request_params` from the lookup. All production callers
   pass `custom_providers=None`, so the lookup loads the live config itself; no caller reuses
   `agent._custom_providers` (it may be stale). A non-`None` value is forwarded to the lookup
   unchanged; tests use it to avoid reading the machine config. The function adds no second load. The function wraps the call in `try/except Exception`, logs with
   `logger.warning(..., exc_info=True)`, and sets `{}` on failure.
3. **Call sites.** Call `refresh_config_request_params` after the `model` and `base_url`
   assignments, unconditionally, in each function that sets `agent.model` after init: `switch_model`,
   `try_activate_fallback`, `restore_primary_runtime`, `try_recover_primary_transport`. In
   `switch_model`, pass `custom_providers=None` and place the call after the whole
   `if base_url:` block. The local `_sm_custom_providers` is not always defined there. The extra
   config load on a `/model` switch is accepted.
4. **Merge.** In `agent/chat_completion_helpers.py`, add `_effective_request_overrides(agent)`.
   It reads `getattr(agent, "_config_request_params", None) or {}` and returns a new dict: the
   config params first, then `agent.request_overrides` on top (treat `None` as `{}`). `extra_body` merges one level
   deep; a nested dict inside `extra_body` (for example `chat_template_kwargs`) is replaced whole.
5. **Use.** Pass `_effective_request_overrides(agent)` as `request_overrides` at the profile-path
   and legacy-path call sites in `build_api_kwargs`. The Codex call site and the fast-mode read
   keep the raw `agent.request_overrides`.

Precedence, highest first. A per-turn value wins because it is a live user choice.

| Source | Key in both sources | Key in one source |
|---|---|---|
| `agent.request_overrides` (per turn, fast mode) | wins | used |
| config `request_params` | loses | used |
| profile or server default | loses | used when no override sets the key |

An override replaces a top-level profile or legacy value such as `temperature`.

`extra_body` merges one level deep; a nested dict value is replaced whole by the higher source.
The profile path already merges `extra_body` in `build_kwargs` (see CRP-3 for the duplicate-rule follow-up).
The dependent thinking-controls spec proposes an explicit final overlay for opted-in custom
models. That future exception preserves template siblings and applies dynamic controls last.
It does not change the general shallow merge rule recorded here.

### Tests (9)

- `test_effective_overrides_per_turn_wins_over_config` — fast mode must not lose to a static config value.
- `test_effective_overrides_extra_body_merges_one_level` — a per-turn `extra_body` key must not delete `top_k`.
- `test_gateway_reassignment_keeps_config_params` — the post-construction assignment in `gateway/run.py` replaces `agent.request_overrides`; config tuning must survive it.
- `test_switch_model_recomputes_config_params` — a `/model` switch to a model without `request_params` must stop sending the old values.
- `test_fallback_activation_recomputes_config_params` — a fallback model must not send the primary model's tuning.
- `test_try_recover_primary_transport_recomputes_config_params` — a transport recovery that swaps the model must also swap the tuning.
- `test_restore_primary_recomputes_config_params` — after a fallback and a restore, the primary model's tuning must return.
- `test_refresh_without_custom_providers_loads_config_once` — `custom_providers=None` makes the lookup call `get_compatible_custom_providers` exactly once (the test patches and counts that function); a load failure gives `{}` and a logged warning.
- `test_effective_overrides_tolerates_missing_attribute` — an agent without `_config_request_params` must not raise `AttributeError`.

---

## CRP-3 — Legacy path replaces `extra_body`

### Problem

In the pre-implementation version of `agent/transports/chat_completions.py`, the legacy path sets `api_kwargs["extra_body"]`,
then runs `api_kwargs.update(overrides)`. If `overrides` holds an `extra_body` key, the update
replaces the whole dict. The implemented loop is at
`agent/transports/chat_completions.py:400`. Any `reasoning` or `thinking_config` entry is lost. The profile path
already merges `extra_body` correctly. Two paths, two behaviors.

### Fix

In the legacy path, copy the profile-path rule: for key `extra_body` with a `dict` value,
call `extra_body.update(v)` before the final assignment; for every other key, set
`api_kwargs[k] = v`. Move the `api_kwargs["extra_body"] = extra_body` assignment after the
override loop. Keep the `if extra_body:` guard and evaluate it after the loop, so an
`extra_body` that the overrides fill is still assigned. Do not extract a shared helper in this spec. Report the duplicated merge rule (this path, the profile path, and `_effective_request_overrides`) once, in the final implementation report, as a follow-up on the one-definition rule (rule 15 in the user's global instructions).

`get_provider_profile` (`providers/__init__.py`) is an exact name or alias lookup. It returns
`None` for `custom:runpod-a40`, and the legacy path is reached when the profile is `None`. The pod therefore likely uses the
legacy path (inference, not run-time verified). CRP-3 is a hard prerequisite of CRP-2: without
it, a config `extra_body` (`top_k`) replaces the provider's own `extra_body` entries.

### Tests (3)

- `test_legacy_overrides_extra_body_merges_not_replaces` — a replaced `extra_body` silently drops provider reasoning settings.
- `test_legacy_overrides_top_level_keys_still_replace` — existing behavior for non-`extra_body` keys stays.
- `test_profile_and_legacy_paths_agree_on_overrides` — for one `request_overrides` input, a provider with a profile and a provider without one give equal override keys and equal `extra_body` contents (other kwargs differ by design and are not compared); the paths must not diverge again.

---

## CRP-4 — Requests carry the values end to end

### Problem

The recorded offline check on 2026-10-06 showed that no sampling value reaches the request. The request assembly owner is
`agent/chat_completion_helpers.py:248`. A unit test of the helper alone would not catch a broken merge point.

### Fix

Add an integration test that builds an agent stub for provider `custom:runpod-a40`, config
with `request_params`, and calls the real `build_api_kwargs` in `chat_completion_helpers.py`.
Run `test_regression_ow1_sampling_reaches_api_kwargs` and `test_no_request_params_leaves_kwargs_unchanged` on both providers (parametrized). Run `test_codex_path_ignores_config_request_params` once, with a Codex-path stub. The provider cases are: with `agent.provider = "custom:runpod-a40"` (profile `None`, the legacy path;
the legacy call sets `is_custom_provider=agent.provider == "custom"`, which is false for this
value, and the test pins it) and with provider `nvidia` (model-provider plugin `plugins/model-providers/nvidia`; the profile path). The profile run must not let the `nvidia` profile drop or rewrite `top_p` or `top_k`; if it does, the implementer picks another provider that has a profile and records the choice in the test file. Both runs use the same `base_url` as the config entry, and the config entry is keyed to that `base_url`. Both
runs first assert that `get_provider_profile` returns `None` for the legacy provider and a profile for the other, then assert the same `top_p` and `extra_body["top_k"]` in the final `api_kwargs`. No network. The implementer must first look for an existing
agent fixture in `tests/agent/` that already feeds `build_api_kwargs` and reuse it. If none
exists, the stub must set every attribute that `build_api_kwargs` reads; the implementer finds
them by running the test until no `AttributeError` remains, and lists them in the test file.

### Tests (3)

- `test_regression_ow1_sampling_reaches_api_kwargs` — config `top_p: 0.95, top_k: 20` appears as `api_kwargs["top_p"]` and `api_kwargs["extra_body"]["top_k"]`; this is the defect from OW-1.
- `test_no_request_params_leaves_kwargs_unchanged` — a config without the block gives the same `api_kwargs` as before this spec.
- `test_codex_path_ignores_config_request_params` — scope guard; asserts that `request_overrides` passed at the Codex call site equals the raw `agent.request_overrides`, with no config keys.

---

## Why this spec is not split

It touches config, agent init and runtime, and the transport. CRP-3 is independently
revertable, but CRP-2 depends on it, so one spec keeps the prerequisite order in one place.
The test count (24) is below the split limit of about 35.

## Implementation order

1. CRP-3 first — it is an independent defect fix and CRP-2 relies on correct `extra_body` merging.
2. CRP-1 — the helper has no callers until CRP-2.
3. CRP-2 — wires the helper.
4. CRP-4 — end-to-end proof.

## Out of scope

- Auxiliary client calls. They keep the server default. Document this next to the `request_params` example in `cli-config.yaml.example` (the implementer confirms the file exists with grep).
- A global (non-per-model) sampling block.
- Anthropic, Bedrock, Codex and Gemini paths.
- Pod launch flags. The 2026-10-06 pod update set the same values server-side. A request
  value overrides a server flag, so both layers can stay in place.

## Test file layout

```python
# tests/agent/test_custom_request_params.py

class TestRequestParamsLookup: ...      # 9 tests (CRP-1)
class TestEffectiveOverrides: ...       # 9 tests (CRP-2)
class TestLegacyExtraBodyMerge: ...     # 3 tests (CRP-3)
class TestSamplingEndToEnd: ...         # 3 tests (CRP-4)
# Total: 24 tests
```

CRP-3 tests call the transport `build_kwargs` directly, with no agent stub. Other tests use `types.SimpleNamespace` agent stubs and a temporary config dict. No network and no
TUI. Do not run `tests/tui/`.

## Verification (after implementation)

1. Run `pytest tests/agent/test_custom_request_params.py tests/agent/transports/test_chat_completions.py`.
2. Run a scratch echo server (`python3 -c` with `http.server`) that prints each POST body.
   Point a scratch `HERMES_HOME` config at it with `request_params` set. Send one prompt.
   Expected: `top_p` and `top_k` are both top-level keys of the POST body (the OpenAI SDK flattens `extra_body`), and no `extra_body` key appears.
   Use a scratch `HERMES_HOME` only (running `hermes` rewrites `~/.hermes/skills`).
