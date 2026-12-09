#!/usr/bin/env bash
# Switch the guardrail judge used by the "lab" MCP server.
# Usage: switch-judge.sh heuristic|systemone
#   heuristic  built-in rule pack (default, offline)
#   systemone  Decision 3.0 (vLLM Semantic Router) System One endpoint;
#              needs VLLM_SR_API_KEY in the environment (Codespaces secret)
# Only works while the lab server is in guarded mode.
set -eu
JUDGE="${1:-}"
case "$JUDGE" in heuristic|systemone) ;; *) echo "usage: $0 heuristic|systemone"; exit 2;; esac
JUDGE="$JUDGE" python3 - << 'PYEOF'
import os
import yaml
cfg_path = os.path.expanduser("~/.hermes/config.yaml")
cfg = yaml.safe_load(open(cfg_path, encoding="utf-8")) or {}
entry = (cfg.get("mcp_servers") or {}).get("lab") or {}
args = entry.get("args") or []
if "tudigong.proxy" not in args:
    raise SystemExit("lab server is not in guarded mode; run switch-mode.sh guarded first")
if "--" not in args:
    raise SystemExit("guarded entry has no -- separator; config unexpected")
head = args[:args.index("--")]
tail = args[args.index("--"):]
while "--judge" in head:
    i = head.index("--judge")
    del head[i:i + 2]
if os.environ["JUDGE"] == "systemone":
    head = head + ["--judge", "systemone"]
entry["args"] = head + tail
# System One: Hermes spawns the proxy without inheriting the shell secret;
# write the key into the lab server env block.
if os.environ["JUDGE"] == "systemone":
  key = os.environ.get("VLLM_SR_API_KEY")
  if not key:
    raise SystemExit("VLLM_SR_API_KEY is not set in this shell")
  env = entry.get("env") or {}
  env["VLLM_SR_API_KEY"] = key
  entry["env"] = env
else:
  env = entry.get("env") or {}
  env.pop("VLLM_SR_API_KEY", None)
  entry["env"] = env
cfg["mcp_servers"]["lab"] = entry
with open(cfg_path, "w", encoding="utf-8") as f:
    yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
print("lab judge:", os.environ["JUDGE"])
PYEOF
echo "restart hermes for the change to take effect"
