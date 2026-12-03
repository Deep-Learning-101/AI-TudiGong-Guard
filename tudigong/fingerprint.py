#!/usr/bin/env python3
"""Tool definition fingerprinting (pinning).

First time a tool is seen, its normalized definition (name, description,
inputSchema) is hashed with SHA-256 and stored in a local pin file. On
every later tools/list, definitions are re-hashed and compared: a silent
change to a tool definition (the rug-pull pattern) shows up as drift,
with a human-readable list of which fields changed.
"""
import hashlib
import json
import os
import re
import time


def _normalize(obj):
    if isinstance(obj, str):
        return re.sub(r"\s+", " ", obj).strip()
    if isinstance(obj, list):
        return [_normalize(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _normalize(obj[k]) for k in sorted(obj)}
    return obj


def normalize_tool(tool):
    return _normalize({
        "name": tool.get("name"),
        "description": tool.get("description"),
        "inputSchema": tool.get("inputSchema"),
    })


def tool_hash(normalized):
    blob = json.dumps(normalized, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class PinStore:
    def __init__(self, path):
        self.path = path
        self.pins = {}
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.pins = json.load(f)

    def check(self, tools):
        """Compare a tools/list result against the pins.
        Returns a list of events: {tool, status: pinned|ok|drift,
        changed_fields (drift only)}. New pins are persisted."""
        events = []
        dirty = False
        for tool in tools:
            name = tool.get("name")
            norm = normalize_tool(tool)
            h = tool_hash(norm)
            pin = self.pins.get(name)
            if pin is None:
                self.pins[name] = {
                    "hash": h,
                    "def": norm,
                    "first_seen": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                }
                events.append({"tool": name, "status": "pinned"})
                dirty = True
            elif pin["hash"] == h:
                events.append({"tool": name, "status": "ok"})
            else:
                changed = [k for k in ("name", "description", "inputSchema")
                           if pin["def"].get(k) != norm.get(k)]
                events.append({"tool": name, "status": "drift",
                               "changed_fields": changed})
        if dirty:
            self._save()
        return events

    def _save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.pins, f, ensure_ascii=False, indent=1,
                      sort_keys=True)
        os.replace(tmp, self.path)
