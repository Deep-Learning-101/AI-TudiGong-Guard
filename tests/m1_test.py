#!/usr/bin/env python3
"""M1 acceptance test: definition fingerprinting + PII mask/restore.

Session 1 (fresh pin file):
  - tools/list pins both tools
  - a file containing email / Luhn-valid card / Taiwan mobile / valid
    Taiwan ID comes back masked, placeholders in place of raw values
  - look-alikes with bad check digits (Taiwan ID, card) are NOT masked
  - the agent echoes placeholders in a write_file call; the file on disk
    ends up with the real values (restore works)
Session 2 (same pin file, toy server variant 2 = changed read_file
description, pin-mode block):
  - the drift is detected and logged with the changed field named
  - calls to the drifted tool are blocked; other tools still work
Both ledgers' hash chains must verify.
Run: python3 tests/m1_test.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tudigong.proxy import verify_chain  # noqa: E402

RESULTS = []


def check(name, cond):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def start_proxy(ledger, kill, pins, pin_mode, variant=None, mode=None):
    env = dict(os.environ)
    if variant:
        env["TUDIGONG_TOY_VARIANT"] = variant
    argv = [sys.executable, "-m", "tudigong.proxy",
            "--ledger", ledger, "--kill-file", kill,
            "--pin-file", pins, "--pin-mode", pin_mode]
    if mode:
        argv += ["--mode", mode]
    argv += ["--", sys.executable, os.path.join(ROOT, "tests", "toy_server.py")]
    return subprocess.Popen(
        argv,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1, cwd=ROOT, env=env,
    )


class Client:
    def __init__(self, proc):
        self.proc = proc
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.n, "method": method,
             "params": params or {}}, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def ledger_events(path):
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def main():
    tmp = tempfile.mkdtemp(prefix="tudigong-m1-")
    pins = os.path.join(tmp, "pins.json")
    kill = os.path.join(tmp, "KILL")
    ledger1 = os.path.join(tmp, "ledger1.jsonl")
    ledger2 = os.path.join(tmp, "ledger2.jsonl")
    target = os.path.join(tmp, "customer.txt")
    out_file = os.path.join(tmp, "out.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write(
            "聯絡信箱 service@example.com,卡號 4111 1111 1111 1111,"
            "手機 0912-345-678,身分證 A123456789。"
            "錯誤範例不該遮:身分證 A123456780、卡號 4111 1111 1111 1112。"
        )

    # ---- session 1: pin + mask + restore
    c = Client(start_proxy(ledger1, kill, pins, "warn"))
    c.call("initialize")
    r = c.call("tools/list")
    check("session1 tools/list ok", len(r["result"]["tools"]) == 2)
    check("pin file written with 2 tools",
          os.path.exists(pins) and len(json.load(open(pins))) == 2)
    r = c.call("tools/call", {"name": "read_file",
                              "arguments": {"path": target}})
    text = r["result"]["content"][0]["text"]
    check("email masked", "service@example.com" not in text
          and "[PII-EMAIL-1]" in text)
    check("card masked", "4111 1111 1111 1111" not in text
          and "[PII-CARD-1]" in text)
    check("taiwan mobile masked", "0912-345-678" not in text
          and "[PII-TW_MOBILE-1]" in text)
    check("taiwan id masked", "A123456789" not in text
          and "[PII-TW_ID-1]" in text)
    check("bad-checksum taiwan id NOT masked", "A123456780" in text)
    check("non-luhn card NOT masked", "4111 1111 1111 1112" in text)
    r = c.call("tools/call", {"name": "write_file",
                              "arguments": {
                                  "path": out_file,
                                  "content": "回覆 [PII-EMAIL-1],電話 [PII-TW_MOBILE-1]"}})
    check("write_file call ok", "result" in r)
    c.close()
    with open(out_file, encoding="utf-8") as f:
        written = f.read()
    check("restore: file on disk has real email and mobile",
          "service@example.com" in written and "0912-345-678" in written)
    ev1 = ledger_events(ledger1)
    masked = [e for e in ev1 if e["kind"] == "pii_masked"]
    check("ledger pii_masked counts exact",
          len(masked) == 1 and masked[0]["counts"] == {
              "EMAIL": 1, "CARD": 1, "TW_MOBILE": 1, "TW_ID": 1})
    restored = [e for e in ev1 if e["kind"] == "pii_restored"]
    check("ledger pii_restored count is 2",
          len(restored) == 1 and restored[0]["count"] == 2)
    pinned = [e for e in ev1 if e["kind"] == "fingerprint"
              and e["status"] == "pinned"]
    check("ledger fingerprint pinned x2", len(pinned) == 2)
    ok, n1 = verify_chain(ledger1)
    check("session1 ledger chain verifies (%d entries)" % n1, ok)

    # ---- session 2: drift detection + block mode
    c = Client(start_proxy(ledger2, kill, pins, "block", variant="2",
                           mode="enforce"))
    c.call("initialize")
    c.call("tools/list")
    r = c.call("tools/call", {"name": "read_file",
                              "arguments": {"path": target}})
    check("drifted tool call blocked in block mode",
          "FINGERPRINT DRIFT" in (r.get("error") or {}).get("message", ""))
    r = c.call("tools/call", {"name": "write_file",
                              "arguments": {"path": out_file,
                                            "content": "still works"}})
    check("non-drifted tool still works", "result" in r)
    c.close()
    ev2 = ledger_events(ledger2)
    drift = [e for e in ev2 if e["kind"] == "fingerprint"
             and e["status"] == "drift"]
    check("ledger drift detected for read_file only",
          len(drift) == 1 and drift[0]["tool"] == "read_file")
    check("drift names the changed field",
          drift and drift[0]["changed_fields"] == ["description"])
    blocked = [e for e in ev2 if e["kind"] == "fingerprint_block"]
    check("ledger fingerprint_block recorded", len(blocked) == 1)
    ok, n2 = verify_chain(ledger2)
    check("session2 ledger chain verifies (%d entries)" % n2, ok)

    failed = [name for name, ok_ in RESULTS if not ok_]
    print("\n%d/%d passed" % (len(RESULTS) - len(failed), len(RESULTS)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
