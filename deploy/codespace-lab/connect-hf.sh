#!/usr/bin/env bash
# Add the hosted HF guard endpoint as a second MCP server in Hermes.
# Usage: connect-hf.sh https://deeplearning101-tudigong-demo.hf.space/mcp-guard/<token>
# Get the URL from the Space tab "接你的 Agent" (a fresh token is needed
# after every Space restart).
set -eu
URL="${1:-}"
case "$URL" in https://*/mcp-guard/*) ;; *) echo "usage: $0 <mcp-guard url>"; exit 2;; esac
URL="$URL" python3 - << 'PYEOF'
import os
import yaml
cfg_path = os.path.expanduser("~/.hermes/config.yaml")
cfg = yaml.safe_load(open(cfg_path, encoding="utf-8")) or {}
cfg.setdefault("mcp_servers", {})["tudigong_hf"] = {"url": os.environ["URL"]}
with open(cfg_path, "w", encoding="utf-8") as f:
    yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
print("tudigong_hf server added")
PYEOF
echo "restart hermes for the change to take effect"
