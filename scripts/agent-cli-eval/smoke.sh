#!/usr/bin/env bash
# Check that each agent can complete one file-writing tool call, and record every
# outbound connection it opens.
#
# Usage: smoke.sh [agent...]   (default: codex gemini qwen hermes)
# Uses the same environment as run.sh. Needs strace and jq. Results go to
# $EVAL_STATE/smoke/<UTC time>/<agent>.{out,connect,usage.jsonl,requests.jsonl,status}.
# The tokens line sums the per-request usage log: prompt_first is the prompt of
# the first request, prompt_max the largest prompt (peak context use).
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
agents=("$@")
[[ ${#agents[@]} -gt 0 ]] || agents=(codex gemini qwen hermes)
root=${EVAL_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/agent-cli-eval}/smoke/$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$root"
prompt='Create a file named hello.txt in the current directory. Its whole content must be the word ok. Do nothing else.'
echo "results: $root"

for agent in "${agents[@]}"; do
  work=$root/$agent-work
  mkdir -p "$work" && git -C "$work" init -q
  case $agent in
  codex) args=(exec --skip-git-repo-check -s workspace-write "$prompt") ;;
  gemini) args=(-p "$prompt" --yolo --skip-trust) ;;
  qwen) args=(-p "$prompt" --yolo) ;;
  hermes) args=(chat -Q --yolo -q "$prompt") ;;
  *) echo "unknown agent: $agent" >&2; continue ;;
  esac
  start=$(date +%s)
  (cd "$work" && EVAL_USAGE_LOG=$root/$agent.usage.jsonl EVAL_REQUEST_LOG=$root/$agent.requests.jsonl timeout "${EVAL_SMOKE_TIMEOUT:-900}" strace -f -qq -e trace=connect -e signal=none \
    -o "$root/$agent.strace" "$here/run.sh" "$agent" "${args[@]}") </dev/null >"$root/$agent.out" 2>&1
  code=$?
  # Unique IPv4/IPv6 destinations; the local Unix sockets are not network egress.
  sed -nE 's/.*sin6?_port=htons\(([0-9]+)\).*(inet_addr\(|AF_INET6, )"([^"]+)".*/\3:\1/p' "$root/$agent.strace" \
    | sort | uniq -c >"$root/$agent.connect"
  content=$(cat "$work/hello.txt" 2>/dev/null | tr -d '[:space:]')
  result=FAIL
  [[ $code -eq 0 && $content == ok ]] && result=PASS
  printf '%s %s exit=%s seconds=%s hello.txt=%q\n' "$agent" "$result" "$code" "$(($(date +%s) - start))" "$content" | tee "$root/$agent.status"
  echo "  connections: $(tr -s ' \n' ' ' <"$root/$agent.connect")"
  [[ -s $root/$agent.usage.jsonl ]] && jq -rs 'map(select(.prompt_tokens != null)) as $c
    | "  tokens: requests=\(length) no_usage=\(length - ($c | length)) prompt_first=\($c[0].prompt_tokens // 0)"
      + " prompt_max=\([$c[].prompt_tokens] | max // 0) prompt_sum=\([$c[].prompt_tokens] | add // 0)"
      + " cached_sum=\([$c[].cached_tokens // 0] | add // 0) completion_sum=\([$c[].completion_tokens // 0] | add // 0)"' \
    "$root/$agent.usage.jsonl" | tee -a "$root/$agent.status"
done
