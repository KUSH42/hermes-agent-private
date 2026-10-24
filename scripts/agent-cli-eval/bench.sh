#!/usr/bin/env bash
# Run each task once per agent per round, check the result, and record time, CPU, memory,
# tool calls and token use.
#
# Usage: bench.sh [agent...]   (default: codex gemini qwen hermes)
# Uses the same environment as run.sh, plus:
#   EVAL_TASKS         space-separated task names under tasks/ (default: all)
#   EVAL_ROUNDS        rounds (default 3); each round runs every task with every agent
#   EVAL_TASK_TIMEOUT  seconds per run (default 600)
# Needs jq, curl and GNU time.
#
# A task is tasks/<name>/ with prompt.txt, check.sh (run in the work directory; exit 0 is a
# pass) and optional files/ (copied into the work directory). Each run starts with a fresh
# agent state and a fresh git repository that holds the task files in one commit. The agent
# order rotates each round. Results go to $EVAL_STATE/bench/<UTC time>/: meta.json,
# results.jsonl (one line per run), summary.md (from summary.jq), and runs/<task>/r<round>/.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
agents=("$@")
[[ ${#agents[@]} -gt 0 ]] || agents=(codex gemini qwen hermes)
read -ra tasks <<<"${EVAL_TASKS:-$(ls "$here/tasks" | tr "\n" " ")}"
rounds=${EVAL_ROUNDS:-3}
root=${EVAL_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/agent-cli-eval}/bench/$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$root"
source "$here/agent_args.sh"
: "${EVAL_BASE_URL:?set EVAL_BASE_URL}" "${EVAL_MODEL:?set EVAL_MODEL}"
base=${EVAL_BASE_URL%/}
# The key goes to curl on stdin, so it does not show in the process list.
build=$(curl -fsS -A agent-cli-eval-bench -H @- "${base%/v1}/props" <<<"Authorization: Bearer ${EVAL_API_KEY:-none}" \
  | jq -r '.build_info // empty')
jq -n --arg started "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg model "$EVAL_MODEL" --arg server_build "$build" \
  --arg revision "$(git -C "$here" rev-parse HEAD)" --arg dirty "$(git -C "$here" status --porcelain -- .)" \
  --argjson rounds "$rounds" --args '{started: $started, model: $model, server_build: $server_build,
    harness_revision: $revision, harness_dirty: ($dirty != ""), rounds: $rounds, agents: $ARGS.positional}' \
  "${agents[@]}" >"$root/meta.json"
echo "results: $root"

for round in $(seq "$rounds"); do
  for task in "${tasks[@]}"; do
    prompt=$(<"$here/tasks/$task/prompt.txt")
    for i in "${!agents[@]}"; do
      agent=${agents[(i + round - 1) % ${#agents[@]}]}
      agent_args "$agent" "$prompt" || { echo "unknown agent: $agent" >&2; continue; }
      run=$root/runs/$task/r$round
      work=$run/$agent-work
      mkdir -p "$work" "$run/$agent"
      [[ -d $here/tasks/$task/files ]] && cp -r "$here/tasks/$task/files/." "$work/"
      git -C "$work" init -q && git -C "$work" add -A \
        && git -C "$work" -c user.name=eval -c user.email=eval@example.invalid commit -qm fixture --allow-empty
      touch "$run/$agent/usage.jsonl" "$run/$agent/requests.jsonl"
      # Wall-clock seconds: the relay is another process, and its log times are wall-clock UTC.
      start=$(date +%s.%N)
      (cd "$work" && EVAL_STATE=$run EVAL_TIME_LOG=$run/$agent.time timeout "${EVAL_TASK_TIMEOUT:-600}" \
        "$here/run.sh" "$agent" "${args[@]}") </dev/null >"$run/$agent.out" 2>&1
      code=$?
      end=$(date +%s.%N)
      pass=false
      (cd "$work" && "$here/tasks/$task/check.sh") >/dev/null 2>&1 && pass=true
      # GNU time writes "Command exited with non-zero status N" before the format line on failure.
      measured=$(tail -n 1 "$run/$agent.time" 2>/dev/null)
      jq -nc --arg agent "$agent" --arg task "$task" --argjson round "$round" --argjson pass "$pass" \
        --argjson exit "$code" --argjson start "$start" --argjson end "$end" --arg measured "$measured" \
        --slurpfile usage "$run/$agent/usage.jsonl" --slurpfile req "$run/$agent/requests.jsonl" '
        def epoch: (.[:19] + "Z" | fromdateiso8601) + (.[20:23] | tonumber / 1000);
        def r3: if . == null then null else . * 1000 | round / 1000 end;
        # Tool calls that the conversation sends back to the model; chat and Responses forms.
        def calls: ([.messages[]? | .tool_calls // [] | length] | add // 0)
          + ([.input[]? | objects | select(.type | IN("function_call", "custom_tool_call", "local_shell_call"))] | length);
        ($measured | split(" ") | map(tonumber? // empty)) as $t
        | ($usage | map(select(.prompt_tokens != null))) as $c
        | ([$usage[].seconds // 0] | add) as $server
        | {agent: $agent, task: $task, round: $round, pass: $pass, exit: $exit,
           wall_s: ($end - $start | r3),
           startup_s: (if $usage[0] then ($usage[0].time | epoch) - $usage[0].seconds - $start | r3 else null end),
           server_s: ($server | r3), client_s: ($end - $start - ($server // 0) | r3),
           first_byte_s: $usage[0].first_byte_s,
           agent_cpu_s: (if ($t | length) == 4 then $t[1] + $t[2] | r3 else null end),
           max_rss_mib: (if ($t | length) == 4 then $t[3] / 1024 | r3 else null end),
           requests: ($usage | length), tool_calls: ([$req[].body | calls] | max // 0),
           prompt_first: $c[0].prompt_tokens, prompt_max: ([$c[].prompt_tokens] | max),
           prompt_sum: ([$c[].prompt_tokens] | add), cached_sum: ([$c[].cached_tokens // 0] | add),
           completion_sum: ([$c[].completion_tokens // 0] | add)}' | tee -a "$root/results.jsonl" \
        | jq -r '"r\(.round) \(.task) \(.agent) \(if .pass then "PASS" else "FAIL" end) exit=\(.exit) wall=\(.wall_s)s"
            + " requests=\(.requests) tool_calls=\(.tool_calls) prompt_sum=\(.prompt_sum)"'
    done
  done
done
jq -rs -f "$here/summary.jq" "$root/results.jsonl" | tee "$root/summary.md"
