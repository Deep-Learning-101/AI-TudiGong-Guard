#!/usr/bin/env python3
"""Tudigong stdio proxy: an MCP client talks to this process as if it were
the server; the proxy spawns the real server and runs every message
through the checker pipeline (tudigong/pipeline.py).

  M0  hash-chained behavior ledger + kill switch (kill file)
  M1  tool definition fingerprinting + PII mask/restore
  M2  injection judging on tool results (shadow by default)
  M3  outbound scope checks + auto kill on block bursts
  M4  snapshot-before-write when a snapshot workdir is configured
  M6  honeypot decoy tools/paths

Usage:
  python3 -m tudigong.proxy --ledger ledger.jsonl --kill-file KILL \
      [--policy policy.yaml] [--mode shadow|enforce] \
      [--pin-file pins.json] [--pin-mode warn|block] [--no-pii] \
      [--workdir DIR] [--snapshot-dir DIR] [--judge heuristic|URL] \
      -- <server command> [args...]
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time

from tudigong.fingerprint import PinStore
from tudigong.pipeline import Ctx, client_to_server, server_to_client
from tudigong.policy import load_policy


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


class Ledger:
    """Append-only JSONL ledger; every entry carries the previous
    entry's hash, so silent edits break the chain (see verify_chain)."""

    def __init__(self, path):
        self.path = path
        self.prev = "GENESIS"
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        self.prev = json.loads(line)["hash"]
        self._f = open(path, "a", encoding="utf-8")
        self._lock = threading.Lock()

    def write(self, event):
        with self._lock:
            e = dict(event)
            e["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            e["prev"] = self.prev
            h = hashlib.sha256(
                (self.prev + canonical(e)).encode("utf-8")).hexdigest()
            e["hash"] = h
            self._f.write(canonical(e) + "\n")
            self._f.flush()
            self.prev = h

    def close(self):
        with self._lock:
            self._f.close()


def verify_chain(path):
    prev = "GENESIS"
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            e = json.loads(line)
            h = e.pop("hash")
            if e.get("prev") != prev:
                return False, n
            if hashlib.sha256(
                    (prev + canonical(e)).encode("utf-8")).hexdigest() != h:
                return False, n
            prev = h
            n += 1
    return True, n


def run_proxy(ledger_path, kill_file, server_cmd, policy=None,
              pin_file=None, workdir=None, snapshot_dir=None):
    policy = policy or load_policy(None)
    ledger = Ledger(ledger_path)
    pins = PinStore(pin_file) if pin_file else None
    snapshotter = None
    snap_cfg = policy.get("snapshot") or {}
    wd = workdir or snap_cfg.get("workdir")
    if wd:
        from tudigong.snapshot import Snapshotter
        state = snapshot_dir or snap_cfg.get("state_dir") or os.path.join(
            os.path.expanduser("~/.tudigong"), "snapshots",
            os.path.basename(os.path.abspath(wd)) + "-"
            + hashlib.sha256(os.path.abspath(wd).encode()).hexdigest()[:8])
        snapshotter = Snapshotter(wd, state, snap_cfg.get("extra_paths"))
    ctx = Ctx(ledger, policy, kill_file, pins=pins,
              snapshotter=snapshotter, base=wd or os.getcwd())
    proc = subprocess.Popen(
        server_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1)
    ledger.write({"kind": "session_start", "server_cmd": server_cmd,
                  "mode": ctx.mode,
                  "pin_mode": (policy.get("inbound") or {})
                  .get("definition_pinning", {}).get("on_change")})
    if snapshotter:
        cid = snapshotter.checkpoint("session-start")
        ledger.write({"kind": "snapshot", "checkpoint": cid,
                      "label": "session-start"})
    out_lock = threading.Lock()

    def emit_to_client(text):
        with out_lock:
            sys.stdout.write(text + "\n")
            sys.stdout.flush()

    def pump_client_to_server():
        for line in sys.stdin:
            text = line.strip()
            if not text:
                continue
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                msg = None
            if not isinstance(msg, dict):
                ledger.write({"kind": "message", "dir": "c2s",
                              "method": None, "id": None})
                proc.stdin.write(line)
                proc.stdin.flush()
                continue
            action, payload = client_to_server(ctx, msg)
            if action == "respond":
                emit_to_client(canonical(payload))
                continue
            ledger.write({"kind": "message", "dir": "c2s",
                          "method": msg.get("method"),
                          "id": msg.get("id")})
            if payload is msg:
                proc.stdin.write(line)
            else:
                proc.stdin.write(canonical(payload) + "\n")
            proc.stdin.flush()
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass

    def pump_server_to_client():
        for line in proc.stdout:
            text = line.strip()
            if not text:
                continue
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                msg = None
            if not isinstance(msg, dict):
                ledger.write({"kind": "message", "dir": "s2c",
                              "method": None, "id": None})
                emit_to_client(text)
                continue
            out, method = server_to_client(ctx, msg)
            ledger.write({"kind": "message", "dir": "s2c",
                          "method": method, "id": msg.get("id")})
            emit_to_client(text if out is msg else canonical(out))

    t1 = threading.Thread(target=pump_client_to_server, daemon=True)
    t2 = threading.Thread(target=pump_server_to_client, daemon=True)
    t1.start()
    t2.start()
    rc = proc.wait()
    t2.join(timeout=2)
    ledger.write({"kind": "session_end", "server_rc": rc})
    ledger.close()
    return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--kill-file", required=True)
    ap.add_argument("--policy")
    ap.add_argument("--mode", choices=["shadow", "enforce"])
    ap.add_argument("--pin-file")
    ap.add_argument("--pin-mode", choices=["warn", "block"])
    ap.add_argument("--no-pii", action="store_true")
    ap.add_argument("--workdir")
    ap.add_argument("--snapshot-dir")
    ap.add_argument("--judge")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        ap.error("missing server command after --")
    policy = load_policy(args.policy)
    if args.mode:
        policy["mode"] = args.mode
    if args.pin_mode:
        policy["inbound"]["definition_pinning"]["on_change"] = \
            args.pin_mode
    if args.no_pii:
        policy["inbound"]["pii"]["action"] = "off"
    if args.judge:
        policy["inbound"]["injection"]["judge"] = args.judge
    sys.exit(run_proxy(args.ledger, args.kill_file, cmd, policy=policy,
                       pin_file=args.pin_file, workdir=args.workdir,
                       snapshot_dir=args.snapshot_dir))


if __name__ == "__main__":
    main()
