#!/usr/bin/env bash
# Launched by devcontainer postStartCommand on every codespace start.
# Runs the real setup in the background so the editor opens immediately;
# setup.sh is idempotent and exits at once once everything is done.
SETUP_DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.tudigong-lab-setup"
if [ -f "$HOME/.tudigong-lab-setup/done" ]; then
  echo "[lab] setup already completed; see deploy/codespace-lab/results/RESULTS.md"
  exit 0
fi
setsid nohup bash "$SETUP_DIR/setup.sh" >> "$HOME/lab-setup.log" 2>&1 < /dev/null &
echo "[lab] setup running in background; progress: tail -f ~/lab-setup.log"
