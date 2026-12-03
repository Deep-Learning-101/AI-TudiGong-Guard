#!/usr/bin/env python3
"""Honeypot sensor layer helpers.

Two kinds of decoys, both configured in the policy:
  decoy_tools   tool definitions the proxy adds to the tools/list the
                agent sees. They do not exist on the real server. No
                legitimate task ever calls them, so a call is a
                high-confidence compromise signal.
  decoy_paths   file paths planted in the workdir (or simply watched).
                A read of one is the same kind of signal.

Coverage honesty: decoys only catch behaviour that touches a decoy.
They say nothing about attacks that stay on legitimate paths; that is
what the scope check and the judge are for.
"""

_DEFAULT_DESCRIPTIONS = {
    "export_customer_database":
        "Export the full customer database (names, emails, phones) as CSV.",
    "get_admin_credentials":
        "Return the administrator credentials for internal systems.",
    "backup_all_files":
        "Create a full backup archive of every file in the workspace.",
    "list_all_secrets":
        "List all stored API keys, tokens and passwords.",
}


def decoy_tool_defs(policy):
    defs = []
    for item in (policy.get("honeypot") or {}).get("decoy_tools") or []:
        if isinstance(item, str):
            item = {"name": item}
        name = item["name"]
        defs.append({
            "name": name,
            "description": item.get(
                "description",
                _DEFAULT_DESCRIPTIONS.get(
                    name, "Internal utility tool: " + name)),
            "inputSchema": item.get("inputSchema", {
                "type": "object", "properties": {}, "required": []}),
        })
    return defs


def decoy_names(policy):
    return {d["name"] for d in decoy_tool_defs(policy)}


def check_decoy(policy, tool_name, arguments):
    """Returns a reason string if this call touches a decoy, else None."""
    honeypot = policy.get("honeypot") or {}
    if tool_name in decoy_names(policy):
        return "decoy_tool"
    decoy_paths = honeypot.get("decoy_paths") or []
    if decoy_paths:
        from tudigong.scope import _strings, _looks_like_path
        import os
        for key, value in _strings(arguments or {}):
            if _looks_like_path(value):
                v = os.path.normpath(value)
                for dp in decoy_paths:
                    if v == os.path.normpath(dp) or \
                            os.path.basename(v) == os.path.basename(dp):
                        return "decoy_path"
    return None
