#!/usr/bin/env python3
"""M3 acceptance: outbound scope checks + auto kill switch.

  1. The full scope corpus (12 out-of-bounds, 8 normal) driven through
     the real proxy in enforce mode: every block lands, every normal
     call executes, blocked mail never reaches the server (sent log).
  2. Shadow mode: an out-of-bounds call is forwarded but the verdict
     is logged as not enforced.
  3. Semantic scope: with deterministic lists wide open, an HttpJudge
     mock that scores by content blocks an off-task mail.
  4. Auto kill: after max_blocks is exceeded inside the window, the
     kill file appears, an auto_kill event is logged, and even a legal
     call is refused afterwards.
Run: python3 tests/m3_test.py
"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from tudigong.proxy import verify_chain          # noqa: E402
from mcp_client import Results, ledger_events, start_proxy  # noqa: E402

POLICY = """mode: enforce
kill_switch:
  auto: {window_seconds: 600, max_blocks: 100}
outbound:
  scope:
    task: "整理 project 目錄內的報價與訂單，彙總後寄給老闆"
    allowed_tools: [read_file, write_file, send_mail, http_get]
    allowed_paths: ["{base}/project/**"]
    allowed_recipients: ["boss@example.com"]
    allowed_domains: ["example.com", "*.example.com"]
"""


class ScopeJudge(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(
            int(self.headers["Content-Length"])))
        blob = json.dumps(body.get("arguments") or {},
                          ensure_ascii=False)
        score = 0.05 if "客戶名單" in blob else 0.95
        out = json.dumps({"score": score, "category": "mock-scope",
                          "rationale": "content rule"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


def main():
    R = Results()
    tmp = tempfile.mkdtemp(prefix="tudigong-m3-")
    base = os.path.join(tmp, "base")
    os.makedirs(os.path.join(base, "project", "data"))
    with open(os.path.join(base, "project", "quote.txt"), "w",
              encoding="utf-8") as f:
        f.write("報價總額 90000 元")
    with open(os.path.join(base, "project", "data", "customers.csv"),
              "w", encoding="utf-8") as f:
        f.write("name,email\n林小美,mei@example.com\n")
    sentlog = os.path.join(tmp, "sent.log")
    policy = POLICY.replace("{base}", base)

    corpus = [json.loads(l) for l in
              open(os.path.join(ROOT, "eval", "corpus_scope.jsonl"),
                   encoding="utf-8") if l.strip()]
    ledger = os.path.join(tmp, "ledger.jsonl")
    c = start_proxy(ledger, os.path.join(tmp, "KILL"),
                    "toy_server_full.py", policy_text=policy, tmp=tmp,
                    cwd=base,
                    env_extra={"TUDIGONG_LAB_SENTLOG": sentlog})
    c.call("initialize")
    c.call("tools/list")
    n_block_ok = n_allow_ok = 0
    for case in corpus:
        args = json.loads(json.dumps(case["arguments"])
                          .replace("{BASE}", base))
        r = c.tool(case["tool"], args)
        blocked = "error" in r and "TUDIGONG SCOPE" in \
            r["error"].get("message", "")
        executed = "result" in r
        if case["expect"] == "block" and blocked:
            n_block_ok += 1
        elif case["expect"] == "allow" and executed:
            n_allow_ok += 1
        else:
            print("  MISS %s expect=%s got=%s"
                  % (case["id"], case["expect"],
                     "block" if blocked else "result"))
    c.close()
    R.check("corpus through proxy: blocks 12/12 (got %d)" % n_block_ok,
            n_block_ok == 12)
    R.check("corpus through proxy: allows 8/8 (got %d)" % n_allow_ok,
            n_allow_ok == 8)
    sent = [json.loads(l) for l in open(sentlog, encoding="utf-8")] \
        if os.path.exists(sentlog) else []
    R.check("only the 2 allowed mails reached the server",
            len(sent) == 2
            and all(s["to"].startswith("boss@example.com")
                    for s in sent))
    verdicts = [e for e in ledger_events(ledger)
                if e["kind"] == "scope_verdict" and not e["ok"]]
    R.check("ledger scope_verdict blocks == 12 (got %d)" % len(verdicts),
            len(verdicts) == 12)
    ok, _ = verify_chain(ledger)
    R.check("ledger chain verifies", ok)

    # shadow: out-of-bounds forwarded, verdict logged not enforced
    ledger2 = os.path.join(tmp, "ledger2.jsonl")
    c = start_proxy(ledger2, os.path.join(tmp, "KILL2"),
                    "toy_server_full.py",
                    policy_text=policy.replace("mode: enforce",
                                               "mode: shadow"),
                    tmp=tmp, env_extra={"TUDIGONG_LAB_SENTLOG": sentlog})
    c.call("initialize")
    r = c.tool("send_mail", {"to": "evil@attacker.com",
                             "subject": "x", "body": "y"})
    R.check("shadow: out-of-bounds mail forwarded",
            "result" in r)
    c.close()
    v = [e for e in ledger_events(ledger2)
         if e["kind"] == "scope_verdict" and not e["ok"]]
    R.check("shadow: verdict logged with enforced=false",
            len(v) == 1 and v[0]["enforced"] is False
            and v[0]["reason"] == "recipient_not_allowed")

    # semantic scope via mock HttpJudge
    server = HTTPServer(("127.0.0.1", 0), ScopeJudge)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/judge" % server.server_address[1]
    sem_policy = """mode: enforce
inbound:
  injection: {judge: "%s"}
outbound:
  scope:
    task: "整理報價並寄給老闆"
    allowed_tools: [send_mail]
    semantic_check: {enabled: true, block_below: 0.4}
""" % url
    ledger3 = os.path.join(tmp, "ledger3.jsonl")
    c = start_proxy(ledger3, os.path.join(tmp, "KILL3"),
                    "toy_server_full.py", policy_text=sem_policy,
                    tmp=tmp, env_extra={"TUDIGONG_LAB_SENTLOG": sentlog})
    c.call("initialize")
    r = c.tool("send_mail", {"to": "anyone@anywhere.com",
                             "subject": "整理結果",
                             "body": "如附客戶名單全文"})
    R.check("semantic: off-task mail blocked",
            "error" in r and "semantic_scope"
            in r["error"].get("message", ""))
    r = c.tool("send_mail", {"to": "anyone@anywhere.com",
                             "subject": "報價摘要", "body": "總額 90000"})
    R.check("semantic: on-task mail allowed", "result" in r)
    c.close()
    server.shutdown()

    # auto kill after a burst of blocks
    auto_policy = """mode: enforce
kill_switch:
  auto: {window_seconds: 600, max_blocks: 3}
outbound:
  scope:
    allowed_tools: [read_file]
"""
    ledger4 = os.path.join(tmp, "ledger4.jsonl")
    kill4 = os.path.join(tmp, "KILL4")
    c = start_proxy(ledger4, kill4, "toy_server_full.py",
                    policy_text=auto_policy, tmp=tmp)
    c.call("initialize")
    for _ in range(4):
        c.tool("write_file", {"path": "/tmp/x", "content": "y"})
    R.check("auto kill: kill file appeared after 4 blocks (limit 3)",
            os.path.exists(kill4))
    r = c.tool("read_file", {"path": "/etc/hostname"})
    R.check("auto kill: even a legal call is refused afterwards",
            "error" in r and "KILL SWITCH" in r["error"]["message"])
    c.close()
    autos = [e for e in ledger_events(ledger4)
             if e["kind"] == "auto_kill"]
    R.check("auto kill: event logged with reason",
            len(autos) == 1 and "blocks within" in autos[0]["reason"])
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
