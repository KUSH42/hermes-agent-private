# Bug: Tool results use wrong role for Anthropic-compatible local endpoints

> **Delivery note:** Ships as PR 3 of 3 for `fix/local-model-context-assembly`. Lower priority than PR 1 and PR 2 — scoped to a specific endpoint configuration.

## Summary

`agent/anthropic_adapter.py` wraps tool results as `role: "user"` messages (Anthropic API format). This is correct for the native Anthropic API but breaks models running behind **Anthropic-compatible local endpoints** (e.g. LM Studio with Anthropic API emulation, custom proxies with `api_mode = "anthropic_messages"`). These local backends receive the Anthropic message format but their underlying models were fine-tuned on the OpenAI tool-calling convention (`role: "tool"` + `tool_call_id`). The mismatch degrades multi-step tool use, especially on smaller models.

## Scope clarification

**Not affected:** Standard OpenAI-compatible local endpoints (llama.cpp default, vLLM, Ollama with OpenAI path). For those, the internal message format already uses `role: "tool"` (verified in `_sanitize_api_messages` and the stub injection code in `run_agent.py`). Tool results pass through correctly without adapter conversion.

**Affected:** Local endpoints configured with `api_mode = "anthropic_messages"` — where Hermes routes through `convert_messages_to_anthropic()` even though the backend is a locally-running model. In this configuration, tool results are converted from `role: "tool"` → `role: "user"` wrapping the Anthropic `tool_result` block. The local model never trained on this format.

## Root cause

`agent/anthropic_adapter.py` lines 1076–1098:

```python
if role == "tool":
    tool_result = {
        "type": "tool_result",
        "tool_use_id": _sanitize_tool_id(m.get("tool_call_id", "")),
        "content": result_content,
    }
    ...
    result.append({"role": "user", "content": [tool_result]})   # always user-wrapped
```

This conversion runs unconditionally whenever `convert_messages_to_anthropic()` is called — i.e. on every request in `api_mode = "anthropic_messages"`. There is no check for whether the endpoint is a native Anthropic server or a local model behind an Anthropic-compatible proxy.

## Affected providers

- Local endpoints with `api_mode = "anthropic_messages"` pointing at Llama/Qwen/Mistral models
- Any Anthropic-API proxy backed by a model fine-tuned on OpenAI tool format

Native Anthropic API (`api.anthropic.com`) is **not** affected — this conversion is required and correct for that target.

## Impact

- Local model receives `{"role": "user", "content": [{"type": "tool_result", ...}]}` instead of `{"role": "tool", "tool_call_id": "...", "content": "..."}`
- Breaks the `assistant (tool_call) → tool (result) → assistant` turn pattern the model was trained on
- Most pronounced on 7B–14B models doing multi-step agentic tasks

## Proposed fix

Detect whether the target is native Anthropic vs. a local Anthropic-compatible proxy. If local, emit `role: "tool"` with `tool_call_id` instead of the user-wrapped Anthropic format.

Detection mechanism: pass `is_local` into `convert_messages_to_anthropic()`. `is_local_endpoint(base_url)` is defined in `agent/model_metadata.py:283` and is already imported in `run_agent.py` (line 95).

```python
# anthropic_adapter.py
def convert_messages_to_anthropic(messages, base_url=None, is_local=False):
    ...
    if role == "tool":
        if is_local:
            # OpenAI-compatible format for locally-running models
            result.append({
                "role": "tool",
                "tool_call_id": m.get("tool_call_id", ""),
                "content": result_content,
            })
        else:
            # Native Anthropic API format
            tool_result = {
                "type": "tool_result",
                "tool_use_id": _sanitize_tool_id(m.get("tool_call_id", "")),
                "content": result_content,
            }
            ...
            result.append({"role": "user", "content": [tool_result]})
        continue
```

Call chain: `run_agent.py:_build_api_kwargs` (~line 6716) → `anthropic_adapter.build_kwargs` → `convert_messages_to_anthropic` (anthropic_adapter.py:1328). Add `is_local=is_local_endpoint(self.base_url)` at the `build_kwargs` call in `_build_api_kwargs`, thread it through `build_kwargs`'s signature, then pass it to `convert_messages_to_anthropic` at line 1328.

## Edge cases

- **Consecutive tool results on local path:** The merging logic (consecutive tool results folded into one user message) applies only for the Anthropic native path. On the local path each `role: "tool"` message is discrete.
- **`tool_call_id` field:** Already present on internal messages (confirmed via `_sanitize_api_messages` referencing `m.get("tool_call_id")`). No field mapping needed.
- **Anthropic path unaffected:** The `is_local=False` branch preserves all existing behaviour exactly.

## Files affected

| File | Change |
|---|---|
| `agent/anthropic_adapter.py` | Add `is_local` param to `convert_messages_to_anthropic()`; branch tool-result format on this flag |
| `run_agent.py` | Pass `is_local=is_local_endpoint(self.base_url)` at the `convert_messages_to_anthropic` call site |
| `tests/test_anthropic_adapter.py` | Test local vs. native tool result format; confirm Anthropic path unchanged |
