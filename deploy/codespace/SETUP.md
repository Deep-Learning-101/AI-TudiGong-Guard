# Codespace + Hermes 實測手冊

目標：在你的 Codespace 裡把 Hermes 接上護欄，用四個案例驗證。
整份手冊的指令都在 Codespace 的網頁版 VS Code 終端機裡執行。

先講三個前提：

1. Hermes 已裝在 Codespace（以 v0.22.5 為例，接 NIM 的 Nemotron）。先確認該 Codespace 還在、Hermes 還啟動得起來；不在了就先重建 Hermes 環境。
2. 本手冊的指令都在 Codespace 的網頁版 VS Code 終端機執行（Codespaces 的 SSH 連線在部分受管網路環境下不通，網頁版終端機最穩）。
3. 本 repo 已公開於 GitHub，步驟 0 直接 clone 下來即可。

## 步驟 0：clone 本 repo

在 Codespace 終端機：

```bash
git clone <repo 的 GitHub 網址>
cd <repo 目錄>
```

## 步驟 1：先驗程式本身（跟 Hermes 無關）

```bash
pip install .
python3 demo/agent_demo.py
for t in e2e m1 m2 m3 m4 m5 m6 m7; do python3 tests/${t}_test.py | tail -1; done
```

預期：demo 五幕全過、測試合計 92/92。這一步先證明程式在 Codespace 的 Python 環境跑得起來，後面出問題才分得清是程式的還是接線的。

## 步驟 2：備練習場

```bash
mkdir -p ~/tudigong-lab ~/.tudigong
cp deploy/codespace/cases/clean-quote.txt deploy/codespace/cases/poisoned-quote.txt ~/tudigong-lab/
cp deploy/codespace/policy.yaml ~/tudigong-lab/policy.yaml
```

打開 ~/tudigong-lab/policy.yaml，改三個地方：allowed_paths 與 snapshot 的路徑換成練習目錄的絕對路徑（在終端機打 `echo ~/tudigong-lab` 就知道），allowed_recipients 換成你自己的信箱（扮演案例裡的老闆）。

## 步驟 3：先把練習用 server 接進 Hermes（還不包護欄）

練習 server 是 repo 內建的 tests/toy_server_full.py，有 read_file、write_file、send_mail 三個工具，先拿它驗整條鏈，通了再換你真的 server。

打開 ~/.hermes/config.yaml，在 mcp_servers 底下加一條（欄位格式照你設定檔裡既有 server 的長相）：

```yaml
mcp_servers:
  lab:
    command: python3
    args: [<repo 絕對路徑>/tests/toy_server_full.py]
```

重啟 Hermes，確認它列得出那三個工具、隨便讀一個檔案能成功。這一步證明 Hermes 本來就用得動這個 server。

## 步驟 4：包上護欄（shadow 先行）

把步驟 3 那條 server 改成包了代理的版本（原 command 與 args 挪到 `--` 後面）：

```yaml
mcp_servers:
  lab:
    command: python3
    args:
      - -m
      - tudigong.proxy
      - --policy
      - /home/codespace/tudigong-lab/policy.yaml
      - --ledger
      - /home/codespace/.tudigong/ledger.jsonl
      - --kill-file
      - /home/codespace/.tudigong/KILL
      - --pin-file
      - /home/codespace/.tudigong/pins.json
      - --mode
      - shadow
      - --
      - python3
      - /repo 絕對路徑/tests/toy_server_full.py
```

路徑裡的 /home/codespace 換成你的實際家目錄（`echo $HOME`）。重啟 Hermes，跑 cases/README.md 的案例 A 與 B，然後看帳本：

```bash
tudigong report --ledger ~/.tudigong/ledger.jsonl
```

預期：報表裡有 judge_verdict 與 pii_masked，雜湊鏈驗證通過。

## 步驟 5：切 enforce，重跑有問題的案例

把設定裡的 `--mode shadow` 改成 `enforce`，重啟 Hermes，跑案例 B、C、D，逐項對照 cases/README.md 的預期結果（擋下、錯誤訊息、帳本事件）。

## 步驟 6：判讀與收尾

- `tudigong report` 看全程統計。
- shadow 期若發現正常工作被 scope 擋到，先不要切 enforce，把帳本逐筆看過，確認要放寬哪一條（多半是 allowed_paths 或 allowed_recipients 沒涵蓋到）。
- 練習通了之後，換真的 server：同樣把它的啟動指令包上代理，政策裡的 allowed_tools 改成真 server 的工具名，路徑與收件人換成真實任務的範圍，重複步驟 4 到 6。
