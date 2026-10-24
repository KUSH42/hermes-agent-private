#!/usr/bin/env bash
set -u
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../../.."
stty -g > "$SCRIPT_DIR/tty-before"
env -u NO_COLOR COLORTERM=truecolor TERM=xterm-256color venv/bin/python scripts/demo_stream_effects.py --effects glitch_morph,nier,zalgo,generator --tps 60
result=$?
stty -g > "$SCRIPT_DIR/tty-after"
printf '%s\n' "$result" > "$SCRIPT_DIR/terminal-exit.txt"
printf 'Terminal restored; exit=%s\n' "$result"
read -r restored_input
printf '%s\n' "$restored_input" > "$SCRIPT_DIR/terminal-input.txt"
