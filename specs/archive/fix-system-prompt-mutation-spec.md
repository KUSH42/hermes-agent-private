# Fix Spec: System Prompt Mutated During Compression

**Branch:** `fix/local-model-context-assembly`  
**Files to change:** `agent/context_compressor.py`, `run_agent.py`  
**Status:** Verified against source — ready to implement

> **Delivery note:** This fix ships as its own standalone PR (PR 1 of 3 for this branch).

---

## 1. Root Cause

In `ContextCompressor.compress()` (lines 1143–1151 of `context_compressor.py`), when assembling the compressed message list the code iterates over the head messages and, for the first message with `role == "system"`, appends a `_compression_note` string directly to `msg["content"]`:

```python
# Phase 4: Assemble compressed message list
compressed = []
for i in range(compress_start):
    msg = messages[i].copy()          # shallow copy of the dict
    if i == 0 and msg.get("role") == "system":
        existing = msg.get("content") or ""
        _compression_note = "[Note: Some earlier conversation turns have been ...]"
        if _compression_note not in existing:
            msg["content"] = existing + "\n\n" + _compression_note
    compressed.append(msg)
```

The critical flaw is that `messages[i].copy()` is a **shallow copy** of the dict. The dict's string value at `"content"` is immutable in Python, so `msg["content"] = existing + "\n\n" + _compression_note` does not mutate the original string — but the function receives `messages` as a list that is the **live conversation history held by the caller** (`run_agent.py`). Because `compress()` is passed the live list, and because subsequent calls to `compress()` are fed the same growing history, the compressed head that gets appended to `compressed` at compression N is then itself part of `messages` at compression N+1. The mutation of `msg["content"]` in the local `compressed` list is fine in isolation, but the `compressed` list is **returned and replaces the caller's `messages`**. Therefore the system message that the agent uses for all subsequent API calls will have the compression note appended.

More precisely:

1. `_compress_context()` in `run_agent.py` calls `self.context_compressor.compress(messages, ...)`.
2. `compress()` returns the mutated list as `compressed`.
3. `_compress_context()` returns `(compressed, new_system_prompt)`.
4. The caller assigns `messages = compressed`.
5. **`messages[0]` is now the system message with the note appended.**
6. On every subsequent API call, `messages[0]["content"]` is the altered system prompt — not the original one cached in `self._cached_system_prompt`.
7. After a second compression, the note check `if _compression_note not in existing` passes again on the already-mutated copy, so a **second copy of the note is NOT appended** (the guard catches it) — but the damage from the first compression persists.

---

## 2. Exactly What Gets Mutated and When

| Point in time | State of system message content |
|---|---|
| Session start | `<original system prompt>` |
| First compression | `<original system prompt>\n\n[Note: Some earlier ...]` |
| Second compression | Same as after first (guard prevents double-append) |
| Third compression | Same |

The mutation happens inside `compress()` at `msg["content"] = existing + "\n\n" + _compression_note`, where `msg` is a shallow-copy dict that ends up in the returned `compressed` list. The returned list replaces the caller's live `messages`, so the contaminated system message persists for all future turns.

---

## 3. Why This Breaks Prefix-Cache Coherence

Local inference servers (llama.cpp, vLLM, SGLang, etc.) implement KV-cache prefix matching by exact byte sequence. The system message is always position 0 in the token stream — it anchors the entire prefix cache. When the system message content changes (even by one character), the prefix no longer matches, and **the entire KV cache for the session is invalidated**. On long sessions with large system prompts this means:

- Every compression forces a full cache cold-start on the next request.
- Prompt processing time spikes (can be 5–30 s on large contexts).
- Cache hit rate drops to 0% for the rest of the session, eliminating the primary latency benefit of prefix caching.

Cloud providers (Anthropic, OpenAI) with their own prefix-caching infrastructure are similarly affected: Anthropic's prompt caching explicitly requires the system prompt to be byte-identical across turns to earn cache hits.

---

## 4. The Current (Broken) Flow

```
run_agent.py: _compress_context()
  → context_compressor.compress(messages)        # receives live list
      → assembles compressed[]
      → messages[0].copy() → msg                 # shallow copy
      → msg["content"] += "\n\n<note>"           # new content string on copy
      → compressed[0] = msg                      # copy ends up in output
  → returns (compressed, new_system_prompt)      # caller's messages = compressed
  → _invalidate_system_prompt()
  → _build_system_prompt()                       # rebuilds from disk
  → self._cached_system_prompt = new_system_prompt   # clean rebuild

Per-turn API call path (run_agent.py ~line 9106):
  api_messages = []
  for msg in messages:           # iterates ALL of messages, incl. messages[0]
      api_msg = msg.copy()
      ... strip internal fields ...
      api_messages.append(api_msg)   # messages[0] (contaminated) → api_messages[0]

  effective_system = active_system_prompt or ""   # clean _cached_system_prompt
  api_messages = [{"role": "system", "content": effective_system}] + api_messages
  # ↑ PREPEND: clean system prompt at index 0
  # ↑ contaminated messages[0] is now at api_messages[1]
```

The main conversation loop iterates over **all** of `messages` (including `messages[0]` with `role == "system"`) without stripping the system message first, then unconditionally prepends `effective_system` (the clean `_cached_system_prompt`). The result is that every API call after the first compression sends **two system messages**:

- `api_messages[0]`: clean system prompt from `_cached_system_prompt`  
- `api_messages[1]`: contaminated copy of `messages[0]` (original + appended note)

Effects:
- **Token cost:** Both system messages are tokenized and billed. The appended note adds ~50 tokens on every request for the rest of the session.
- **KV-cache incoherence:** Local inference servers match the cache prefix starting from the first token. Even if the provider uses only the first system message, `api_messages[1]` adds tokens immediately after `api_messages[0]`, shifting the position of all subsequent messages and breaking the prefix cache for everything that follows.
- **Provider behaviour with multiple system messages:** Anthropic's API rejects or ignores second system messages; OpenAI's API (and most compatible endpoints) silently concatenates or uses only the first. Either way, the user intent is not served.

---

## 5. Proposed Fix

### Option A (Recommended): Inject compression note as a standalone `system`-role message at position 1

Instead of mutating the system message at index 0, insert a new message with `role: "system"` immediately after it at index 1 (or as a `user` message if the provider does not support multiple system messages):

```python
# Phase 4: Assemble compressed message list
compressed = []
_compression_note_injected = False
for i in range(compress_start):
    msg = messages[i].copy()
    compressed.append(msg)
    # Inject compression note as a separate message after the system prompt,
    # NOT by mutating the system prompt itself. This preserves the byte-exact
    # system prompt required for KV-cache prefix coherence on local inference
    # servers (llama.cpp, vLLM) and cloud prefix caching (Anthropic, OpenAI).
    if i == 0 and msg.get("role") == "system" and not _compression_note_injected:
        _compression_note = (
            "[Note: Some earlier conversation turns have been compacted into a "
            "handoff summary to preserve context space. The current session state "
            "may still reflect earlier work, so build on that summary and state "
            "rather than re-doing work.]"
        )
        compressed.append({"role": "user", "content": _compression_note})
        _compression_note_injected = True
```

**Why `user` role (not `system`):** Many local inference servers and providers only support a single system message at position 0. Inserting a second `system` message will cause API errors on those backends. A `user` message is universally accepted. The note is framed as informational context, not an instruction, so user-role framing is semantically appropriate.

**Why position 1 (immediately after system):** The note should appear before any conversation history. Position 1 ensures the model sees it as background context before any turn content.

### Option B (Minimal): Strip the compression note injection entirely

If the compression note is considered redundant (the summary itself already explains that context was compacted, via `SUMMARY_PREFIX`), the simplest fix is to **remove the mutation entirely**:

```python
for i in range(compress_start):
    msg = messages[i].copy()
    # No system-prompt mutation — compression context is carried by
    # the summary message inserted below (SUMMARY_PREFIX already
    # informs the model that earlier turns were compacted).
    compressed.append(msg)
```

This is safe because `SUMMARY_PREFIX` already contains:
> "[CONTEXT COMPACTION — REFERENCE ONLY] Earlier turns were compacted into the summary below..."

The compression note in `_compression_note` is partially redundant with this. Removing it is the safest approach for prefix-cache stability.

### Recommendation

Use **Option A** for the first compression event and **skip** injection on subsequent compressions (the `_compression_note_injected` guard is session-scoped, not just per-call). If the note's value is considered low relative to the cache coherence cost, prefer **Option B**.

---

## 6. Cache Coherence After the Fix

With Option A or B applied:

- `messages[0]["content"]` is identical to `self._cached_system_prompt` across all turns and all compressions.
- Local inference servers receive the same byte sequence at position 0 on every request after compression, allowing the KV cache to remain warm.
- The compression note (Option A) or the SUMMARY_PREFIX itself (Option B) still informs the model that context was compacted — the model is never silently surprised.

---

## 7. Edge Cases

### 7.1 Multiple Compressions

With the current (broken) code, the guard `if _compression_note not in existing` prevents the note from being appended a second time, but the mutation from the first compression is already in `messages[0]["content"]`. With the fix, position 0 is never touched, so multiple compressions are safe regardless.

If using Option A: a `_compression_note_injected` flag must be tracked per call to `compress()`, not as instance state, so that a second compression does **not** insert a second standalone note message (it would pile up between the system message and the summary).

Suggested implementation: check if the second message already has the compression note text before inserting:

```python
if (
    i == 0
    and msg.get("role") == "system"
    and (len(compressed) < 2 or compressed[-1].get("content") != _compression_note)
):
    compressed.append({"role": "user", "content": _compression_note})
```

### 7.2 Sessions With No System Message

If `messages[0]` does not have `role == "system"` (edge case: some providers allow no system message), the injection at position 1 would still work — the note would be inserted as the second message regardless. The guard `if msg.get("role") == "system"` already handles this correctly; no change needed.

### 7.3 The `_compress_context` Rebuilds `_cached_system_prompt`

After `compress()` returns, `_compress_context()` calls `_invalidate_system_prompt()` then `_build_system_prompt()`. This rebuild will produce a clean system prompt. But if the API call path uses `messages[0]` from the compressed list rather than `self._cached_system_prompt`, the mutation still propagates. The fix in `compress()` is necessary regardless of how `_cached_system_prompt` is handled.

### 7.4 Call-Site Audit — Does the contaminated `messages[0]` Reach the API? ✅ RESOLVED

**Confirmed: yes, and the impact is worse than initially assumed.**

The api_messages build loop at `run_agent.py:9107` iterates ALL messages unconditionally, including `messages[0]` with `role == "system"`. No filtering occurs before the `effective_system` prepend. The final `api_messages` list always contains:

- `api_messages[0]` — clean `effective_system` (from `_cached_system_prompt`, prepended at line 9167)
- `api_messages[1]` — contaminated `messages[0]` (original + appended note, from the loop)

**For Anthropic API path (`api_mode == "anthropic_messages"`):**  
`convert_messages_to_anthropic()` in `anthropic_adapter.py` extracts role:system messages via a simple assignment loop (`system = content`). Last-write wins. Because the contaminated copy is at index 1 (after the clean prepend at index 0), it is processed second and **overwrites the clean effective_system**. The Anthropic API therefore receives the contaminated prompt — the compression note ends up in the system prompt for the rest of the session, invalidating Anthropic's prompt cache as well as local prefix caches.

**For generic OpenAI-compatible path (local llama.cpp, vLLM, Ollama):**  
Both system messages are sent as-is. The provider typically uses only the first one (the clean effective_system at index 0), so the functional content is correct — but `api_messages[1]` (contaminated) occupies tokens and shifts the positions of all subsequent messages, breaking prefix cache for everything that follows.

**Consequence for the fix:** The compressor-only fix (Option A or B in Section 5) is necessary but not sufficient. Even with the compressor fixed, `messages[0]` (always present in the messages list as a `role: "system"` entry) will still appear twice in `api_messages` on every turn — once from the loop and once from the prepend. The structural double-system-message issue must also be addressed in `run_agent.py` (see companion fix in `github-issue-double-system-message.md`).

**Recommended combined fix:**
1. `context_compressor.py` — Option A or B: stop mutating the system message content (this spec)
2. `run_agent.py` — skip `role == "system"` entries when building `api_messages` from the `messages` loop, since the system is always provided via the `effective_system` prepend (companion spec)

### 7.5 The `_invalidate_system_prompt` / `_build_system_prompt` Cycle

After compression, `_build_system_prompt()` reads memory from disk and reconstructs the system prompt. This is intentional (new memories written by the model before compression are loaded). The rebuilt prompt is stored in `self._cached_system_prompt` and in SQLite. This path is unaffected by the bug fix — it operates on a separate string, not on `messages[0]`.

---

## 8. Tests to Write

### 8.1 Core Bug — System Prompt Not Mutated After Compression

```python
def test_compress_does_not_mutate_system_prompt():
    """compress() must not alter the content of messages[0] (system role)."""
    original_content = "You are a helpful assistant."
    messages = [
        {"role": "system", "content": original_content},
        # ... enough messages to trigger compression ...
    ]
    compressor = ContextCompressor(model="test-model", quiet_mode=True)
    result = compressor.compress(messages)
    
    assert result[0]["content"] == original_content, (
        "compress() must not append _compression_note to system message"
    )
    # Original list should also be untouched
    assert messages[0]["content"] == original_content
```

### 8.2 Compression Note Injected as Separate Message (Option A)

```python
def test_compress_injects_note_as_separate_message():
    """After compression, a standalone note message must appear after the
    system message, not appended to it."""
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        # ... enough messages ...
    ]
    compressor = ContextCompressor(model="test-model", quiet_mode=True)
    result = compressor.compress(messages)
    
    assert result[0]["role"] == "system"
    assert result[0]["content"] == "You are a helpful assistant."
    # The note should be a separate message
    note_msgs = [m for m in result if "compacted" in m.get("content", "").lower()
                 and m["role"] != "system"]
    assert len(note_msgs) >= 1
```

### 8.3 Multiple Compressions — Note Not Duplicated

```python
def test_multiple_compressions_do_not_duplicate_note():
    """Repeated compress() calls must not insert duplicate note messages."""
    messages = build_long_conversation(n_turns=50)
    compressor = ContextCompressor(model="test-model", quiet_mode=True)
    
    result1 = compressor.compress(messages)
    result2 = compressor.compress(result1)
    
    note_count = sum(
        1 for m in result2
        if "compacted" in m.get("content", "").lower() and m["role"] != "system"
    )
    assert note_count <= 1, f"Expected at most 1 note message, got {note_count}"
```

### 8.4 KV Cache Stability — System Prompt Byte Identity

```python
def test_system_prompt_byte_identity_across_compressions():
    """messages[0]['content'] must be byte-identical before and after compression."""
    original = "You are a helpful assistant. " * 100  # large system prompt
    messages = [{"role": "system", "content": original}] + build_long_conversation(30)
    compressor = ContextCompressor(model="test-model", quiet_mode=True)
    
    result = compressor.compress(messages)
    assert result[0]["content"] == original
    
    result2 = compressor.compress(result)
    assert result2[0]["content"] == original
```

### 8.5 Model Still Receives Compression Context

```python
def test_model_receives_compression_context_after_fix():
    """After the fix, the model must still see information that compression
    occurred — via SUMMARY_PREFIX or standalone note message."""
    messages = build_long_conversation(n_turns=40)
    compressor = ContextCompressor(model="test-model", quiet_mode=True)
    result = compressor.compress(messages)
    
    all_content = " ".join(m.get("content", "") for m in result if isinstance(m.get("content"), str))
    assert "compacted" in all_content.lower() or "summary" in all_content.lower(), (
        "Model must receive some indication that context was compressed"
    )
```

### 8.6 No System-Prompt Message Variant

```python
def test_compress_works_without_system_message():
    """compress() must not crash or inject at wrong position when
    messages[0] is not a system message."""
    messages = build_long_conversation(n_turns=30)  # no system message
    compressor = ContextCompressor(model="test-model", quiet_mode=True)
    result = compressor.compress(messages)
    # Should not raise; result[0] should not be a spurious system message
    assert result[0]["role"] != "system" or "You are" in result[0].get("content", "")
```

---

## 9. Files Affected

| File | Change |
|---|---|
| `agent/context_compressor.py` | Remove mutation in `compress()` lines 1146–1150; replace with standalone message injection (Option A) or remove entirely (Option B) |
| `run_agent.py` | Strip `role == "system"` messages from the messages loop at ~line 9107 when building `api_messages` — see companion spec `github-issue-double-system-message.md` (ships as PR 2) |
| `tests/test_context_compressor.py` | Add tests 8.1–8.6 above |
