# Fix Spec: Tool Results Wrapped in `role: "user"` for Local OpenAI-Compatible Endpoints

**Branch:** `fix/local-model-context-assembly`  
**Date:** 2026-04-21  
**Status:** Draft

---

## 1. Root Cause

Hermes's internal message history stores tool results in the OpenAI chat format:

```python
{"role": "tool", "content": "<result>", "tool_call_id": "<id>"}
```

When the `api_mode` is `"anthropic_messages"`, `convert_messages_to_anthropic()` in
`agent/anthropic_adapter.py` (lines 1076–1098) translates every `role: "tool"` message into:

```python
{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "<id>", "content": "<result>"}]}
```

This is correct for the Anthropic Messages API, which requires tool results bundled as
`tool_result` blocks inside a `role: "user"` turn.

The bug arises when a user's local endpoint is auto-detected as `"anthropic_messages"` instead
of `"chat_completions"`. The auto-detection rule in `run_agent.py` (line 860–864) sets
`api_mode = "anthropic_messages"` for **any** base URL whose path ends with `/anthropic`:

```python
elif self._base_url_lower.rstrip("/").endswith("/anthropic"):
    # Third-party Anthropic-compatible endpoints …
    self.api_mode = "anthropic_messages"
```

A user routing a llama.cpp, vLLM, or Ollama instance through a local reverse proxy with a URL
like `http://localhost:8080/anthropic` triggers this branch. The agent then calls
`convert_messages_to_anthropic()` on the message history, converting `role: "tool"` messages to
`role: "user"` + `tool_result` blocks before sending them to an endpoint that actually speaks
OpenAI chat-completions format and expects `role: "tool"` with `tool_call_id`.

Secondary scenario: a user explicitly sets `api_mode: anthropic_messages` in their config for a
locally-hosted model (e.g., a model served through LiteLLM's Anthropic-compat layer) that is
fine-tuned on OpenAI-style tool use. The converted message format breaks the fine-tuned
alternation pattern, degrading multi-step tool-use quality.

---

## 2. Affected vs. Unaffected Providers

### Affected (receive incorrect `role: "user"` tool results)

| Scenario | `api_mode` assigned | Why affected |
|---|---|---|
| Local proxy with URL ending `/anthropic` (e.g. `http://localhost:8080/anthropic`) | `anthropic_messages` (auto-detected) | Endpoint speaks OpenAI chat format but receives Anthropic-format messages |
| Explicit `api_mode: anthropic_messages` in config for OpenAI-wire-compatible local model | `anthropic_messages` (user-configured) | Same mismatch |

### Unaffected

| Provider / Scenario | `api_mode` assigned | Why correct |
|---|---|---|
| Anthropic API (`api.anthropic.com`) | `anthropic_messages` | Anthropic API requires `role: "user"` + `tool_result` — this is correct |
| MiniMax, DashScope, ZAI, Alibaba Anthropic-compat endpoints (`/anthropic` suffix on their official URLs) | `anthropic_messages` | These implement Anthropic Messages wire format — tool_result is correct |
| llama.cpp, vLLM, Ollama, LM Studio via standard `/v1` URL | `chat_completions` | Messages passed through without conversion; `role: "tool"` + `tool_call_id` arrives intact |
| OpenRouter, Copilot, OpenAI | `chat_completions` or `codex_responses` | Not affected by anthropic_adapter message conversion |
| AWS Bedrock | `bedrock_converse` | Has its own adapter (`bedrock_adapter.py`) |

The key distinction is: a local server may speak **either** OpenAI chat-completions format **or**
Anthropic Messages format — but not both. When the auto-detection rule misfires, the wrong
wire format is used.

---

## 3. Proposed Fix

### 3.1 Provider-Aware `api_mode` Selection (Primary Fix)

Add a capability flag — `openai_tool_format` — to the `custom_providers` config schema.
When `openai_tool_format: true` is set for a provider, the agent forces `api_mode =
"chat_completions"` even if the base URL ends with `/anthropic`. This gives users an explicit
escape hatch without changing auto-detection behavior for legitimate Anthropic-compat endpoints
(MiniMax, DashScope, etc.).

**Config example:**
```yaml
custom_providers:
  - name: my-local-llama
    base_url: http://localhost:8080/anthropic
    openai_tool_format: true   # ← new flag
```

When `openai_tool_format: true` is present, `api_mode` is forced to `"chat_completions"` in
the `AIAgent.__init__()` auto-detection block.

### 3.2 Refine Auto-Detection (Supplementary Fix)

Improve the `/anthropic` suffix detection to exclude URLs that also match a known local host
pattern. If `is_local_endpoint(base_url)` returns `True` **and** the URL ends with `/anthropic`,
emit a warning and fall back to `"chat_completions"` with guidance to set `openai_tool_format`
explicitly. This prevents silent misfires for local proxy setups.

**Logic change in `AIAgent.__init__()`** (lines 860–864 of `run_agent.py`):

```python
elif self._base_url_lower.rstrip("/").endswith("/anthropic"):
    if is_local_endpoint(self.base_url):
        # Local reverse proxy with /anthropic suffix — likely OpenAI wire format.
        # Warn and default to chat_completions; user can override with:
        #   custom_providers[...].openai_tool_format: true  (explicit OpenAI format)
        #   api_mode: anthropic_messages                    (explicit Anthropic format)
        logger.warning(
            "base_url %r ends with /anthropic but points to a local endpoint. "
            "Defaulting to chat_completions (OpenAI format). "
            "Set openai_tool_format: true in custom_providers to suppress this warning, "
            "or api_mode: anthropic_messages to force Anthropic format.",
            self.base_url,
        )
        self.api_mode = "chat_completions"
    else:
        self.api_mode = "anthropic_messages"
```

### 3.3 No Changes to `convert_messages_to_anthropic()` (Migration Safety)

The `convert_messages_to_anthropic()` function in `agent/anthropic_adapter.py` is correct for
all endpoints that truly speak Anthropic Messages API (Anthropic native, MiniMax, DashScope,
ZAI, Alibaba, Bedrock via the Anthropic SDK path). No changes are needed there.

The fix is entirely in `run_agent.py`'s `api_mode` routing logic and the config schema.

---

## 4. Migration Safety — No Breaking Changes to the Anthropic Path

- Anthropic native (`api.anthropic.com`) is auto-detected by hostname, not by URL suffix (line
  857–859). This detection runs **before** the `/anthropic` suffix check and is unaffected.
- Third-party Anthropic-compatible providers (MiniMax, DashScope, etc.) use non-local hostnames,
  so `is_local_endpoint()` returns `False` for them. The supplementary fix (3.2) leaves their
  auto-detection unchanged.
- Existing configs with `api_mode: anthropic_messages` (explicit) are unaffected — the explicit
  value is applied at line 842–843, before any auto-detection.
- The `openai_tool_format` flag defaults to `False` (absent), so existing configs need no changes.

---

## 5. Edge Cases

### 5.1 Parallel Tool Calls

When multiple tool calls are issued in one assistant turn, `run_agent.py` appends one
`{"role": "tool", "content": ..., "tool_call_id": tc.id}` message per call (parallel path:
lines 8049–8054; sequential path: lines 8409–8413). The `convert_messages_to_anthropic()`
function merges consecutive tool messages into a single `role: "user"` message containing a list
of `tool_result` blocks (lines 1089–1098 of `anthropic_adapter.py`).

For affected local endpoints, all parallel tool results land as separate `role: "tool"` messages
with distinct `tool_call_id` values. This is the correct OpenAI format. The fix preserves this:
in `chat_completions` mode, no conversion happens, so parallel results remain as separate
`role: "tool"` entries, which is what OpenAI-compatible backends expect.

For Anthropic endpoints (unaffected), the existing merging behavior is preserved.

### 5.2 Missing `tool_call_id`

If a tool result is missing `tool_call_id` (e.g., produced by a legacy code path or a plugin
that does not populate the field), `convert_messages_to_anthropic()` calls `_sanitize_tool_id()`
which returns `"tool_0"` as a fallback (line 1083). This fallback applies only to the Anthropic
path and is unaffected by the fix.

For the `chat_completions` path to local endpoints, a missing `tool_call_id` causes the
OpenAI-compatible server to fail to match the tool result to a pending `tool_call`. This is a
pre-existing issue unrelated to the role-conversion bug and is not addressed in this spec.

### 5.3 `/steer` Injection

The `_apply_pending_steer_to_tool_results()` method appends steer text to the last
`role: "tool"` message's content (line 3701). This runs after tool messages are appended to
`messages[]` in run_agent.py. Since the internal representation always uses `role: "tool"`,
steer injection is unaffected by whether the eventual API call uses Anthropic or OpenAI format —
the steer is appended in-memory before `_build_api_kwargs()` or `convert_messages_to_anthropic()`
is called. No change needed.

### 5.4 `_sanitize_api_messages()` Orphan Cleanup

`_sanitize_api_messages()` (lines 4154–4212) removes orphaned tool results (tool results with no
matching `tool_call_id` in any preceding assistant message). It operates on `role: "tool"`
messages, which is the canonical internal format. The fix does not affect this function.

### 5.5 Local Endpoint with Explicit `api_mode: anthropic_messages`

A user might legitimately run a local model behind LiteLLM's Anthropic proxy (which translates
Anthropic Messages API calls to OpenAI format internally). In this case the local endpoint truly
speaks Anthropic format — the user should keep `api_mode: anthropic_messages`. The supplementary
warning (3.2) fires but the user can suppress it by setting `openai_tool_format: false` explicitly
or adding the explicit `api_mode: anthropic_messages` config key.

---

## 6. Test Plan

### 6.1 Unit Tests — `anthropic_adapter.py`

These test that `convert_messages_to_anthropic()` produces `role: "user"` + `tool_result` for
tool messages, verifying the Anthropic path is unaffected.

- `test_tool_result_becomes_user_role_in_anthropic_format`: single tool result is emitted as
  `{"role": "user", "content": [{"type": "tool_result", ...}]}`
- `test_parallel_tool_results_merged_into_single_user_message`: two consecutive `role: "tool"`
  messages are merged into one `role: "user"` message with two `tool_result` blocks
- `test_missing_tool_call_id_uses_fallback`: `tool_call_id=None` → `tool_use_id="tool_0"`

### 6.2 Unit Tests — `api_mode` Routing in `run_agent.py` / `AIAgent.__init__()`

- `test_local_proxy_with_anthropic_suffix_defaults_to_chat_completions`: agent with
  `base_url="http://localhost:8080/anthropic"` gets `api_mode="chat_completions"` (supplementary
  fix 3.2) and emits a warning log
- `test_remote_anthropic_suffix_url_uses_anthropic_messages`: agent with
  `base_url="https://api.minimax.io/anthropic"` keeps `api_mode="anthropic_messages"`
- `test_explicit_anthropic_messages_overrides_local_detection`: agent with
  `base_url="http://localhost:8080/anthropic"` and explicit `api_mode="anthropic_messages"` keeps
  that mode without a warning
- `test_openai_tool_format_flag_forces_chat_completions`: agent with
  `base_url="http://localhost:8080/anthropic"` and `openai_tool_format=True` in custom_providers
  gets `api_mode="chat_completions"` without a warning

### 6.3 Integration Tests — Provider Path Round-Trip

- `test_local_chat_completions_tool_result_role_is_tool`: for `api_mode="chat_completions"`,
  `_build_api_kwargs()` passes messages through with `role: "tool"` intact
- `test_anthropic_messages_tool_result_role_is_user`: for `api_mode="anthropic_messages"`,
  `_build_api_kwargs()` → `build_anthropic_kwargs()` produces messages where tool results have
  `role: "user"` with `tool_result` content blocks
- `test_parallel_tool_calls_local_endpoint_preserves_individual_role_tool_messages`: two parallel
  tool results in `chat_completions` mode remain as two separate `role: "tool"` messages
- `test_parallel_tool_calls_anthropic_endpoint_merges_into_one_user_message`: two parallel tool
  results in `anthropic_messages` mode are merged into one `role: "user"` message

### 6.4 Regression Tests — Anthropic Native Unaffected

- `test_anthropic_native_api_mode_unchanged`: agent with `base_url="https://api.anthropic.com/v1"`
  keeps `api_mode="anthropic_messages"` and no warning is emitted
- `test_minimax_anthropic_compat_api_mode_unchanged`: agent with
  `base_url="https://api.minimax.io/anthropic"` keeps `api_mode="anthropic_messages"`
