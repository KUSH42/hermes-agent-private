# Agent CLI comparison — execution plan

**Status:** DRAFT
**Implementation:** partial (setup only)
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`

## Scope

Compare four coding-agent CLIs against the same self-hosted model server before
choosing a base for a high-performance agent CLI. The candidates are Codex (Rust,
Ratatui), Gemini CLI (TypeScript, Ink), Qwen Code (TypeScript fork of Gemini CLI),
and Hermes (Python, Textual). This plan owns setup, order, and evidence. It
selects no fork and changes no Hermes code.

The harness lives in `scripts/agent-cli-eval/`. `run.sh` owns the per-agent
configuration and usage text; `smoke.sh` owns the wiring check;
`gemini_openai_proxy.py` owns the Gemini-to-OpenAI translation;
`backend_relay.py` owns the token usage log and the Codex request fix described
under "Known confounds". All four agents reach the server through
`backend_relay.py`; Gemini CLI reaches it through `gemini_openai_proxy.py`.

## Pinned versions

`scripts/agent-cli-eval/package-lock.json` owns the exact versions and integrity
hashes. Install with `npm ci --ignore-scripts` in that directory.

Each version was at least 10 days old on 2026-10-24, to match the user's npm
`min-release-age=10`. The newest releases were therefore not selected: Codex
0.162.1 rather than the locally installed 0.163.0 (published 2026-10-15), Gemini
CLI 0.64.0 rather than 0.65.0, and Qwen Code 0.25.1 rather than 0.26.0.

Hermes runs from the `dev` checkout through `venv/bin/hermes`.

## Isolation and privacy

- Each agent uses its own home under `$EVAL_STATE/<agent>` (`CODEX_HOME`,
  `GEMINI_CLI_HOME`, `QWEN_HOME`, `HERMES_HOME`). The user's real homes are not
  read or written.
- `run.sh` unsets the user's provider keys, so only `EVAL_API_KEY` reaches the
  evaluation endpoint.
- Defaults found in the shipped bundles, turned off by `run.sh`:
  - Gemini CLI 0.64.0: `privacy.usageStatisticsEnabled` default `true`, sends to
    `play.googleapis.com/log` (Clearcut); `general.enableAutoUpdate` default `true`.
  - Qwen Code 0.25.1: `privacy.usageStatisticsEnabled` default `true`, sends to
    `gb4w8c3ygj-default-sea.rum.aliyuncs.com`; `general.enableAutoUpdate` default
    `true`, downloads from `qwen-code-assets.oss-cn-hangzhou.aliyuncs.com`.
  - Codex: `analytics.enabled`, `feedback.enabled`, `check_for_update_on_startup`,
    and `otel` exporters turned off; `web_search = "disabled"`. Codex 0.162.1 also
    runs `git ls-remote` on `https://github.com/openai/plugins` at start;
    `[features] plugins = false` stops it.
  - Qwen Code 0.25.1 also fetches `https://models.dev/api.json` at start;
    `QWEN_CODE_MODELS_DEV=off` stops it.
- Hermes keeps two GitHub connections at start, and `run.sh` does not stop them:
  - `git fetch origin` from `check_for_updates()` in `hermes_cli/banner.py`. It
    runs at most once per 6 hours per `HERMES_HOME`; the cache file is
    `$HERMES_HOME/.update_check`. It uses SSH (port 22) when the checkout's
    remotes use SSH.
  - One HTTPS connection to `api.github.com` (140.82.114.6:443) from the main
    process. The caller is not identified; the candidates are the
    `api.github.com` calls in `tools/skills_hub.py`.
  Both connections send no prompt or model data; they add start time to the
  first run of each `HERMES_HOME`.
- `smoke.sh` records every IPv4 and IPv6 `connect()` with `strace`, so the
  settings above are checked, not assumed.

## Known confounds

- Gemini CLI has no OpenAI protocol. It runs through `gemini_openai_proxy.py`,
  so a proxy defect counts against Gemini CLI. `countTokens` returns an estimate
  of 4 characters per token. LiteLLM was rejected as the translator: PyPI
  release 1.107.0 carried a credential stealer on 2026-10-21.
- Gemini CLI derives its token limit from the model name; an unknown name may
  delay history compression past the server context.
- Codex has no catalog metadata for the served model and uses its defaults.
- Codex sends the Responses API; llama.cpp converts it to chat completions.
  Codex sends two leading developer messages. llama.cpp maps each to a system
  message, and the Qwen chat template rejects the second with HTTP 500
  ("System message must be at the beginning."). `codex_responses_proxy.py`
  joins the leading developer messages into one; it changes nothing else.
- Hermes sees the relay at `127.0.0.1`, so it applies its local-endpoint rules
  even when the server is a pod (`is_local_endpoint()` in
  `agent/model_metadata.py`): a longer stream read timeout and no stale-stream
  detector (`agent/chat_completion_helpers.py`). The other agents get fixed
  long timeouts from `run.sh`.
- Token counts come from the server. A streamed chat request without
  `stream_options.include_usage` gets only llama.cpp `timings`; the relay reads
  `prompt_n + cache_n` as prompt tokens. A server other than llama.cpp may send
  neither, and the record then has null counts.
- Hermes refuses a context window below 64,000 tokens. `EVAL_CONTEXT` must be at
  least 64000, and the server must serve that context.
- All results depend on one model and one server build; record both per run.
- The pod server's default temperature is 1.0. An agent that sends no
  temperature gets that default; which agents send one is not yet checked.

## Tasks

| ID | Task | Depends on | Verification | State |
| --- | --- | --- | --- | --- |
| ACE-1 | Install the three npm CLIs from the lockfile. | — | `node_modules/.bin/{codex,gemini,qwen} --version` print the pinned versions. | complete |
| ACE-2 | Write the launcher and the Gemini proxy. | ACE-1 | Syntax checks pass; offline mapping check of the proxy. | complete |
| ACE-3 | Smoke-test all four agents on the local llama-server. | ACE-2 | `smoke.sh` prints PASS for each agent; no connection other than the endpoint. | complete: all PASS; Hermes GitHub connections remain (see "Isolation and privacy") |
| ACE-4 | Smoke-test all four agents on the Runpod endpoint. | ACE-3, a running pod | Same as ACE-3 with `EVAL_BASE_URL` on the pod. Read `~/.agents/skills/runpod-storage-policy/SKILL.md` before creating or changing the pod. | complete: all PASS, see "Evidence" |
| ACE-5 | Choose the task set and metrics. | — | User decision recorded here. Proposed metrics: time to first token, wall time per task, task success, TUI CPU while streaming, size of the fixed prompt per request. | blocked: user decision |
| ACE-6 | Run the timed comparison. | ACE-4, ACE-5 | Results file per agent and run, with model, server build, and harness revision. | pending |

## Evidence

`backend_relay.py` writes one JSON line per POST to `EVAL_USAGE_LOG`, default
`$EVAL_STATE/<agent>/usage.jsonl`, with `time`, `path`, `status`,
`prompt_tokens`, `completion_tokens`, and `cached_tokens`. `smoke.sh` keeps a
log per agent and run and prints its sums.

Results of `smoke.sh` go to `$EVAL_STATE/smoke/<UTC time>/`; that directory is
outside the repository.

ACE-3, run 2026-10-24T02:17:40Z, harness revision: working tree on top of
`d2b6cfe7b7b`, with `backend_relay.py`. Server: local llama.cpp
b10867-f3f1a8f27 at `http://127.0.0.1:8080/v1`, model alias `qwen3.8-27b`,
`EVAL_CONTEXT=131072`. The local GPU was slow and the sampling temperature was
not checked, so the times are not comparison data. The token counts do not
depend on GPU speed; `prompt_first` is the size of each agent's fixed prompt
(instructions and tool definitions) plus the task.

| Agent | Result | Seconds | Requests | prompt_first | prompt_max | prompt_sum | cached_sum | completion_sum |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| codex | PASS | 128 | 2 | 9169 | 9569 | 18738 | 9512 | 403 |
| gemini | PASS | 212 | 3 | 11725 | 12145 | 35813 | 23660 | 680 |
| qwen | PASS | 155 | 3 | 20235 | 20480 | 47092 | 25104 | 328 |
| hermes | PASS | 120 | 2 | 17119 | 17276 | 34395 | 17115 | 235 |

Connections outside 127.0.0.1: Hermes only, 1 to 140.82.114.6:443
(`api.github.com`) and DNS. The Hermes update check did not run, because the
run 3 result was still in its 6-hour cache. Run 3 (2026-10-24T02:04:55Z, before
the relay) also passed for all four agents and showed the SSH connection.

A later change to any file in `scripts/agent-cli-eval/` makes this evidence stale.

ACE-4, run 2026-10-24T02:33:23Z, same harness with the relay user-agent fix.
Pod `3xhqvhd09tjj0s` (network volume attached), llama.cpp b11804-c7fc50941,
model alias `qwen3.8-27b` (Q6_K), server context 196608, `EVAL_CONTEXT=196608`,
API key required. The first attempt at 02:32:43Z failed for all four agents:
Cloudflare in front of the Runpod proxy answers 403 to the user agent
`Python-urllib/3.11`. `backend_relay.py` now sends `agent-cli-eval-relay`.

| Agent | Result | Seconds | Requests | prompt_first | prompt_max | prompt_sum | cached_sum | completion_sum |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| codex | PASS | 11 | 3 | 10110 | 10316 | 30634 | 20411 | 141 |
| gemini | PASS | 16 | 2 | 11578 | 11745 | 23323 | 11574 | 398 |
| qwen | PASS | 19 | 3 | 20088 | 20289 | 46623 | 19572 | 280 |
| hermes | PASS | 23 | 2 | 17178 | 17303 | 34481 | 17174 | 158 |

Connections outside 127.0.0.1: only the pod proxy addresses (104.18.6.228,
104.18.7.228, 2606:4700::6812:6e4, 2606:4700::6812:7e4) and DNS. The IPv6
entries are UDP `connect()` calls that glibc makes to sort DNS results. Hermes
made no GitHub connection in this run. The update check was inside its 6-hour
cache; why the `api.github.com` call did not occur is not known. One smoke task per agent is wiring evidence, not timing
data.
