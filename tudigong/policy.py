#!/usr/bin/env python3
"""Policy loading. A policy is a YAML or JSON file deep-merged over the
defaults below, so a client policy only states what it overrides.

Modes: shadow (record everything, block nothing except the kill switch
and honeypot decoys) and enforce (blocks take effect). Always start a new
deployment in shadow, calibrate, then switch to enforce.
"""
import copy
import json
import os

DEFAULTS = {
    "version": "0",
    "mode": "shadow",
    "inbound": {
        "pii": {"action": "mask"},
        "injection": {"judge": "heuristic",
                      "block_above": 0.85, "flag_above": 0.5},
        "definition_pinning": {"on_change": "warn"},   # warn | block
    },
    "outbound": {
        "scope": {
            "task": "",
            "allowed_tools": None,        # None = no tool restriction
            "allowed_paths": [],          # empty = no path restriction
            "allowed_domains": [],       # empty = no domain restriction
            "allowed_recipients": [],    # empty = no recipient restriction
            "semantic_check": {"enabled": False, "block_below": 0.4},
        },
        "high_risk": {"block_tools": []},
        # Source-tag flow control: an argument to a listed tool that
        # copies a >= min_match_chars verbatim fragment from an earlier
        # tool result is treated as tainted. Default off: enabling it
        # is a deployment decision, existing behaviour is unchanged.
        "taint_check": {"enabled": False, "min_match_chars": 12,
                        "tools": ["send_mail", "write_file"],
                        "action": "block"},          # block | flag
    },
    "kill_switch": {"auto": {"window_seconds": 600, "max_blocks": 5}},
    "honeypot": {"decoy_tools": [], "decoy_paths": [],
                 "on_trigger": "soft_stop"},          # alert | soft_stop
    "snapshot": {"workdir": None, "extra_paths": [],
                 "write_tools": ["write_file", "edit_file",
                                 "delete_file", "move_file"]},
}


def _merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_policy(path=None):
    if not path:
        return copy.deepcopy(DEFAULTS)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith((".yaml", ".yml")):
        import yaml
        data = yaml.safe_load(text) or {}
    else:
        data = json.loads(text)
    policy = _merge(DEFAULTS, data)
    policy["_path"] = os.path.abspath(path)
    return policy
