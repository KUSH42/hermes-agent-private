# Bug: Context compressor mutates system prompt, destroying prefix cache coherence

## Summary

`agent/context_compressor.py` appends a compression note directly to the system message content in the messages list. This mutates what should be a stable system prompt, destroying prefix cache coherence on local inference servers (llama.cpp, vLLM) that match KV cache by exact byte prefix. Every compression cycle invalidates the entire KV cache for the session, eliminating the performance benefit of prefix caching.

## Root cause

```python
# agent/context_compressor.py
if i == 0 and msg.get("role") == "system":
    _compression_note = "[Note: Some earlier conversation turns have been summarised...]"
    msg["content"] = existing + "\n\n" + _compression_note
```

This modifies the system message in-place. On the next API call the system prompt differs from all prior turns — cache miss guaranteed.

## Affected providers

- llama.cpp (KV cache invalidated on prefix mismatch)
- vLLM (same)
- Anthropic (prompt cache miss, ~75% cost increase for cached turns post-compression)
- Any provider with prefix-based caching

## Impact

In long sessions where context compression fires (common on local models with small context windows), every compression permanently breaks prefix caching for the rest of the session. This:

1. Increases latency for every subsequent turn
2. Increases token cost on providers that charge for cache misses
3. Defeats the point of a stable system prompt

## Proposed fix

Do not mutate the system message. Instead, inject the compression note as a separate message after the system message — either a brief `role: "system"` continuation (where supported) or a short `role: "assistant"` acknowledgement:

```python
# Insert after position 0, don't mutate position 0
compression_msg = {
    "role": "system",
    "content": "[Note: Some earlier conversation turns have been summarised to save context.]"
}
compressed_messages.insert(1, compression_msg)
```

The original system message stays byte-for-byte identical across turns, preserving prefix cache hits.
