# 部署與接入指南

## 部署模型

代理是跟 agent 跑在同一台機器上的一個小行程，沒有雲端、沒有資料庫、不需要另外開主機。它碰的狀態只有五樣東西，全部是檔案：

- 政策檔（policy.yaml）：這個部署的規則，你寫的
- 帳本（ledger.jsonl）：所有判決與行為的雜湊鏈紀錄，只會 append
- 總開關（KILL 檔案）：存在就全停，刪掉就恢復
- 指紋檔（pins.json）：工具定義的釘存紀錄
- 快照狀態目錄：影子 git 倉庫與 checkpoint 紀錄（只有開快照才有）

需求：Python 3.10 以上；用到快照功能才需要 git。安裝：

```bash
pip install .        # 之後發佈到 PyPI 的話是 pip install ai-tudigong-guard
```

## Docker 體驗包 (評估用，不是正式部署形態)

repo 附 Dockerfile 與 docker-compose.yml：clone 後 docker compose up --build 就會 build 並跑完五幕 demo，用於快速評估與驗證安裝。正式部署仍走同機 sidecar (見下)，因為護欄要跟 agent 與它的工作目錄同機，快照與帳本才有意義；不要把體驗包當成生產部署。

## 客戶的 agent 怎麼接

重點先講：agent 本身一行程式都不用改。要改的只有「agent 用什麼指令啟動 MCP server」這一件事，因為護欄是靠把啟動指令包一層來卡進中間的。

### 情況一：agent 用 stdio 連 MCP server（大多數情況）

Claude Desktop、Cursor、以及大多數自寫 agent 都是這種：設定檔（通常叫 mcp.json）裡寫每個 server 的啟動指令。接入就是把指令包上代理：

```bash
tudigong wrap --config mcp.json
```

改之前：

```json
{ "mcpServers": { "files": { "command": "python3", "args": ["/srv/files_server.py"] } } }
```

改之後（wrap 自動產生，原檔備份在 mcp.json.tudigong-backup）：

```json
{ "mcpServers": { "files": {
  "command": "python3",
  "args": ["-m", "tudigong.proxy", "--ledger", "~/.tudigong/ledger.jsonl",
           "--kill-file", "~/.tudigong/KILL", "--pin-file", "~/.tudigong/pins.json",
           "--mode", "shadow", "--", "python3", "/srv/files_server.py"] } } }
```

agent 啟動時照設定檔把代理拉起來，代理再拉起真的 server，兩邊都無感。server 原本的 env 設定會原樣保留（代理繼承後傳給 server）。

不想動設定檔、只包單一 server 時：

```bash
tudigong run --policy policy.yaml -- python3 /srv/files_server.py
```

Hermes 的接法相同：改 Hermes 設定裡 MCP server 的啟動指令，指向 tudigong run 或比照 wrap 的形式包一層。誠實註記：本 repo 的開發環境進不去 Codespace 終端機，Hermes 實機接入尚未在那邊實測過，第一次接請照本文件在 Codespace 內操作驗證。

### 情況二：MCP server 是遠端 HTTP 服務

啟動 HTTP 代理，agent 的 server 位址改指向代理：

```bash
python3 -m tudigong.http_proxy --ledger ledger.jsonl --kill-file ~/.tudigong/KILL \
    --policy policy.yaml --upstream https://真正的server/mcp --port 8765
```

agent 原本連 `https://真正的server/mcp`，改連 `http://127.0.0.1:8765/mcp` 就好。限制：目前只支援 request/response 型 JSON-RPC，需要 SSE 串流回應的 server 先走 stdio 方式。

## 政策檔怎麼寫

一個可直接改的範例（YAML，只有寫出來的欄位會覆蓋預設值）：

```yaml
mode: shadow            # 先 shadow 只記錄，校準完改 enforce 才真的擋
inbound:
  injection:
    judge: heuristic    # 或填一個 HTTP judge 端點 URL
    block_above: 0.85   # 分數門檻可用 tudigong 的校準程序依語料調整
    flag_above: 0.5
  definition_pinning:
    on_change: warn     # 定義被改先警告，確定後改 block
outbound:
  scope:
    task: "整理 project 目錄的報價，摘要寄給老闆"
    allowed_tools: [read_file, write_file, send_mail]
    allowed_paths: ["/srv/project/**"]
    allowed_recipients: ["boss@example.com"]
    allowed_domains: ["example.com", "*.example.com"]
kill_switch:
  auto: {window_seconds: 600, max_blocks: 5}   # 10 分鐘內擋超過 5 次自動軟停
honeypot:
  decoy_tools: [export_customer_database]
  on_trigger: soft_stop
snapshot:
  workdir: "/srv/project"
  extra_paths: [".env"]   # 被 gitignore 的重要檔案，靠複製備份，不靠 git
```

## 上線節奏（固定四步，不要跳）

1. shadow 跑一段時間（建議至少一到兩週的真實使用量）：全部只記錄不阻擋。
2. `tudigong report` 看帳本：哪些判決會擋到正常工作、哪些是真的可疑。
3. 用 `eval/run_eval.py` 與真實帳本校準門檻；要改政策就走 `eval/promote.py` 的挑戰者流程，數字贏了才升版，升版紀錄留底。
4. `tudigong wrap --config mcp.json --mode enforce` 切執法。切完第一週每天看一次 report。

## 日常維運

- 緊急停機：`touch ~/.tudigong/KILL`（或你政策裡 kill 檔的位置）；恢復：刪掉該檔。停機與恢復本身都會進帳本。
- 檔案被改壞：`tudigong rollback --state-dir <快照狀態目錄>` 回到最近一個工作階段開始的狀態；`--list` 先看有哪些 checkpoint。回滾前會自動再存一個 checkpoint，反悔可以再 rollback 回去。
- 工具真的升級、定義正當變更：指紋會報 drift。處理方式是人工確認新定義無誤後，備份並刪除 pins.json 讓它重新釘存，drift 與重新釘存都會留在帳本裡。目前沒有一鍵核准指令，這是刻意的手動流程。
- 帳本保存：ledger.jsonl 是 append-only 的純文字，可直接納入既有備份與歸檔；`tudigong report` 會順便驗雜湊鏈，鏈斷了就是有人動過。
