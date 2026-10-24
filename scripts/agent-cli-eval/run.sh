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
#   EVAL_PROXY_PORT  local proxy port for gemini and codex (default 8788)
#
# Each run rewrites the agent's config from these values. Sessions and logs stay
# in $EVAL_STATE/<agent>. The user's own ~/.codex, ~/.gemini, ~/.qwen and
# ~/.hermes are never read or written.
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
mkdir -p "$state"

# Start a local proxy script, stop it when this script exits, and wait until it listens.
start_proxy() {
  python3 -I "$here/$1" "${@:2}" --port "$port" 2>>"$state/proxy.log" &
  proxy=$!
  trap 'kill $proxy 2>/dev/null || true' EXIT
  for _ in $(seq 50); do
    (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null && return
    sleep 0.1
  done
  echo "proxy $1 did not start; see $state/proxy.log" >&2
  exit 1
}

# Keep the user's real provider keys away from the evaluation endpoint.
unset OPENAI_API_KEY OPENROUTER_API_KEY ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY \
  GOOGLE_CLOUD_PROJECT GOOGLE_GENAI_USE_VERTEXAI GOOGLE_APPLICATION_CREDENTIALS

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
base_url = "http://127.0.0.1:$port/v1"
wire_api = "responses"
stream_idle_timeout_ms = 600000
$env_key
EOF
  [[ $base_url == */v1 ]] || { echo "EVAL_BASE_URL must end in /v1 for codex" >&2; exit 1; }
  start_proxy codex_responses_proxy.py --backend "${base_url%/v1}"
  CODEX_HOME=$state "$bin/codex" "$@"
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
  start_proxy gemini_openai_proxy.py --backend "$base_url" --model "$EVAL_MODEL"
  # The proxy ignores this key; Gemini CLI needs a non-empty value to use API-key auth.
  GEMINI_CLI_HOME=$state GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:$port GEMINI_API_KEY=eval-proxy \
    "$bin/gemini" -m "$EVAL_MODEL" "$@"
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
  QWEN_CODE_MODELS_DEV=off QWEN_HOME=$state OPENAI_BASE_URL=$base_url OPENAI_MODEL=$EVAL_MODEL OPENAI_API_KEY=${EVAL_API_KEY:-no-key} \
    exec "$bin/qwen" "$@"
  ;;
hermes)
  cat >"$state/config.yaml" <<EOF
model:
  default: $EVAL_MODEL
  base_url: $base_url
  provider: custom
  context_length: $context
providers:
  custom:
    request_timeout_seconds: 600
EOF
  [[ -n ${EVAL_API_KEY:-} ]] && export OPENAI_API_KEY=$EVAL_API_KEY
  HERMES_HOME=$state exec "$repo/venv/bin/hermes" "$@"
  ;;
*)
  echo "unknown agent: $agent (expected codex, gemini, qwen or hermes)" >&2
  exit 2
  ;;
esac
