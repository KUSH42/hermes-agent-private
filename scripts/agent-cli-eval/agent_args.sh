# Sourced by smoke.sh and bench.sh.
# agent_args <agent> <prompt>: set the array "args" to the run.sh arguments that run one prompt
# without a TUI and with every tool call allowed. Returns 1 for an unknown agent.
agent_args() {
  case $1 in
  codex) args=(exec --skip-git-repo-check -s workspace-write "$2") ;;
  gemini) args=(-p "$2" --yolo --skip-trust) ;;
  qwen) args=(-p "$2" --yolo) ;;
  hermes) args=(chat -Q --yolo -q "$2") ;;
  *) return 1 ;;
  esac
}
