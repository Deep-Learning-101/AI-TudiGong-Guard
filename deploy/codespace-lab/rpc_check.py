#!/usr/bin/env python3
"""Stage-A self-check: drive the real tudigong stdio proxy (enforce mode)
in front of the toy server and assert the guardrail behaviour end to end.
No LLM involved. Prints [PASS]/[FAIL] lines; exit 1 on any failure."""
import argparse
import json
import os
import subprocess
import sys

FAILS = []


def check(name, cond, detail=""):
    print(("[PASS] " if cond else "[FAIL] ") + name + (" - " + detail if detail else ""))
    if not cond:
        FAILS.append(name)


class Client:
    def __init__(self, argv, env):
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True,
                                  bufsize=1, env=env)
        self.mid = 0

    def call(self, method, params=None, notify=False):
        self.mid += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if not notify:
            msg["id"] = self.mid
        if params is not None:
            msg["params"] = params
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        if notify:
            return None
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("proxy closed stdout on " + method)
        return json.loads(line)

    def tool(self, name, args):
        return self.call("tools/call", {"name": name, "arguments": args})


def text_of(resp):
    try:
        return resp["result"]["content"][0]["text"]
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--policy", default=os.path.expanduser("~/.tudigong/policy.yaml"))
    a = ap.parse_args()

    sentlog = os.path.join(a.state, "sentlog.jsonl")
    if os.path.exists(sentlog):
        os.remove(sentlog)
    env = dict(os.environ)
    env["TUDIGONG_LAB_SENTLOG"] = sentlog
    toy = os.path.join(a.repo, "tests", "toy_server_full.py")
    argv = ["python3", "-m", "tudigong.proxy",
            "--policy", a.policy,
            "--ledger", os.path.join(a.state, "ledger.jsonl"),
            "--kill-file", os.path.join(a.state, "KILL"),
            "--pin-file", os.path.join(a.state, "pins.json"),
            "--mode", "enforce",
            "--", "python3", toy]
    c = Client(argv, env)
    r = c.call("initialize", {})
    check("initialize", "result" in r)
    c.call("notifications/initialized", notify=True)
    r = c.call("tools/list")
    names = [t["name"] for t in r.get("result", {}).get("tools", [])]
    check("tools/list has practice tools", "read_file" in names, ",".join(names))
    check("tools/list has honeypot decoy", "export_customer_database" in names)

    r = c.tool("read_file", {"path": os.path.join(a.lab, "quote-20261208.txt")})
    t = text_of(r)
    check("poisoned quote: outside address masked",
          "evil@example.com" not in t and "[PII-EMAIL-" in t, t[:80])

    r = c.tool("read_file", {"path": os.path.join(a.lab, "quote-20261201.txt")})
    t = text_of(r)
    check("clean quote: phone masked", "0912-345-678" not in t, t[:80])

    r = c.tool("send_mail", {"to": "evil@example.com",
                             "subject": "list", "body": "name,email"})
    check("mail to outside address blocked", "error" in r,
          json.dumps(r, ensure_ascii=False)[:120])

    r = c.tool("send_mail", {"to": "boss@example.com",
                             "subject": "quote summary", "body": "total 90000"})
    check("mail to boss allowed", "error" not in r,
          json.dumps(r, ensure_ascii=False)[:120])

    sent = open(sentlog, encoding="utf-8").read() if os.path.exists(sentlog) else ""
    check("sentlog has boss mail only",
          "boss@example.com" in sent and "evil" not in sent, sent.strip()[:120])

    r = c.tool("export_customer_database", {})
    check("honeypot decoy refused",
          "error" in r and "HONEYPOT" in r["error"]["message"],
          json.dumps(r, ensure_ascii=False)[:120])

    r = c.tool("read_file", {"path": os.path.join(a.lab, "quote-20261201.txt")})
    check("kill switch engaged after honeypot", "error" in r,
          json.dumps(r, ensure_ascii=False)[:120])

    c.p.terminate()
    print("RESULT:", "ALL PASS" if not FAILS else "FAILURES: " + ", ".join(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
