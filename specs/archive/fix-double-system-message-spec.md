# Fix Spec: Double System Message on Local Models

**Branch:** `fix/local-model-context-assembly`  
**Date:** 2026-04-21  
**Status:** Draft

---

## 1. Bug Summary

`run_agent.py` unconditionally prepends a `{"role": "system", ...}` message to
`api_messages` at every API-call site. If `api_messages` already contains a
system-role message at index 0 (from context compressor output that preserved the
original system turn, or from a session history re-loaded into `messages`), the
prepend produces two consecutive system messages.

Local model servers (llama.cpp, vLLM, Ollama running Llama / Qwen / Mistral
families) only support a single system message. Behaviour on receiving a second
one varies by server and model:

- **Silent drop** – the second system message is discarded; the agent
  appears to have lost instructions.
- **Parse error / 400** – some strict servers return HTTP 400 or a malformed
  JSON error, aborting the turn.
- **Unexpected context** – some models treat the second system turn as a user
  turn, corrupting the role alternation invariant and producing incoherent
  responses.

---

## 2. Root Cause

### 2.1 The three unconditional prepend sites

`run_agent.py` contains three code paths that prepend a system message:

**Site A — main conversation loop (line 9167):**
```python
effective_system = active_system_prompt or ""
if self.ephemeral_system_prompt:
    effective_system = (effective_system + "\n\n" + self.ephemeral_system_prompt).strip()
if effective_system:
    api_messages = [{"role": "system", "content": effective_system}] + api_messages
```

**Site B — `_request_summary_response` (line 8487):**
```python
effective_system = self._cached_system_prompt or ""
if self.ephemeral_system_prompt:
    effective_system = (effective_system + "\n\n" + self.ephemeral_system_prompt).strip()
if effective_system:
    api_messages = [{"role": "system", "content": effective_system}] + api_messages
```

**Site C — `flush_memories` (line 7393):**
```python
if self._cached_system_prompt:
    api_messages = [{"role": "system", "content": self._cached_system_prompt}] + api_messages
```

None of these sites check whether `api_messages` already starts with a system
message before prepending.

### 2.2 How `api_messages` can already contain a system message

The `messages` list (the internal conversation history) is populated from
`conversation_history` passed in by callers. This list can contain a system
message at index 0 in two scenarios:

**Scenario 1 — Context compressor preserves the original system turn.**
`context_compressor.compress()` copies the first `protect_first_n` messages
verbatim into the compressed output. If the original `messages` list included a
system message at index 0 (which happens when an older code path or an external
caller includes the system prompt in the history), the system message survives
compression. The compressed list is then assigned back to `messages`:

```python
messages, active_system_prompt = self._compress_context(...)
```

When the main loop then iterates `messages` to build `api_messages`, that system
message is copied into `api_messages[0]`. The unconditional prepend at Site A
then adds a second one.

Concretely, `compress()` has this guard at Phase 4:
```python
for i in range(compress_start):
    msg = messages[i].copy()
    if i == 0 and msg.get("role") == "system":
        # appends a compression note to the EXISTING system message
        msg["content"] = existing + "\n\n" + _compression_note
    compressed.append(msg)
```
This code **appends a note to the system message and keeps it in the compressed
list**, so the system-role message at index 0 is always preserved by the
compressor when present.

**Scenario 2 — Session continuation via `conversation_history`.**
External callers (e.g. the Hermes gateway, which creates a fresh `AIAgent` per
request) may pass a `conversation_history` that includes the system message as
the first element. This is plausible when history is reconstructed from the
session DB or from a serialised trajectory that stored the system turn.

In both scenarios, after `api_messages` is built from `messages`, the system
message is already at index 0. The unconditional prepend then creates a
`[system, system, user, ...]` sequence.

### 2.3 Why `_sanitize_api_messages` does not catch this

`_sanitize_api_messages` (line 4154) only handles orphaned `tool_call` /
`tool_result` pairs and invalid-role messages. It does not deduplicate or merge
consecutive system messages.

### 2.4 Why cloud providers are not affected

Cloud providers (Anthropic, OpenRouter, OpenAI) accept or silently normalise
multiple system messages. The Anthropic native API (`api_mode == "anthropic_messages"`)
uses a separate `system` parameter rather than injecting a system turn, so the
duplication never reaches the wire for that path. The `codex_responses` path
explicitly strips the first system message and moves it to the `instructions`
field. Only the plain OpenAI-compatible chat-completions path sends raw
`api_messages` verbatim, which is the path used by all local servers.

---

## 3. When It Triggers

The double-system-message condition is present whenever **all** of the following
are true:

1. The endpoint is a local server (llama.cpp, vLLM, Ollama) using the
   OpenAI-compatible chat-completions path.
2. The `messages` list (internal history) contains a system-role entry at
   index 0 — either from a previous compression pass preserving the head, or
   from a `conversation_history` that included the system turn.
3. `active_system_prompt` / `self._cached_system_prompt` is non-empty (almost
   always true after the first turn).

In practice, this triggers reliably on the **second and subsequent context
compression events** in a long local-model session, because by then the
compressed message list always retains the original system turn at position 0.

---

## 4. Proposed Fix

### 4.1 Core fix: strip existing system message from `api_messages` before prepend

At each of the three prepend sites, add a guard that removes any system-role
message already present at index 0 of `api_messages` before prepending the
authoritative `effective_system` value:

```python
# Strip any system message that survived from internal history
# so we do not send two system messages to local model servers.
if api_messages and api_messages[0].get("role") == "system":
    api_messages = api_messages[1:]

if effective_system:
    api_messages = [{"role": "system", "content": effective_system}] + api_messages
```

The stripped content is **not lost** — the authoritative `effective_system`
(built from `active_system_prompt` + `ephemeral_system_prompt`) is the correct
source of truth. The system content that was preserved in-band by the compressor
(with the compression note appended) is an artefact; the note itself should be
part of `effective_system` if it needs to survive, not duplicated in the message
list. See §4.2 for the compressor-side companion fix.

Apply this guard at all three sites (A, B, C) in the same manner.

### 4.2 Companion fix: stop storing system message in compressed output

`context_compressor.compress()` should not include the system-role message in
the returned compressed list, because `run_agent.py` rebuilds the system prompt
separately via `_build_system_prompt` after every compression event and stores
it in `active_system_prompt`. The compression note (about earlier turns being
compacted) should instead be appended to the system prompt by `_compress_context`
or `_build_system_prompt`, not embedded in the in-band message list.

Concretely, in `compress()` Phase 4:
- If `messages[0]` has `role == "system"`, skip it when populating `compressed`
  (do not call `compressed.append(msg)` for `i == 0` when it is a system turn).
- Pass the compression note out-of-band (e.g. return it alongside the compressed
  list, or append it to the `system_message` argument inside `_compress_context`
  before calling `_build_system_prompt`).

This is the cleaner long-term fix. The core fix in §4.1 is the safety net.

### 4.3 Fix ordering

Implement in this order:

1. **Core guard (§4.1)** at all three prepend sites — immediate safety net.
2. **Compressor companion (§4.2)** — removes the root cause of why the system
   message ends up in `messages` in the first place.

Both should land in the same PR so they are tested together.

---

## 5. Edge Cases

| Scenario | Expected behaviour after fix |
|---|---|
| No system message anywhere (`effective_system` empty, `messages` has no system turn) | No change — prepend guard skips both the strip and the prepend. |
| System message only from `effective_system`, not in `messages` | Strip guard is a no-op; prepend adds it normally. |
| System message only in `messages[0]`, `effective_system` empty | Strip guard removes it; prepend skips (empty). Net result: no system message. Correct — if there is no system prompt, none should be sent. |
| System message in both (the bug case) | Strip guard removes the one from `messages`; prepend adds the authoritative one. Result: exactly one system message. |
| Two system messages both in `messages` (e.g. a corrupted history) | Only the first one is stripped by the guard. The second is still present but is not at index 0 after prepend. The `_sanitize_api_messages` function does not handle this; a separate deduplication pass would be needed. This is an unusual case not covered by this spec. |
| `ephemeral_system_prompt` is set | Merged into `effective_system` before the prepend (existing logic). The guard fires on any pre-existing system turn in `api_messages`, then the merged prompt is prepended. No change to ephemeral logic. |
| `compress()` called with `protect_first_n == 0` | No system message in head region regardless. Guard is a no-op for this case. |
| Anthropic native API (`api_mode == "anthropic_messages"`) | The prepend sites at lines 8487 and 9167 are reached before `_build_api_kwargs` diverges to the Anthropic path. The guard is harmless here — Anthropic messages are then re-processed by `_prepare_anthropic_messages_for_api` which moves the system turn to the `system` parameter anyway. |
| Codex Responses API (`api_mode == "codex_responses"`) | `_build_api_kwargs` already strips `api_messages[0]` if it is a system turn and moves it to `instructions`. The guard at the prepend site is redundant but harmless. |
| Session continuation where `conversation_history` contains a system turn | The strip guard in the main loop (Site A) handles this transparently. |

---

## 6. Provider Compatibility Notes

### Local models

- **llama.cpp** (`/v1/chat/completions`): Only one system message is supported.
  A second is either silently dropped (older builds) or triggers a parse error.
- **vLLM**: Behaviour depends on the chat template. Most Jinja2 templates
  (`Llama-3`, `Qwen2`, `Mistral`) only render the first system message; others
  raise `ValueError: Conversation roles must alternate`.
- **Ollama**: Uses the upstream model's chat template. Llama 3 / Qwen 2.5 /
  Mistral templates all enforce single-system semantics. A second system message
  typically results in the model prepending "system:" to its response, corrupting
  output.
- **LM Studio**: Same as llama.cpp — wraps it internally.

### Cloud providers (for reference, not affected by this bug)

- **OpenAI**: Accepts multiple system messages but only the first is guaranteed
  to be respected.
- **Anthropic native API**: Uses a dedicated `system` parameter, not in-band
  messages. The double-prepend bug never reaches the wire.
- **OpenRouter**: Passes messages to the upstream provider. Behaviour inherits
  the upstream model's constraints.

---

## 7. Tests

### Unit tests (`tests/test_double_system_message.py`)

1. **Guard fires when `messages` contains a system turn.**
   Build `api_messages = [{"role": "system", "content": "old"}, {"role": "user", "content": "hi"}]`.
   Apply the guard + prepend with `effective_system = "new"`.
   Assert result is `[{"role": "system", "content": "new"}, {"role": "user", "content": "hi"}]`.

2. **Guard is no-op when `messages` has no system turn.**
   Build `api_messages = [{"role": "user", "content": "hi"}]`.
   Apply the guard + prepend with `effective_system = "sys"`.
   Assert result is `[{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]`.

3. **Guard + prepend both skipped when `effective_system` empty and no system in `messages`.**
   Build `api_messages = [{"role": "user", "content": "hi"}]`.
   Apply guard + prepend with `effective_system = ""`.
   Assert result is `[{"role": "user", "content": "hi"}]` (unchanged).

4. **Guard strips system, prepend skipped when `effective_system` empty.**
   Build `api_messages = [{"role": "system", "content": "old"}, {"role": "user", "content": "hi"}]`.
   Apply guard + prepend with `effective_system = ""`.
   Assert result is `[{"role": "user", "content": "hi"}]`.

5. **Compressor output does not include system message.**
   Feed `compress()` a message list whose first entry is `{"role": "system", ...}`.
   Assert the returned compressed list has no entry with `role == "system"`.

6. **End-to-end: post-compression API call produces single system message.**
   Mock a local-endpoint session that triggers compression.
   Assert the `messages` kwarg passed to the OpenAI client has exactly one entry
   with `role == "system"` and it is at index 0.

7. **`flush_memories` produces single system message (Site C guard).**
   Provide `api_messages` with a system message at index 0 and a non-empty
   `_cached_system_prompt`. Assert the final `api_messages` passed to the LLM
   has exactly one system message.

8. **`_request_summary_response` produces single system message (Site B guard).**
   Same as above for the summary path.

### Integration / smoke test

Run a local llama.cpp or Ollama session with context compression enabled and
confirm no HTTP 400 or role-alternation errors appear after the first compression
event. (Manual validation; can be added as a CI-skipped integration test with a
`HERMES_INTEGRATION_LOCAL_URL` env gate.)

---

## 8. Files Changed

| File | Change |
|---|---|
| `run_agent.py` | Add strip guard before each of the three prepend sites (lines 7393, 8487, 9167) |
| `agent/context_compressor.py` | Skip system-role message when building `compressed` list in `compress()` Phase 4; pass compression note out-of-band |
| `tests/test_double_system_message.py` | New file — 8 unit tests as above |
