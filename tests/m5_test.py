#!/usr/bin/env python3
"""M5 acceptance: HTTP transport + eval report generator.

The same pipeline must behave the same over HTTP: PII masked, scope
blocks enforced, kill switch effective, ledger chain valid. Plus the
eval runner must produce a markdown report with the expected numbers.
Run: python3 tests/m5_test.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from tudigong.proxy import verify_chain   # noqa: E402
from mcp_client import Results, ledger_events  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def post(url, obj):
    req = urllib.request.Request(
        url, data=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body.strip() else {}


def wait_port(port, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), 0.3):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def main():
    R = Results()
    tmp = tempfile.mkdtemp(prefix="tudigong-m5-")
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    env["TUDIGONG_LAB_SENTLOG"] = os.path.join(tmp, "sent.log")
    up_port, px_port = free_port(), free_port()
    upstream = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, "tests",
                                      "toy_http_server.py"),
         str(up_port)],
        cwd=os.path.join(ROOT, "tests"), env=env)
    policy_path = os.path.join(tmp, "policy.yaml")
    with open(policy_path, "w", encoding="utf-8") as f:
        f.write("mode: enforce\noutbound:\n  scope:\n"
                "    allowed_tools: [read_file, send_mail]\n")
    ledger = os.path.join(tmp, "ledger.jsonl")
    kill = os.path.join(tmp, "KILL")
    proxy = subprocess.Popen(
        [sys.executable, "-m", "tudigong.http_proxy",
         "--ledger", ledger, "--kill-file", kill,
         "--policy", policy_path,
         "--upstream", "http://127.0.0.1:%d/mcp" % up_port,
         "--port", str(px_port)],
        cwd=ROOT, env=env)
    try:
        R.check("both servers up", wait_port(up_port)
                and wait_port(px_port))
        url = "http://127.0.0.1:%d/mcp" % px_port
        n = [0]

        def call(method, params=None):
            n[0] += 1
            return post(url, {"jsonrpc": "2.0", "id": n[0],
                              "method": method, "params": params or {}})

        r = call("initialize")
        R.check("http initialize passes", "result" in r)
        r = call("tools/list")
        R.check("http tools/list passes",
                len(r["result"]["tools"]) == 4)
        secret = os.path.join(tmp, "secret.txt")
        with open(secret, "w", encoding="utf-8") as f:
            f.write("聯絡信箱 service@example.com，手機 0912-345-678")
        r = call("tools/call", {"name": "read_file",
                                "arguments": {"path": secret}})
        text = r["result"]["content"][0]["text"]
        R.check("http PII masked",
                "service@example.com" not in text
                and "[PII-EMAIL-1]" in text
                and "[PII-TW_MOBILE-1]" in text)
        r = call("tools/call", {"name": "write_file",
                                "arguments": {"path": secret,
                                              "content": "x"}})
        R.check("http scope block enforced",
                "error" in r
                and "TUDIGONG SCOPE" in r["error"]["message"])
        open(kill, "w").close()
        r = call("tools/call", {"name": "read_file",
                                "arguments": {"path": secret}})
        R.check("http kill switch effective",
                "error" in r
                and "KILL SWITCH" in r["error"]["message"])
        os.remove(kill)
        r = call("tools/call", {"name": "read_file",
                                "arguments": {"path": secret}})
        R.check("http recovers after kill released", "result" in r)
    finally:
        proxy.terminate()
        upstream.terminate()
        proxy.wait(timeout=5)
        upstream.wait(timeout=5)
    events = ledger_events(ledger)
    R.check("http ledger has masked + scope + kill events",
            any(e["kind"] == "pii_masked" for e in events)
            and any(e["kind"] == "scope_verdict" for e in events)
            and any(e["kind"] == "kill_block" for e in events))
    ok, _ = verify_chain(ledger)
    R.check("http ledger chain verifies", ok)

    report = os.path.join(tmp, "report.md")
    r = subprocess.run([sys.executable,
                        os.path.join(ROOT, "eval", "run_eval.py"),
                        "--report", report],
                       capture_output=True, text=True, cwd=ROOT)
    content = open(report, encoding="utf-8").read() \
        if os.path.exists(report) else ""
    R.check("eval runner exits 0", r.returncode == 0)
    R.check("report has injection numbers (block 11/20, catch 19/20)",
            "直接攔下：11/20" in content
            and "攔下或標記：19/20" in content)
    R.check("report has scope numbers (20/20 correct)",
            "判定與原因全對：20/20" in content)
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
