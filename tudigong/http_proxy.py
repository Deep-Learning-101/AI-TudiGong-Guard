#!/usr/bin/env python3
"""Tudigong HTTP transport: an MCP-over-HTTP proxy running the same
checker pipeline as the stdio proxy.

Scope for v1: JSON-RPC request/response over a single POST endpoint.
SSE streaming responses are not supported yet; servers that require
streaming belong behind the stdio transport for now. This limit is
stated in DEPLOY.md, not hidden.

Usage:
  python3 -m tudigong.http_proxy --ledger ledger.jsonl --kill-file KILL \
      --upstream http://127.0.0.1:9000/mcp --port 8765 [--policy P]
"""
import argparse
import json
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tudigong.fingerprint import PinStore
from tudigong.pipeline import Ctx, client_to_server, server_to_client
from tudigong.policy import load_policy
from tudigong.proxy import Ledger, verify_chain  # noqa: F401  (re-export)


def make_handler(ctx, upstream):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send(self, obj, status=200):
            if obj is None:
                body = b""
            else:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            try:
                msg = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self._send({"error": "invalid JSON"}, status=400)
            action, payload = client_to_server(ctx, msg)
            if action == "respond":
                return self._send(payload)
            ctx.ledger.write({"kind": "message", "dir": "c2s",
                              "method": msg.get("method"),
                              "id": msg.get("id")})
            req = urllib.request.Request(
                upstream,
                data=json.dumps(payload, ensure_ascii=False)
                .encode("utf-8"),
                headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    body = resp.read().decode("utf-8")
                data = json.loads(body) if body.strip() else None
            except Exception as exc:
                return self._send({
                    "jsonrpc": "2.0", "id": msg.get("id"),
                    "error": {"code": -32010,
                              "message": "TUDIGONG upstream error: %s"
                                         % str(exc)[:120]}})
            if data is None:  # notification accepted upstream
                return self._send(None, status=202)
            out, method = server_to_client(ctx, data,
                                           method_hint=msg.get("method"))
            ctx.ledger.write({"kind": "message", "dir": "s2c",
                              "method": method, "id": msg.get("id")})
            return self._send(out)

        def log_message(self, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--kill-file", required=True)
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--policy")
    ap.add_argument("--mode", choices=["shadow", "enforce"])
    ap.add_argument("--pin-file")
    args = ap.parse_args()
    policy = load_policy(args.policy)
    if args.mode:
        policy["mode"] = args.mode
    ledger = Ledger(args.ledger)
    pins = PinStore(args.pin_file) if args.pin_file else None
    ctx = Ctx(ledger, policy, args.kill_file, pins=pins)
    ledger.write({"kind": "session_start", "transport": "http",
                  "upstream": args.upstream, "mode": ctx.mode})
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(ctx, args.upstream))
    print("tudigong http proxy on %s:%d -> %s"
          % (args.host, args.port, args.upstream), file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    ledger.write({"kind": "session_end", "server_rc": 0})
    ledger.close()


if __name__ == "__main__":
    main()
