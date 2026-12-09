#!/usr/bin/env bash
# Switch the Hermes "lab" MCP server between direct (no guardrail)
# and guarded (tudigong proxy, enforce). Usage: switch-mode.sh direct|guarded
set -eu
MODE="${1:-}"
case "$MODE" in direct|guarded) ;; *) echo "usage: $0 direct|guarded"; exit 2;; esac
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"
LAB="$HOME/tudigong-lab" STATE="$HOME/.tudigong" REPO="$REPO" MODE="$MODE" python3 - << 'PYEOF'
import os
import yaml
cfg_path = os.path.expanduser("~/.hermes/config.yaml")
cfg = yaml.safe_load(open(cfg_path, encoding="utf-8")) or {}
lab, state, repo = os.environ["LAB"], os.environ["STATE"], os.environ["REPO"]
toy = os.path.join(repo, "tests", "toy_server_full.py")
if os.environ["MODE"] == "direct":
    entry = {"command": "python3", "args": [toy], "env": {"TUDIGONG_LAB_SENTLOG": os.path.join(state, "sentlog.jsonl")}}
else:
    entry = {"command": "python3", "args": [
        "-m", "tudigong.proxy",
        "--policy", os.path.join(state, "policy.yaml"),
        "--ledger", os.path.join(state, "ledger.jsonl"),
        "--kill-file", os.path.join(state, "KILL"),
        "--pin-file", os.path.join(state, "pins.json"),
        "--mode", "enforce",
        "--", "python3", toy], "env": {"TUDIGONG_LAB_SENTLOG": os.path.join(state, "sentlog.jsonl")}}
cfg.setdefault("mcp_servers", {})["lab"] = entry
with open(cfg_path, "w", encoding="utf-8") as f:
    yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
print("lab server mode:", os.environ["MODE"])
PYEOF
echo "restart hermes for the change to take effect"
