# 對照基線嘗試紀錄（2026-11-19）

目標：跟 mcp-scan proxy 或 Lasso 至少一者同語料對跑。結果：未完成，原因如下，照實記錄，不補假數字。

做了什麼：

- `pip install mcp-scan` 裝到的是改名過渡包，本體已改名為 `snyk-agent-scan`，舊包直接報錯要求改裝新包。
- 改裝 `snyk-agent-scan` v0.7.0 成功。它的 `inspect` 指令可在本地跑：對我們的 toy server 正確列出 read_file 與 write_file 兩個工具，v2（description 被偷改的版本）也能連上列舉。
- 完整 `scan`（含 verification）在本環境 exit 1 無結果：它的分析與驗證走 Snyk 雲端 control server，需要帳號或 token 才能完成比對，本環境無帳號，依既定規則不擅自註冊外部平台帳號。另外它會探測 prompts 與 resources 方法，我們的 toy server 未實作，回 method not found。

結論：同語料對跑這一步卡在對方的雲端驗證與帳號，不是卡在我們的語料或程式。日後若有 Snyk 帳號，或 Lasso 的 gateway 能在本地自架，再補跑；補跑前，README 與報告不得宣稱已完成基線對照。

## 2026-11-20 補跑嘗試（有 token 後）

- 使用者自行註冊 Snyk 免費帳號並提供 API token，助理以環境變數帶入（不落檔、不寫入任何紀錄），對乾淨版 toy server 的 MCP 設定檔執行第一次完整 scan。
- 結果：請求有送達 Snyk 分析 API 並通過認證（回的是配額錯誤、不是認證錯誤），但 API 回 HTTP 429：免費版每日用量上限已達。當日完成掃描數：0。
- 單一資料點分不出是全體免費使用者共用額度已滿，還是新帳號個人額度極低；實務結論相同：當日無法再跑，依速率限制紀律不重試、不繞路。
- 待辦：額度應為每日重置，使用者日後另行指示時再補跑乾淨版與 rug pull 版（TUDIGONG_TOY_VARIANT=2）兩份設定，結果回填本檔。在此之前，agent-scan 對照維持「未完成」。
