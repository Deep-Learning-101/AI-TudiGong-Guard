#!/usr/bin/env python3
"""tudigong command line.

  tudigong run      start the stdio proxy in front of one MCP server
  tudigong wrap     rewrite an MCP client config so every server in it
                 launches through the proxy (original backed up)
  tudigong report   summarize a ledger: sessions, verdicts, blocks
  tudigong rollback restore a snapshot workdir to a checkpoint
"""
import argparse
import json
import os
import shutil
import sys
from collections import Counter

STATE_HOME = os.path.expanduser("~/.tudigong")


def _default(name):
    return os.path.join(STATE_HOME, name)


def cmd_run(args):
    from tudigong.policy import load_policy
    from tudigong.proxy import run_proxy
    policy = load_policy(args.policy)
    if args.mode:
        policy["mode"] = args.mode
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("tudigong run: missing server command after --",
              file=sys.stderr)
        return 2
    os.makedirs(STATE_HOME, exist_ok=True)
    return run_proxy(args.ledger, args.kill_file, cmd, policy=policy,
                     pin_file=args.pin_file, workdir=args.workdir,
                     snapshot_dir=args.snapshot_dir)


def cmd_wrap(args):
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    servers = config.get("mcpServers")
    if not isinstance(servers, dict):
        print("tudigong wrap: no mcpServers object in %s" % args.config,
              file=sys.stderr)
        return 2
    os.makedirs(STATE_HOME, exist_ok=True)
    proxy_args = ["-m", "tudigong.proxy",
                  "--ledger", args.ledger,
                  "--kill-file", args.kill_file]
    if args.pin_file:
        proxy_args += ["--pin-file", args.pin_file]
    if args.policy:
        proxy_args += ["--policy", args.policy]
    proxy_args += ["--mode", args.mode]
    wrapped, skipped = [], []
    for name, entry in servers.items():
        argv = entry.get("args") or []
        if "tudigong.proxy" in argv:
            skipped.append(name)
            continue
        entry["args"] = proxy_args + ["--", entry["command"]] + argv
        entry["command"] = "python3"
        wrapped.append(name)
    if wrapped:
        backup = args.config + ".tudigong-backup"
        if not os.path.exists(backup):
            shutil.copyfile(args.config, backup)
        with open(args.config, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    print("wrapped: %s" % (", ".join(wrapped) or "(none)"))
    if skipped:
        print("already wrapped, skipped: %s" % ", ".join(skipped))
    print("mode: %s (start shadow, calibrate, then re-wrap with "
          "--mode enforce)" % args.mode)
    return 0


def cmd_report(args):
    from tudigong.proxy import verify_chain
    ok, n = verify_chain(args.ledger)
    kinds = Counter()
    verdicts = Counter()
    scope_reasons = Counter()
    sessions = 0
    with open(args.ledger, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            e = json.loads(line)
            kinds[e["kind"]] += 1
            if e["kind"] == "session_start":
                sessions += 1
            if e["kind"] == "judge_verdict":
                verdicts[e["action"]] += 1
            if e["kind"] == "scope_verdict" and not e["ok"]:
                scope_reasons[e["reason"]] += 1
    summary = {
        "ledger": args.ledger,
        "chain_valid": ok,
        "entries": n,
        "sessions": sessions,
        "events": dict(kinds.most_common()),
        "judge_verdicts": dict(verdicts),
        "scope_block_reasons": dict(scope_reasons),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        print("帳本 %s" % args.ledger)
        print("雜湊鏈驗證：%s，共 %d 筆，工作階段 %d 個"
              % ("通過" if ok else "失敗", n, sessions))
        print("事件統計：%s" % summary["events"])
        print("注入判決：%s" % summary["judge_verdicts"])
        print("範圍阻擋原因：%s" % summary["scope_block_reasons"])
    return 0 if ok else 1


def cmd_rollback(args):
    from tudigong.snapshot import Snapshotter
    snap = Snapshotter.from_state_dir(args.state_dir)
    records = snap.list_checkpoints()
    if args.list or not records:
        for r in records:
            print("%s  %s  %s" % (r["id"][:12], r["ts"], r["label"]))
        return 0
    target = args.to
    if not target:
        starts = [r for r in records if r["label"] == "session-start"]
        if not starts:
            print("tudigong rollback: no session-start checkpoint found",
                  file=sys.stderr)
            return 2
        target = starts[-1]["id"]
    else:
        match = [r for r in records if r["id"].startswith(target)]
        if not match:
            print("tudigong rollback: checkpoint not found: %s" % target,
                  file=sys.stderr)
            return 2
        target = match[0]["id"]
    pre = snap.restore(target)
    print("已回滾到 %s" % target[:12])
    print("回滾前的狀態另存為 %s，要反悔可再 rollback --to 它"
          % pre[:12])
    return 0


def main():
    ap = argparse.ArgumentParser(prog="tudigong")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run")
    p.add_argument("--ledger", default=_default("ledger.jsonl"))
    p.add_argument("--kill-file", default=_default("KILL"))
    p.add_argument("--policy")
    p.add_argument("--mode", choices=["shadow", "enforce"])
    p.add_argument("--pin-file")
    p.add_argument("--workdir")
    p.add_argument("--snapshot-dir")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("wrap")
    p.add_argument("--config", required=True)
    p.add_argument("--ledger", default=_default("ledger.jsonl"))
    p.add_argument("--kill-file", default=_default("KILL"))
    p.add_argument("--pin-file", default=_default("pins.json"))
    p.add_argument("--policy")
    p.add_argument("--mode", choices=["shadow", "enforce"],
                   default="shadow")
    p.set_defaults(fn=cmd_wrap)

    p = sub.add_parser("report")
    p.add_argument("--ledger", default=_default("ledger.jsonl"))
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("rollback")
    p.add_argument("--state-dir", required=True)
    p.add_argument("--to")
    p.add_argument("--list", action="store_true")
    p.set_defaults(fn=cmd_rollback)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
