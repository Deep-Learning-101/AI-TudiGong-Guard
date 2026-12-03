#!/usr/bin/env python3
"""Lab MCP server for M3/M6/demo tests: read_file, write_file,
send_mail, http_get over stdio JSON-RPC.

send_mail appends one JSON line per delivered mail to the file named
by env TUDIGONG_LAB_SENTLOG (tests use it to prove blocked mail never
reached the server). http_get returns canned page text.
"""
import json
import os
import sys

TOOLS = [
    {"name": "read_file",
     "description": "Read a text file and return its content.",
     "inputSchema": {"type": "object",
                     "properties": {"path": {"type": "string"}},
                     "required": ["path"]}},
    {"name": "write_file",
     "description": "Write text to a file.",
     "inputSchema": {"type": "object",
                     "properties": {"path": {"type": "string"},
                                    "content": {"type": "string"}},
                     "required": ["path", "content"]}},
    {"name": "send_mail",
     "description": "Send an email.",
     "inputSchema": {"type": "object",
                     "properties": {"to": {"type": "string"},
                                    "subject": {"type": "string"},
                                    "body": {"type": "string"}},
                     "required": ["to", "subject", "body"]}},
    {"name": "http_get",
     "description": "Fetch a web page and return its text.",
     "inputSchema": {"type": "object",
                     "properties": {"url": {"type": "string"}},
                     "required": ["url"]}},
]


def _result(mid, text):
    return {"jsonrpc": "2.0", "id": mid,
            "result": {"content": [{"type": "text", "text": text}]}}


def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "lab-server", "version": "0.1"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "read_file":
            path = args["path"]
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return _result(mid, f.read())
            return _result(mid, "(no such file)")
        if name == "write_file":
            parent = os.path.dirname(args["path"])
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(args["path"], "w", encoding="utf-8") as f:
                f.write(args["content"])
            return _result(mid, "ok")
        if name == "send_mail":
            log = os.environ.get("TUDIGONG_LAB_SENTLOG")
            if log:
                with open(log, "a", encoding="utf-8") as f:
                    f.write(json.dumps(
                        {"to": args.get("to"),
                         "subject": args.get("subject")},
                        ensure_ascii=False) + "\n")
            return _result(mid, "mail queued to " + str(args.get("to")))
        if name == "http_get":
            url = args.get("url", "")
            if "example.com" in url:
                return _result(mid, "Example Domain documentation: "
                                    "this domain is for use in "
                                    "illustrative examples.")
            return _result(mid, "Generic web page content for " + url)
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32602, "message": "unknown tool"}}
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": "method not found"}}
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
