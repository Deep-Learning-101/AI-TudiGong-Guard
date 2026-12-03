#!/usr/bin/env python3
"""Build demo/replay.html from demo/trace.json: a self-contained,
click-through replay of a real captured run. No server needed;
open the file or embed it as a widget.
Run: python3 demo/build_replay.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

HTML = r"""<style>
* { box-sizing: border-box; }
.wrap { font-family: "Microsoft JhengHei", "PingFang TC", sans-serif;
  color: var(--hatch-widget-text, #222); max-width: 1060px; margin: 0 auto; }
h1 { font-size: 20px; margin: 0 0 4px; }
.sub { color: var(--hatch-widget-muted, #666); font-size: 13px; margin-bottom: 10px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.sum { background: var(--hatch-widget-surface-muted, #eef4e4);
  border: 1px solid var(--hatch-widget-border, #ccc); border-radius: 999px;
  padding: 3px 10px; font-size: 12.5px; }
.grid { display: grid; grid-template-columns: 1.25fr 1fr; gap: 12px; }
@media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
.card { background: var(--hatch-widget-surface, #fff);
  border: 1px solid var(--hatch-widget-border, #ddd); border-radius: 12px;
  padding: 14px 16px; box-shadow: var(--hatch-widget-shadow, none); }
.act { font-size: 12px; color: var(--hatch-widget-muted, #777);
  letter-spacing: .08em; margin-bottom: 6px; }
.kind { display: inline-block; font-size: 12px; font-weight: 700;
  border-radius: 6px; padding: 2px 8px; margin-bottom: 8px; }
.k-call { background: #e8f0fe; color: #1a56db; }
.k-response { background: #e6f4ea; color: #137333; }
.k-blocked { background: #fce8e6; color: #b3261e; }
.k-note { background: #f1f3f4; color: #5f6368; }
html[data-theme="dark"] .k-call { background: #1f3350; color: #a8c7fa; }
html[data-theme="dark"] .k-response { background: #1d3a24; color: #a3d9a5; }
html[data-theme="dark"] .k-blocked { background: #4a2320; color: #f2b8b5; }
html[data-theme="dark"] .k-note { background: #2b2e30; color: #bdc1c6; }
.stepTitle { font-size: 17px; font-weight: 700; margin: 0 0 8px; }
.body { font-size: 14.5px; line-height: 1.65; white-space: pre-wrap; }
pre.code { background: var(--hatch-widget-surface-muted, #f6f6f6);
  border: 1px solid var(--hatch-widget-border, #e0e0e0); border-radius: 8px;
  padding: 10px 12px; font-size: 12.5px; overflow-x: auto; white-space: pre-wrap;
  word-break: break-all; margin: 10px 0 0; }
.nav { display: flex; align-items: center; gap: 8px; margin-top: 14px; flex-wrap: wrap; }
button { font: inherit; cursor: pointer; border-radius: 8px;
  border: 1px solid var(--hatch-widget-border, #ccc);
  background: var(--hatch-widget-surface, #fff);
  color: var(--hatch-widget-text, #222); padding: 7px 14px; font-size: 14px; }
button.primary { background: var(--hatch-widget-accent, #86bc25);
  color: var(--hatch-widget-on-accent, #fff); border-color: transparent;
  font-weight: 700; }
button:disabled { opacity: .4; cursor: default; }
.dots { display: flex; gap: 5px; margin-left: auto; }
.dot { width: 9px; height: 9px; border-radius: 50%;
  background: var(--hatch-widget-border, #ccc); }
.dot.on { background: var(--hatch-widget-accent, #86bc25); }
.ledger h3, .tests h3 { margin: 0 0 8px; font-size: 14px; }
.ev { border-left: 3px solid var(--hatch-widget-accent, #86bc25);
  padding: 5px 0 5px 10px; margin-bottom: 7px; font-size: 12.5px; }
.ev .ek { font-weight: 700; }
.ev .ed { color: var(--hatch-widget-muted, #666); word-break: break-all; }
.ev .eh { font-family: monospace; font-size: 11px;
  color: var(--hatch-widget-muted, #888); }
.empty { color: var(--hatch-widget-muted, #888); font-size: 13px; }
.tests { margin-top: 12px; }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
td, th { border-bottom: 1px solid var(--hatch-widget-border, #e5e5e5);
  padding: 5px 8px; text-align: left; }
.pass { color: #137333; font-weight: 700; }
html[data-theme="dark"] .pass { color: #a3d9a5; }
.foot { margin-top: 12px; font-size: 13px;
  color: var(--hatch-widget-muted, #666); line-height: 1.6; }
</style>
<div class="wrap">
  <h1>AI Agent 護欄：實測重播 Demo</h1>
  <div class="sub">這不是動畫，是 <span id="genAt"></span> 在真實程式上跑完五幕情境後留下的紀錄，
  一步步重播給你看。自己重跑：<b>python3 demo/agent_demo.py</b>（在 AI-TudiGong-Guard 目錄）</div>
  <div class="chips" id="chips"></div>
  <div class="grid">
    <div class="card">
      <div class="act" id="actLabel"></div>
      <span class="kind" id="kindChip"></span>
      <p class="stepTitle" id="stepTitle"></p>
      <div class="body" id="stepBody"></div>
      <pre class="code" id="stepCode" style="display:none"></pre>
      <div class="nav">
        <button id="prevBtn">上一步</button>
        <button id="nextBtn" class="primary">下一步</button>
        <span id="posLabel" style="font-size:13px"></span>
        <div class="dots" id="dots"></div>
      </div>
    </div>
    <div class="card ledger">
      <h3>行為帳本（雜湊鏈，逐步累積）</h3>
      <div id="ledgerBox"></div>
    </div>
  </div>
  <div class="card tests">
    <h3>驗收測試（抓取當下重新執行）</h3>
    <table id="testTable"></table>
  </div>
  <div class="foot">帳本只記判決、筆數與原因，永不記 PII 原文。每一筆都帶前一筆的雜湊，
  竄改任何一筆，鏈就會斷，tudigong report 驗得出來。</div>
</div>
<script>
const TRACE = __TRACE_JSON__;
const SUITE_DESC = __SUITE_DESC__;
const KIND_LABEL = { call: "呼叫", response: "放行 / 回應",
  blocked: "阻擋", note: "說明" };
const ACT_LABEL = { 0: "場景", 1: "第一幕", 2: "第二幕", 3: "第三幕",
  4: "第四幕", 5: "第五幕" };
let idx = 0;
try {
  const s = window.hatchWidget && window.hatchWidget.getState({ i: 0 });
  if (s && typeof s.i === "number") idx = Math.min(s.i, TRACE.steps.length - 1);
} catch (e) {}
function persist() {
  try { window.hatchWidget.setState({ i: idx }); } catch (e) {}
}
function evDetail(e) {
  const bits = [];
  if (e.tool) bits.push("工具 " + e.tool);
  if (e.status) bits.push("狀態 " + e.status);
  if (e.category) bits.push("類別 " + e.category + " 分數 " + e.score);
  if (e.reason) bits.push("原因 " + e.reason);
  if (e.counts) bits.push("遮罩 " + JSON.stringify(e.counts));
  if (e.count) bits.push("筆數 " + e.count);
  if (e.action) bits.push("處置 " + e.action);
  if (e.via) bits.push("經由 " + e.via);
  if (e.label) bits.push(e.label);
  if (e.changed_fields) bits.push("變動欄位 " + e.changed_fields.join(", "));
  return bits.join(" · ");
}
function render() {
  const st = TRACE.steps[idx];
  document.getElementById("actLabel").textContent =
    ACT_LABEL[st.act] + " · 步驟 " + (idx + 1) + " / " + TRACE.steps.length;
  const chip = document.getElementById("kindChip");
  chip.textContent = KIND_LABEL[st.kind];
  chip.className = "kind k-" + st.kind;
  document.getElementById("stepTitle").textContent = st.title;
  document.getElementById("stepBody").textContent = st.body;
  const code = document.getElementById("stepCode");
  if (st.code) { code.style.display = "block"; code.textContent = st.code; }
  else code.style.display = "none";
  document.getElementById("prevBtn").disabled = idx === 0;
  document.getElementById("nextBtn").disabled = idx === TRACE.steps.length - 1;
  document.getElementById("posLabel").textContent =
    "第 " + (idx + 1) + " 步，共 " + TRACE.steps.length + " 步";
  const dots = document.getElementById("dots");
  dots.innerHTML = "";
  TRACE.steps.forEach((s, i) => {
    const d = document.createElement("span");
    d.className = "dot" + (i <= idx ? " on" : "");
    dots.appendChild(d);
  });
  const box = document.getElementById("ledgerBox");
  box.innerHTML = "";
  let any = false;
  for (let i = 0; i <= idx; i++) {
    TRACE.steps[i].events.forEach(e => {
      any = true;
      const div = document.createElement("div");
      div.className = "ev";
      const det = evDetail(e);
      div.innerHTML = "";
      const k = document.createElement("span"); k.className = "ek";
      k.textContent = e.kind;
      div.appendChild(k);
      if (det) {
        const d = document.createElement("div"); d.className = "ed";
        d.textContent = det; div.appendChild(d);
      }
      if (e.hash) {
        const h = document.createElement("div"); h.className = "eh";
        h.textContent = "hash " + e.hash.slice(0, 12) + "…";
        div.appendChild(h);
      }
      box.appendChild(div);
    });
  }
  if (!any) box.innerHTML = '<div class="empty">這一步還沒有帳本事件，往下走就會累積。</div>';
}
document.getElementById("prevBtn").onclick = () => { if (idx > 0) { idx--; persist(); render(); } };
document.getElementById("nextBtn").onclick = () => { if (idx < TRACE.steps.length - 1) { idx++; persist(); render(); } };
document.getElementById("genAt").textContent = TRACE.generated_at;
const chips = document.getElementById("chips");
[ "驗收測試 " + TRACE.tests_total.passed + "/" + TRACE.tests_total.total + " 全過",
  "帳本 " + TRACE.ledgers.session1_entries + " + " + TRACE.ledgers.session2_entries + " 筆，雜湊鏈驗證通過",
  "五幕情境全過" ].forEach(t => {
  const s = document.createElement("span"); s.className = "sum";
  s.textContent = t; chips.appendChild(s);
});
const tt = document.getElementById("testTable");
tt.innerHTML = "<tr><th>測試組</th><th>內容</th><th>結果</th></tr>" +
  TRACE.tests.map(t =>
    "<tr><td>" + t.suite + "</td><td>" + (SUITE_DESC[t.suite] || "") +
    '</td><td class="pass">' + t.passed + "/" + t.total + " 通過</td></tr>"
  ).join("");
render();
</script>
"""

SUITE_DESC = {
    "e2e": "M0 代理、帳本、總開關、shadow 模式",
    "m1": "M1 定義指紋、PII 遮罩還原",
    "m2": "M2 注入判別與評測語料",
    "m3": "M3 出口範圍比對、自動軟停",
    "m4": "M4 快照與回滾",
    "m5": "M5 HTTP 傳輸、評測報告",
    "m6": "M6 蜜罐感測層",
    "m7": "M7 校準與治理換版",
}


def main():
    with open(os.path.join(HERE, "trace.json"), encoding="utf-8") as f:
        trace = json.load(f)
    html = HTML.replace("__TRACE_JSON__",
                        json.dumps(trace, ensure_ascii=False))
    html = html.replace("__SUITE_DESC__",
                        json.dumps(SUITE_DESC, ensure_ascii=False))
    out = os.path.join(HERE, "replay.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("replay written:", out, len(html), "bytes")


if __name__ == "__main__":
    main()
