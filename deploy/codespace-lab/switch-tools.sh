#!/usr/bin/env bash
# Switch Hermes between its full native toolset and MCP-only mode.
# Usage: switch-tools.sh mcp-only|full
#   mcp-only  disable the built-in Hermes toolsets that can read files,
#             run commands or reach the network (file, terminal,
#             code_execution, browser, web, computer_use, delegation,
#             cronjob, connections, image_gen, video_gen, tts), so the
#             agent can only act through MCP servers (lab / tudigong_hf).
#             This is the deployment shape a guardrail proxy needs:
#             in the 2026-12-09 hands-on run the agent walked around
#             the guarded MCP path with its own file tools, because
#             stock Hermes keeps both doors open.
#   full      restore the stock Hermes toolsets.
# Only touches agent.disabled_toolsets in ~/.hermes/config.yaml;
# mcp_servers, model and everything else are left untouched.
set -eu
MODE="${1:-}"
case "$MODE" in mcp-only|full) ;; *) echo "usage: $0 mcp-only|full"; exit 2;; esac
MODE="$MODE" python3 - << 'PYEOF'
import os
import yaml
cfg_path = os.path.expanduser("~/.hermes/config.yaml")
cfg = yaml.safe_load(open(cfg_path, encoding="utf-8")) or {}
agent = cfg.setdefault("agent", {})
if os.environ["MODE"] == "mcp-only":
    agent["disabled_toolsets"] = [
        "browser", "code_execution", "computer_use", "connections",
        "cronjob", "delegation", "file", "image_gen", "terminal",
        "tts", "video_gen", "web",
    ]
else:
    agent.pop("disabled_toolsets", None)
cfg["agent"] = agent
with open(cfg_path, "w", encoding="utf-8") as f:
    yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
print("hermes toolsets:", os.environ["MODE"])
PYEOF
echo "restart hermes for the change to take effect"
