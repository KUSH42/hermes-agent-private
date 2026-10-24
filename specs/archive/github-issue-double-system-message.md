# Bug: Duplicate system message corrupts context for local models

> **Delivery note:** Ships as PR 2 of 3 for `fix/local-model-context-assembly`. Independent of PR 1 — can merge in either order, but PR1→PR2 recommended for cleaner test isolation.

## Summary

`run_agent.py` builds `api_messages` by iterating ALL entries in the internal `messages` list — including `messages[0]` which always has `role: "system"`. It then unconditionally prepends `effective_system` (from `_cached_system_prompt`) at position 0. The result is **two system messages on every single API call**, not just after compression.

For OpenAI-compatible local endpoints (llama.cpp, vLLM, Ollama), the duplicate is typically harmless functionally (first is used), but it wastes tokens and shifts the positions of all subsequent messages, breaking KV-cache prefix matching for the entire conversation.

For the **Anthropic API path** the impact is worse: `convert_messages_to_anthropic()` processes system messages via last-write-wins assignment. The contaminated `messages[0]` at index 1 overwrites the clean `effective_system` at index 0 — the Anthropic API receives the wrong (contaminated, post-compression) system prompt for the rest of the session.

## Affected providers

- **All providers** — the structural issue is universal; effects vary by provider
- llama.cpp / vLLM / Ollama — duplicate system message wastes tokens, breaks prefix cache
- Anthropic API — contaminated system prompt reaches API (last-write-wins in adapter), invalidating Anthropic prompt cache
- OpenAI — typically silently uses first system message; second wastes token budget

## Root cause

Two code paths in `run_agent.py` have this bug:
- **Main agent loop** (~line 9107): the per-turn API call path
- **Summary/compaction path** (~line 8474): the API call used by the context compressor to generate summaries

Both paths iterate ALL entries in the `messages` list — including `messages[0]` (always `role: "system"`) — without filtering, then unconditionally prepend `effective_system`. Both must be fixed.

Canonical example from the main loop (`run_agent.py` ~line 9107):

```python
api_messages = []
for idx, msg in enumerate(messages):   # iterates ALL messages, including messages[0] (system)
    api_msg = msg.copy()
    ...
    api_messages.append(api_msg)

if effective_system:
    api_messages = [{"role": "system", "content": effective_system}] + api_messages
    #               ↑ clean system prepended at index 0
    #                              messages[0] (system) is now at index 1
```

The `messages` list always starts with `messages[0] = {"role": "system", "content": ...}`. It is never filtered before being fed into the `api_messages` loop. The effective_system prepend adds a second copy. This happens on every turn.

The issue is structural: `messages[0]` is a historical artifact (the session's original system prompt written into the conversation history). The live, canonical system prompt is `_cached_system_prompt` (materialized as `effective_system`). Both end up in `api_messages`.

## Steps to reproduce

1. Use any endpoint (local or cloud)
2. Inspect outgoing API payload on any turn after session start
3. Count system messages — there will always be two

## Expected behavior

Exactly one system message in `api_messages`, always at position 0, always equal to `effective_system`.

## Proposed fix

**Filter `role: "system"` entries from the messages loop** when building `api_messages`. The system prompt is always provided via the `effective_system` prepend — the copy in `messages[0]` is redundant and always stale relative to `_cached_system_prompt`.

```python
api_messages = []
for idx, msg in enumerate(messages):
    if msg.get("role") == "system":
        continue   # system is provided via effective_system prepend below
    api_msg = msg.copy()
    ...
    api_messages.append(api_msg)

if effective_system:
    api_messages = [{"role": "system", "content": effective_system}] + api_messages
```

**Why not "check and overwrite" the existing entry:** The check-and-overwrite approach (`if api_messages[0]["role"] == "system": api_messages[0]["content"] = effective_system`) is brittle — it assumes index 0 contains the system entry after the loop, which changes if messages[0] is non-system. It also silently drops the old content without logging. Filtering at source is explicit and correct.

**Why not merge:** The system message in `messages[0]` is always a subset of or equal to `effective_system` (which is freshly rebuilt after every compression). There is nothing to merge — the effective_system is the canonical and complete system prompt.

## Edge cases

- **No system message in messages:** If `messages[0]` does not have `role: "system"` (unusual), the filter is a no-op and the prepend path handles the system message normally.
- **Multiple system messages in messages list:** The filter removes all of them, leaving only the clean effective_system prepend.
- **`effective_system` is empty:** No system message is prepended. This is unchanged from current behaviour.

## Files affected

| File | Change |
|---|---|
| `run_agent.py` (main agent loop ~line 9107) | Filter `role == "system"` from messages loop before building `api_messages` |
| `run_agent.py` (summary/compaction path ~line 8474) | Same filter — this path also iterates `messages` and prepends system at ~line 8487 |
| `tests/test_run_agent.py` or `tests/test_context_assembly.py` | Assert `api_messages` contains exactly one system message; assert it equals `effective_system` |
