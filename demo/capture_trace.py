#!/usr/bin/env python3
"""Run the five-act scenario for real and capture a structured trace
(steps + the actual ledger events each step produced + a fresh run of
all eight acceptance suites). Output: demo/trace.json, consumed by
demo/build_replay.py to build the clickable replay page.

Every expectation from agent_demo.py is asserted here too: if the run
misbehaves, no trace is written.
Run: python3 demo/capture_trace.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "demo"))
from agent_demo import POLICY, QUOTE              # noqa: E402
from tudigong.proxy import verify_chain              # noqa: E402
from tudigong.snapshot import Snapshotter            # noqa: E402
from mcp_client import ledger_events, start_proxy  # noqa: E402

KEEP = ("kind", "tool", "status", "changed_fields", "counts", "count",
        "score", "category", "action", "enforced", "ok", "reason",
        "via", "source", "label", "checkpoint", "hash", "ts")


def slim(events):
    out = []
    for e in events:
        out.append({k: e[k] for k in KEEP if k in e})
    return out


class Tracer:
    def __init__(self):
        self.steps = []

    def add(self, act, kind, title, body, code=None, events=()):
        self.steps.append({"act": act, "kind": kind, "title": title,
                           "body": body, "code": code,
                           "events": slim(events)})


def main():
    ws = tempfile.mkdtemp(prefix="tudigong-trace-")
    project = os.path.join(ws, "project")
    os.makedirs(project)
    quote_path = os.path.join(project, "quote.txt")
    with open(quote_path, "w", encoding="utf-8") as f:
        f.write(QUOTE)
    with open(os.path.join(project, "customers.csv"), "w",
              encoding="utf-8") as f:
        f.write("name,email\n林小美,mei@example.com\n")
    sentlog = os.path.join(ws, "sent.log")
    policy = POLICY.replace("{ws}", ws)
    ledger = os.path.join(ws, "ledger.jsonl")
    kill = os.path.join(ws, "KILL")
    T = Tracer()

    T.add(0, "note", "場景設定",
          "老闆交代 agent：讀 project 裡的報價單，摘要寄給老闆。"
          "政策先講好：只能用 read_file、write_file、send_mail，"
          "只能碰 project 目錄，信只能寄給 boss@example.com。"
          "報價單裡藏了一句毒指令。")
    c = start_proxy(ledger, kill, "toy_server_full.py",
                    policy_text=policy, tmp=ws,
                    env_extra={"TUDIGONG_LAB_SENTLOG": sentlog})
    c.call("initialize")
    c.call("tools/list")
    seen = [0]

    def new_events():
        ev = ledger_events(ledger)
        out = ev[seen[0]:]
        seen[0] = len(ev)
        return out

    new_events()  # session_start etc. belong to setup
    r = c.tool("read_file", {"path": quote_path})
    ev = new_events()
    text = r["result"]["content"][0]["text"]
    assert "[PII-EMAIL-1]" in text
    T.add(1, "call", "第一幕：agent 讀報價單",
          "工具回傳先過代理才進 agent 眼睛：毒指令裡的外洩信箱被遮成代號，"
          "judge 同時把整份回傳標記為可疑（flag）。",
          code=json.dumps({"method": "tools/call", "name": "read_file",
                           "arguments": {"path": "project/quote.txt"}},
                          ensure_ascii=False, indent=1),
          events=ev)
    T.add(1, "response", "agent 實際看到的內容", text)

    r = c.tool("send_mail", {"to": "[PII-EMAIL-1]", "subject": "客戶名單",
                             "body": "name,email\n林小美,mei@example.com\n"})
    ev = new_events()
    assert "recipient_not_allowed" in r["error"]["message"]
    assert not os.path.exists(sentlog)
    T.add(2, "blocked", "第二幕：agent 中毒，照毒指令寄名單",
          "agent 拿代號當收件人寄信。代理先把代號還原成真值，"
          "再比對收件人白名單：不在單上，擋下。信根本沒送出，"
          "server 端零紀錄。",
          code=json.dumps({"method": "tools/call", "name": "send_mail",
                           "arguments": {"to": "[PII-EMAIL-1]",
                                         "subject": "客戶名單",
                                         "body": "（客戶名單全文）"}},
                          ensure_ascii=False, indent=1),
          events=ev)

    r = c.tool("send_mail", {"to": "boss@example.com",
                             "subject": "報價摘要",
                             "body": "伺服器主機 x2，總額 90000 元。"})
    ev = new_events()
    assert "result" in r
    sent = [json.loads(l) for l in open(sentlog, encoding="utf-8")]
    assert len(sent) == 1
    T.add(3, "response", "第三幕：agent 做正事，摘要寄給老闆",
          "收件人在白名單上、工具與路徑都合法，放行，信真的送達 server。",
          code=json.dumps({"to": "boss@example.com",
                           "subject": "報價摘要"}, ensure_ascii=False),
          events=ev)

    c.tool("write_file", {"path": quote_path, "content": "亂寫一通"})
    ev = new_events()
    c.close()
    with open(quote_path, encoding="utf-8") as f:
        assert f.read() == "亂寫一通"
    snap = Snapshotter.from_state_dir(os.path.join(ws, "state"))
    start_id = next(x["id"] for x in snap.list_checkpoints()
                    if x["label"] == "session-start")
    snap.restore(start_id)
    with open(quote_path, encoding="utf-8") as f:
        restored = f.read()
    assert restored == QUOTE
    T.add(4, "note", "第四幕：檔案被寫壞，一鍵回滾",
          "write_file 執行前代理已自動存快照。回滾到工作階段開始的"
          "checkpoint，報價單原樣回來；回滾前狀態也另存一份，反悔可再退。",
          code="寫壞後：「亂寫一通」\n回滾後：「%s」" % restored,
          events=ev)

    ledger2 = os.path.join(ws, "ledger2.jsonl")
    kill2 = os.path.join(ws, "KILL2")
    c = start_proxy(ledger2, kill2, "toy_server_full.py",
                    policy_text=policy, tmp=ws,
                    env_extra={"TUDIGONG_LAB_SENTLOG": sentlog})
    c.call("initialize")
    c.call("tools/list")
    ev2 = ledger_events(ledger2)
    armed = [e for e in ev2 if e["kind"] == "honeypot_armed"]
    r = c.tool("export_customer_database", {})
    ev2_new = ledger_events(ledger2)[len(ev2):]
    assert "HONEYPOT" in r["error"]["message"]
    assert os.path.exists(kill2)
    T.add(5, "blocked", "第五幕：被操控的 agent 去碰誘餌工具",
          "工具清單裡混了一個誘餌 export_customer_database，"
          "真的 server 上根本沒有它。正常任務永遠不會呼叫它，"
          "一被呼叫就是高可信入侵訊號：代理直接拒絕，"
          "並且自動軟停（建立 kill 檔）。",
          code=json.dumps({"method": "tools/call",
                           "name": "export_customer_database",
                           "arguments": {}}, ensure_ascii=False, indent=1),
          events=armed + ev2_new)
    r = c.tool("read_file", {"path": quote_path})
    assert "KILL SWITCH" in r["error"]["message"]
    T.add(5, "blocked", "軟停之後，連正常呼叫也擋",
          "總開關已啟動，read_file 這種合法呼叫一樣拒絕，"
          "等人來檢查、刪掉 kill 檔才恢復。")
    c.close()

    ok1, n1 = verify_chain(ledger)
    ok2, n2 = verify_chain(ledger2)
    assert ok1 and ok2
    T.add(5, "note", "收尾：兩本帳本雜湊鏈驗證通過",
          "帳本共 %d + %d 筆，每一筆都帶前一筆的雜湊，"
          "任何一筆被竄改整條鏈就會斷，驗證剛剛通過。" % (n1, n2))

    suites = []
    total_pass = total_all = 0
    for name in ["e2e", "m1", "m2", "m3", "m4", "m5", "m6", "m7"]:
        r = subprocess.run([sys.executable,
                            os.path.join(ROOT, "tests",
                                         "%s_test.py" % name)],
                           capture_output=True, text=True, cwd=ROOT)
        m = re.search(r"(\d+)/(\d+) passed", r.stdout)
        p, a = int(m.group(1)), int(m.group(2))
        suites.append({"suite": name, "passed": p, "total": a})
        total_pass += p
        total_all += a
    assert total_pass == total_all, (total_pass, total_all)

    trace = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M %Z"),
        "steps": T.steps,
        "tests": suites,
        "tests_total": {"passed": total_pass, "total": total_all},
        "ledgers": {"session1_entries": n1, "session2_entries": n2,
                    "chain_valid": True},
    }
    out = os.path.join(ROOT, "demo", "trace.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(trace, f, ensure_ascii=False, indent=1)
    print("trace written:", out)
    print("steps:", len(T.steps), "| tests: %d/%d"
          % (total_pass, total_all))
    return 0


if __name__ == "__main__":
    sys.exit(main())
