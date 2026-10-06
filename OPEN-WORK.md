# Open work (backburner)

Items here are not scheduled. Move an item to its own spec when work starts.

## OW-1: Sampling parameters from config.yaml to the model

**Status:** BACKBURNER (2026-10-06). Specs drafted, not reviewed:
`~/.hermes/2026-10-06-custom-provider-request-params-spec.md` (16 tests) and
`~/.hermes/2026-10-06-custom-provider-thinking-controls-spec.md` (8 tests).

**Problem:** Hermes sends no sampling values to a custom `openai_chat` provider.
`config.yaml` has no `temperature`, `top_p`, `top_k`, `min_p` or `presence_penalty` key.
`request_overrides` (`agent/chat_completion_helpers.py:318`) is filled only for fast mode
(`hermes_cli/models.py:2012`). The server default applies.

**Also:** `agent.reasoning_effort` does not reach custom providers.
`_supports_reasoning_extra_body` (`run_agent.py:3587`) returns false for any URL that is not
Nous, Vercel, GitHub, LM Studio or OpenRouter. Qwen3.8 accepts `reasoning_effort` and
`chat_template_kwargs` (`enable_thinking`, `preserve_thinking`).

**Current workaround:** Pod `qwen38-27b-a40-migration` has the model-card values set as
llama-server flags (temp 1.0, top_p 0.95, top_k 20, min_p 0.0, presence 0.0, repeat 1.0).
Source of the values: `Qwen/Qwen3.8-27B` README, thinking mode.

**Open decisions:**
- Config key shape, for example `model.sampling:` or a per-provider block.
- Whether the key feeds `request_overrides` or `extra_body_additions`.
- How to pass `reasoning_effort` and `chat_template_kwargs` to custom providers.

**Needs:** a spec from `/home/xush/.hermes/spec-template.md`, with a regression test that checks
the built request contains the configured values.
