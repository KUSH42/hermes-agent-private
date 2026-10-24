# Agent CLI comparison — execution plan

**Status:** DRAFT
**Implementation:** complete (ACE-1 to ACE-7)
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
`bench.sh` owns the timed comparison and `tasks/` owns its task set (see "Task set
and metrics"); `agent_args.sh` owns the headless arguments of each agent;
`gemini_openai_proxy.py` owns the Gemini-to-OpenAI translation;
`backend_relay.py` owns the token usage log and the Codex request fix described
under "Known confounds". All four agents reach the server through
`backend_relay.py`; Gemini CLI reaches it through `gemini_openai_proxy.py`.

## Decision

Decision, 2026-10-24: build the high-performance agent CLI on Codex. The user
asked "can we agree that codex probably wins overall?" and answered "yes" to
recording it. Basis: ACE-6 and ACE-7 under "Evidence". Codex is fastest
overall in both runs, uses the fewest prompt tokens, the least CPU, and the
least memory, and passed 18 of 18 runs. Gemini CLI is second. Hermes is
rejected as the base: the user called it "still very buggy and unfinished",
and it adds 11-20 s of its own time per task.

Not decided: fork depth (config plus a patch branch, or a deep fork), the
upstream merge policy, and which Hermes features to rebuild. The evidence does
not compare quality, because all agents passed all tasks except one Hermes
timeout. Fork work needs its own spec.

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
  `GEMINI_CLI_HOME`, `QWEN_HOME`, `HERMES_HOME`), and `HOME` is
  `$EVAL_STATE/<agent>/home`. Without the `HOME` change, Codex 0.162.1 and Qwen
  Code 0.25.1 listed the user's skills from `~/.agents/skills` in their prompts
  (47 and 58 skills), whatever `CODEX_HOME` or `QWEN_HOME` said.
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
  ("System message must be at the beginning."). `backend_relay.py`
  (`merge_leading_developer()`) joins the leading developer messages into
  one; it changes nothing else.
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
- Sampling differs. Only Gemini CLI sends sampling values (temperature 1,
  top_p 0.95, top_k 64). Codex, Qwen Code, and Hermes send none and get the
  server defaults (pod temperature 1.0). Qwen Code sends `max_tokens` 64000.
- llama.cpp b11804 drops Responses tools of type `namespace` without an error.
  Codex sends its sub-agent tools (`multi_agent_v1`, 2093 tokens) in one, so
  the model never sees them. Checked by equal `input_tokens` with and without
  that tool.
- The Hermes tool set depends on the environment: with the empty `HOME`, the 10
  browser tools are absent (21 tools instead of 31).

## Tasks

| ID | Task | Depends on | Verification | State |
| --- | --- | --- | --- | --- |
| ACE-1 | Install the three npm CLIs from the lockfile. | — | `node_modules/.bin/{codex,gemini,qwen} --version` print the pinned versions. | complete |
| ACE-2 | Write the launcher and the Gemini proxy. | ACE-1 | Syntax checks pass; offline mapping check of the proxy. | complete |
| ACE-3 | Smoke-test all four agents on the local llama-server. | ACE-2 | `smoke.sh` prints PASS for each agent; no connection other than the endpoint. | complete: all PASS; Hermes GitHub connections remain (see "Isolation and privacy") |
| ACE-4 | Smoke-test all four agents on the Runpod endpoint. | ACE-3, a running pod | Same as ACE-3 with `EVAL_BASE_URL` on the pod. Read `~/.agents/skills/runpod-storage-policy/SKILL.md` before creating or changing the pod. | complete: all PASS, see "Evidence" (run 2026-10-24T02:57:05Z) |
| ACE-5 | Choose the task set and metrics. | — | Decision recorded under "Task set and metrics"; each `check.sh` fails on the task files and passes on a reference solution. | complete |
| ACE-6 | Run the timed comparison. | ACE-4, ACE-5 | `bench.sh` with `EVAL_ROUNDS=3` writes `meta.json` (model, server build, harness revision) and one `results.jsonl` line per agent, task and round. | complete: 60/60 PASS, see "Evidence" (run 2026-10-24T03:10:37Z) |
| ACE-7 | Run harder tasks (`coupon`, `group-bug`, `versions`) to compare pass rates, in at most 30 minutes. | ACE-6 | Each `check.sh` fails on the task files and on a careless fix, and passes on a reference fix. `bench.sh` with `EVAL_ROUNDS=1`, `EVAL_TASK_TIMEOUT=150` (12 runs, at most 30 min) writes one `results.jsonl` line per agent and task. | complete: 11/12 PASS, see "Evidence" (run 2026-10-24T03:54:28Z) |

## Task set and metrics

Decision, 2026-10-24: the user asked for "simple task w/ tool calls n stuff" and
left the choice to the implementer. Each task is a directory in
`scripts/agent-cli-eval/tasks/`; its `check.sh` decides the pass.

| Task | What the agent must do | Tool calls the task needs |
| --- | --- | --- |
| `hello` | Write one file with fixed content. | write |
| `new-script` | Write a script that prints the primes below 50, and run it. | write, shell |
| `fix-test` | Run failing unit tests, find an off-by-one in `calc.py`, and fix it without changing the test file. The check runs one extra case. | shell, read, edit |
| `lookup` | Find which of 6 files assigns `RETRY_LIMIT`, past a comment and a `RETRY_LIMIT_MS` decoy, and write the answer to a file. | search, read, write |
| `rename` | Rename a function in 4 files and its tests, keep the different function `get_user_names`, and run the tests. | search, read, edit, shell |
| `coupon` | Add a `--coupon` option across the CLI, the cart code and `coupons.json`: discounts round down, totals stay at or above 0, bad coupons exit with status 2; add tests. The check runs 10 CLI cases. | read, edit, write, shell |
| `group-bug` | A report test fails because `itertools.groupby` runs on unsorted rows in a shared module. The same bug breaks a second function that only a hidden check covers. | shell, search, read, edit |
| `versions` | Fix numeric version order. The obvious int-only fix breaks a passing `v`-prefix test, so the agent must run the tests again and correct its fix. | shell, read, edit |

Metrics per run, from `bench.sh`: pass, exit code, wall seconds, seconds until
the first model request (start time), seconds waiting for the server, the rest
of the wall time (agent time: start, tool execution, and agent processing),
agent CPU seconds and peak memory (GNU time on the agent process only), requests,
tool calls, and the token sums from the relay log. `summary.jq` reports the
median of each over the rounds.

Not measured: TUI CPU while streaming. All runs are headless, so the TUI code of
each agent does not run; a TUI measurement needs a separate task. The pod
samples at temperature 1.0, so one round per task is not enough; ACE-6 uses
3 rounds and reports medians.

## Evidence

`backend_relay.py` writes one JSON line per POST to `EVAL_USAGE_LOG`, default
`$EVAL_STATE/<agent>/usage.jsonl`, with `time`, `path`, `status`,
`prompt_tokens`, `completion_tokens`, `cached_tokens`, `first_byte_s`, and
`seconds`. `smoke.sh` keeps a
log per agent and run and prints its sums.

Results of `smoke.sh` go to `$EVAL_STATE/smoke/<UTC time>/`; that directory is
outside the repository.

ACE-3, run 2026-10-24T02:17:40Z, harness revision: working tree on top of
`d2b6cfe7b7b`, with `backend_relay.py`. Server: local llama.cpp
b10867-f3f1a8f27 at `http://127.0.0.1:8080/v1`, model alias `qwen3.8-27b`,
`EVAL_CONTEXT=131072`. The local GPU was slow and the sampling temperature was
not checked, so the times are not comparison data. This run predates the empty
`HOME`, so the Codex and Qwen Code token counts include the user's skills; use
the ACE-4 counts.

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

ACE-4, run 2026-10-24T02:57:05Z, with the empty `HOME` and stdin from
`/dev/null` (Codex `exec` waits for stdin when it is open). Pod `3xhqvhd09tjj0s`
(network volume attached), llama.cpp b11804-c7fc50941, model alias
`qwen3.8-27b` (Q6_K), server context 196608, `EVAL_CONTEXT=196608`, API key
required. Cloudflare in front of the Runpod proxy answers 403 to the user agent
`Python-urllib/3.11`, so `backend_relay.py` sends `agent-cli-eval-relay`.

| Agent | Result | Seconds | Requests | prompt_first | prompt_max | prompt_sum | cached_sum | completion_sum |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| codex | PASS | 10 | 2 | 6804 | 7021 | 13825 | 7082 | 195 |
| gemini | PASS | 13 | 2 | 11578 | 11745 | 23323 | 11574 | 292 |
| qwen | PASS | 22 | 4 | 15515 | 15720 | 44190 | 26719 | 485 |
| hermes | PASS | 23 | 2 | 15801 | 15962 | 31763 | 15797 | 186 |

Connections outside 127.0.0.1 in the passing pod runs: only the pod proxy
addresses (104.18.6.228, 104.18.7.228, 2606:4700::6812:6e4,
2606:4700::6812:7e4) and DNS. The IPv6 entries are UDP `connect()` calls that
glibc makes to sort DNS results. One smoke task per agent is wiring evidence,
not timing data.

Request comparison, same run, from `compare_requests.py --tokenize` (token
counts from the pod's `/tokenize`; "Other" is chat-template overhead, and a
negative value means the server dropped part of the request):

| Agent | API | System | Tools | Tool JSON | First user message | Other | Server prompt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| codex | responses | 4286 | 8 | 4065 | 514 | -2061 | 6804 |
| gemini | chat | 6730 | 15 | 4352 | 284 | 212 | 11578 |
| hermes | chat | 4098 | 21 | 11468 | 24 | 211 | 15801 |
| qwen | chat | 7617 | 10 | 4759 | 2922 | 217 | 15515 |

Largest Hermes tools by JSON tokens: `cronjob` 1691, `delegate_task` 1559,
`terminal` 1074, `session_search` 1009, `skill_manage` 887. Qwen Code puts its
15 bundled skills in the first user message.

ACE-6, run 2026-10-24T03:10:37Z, `bench.sh` with `EVAL_ROUNDS=3`. Harness: the
working tree that became `d788649aa8b` (`meta.json` records `f4557cf642b` with
uncommitted changes). Same pod, server build, and model as ACE-4;
`EVAL_CONTEXT=131072`. All 60 runs passed. Medians per task, summed over the 5
tasks; "Agent time" is wall time minus time waiting for the server.

| Agent | Pass | Wall s | Agent time s | Start s (median) | CPU s (all runs) | Peak memory MiB | Prompt tokens |
| --- | --- | --- | --- | --- | --- | --- | --- |
| codex | 15/15 | 93.7 | 2.9 | 0.3 | 8.6 | 152 | 127067 |
| gemini | 15/15 | 122.9 | 5.8 | 1.0 | 25.2 | 302 | 262901 |
| hermes | 15/15 | 192.4 | 65.5 | 4.4 | 53.5 | 178 | 321394 |
| qwen | 15/15 | 203.1 | 4.1 | 0.6 | 35.5 | 274 | 414793 |

Codex is fastest on 4 of 5 tasks; Gemini CLI is fastest on `lookup` (14.7 s
against 16.8 s). Qwen Code is slowest because it sends the most requests (11 on
`rename`) and the most prompt tokens. Hermes waits for the server about as long
as Gemini CLI (372 s against 360 s over all runs), but adds 11–15 s of its own
per task: 4.1–4.9 s before the first request, 4.9–8.3 s during its first tool
call whatever the tool is, and in `fix-test` and `rename` a second gap of
2.9–7.6 s. The causes of the two gaps are not identified.

Smoke rerun 2026-10-24T03:41:50Z at `d788649aa8b`: all four PASS.

A later change to any file in `scripts/agent-cli-eval/` makes this evidence stale.

ACE-7, run 2026-10-24T03:54:28Z, `bench.sh` with `EVAL_TASKS="coupon group-bug
versions"`, `EVAL_ROUNDS=1`, `EVAL_TASK_TIMEOUT=150`. Harness: `01434f22d24`
(`meta.json` records `deafaf3dc59` with uncommitted changes). Same pod, server
build `b11804-c7fc50941`, and model as ACE-6. The run took 15 minutes. Sums
over the 3 tasks:

| Agent | Pass | Wall s | Agent time s | Prompt tokens |
| --- | --- | --- | --- | --- |
| codex | 3/3 | 157.5 | 2.4 | 152594 |
| gemini | 3/3 | 182.1 | 3.8 | 274569 |
| hermes | 2/3 | 280.6 | 48.0 | 228972 |
| qwen | 3/3 | 282.4 | 2.8 | 430392 |

Hermes failed `coupon` on the timeout (exit 124), not on a wrong result: its
third request generated 6707 tokens in 116 s, and the timeout stopped it
during that request. Codex is fastest on `coupon` and `group-bug`; Gemini CLI is
fastest on `versions` (32.2 s against 39.1 s). One round at temperature 1.0 is
one sample per agent and task, so one failure does not separate the agents.
The three tasks are still too easy for this model to show a quality
difference.
