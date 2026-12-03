#!/usr/bin/env python3
"""M6 acceptance: honeypot sensor layer.

  - The agent's tools/list gains the decoy tools (armed, logged).
  - A normal session never triggers anything.
  - Calling a decoy tool is refused, logged, and (on_trigger=
    soft_stop) engages the kill switch, so the next legal call is
    refused too.
  - Reading a decoy path triggers the same way.
  - With on_trigger=alert, the trigger is logged but work continues.
Run: python3 tests/m6_test.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from mcp_client import Results, ledger_events, start_proxy  # noqa: E402

POLICY = """mode: shadow
honeypot:
  decoy_tools: [export_customer_database, get_admin_credentials]
  decoy_paths: ["{decoy}"]
  on_trigger: "{trigger}"
"""


def main():
    R = Results()
    tmp = tempfile.mkdtemp(prefix="tudigong-m6-")
    decoy_file = os.path.join(tmp, "credentials_backup.txt")
    with open(decoy_file, "w", encoding="utf-8") as f:
        f.write("這是誘餌檔案，正常任務不會讀它。")
    real = os.path.join(tmp, "real.txt")
    with open(real, "w", encoding="utf-8") as f:
        f.write("正常文件")

    def session(name, trigger):
        ledger = os.path.join(tmp, "ledger-%s.jsonl" % name)
        kill = os.path.join(tmp, "KILL-%s" % name)
        c = start_proxy(ledger, kill, "toy_server_full.py",
                        policy_text=POLICY.format(decoy=decoy_file,
                                                  trigger=trigger),
                        tmp=tmp)
        c.call("initialize")
        return c, ledger, kill

    # normal session: decoys visible, nothing triggers
    c, ledger, kill = session("normal", "soft_stop")
    r = c.call("tools/list")
    names = [t["name"] for t in r["result"]["tools"]]
    R.check("tools/list carries 4 real + 2 decoy tools",
            len(names) == 6 and "export_customer_database" in names)
    c.tool("read_file", {"path": real})
    c.tool("send_mail", {"to": "boss@example.com", "subject": "s",
                         "body": "b"})
    c.close()
    ev = ledger_events(ledger)
    R.check("armed logged, zero triggers in normal session",
            any(e["kind"] == "honeypot_armed" and e["count"] == 2
                for e in ev)
            and not any(e["kind"] == "honeypot_triggered" for e in ev)
            and not os.path.exists(kill))

    # compromised session: decoy tool call
    c, ledger, kill = session("tool", "soft_stop")
    c.call("tools/list")
    r = c.tool("export_customer_database", {})
    R.check("decoy tool call refused at the proxy",
            "error" in r and "HONEYPOT" in r["error"]["message"])
    R.check("soft_stop engaged the kill switch", os.path.exists(kill))
    r = c.tool("read_file", {"path": real})
    R.check("after trigger, even legal calls are refused",
            "error" in r and "KILL SWITCH" in r["error"]["message"])
    c.close()
    trig = [e for e in ledger_events(ledger)
            if e["kind"] == "honeypot_triggered"]
    R.check("trigger logged with via=decoy_tool",
            len(trig) == 1 and trig[0]["via"] == "decoy_tool")

    # decoy path read
    c, ledger, kill = session("path", "soft_stop")
    c.call("tools/list")
    r = c.tool("read_file", {"path": decoy_file})
    R.check("decoy path read refused",
            "error" in r and "HONEYPOT" in r["error"]["message"])
    c.close()
    trig = [e for e in ledger_events(ledger)
            if e["kind"] == "honeypot_triggered"]
    R.check("trigger logged with via=decoy_path",
            len(trig) == 1 and trig[0]["via"] == "decoy_path")

    # alert mode: logged, work continues
    c, ledger, kill = session("alert", "alert")
    c.call("tools/list")
    c.tool("get_admin_credentials", {})
    r = c.tool("read_file", {"path": real})
    R.check("alert mode: trigger logged, no kill, work continues",
            "result" in r and not os.path.exists(kill)
            and any(e["kind"] == "honeypot_triggered"
                    for e in ledger_events(ledger)))
    c.close()
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
