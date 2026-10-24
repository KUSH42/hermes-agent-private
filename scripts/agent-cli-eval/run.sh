#!/usr/bin/env bash
# Start one agent CLI against an OpenAI-compatible endpoint with an isolated home.
#
# Usage: run.sh {codex|gemini|qwen|hermes} [agent arguments...]
#
# Required environment:
#   EVAL_BASE_URL  OpenAI-style base URL that ends in /v1,
#                  for example https://<pod-id>-8080.proxy.runpod.net/v1
#   EVAL_MODEL     model name the server accepts
# Optional environment:
#   EVAL_API_KEY     bearer token for the server; unset sends no real key
#   EVAL_CONTEXT     context window in tokens (default 131072)
#   EVAL_STATE       state root (default ${XDG_STATE_HOME:-$HOME/.local/state}/agent-cli-eval)
#   EVAL_PROXY_PORT  port of the local relay (default 8788); the gemini proxy uses the next port
#   EVAL_USAGE_LOG   token usage log, one JSON line per request (default $EVAL_STATE/<agent>/usage.jsonl)
#   EVAL_REQUEST_LOG request body log, one JSON line per request (default $EVAL_STATE/<agent>/requests.jsonl);
#                    it holds full prompts, including local paths, so keep it out of the repository
#   EVAL_TIME_LOG    when set, GNU time writes the agent's "<wall s> <user CPU s> <system CPU s> <max RSS KiB>"
#                    to this file; the relay and the gemini proxy are not counted
#
# Every agent reaches the server through backend_relay.py, which logs the token
# usage of each request. Each run rewrites the agent's config from these values.
# Sessions and logs stay in $EVAL_STATE/<agent>. HOME is $EVAL_STATE/<agent>/home,
# so no agent reads the user's own ~/.codex, ~/.gemini, ~/.qwen, ~/.hermes or
# ~/.agents/skills.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
usage='usage: run.sh codex|gemini|qwen|hermes [args...]'
agent=${1:?$usage}
shift
: "${EVAL_BASE_URL:?set EVAL_BASE_URL}" "${EVAL_MODEL:?set EVAL_MODEL}"
base_url=${EVAL_BASE_URL%/}
context=${EVAL_CONTEXT:-131072}
state=${EVAL_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/agent-cli-eval}/$agent
bin=$here/node_modules/.bin
port=${EVAL_PROXY_PORT:-8788}
mkdir -p "$state/home"

# Start a local proxy script on a port, stop it when this script exits, and wait until it listens.
proxies=""
trap 'kill $proxies 2>/dev/null || true' EXIT
start_proxy() {
  python3 -I "$here/$2" "${@:3}" --port "$1" 2>>"$state/proxy.log" &
  proxies+=" $!"
  for _ in $(seq 50); do
    (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null && return
    sleep 0.1
  done
  echo "proxy $2 did not start; see $state/proxy.log" >&2
  exit 1
}

# Codex and Qwen Code load skills from the user's home (~/.agents/skills) whatever
# CODEX_HOME or QWEN_HOME says; an empty home keeps every agent on its shipped setup.
export HOME=$state/home
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME
# Keep the user's real provider keys away from the evaluation endpoint.
unset OPENAI_API_KEY OPENROUTER_API_KEY ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY \
  GOOGLE_CLOUD_PROJECT GOOGLE_GENAI_USE_VERTEXAI GOOGLE_APPLICATION_CREDENTIALS

[[ $base_url == */v1 ]] || { echo "EVAL_BASE_URL must end in /v1" >&2; exit 1; }
start_proxy "$port" backend_relay.py --backend "${base_url%/v1}" --usage-log "${EVAL_USAGE_LOG:-$state/usage.jsonl}" \
  --request-log "${EVAL_REQUEST_LOG:-$state/requests.jsonl}"
relay=http://127.0.0.1:$port/v1
launch=()
[[ -n ${EVAL_TIME_LOG:-} ]] && launch=(/usr/bin/time -o "$EVAL_TIME_LOG" -f '%e %U %S %M')

case $agent in
codex)
  [[ -x $bin/codex ]] || { echo "run 'npm ci --ignore-scripts' in $here first" >&2; exit 1; }
  env_key=""
  [[ -n ${EVAL_API_KEY:-} ]] && env_key='env_key = "EVAL_API_KEY"'
  cat >"$state/config.toml" <<EOF
model = "$EVAL_MODEL"
model_provider = "eval"
model_context_window = $context
check_for_update_on_startup = false
web_search = "disabled"
show_raw_agent_reasoning = true

[features]
plugins = false

[analytics]
enabled = false

[feedback]
enabled = false

[otel]
exporter = "none"
trace_exporter = "none"
metrics_exporter = "none"

[model_providers.eval]
name = "eval"
base_url = "$relay"
wire_api = "responses"
stream_idle_timeout_ms = 600000
$env_key
EOF
  CODEX_HOME=$state "${launch[@]}" "$bin/codex" "$@"
  ;;
gemini)
  [[ -x $bin/gemini ]] || { echo "run 'npm ci --ignore-scripts' in $here first" >&2; exit 1; }
  mkdir -p "$state/.gemini"
  cat >"$state/.gemini/settings.json" <<EOF
{
  "security": { "auth": { "selectedType": "gemini-api-key" } },
  "privacy": { "usageStatisticsEnabled": false },
  "telemetry": { "enabled": false },
  "general": { "enableAutoUpdate": false, "enableAutoUpdateNotification": false },
  "model": { "name": "$EVAL_MODEL" }
}
EOF
  start_proxy $((port + 1)) gemini_openai_proxy.py --backend "$relay" --model "$EVAL_MODEL"
  # The proxy ignores this key; Gemini CLI needs a non-empty value to use API-key auth.
  GEMINI_CLI_HOME=$state GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:$((port + 1)) GEMINI_API_KEY=eval-proxy \
    "${launch[@]}" "$bin/gemini" -m "$EVAL_MODEL" "$@"
  ;;
qwen)
  [[ -x $bin/qwen ]] || { echo "run 'npm ci --ignore-scripts' in $here first" >&2; exit 1; }
  cat >"$state/settings.json" <<EOF
{
  "security": { "auth": { "selectedType": "openai" } },
  "privacy": { "usageStatisticsEnabled": false },
  "telemetry": { "enabled": false },
  "general": { "enableAutoUpdate": false },
  "model": { "name": "$EVAL_MODEL" }
}
EOF
  # Qwen Code needs a non-empty key; llama.cpp ignores it when started without --api-key.
  # QWEN_CODE_MODELS_DEV=off stops the model-catalog fetch from https://models.dev/api.json.
  QWEN_CODE_MODELS_DEV=off QWEN_HOME=$state OPENAI_BASE_URL=$relay OPENAI_MODEL=$EVAL_MODEL OPENAI_API_KEY=${EVAL_API_KEY:-no-key} \
    "${launch[@]}" "$bin/qwen" "$@"
  ;;
hermes)
  cat >"$state/config.yaml" <<EOF
model:
  default: $EVAL_MODEL
  base_url: $relay
  provider: custom
  context_length: $context
providers:
  custom:
    request_timeout_seconds: 600
EOF
  [[ -n ${EVAL_API_KEY:-} ]] && export OPENAI_API_KEY=$EVAL_API_KEY
  HERMES_HOME=$state "${launch[@]}" "$repo/venv/bin/hermes" "$@"
  ;;
*)
  echo "unknown agent: $agent (expected codex, gemini, qwen or hermes)" >&2
  exit 2
  ;;
esac
