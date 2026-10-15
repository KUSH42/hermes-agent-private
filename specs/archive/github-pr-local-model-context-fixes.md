# PR Templates: Local Model Context Assembly Fixes

> **Delivery plan: 3 separate PRs.** Do not combine. All three are independently mergeable. Recommended merge order: PR 1 → PR 2 → PR 3 (PR1 and PR2 fix different bugs and are logically independent, but landing PR1 first means test runs for PR2 start from a cleaner baseline; PR3 is lowest priority and has no ordering dependency).

---

## PR 1 — Fix: compression note must not mutate system prompt (`agent/context_compressor.py`)

### What does this PR do?

The context compressor appended a compression note directly to `messages[0]["content"]` (the system prompt). This mutated the system prefix on every compression event, causing guaranteed KV-cache misses on all subsequent turns for local inference servers (llama.cpp, vLLM, Ollama) and Anthropic's prompt cache. The fix injects the note as a standalone message after the system prompt, leaving the system message byte-for-byte identical across the session.

### Related Issues

Fixes #XXXX (system prompt mutated during context compression)

### Type of Change

- [x] 🐛 Bug fix (non-breaking change that fixes an issue)

### Changes Made

**`agent/context_compressor.py`** — Phase 4 assembly loop (~line 1144):

Before: shallow-copies `messages[0]`, appends `_compression_note` string to its content, puts the contaminated copy into the returned `compressed` list.

After (Option A — recommended): inserts `_compression_note` as a separate `{"role": "user", "content": ...}` message immediately after the system message, leaving `messages[0]["content"]` byte-identical across all compressions. Guard prevents duplicate injection on repeated compressions.

After (Option B — minimal): removes the `_compression_note` injection entirely. The `SUMMARY_PREFIX` in the generated summary already informs the model that earlier turns were compacted; the note is redundant.

### How to Test

Run a session with a local llama.cpp or vLLM endpoint with KV-cache logging. Trigger context compression. Confirm that all subsequent API calls still hit the prefix cache (system message identical). Confirm the model still sees compression context via the injected note message.

### Checklist

- [x] I've read the [Contributing Guide](https://github.com/NousResearch/hermes-agent/blob/main/CONTRIBUTING.md)
- [x] Conventional Commits (`fix(context): compression note injected as separate message`)
- [x] No unrelated changes
- [x] Tests added: `tests/test_context_compressor.py` (tests 8.1–8.6 from spec)
- [x] Tested on Ubuntu 24.04

---

## PR 2 — Fix: strip duplicate system message from api_messages loop (`run_agent.py`)

### What does this PR do?

The `api_messages` build loop at `run_agent.py:9107` iterated ALL entries in the internal `messages` list, including `messages[0]` (always `role: "system"`). A clean system message was then unconditionally prepended via `effective_system`. Every API call therefore sent two system messages.

For the Anthropic API, `convert_messages_to_anthropic()` uses last-write-wins for system messages — the contaminated `messages[0]` at index 1 overwrote the clean `effective_system` at index 0, meaning the wrong (post-compression, note-appended) system prompt reached the API. For local OpenAI-compatible endpoints, the duplicate wasted tokens and broke prefix-cache position alignment for all subsequent messages.

The fix: skip `role: "system"` entries in the messages loop. The system prompt is always provided via the `effective_system` prepend — the copy in `messages[0]` is redundant and always stale relative to `_cached_system_prompt`.

### Related Issues

Fixes #XXXX (duplicate system message in api_messages on every turn)

### Type of Change

- [x] 🐛 Bug fix (non-breaking change that fixes an issue)

### Changes Made

**`run_agent.py`** — Two call sites, same filter:
- Main agent loop (~line 9107): add `if msg.get("role") == "system": continue` before `api_messages.append(api_msg)`.
- Summary/compaction path (~line 8474): same loop pattern, same fix. System is prepended at ~line 8487.

### How to Test

1. Intercept any outgoing API payload (add debug logging before the API call). Confirm exactly one system message at `api_messages[0]`.
2. Trigger context compression, then confirm subsequent API calls still have exactly one system message equal to the clean `_cached_system_prompt`.
3. Confirm Anthropic prompt cache hits are maintained across turns (no cache-miss spike after compression).

### Checklist

- [x] Conventional Commits (`fix(agent): strip duplicate system message from api_messages loop`)
- [x] No unrelated changes
- [x] Tests added: assert single system message in assembled `api_messages`
- [x] Tested on Ubuntu 24.04

---

## PR 3 — DEFERRED (tracked as GitHub issue only)

**Not implemented.** The affected population is too small to justify the change — this only hits endpoints with `api_mode = "anthropic_messages"` + `is_local_endpoint() == True`, i.e. someone running llama.cpp/vLLM behind an Anthropic-API-compatible proxy (LiteLLM, llama-cpp-python's Anthropic-compat server). That's a niche setup; standard OpenAI-compat local paths already receive `role: "tool"` correctly.

Filed as a GitHub issue (`github-issue-tool-result-role.md`) for future pickup if demand materialises. Full implementation spec is in that file.
