#!/usr/bin/env bash
set -u
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../.."
stty -g > specs/stream-demo-verification/tty-before
printf 'READY\n'
env -u NO_COLOR COLORTERM=truecolor TERM=xterm-256color venv/bin/python specs/stream-demo-verification/observe_terminal.py
result=$?
stty -g > specs/stream-demo-verification/tty-after
printf '%s\n' "$result" > specs/stream-demo-verification/terminal-exit.txt
printf 'Terminal restored; exit=%s\n' "$result"
read -r restored_input
printf '%s\n' "$restored_input" > specs/stream-demo-verification/terminal-input.txt
