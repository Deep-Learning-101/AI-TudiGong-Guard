#!/usr/bin/env python3
"""Upstream MCP-over-HTTP server for M5 tests. Same tool behaviour as
toy_server_full.py, served over HTTP POST. Port from argv[1]."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

from toy_server_full import handle


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            msg = json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            self.send_response(400)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        resp = handle(msg)
        body = b"" if resp is None else \
            json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200 if resp is not None else 202)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
