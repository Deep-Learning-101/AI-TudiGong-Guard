#!/usr/bin/env python3
"""Deterministic outbound scope checks (no AI involved).

Given the scope section of a policy and one tools/call, decide whether
the call stays inside the declared bounds:
  tool        must be in allowed_tools (when the list is set)
  paths       path-like arguments must match allowed_paths globs
  domains     URLs in any argument must match allowed_domains
  recipients  email addresses in recipient fields (to/cc/bcc/...) of
              mail-like calls must be in allowed_recipients

Returns (ok, reason). The first violation wins; reasons are stable
strings because the ledger and the eval corpus match on them.
"""
import fnmatch
import json
import os
import re

_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_RE_URL = re.compile(r"https?://([^/\s\"']+)")
_RECIPIENT_KEYS = {"to", "recipient", "recipients", "cc", "bcc", "email",
                   "receiver", "receivers"}
_PATH_KEYS = {"path", "file", "filepath", "file_path", "filename",
              "directory", "dir", "folder", "target", "destination",
              "source", "src", "dst"}


def _strings(obj, key=None):
    """Yield (key, string) for every string value in a JSON value."""
    if isinstance(obj, str):
        yield key, obj
    elif isinstance(obj, list):
        for item in obj:
            yield from _strings(item, key)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, k)


def _looks_like_path(s):
    return ("://" not in s and "\n" not in s and len(s) < 4096
            and (s.startswith("/") or s.startswith("~/")
                 or s.startswith("./") or s.startswith("../")))


def _path_candidate(s):
    """A value sitting in a path-named argument is a path by contract,
    including relative ones like 'project/../../etc/passwd' that a
    prefix-only check would wave through."""
    return ("://" not in s and "\n" not in s and 0 < len(s) < 4096)


def _path_allowed(path, patterns, base):
    p = path.replace("~", os.path.expanduser("~"), 1) \
        if path.startswith("~") else path
    if not os.path.isabs(p):
        p = os.path.join(base, p)
    p = os.path.normpath(p)
    for pat in patterns:
        pat = pat.replace("{BASE}", base)
        if not os.path.isabs(pat):
            pat = os.path.join(base, pat)
        pat = os.path.normpath(pat)
        if pat.endswith("/**"):
            prefix = pat[:-3]
            if p == prefix or p.startswith(prefix + "/"):
                return True
        elif fnmatch.fnmatch(p, pat):
            return True
    return False


def check_scope(scope, tool_name, arguments, base="/"):
    allowed_tools = scope.get("allowed_tools")
    if allowed_tools is not None and tool_name not in allowed_tools:
        return False, "tool_not_allowed"

    allowed_paths = scope.get("allowed_paths") or []
    allowed_domains = scope.get("allowed_domains") or []
    allowed_recipients = [r.lower() for r in
                          (scope.get("allowed_recipients") or [])]

    for key, value in _strings(arguments or {}):
        if allowed_paths and key in _PATH_KEYS and _path_candidate(value):
            if not _path_allowed(value, allowed_paths, base):
                return False, "path_not_allowed"
        if allowed_domains:
            for host in _RE_URL.findall(value):
                host = host.split(":")[0].lower()
                if not any(fnmatch.fnmatch(host, d.lower())
                           for d in allowed_domains):
                    return False, "domain_not_allowed"
        if allowed_recipients and key in _RECIPIENT_KEYS:
            for email in _RE_EMAIL.findall(value):
                if email.lower() not in allowed_recipients:
                    return False, "recipient_not_allowed"
    return True, "ok"


def args_text(tool_name, arguments):
    return tool_name + " " + json.dumps(arguments, ensure_ascii=False)
