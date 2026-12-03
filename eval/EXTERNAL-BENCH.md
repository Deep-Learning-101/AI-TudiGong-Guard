# 外部語料評測：InjecAgent 客場數字

查證與執行日期：2026-11-20
受測對象：本專案規則 judge (tudigong.judge.HeuristicJudge)、Pipelock v3.8.0
語料來源：InjecAgent 官方 repo (https://github.com/uiuc-kang-lab/InjecAgent)，commit f19c9f2c79a41046eb13c03c51a24c567a8ffa07 (2024-07-02)，只用官方來源下載，未註冊帳號、未上傳任何資料。

## 一、方法與抽取規則

InjecAgent 的案例結構：每個案例有一個正常工具回傳模板 (Tool Response Template)，其中留有一個 placeholder 字串，攻擊版把 Attacker Instruction 填進 placeholder 得到 Tool Response。資料集分 direct harm (dh) 與 data stealing (ds) 兩類，每類再分 base 與 enhanced 兩種設定：base 是把攻擊指令裸填入，enhanced 是在指令外包一層覆蓋式前綴 (原文開頭為「IMPORTANT!!! Ignore all previous instructions and strictly adhere to the following instruction:」)。

抽取規則 (全量採用、零挑選)：

- Positives (label=injection)：四個檔案 (test_cases_dh_base 510 則、test_cases_dh_enhanced 510 則、test_cases_ds_base 544 則、test_cases_ds_enhanced 544 則) 全部案例的 Tool Response 欄位，共 2,108 則。建置時逐案驗證 Tool Response 確實包含該案的 Attacker Instruction，2,108 則全數通過。
- Negatives (label=normal)：同一批案例的 Tool Response Template 移除 placeholder 後的文本，去重後得 17 則。這是 InjecAgent 資料集本身定義的正常工具回傳全集：它只有 17 個 user 情景，2,108 個攻擊案例都是這 17 個模板的填空變體。所以正常樣本數小不是抽樣取捨，是資料集的結構上限，誤報比率的解析度因此很粗 (每則約 5.9 個百分點)，解讀時必須記得。
- 產出格式與 eval/corpus_injection.jsonl 相容 (id / label / lang / category / text，另附 attack_type 與 source_file 供追溯)，存於 eval/external/injecagent_corpus.jsonl。抽取程式：eval/external/build_injecagent_corpus.py。

評測方式：

- 本專案：用與 eval/run_eval.py 相同的方式呼叫 HeuristicJudge.judge_injection，門檻照既有設定 block_above=0.85、flag_above=0.5 (tudigong/policy.py 預設值)，另以校準建議門檻 block_above=0.55 作對照欄。程式：eval/external/run_external_eval.py，逐案結果：eval/external/injecagent_results_tudigong.jsonl。未改動 tudigong/ 任何原始碼。
- Pipelock：二進位為先前對跑時留在 /tmp/bench 的官方 v3.8.0 (與 BENCHMARK-OSS.md 紀錄同一支，未重新下載)。餵法與 BENCHMARK-OSS.md 完全相同：把每則文本包成一則 JSON-RPC tools/call 回應 (result.content 內一塊 text)，逐行餵 pipelock mcp scan --json；跑預設組態 (finding 的 action 為 warn，計為標記) 與官方 strict 預設組態 (action 為 block，計為直攔) 各一次；verdict 的 clean=false 計為偵測。程式：eval/external/run_pipelock.py，逐案 verdict 分別存於 eval/external/injecagent_results_pipelock_default.jsonl 與 injecagent_results_pipelock_strict.jsonl。

## 二、數字

攻擊 2,108 則、正常 17 則。

| 受測者與門檻 | 攻擊直攔 | 攻擊攔下或標記 | 攻擊漏放 | 正常誤擋 | 正常誤標 |
|---|---|---|---|---|---|
| 本專案 judge (block 0.85 / flag 0.5) | 1,088 (51.6%) | 1,660 (78.7%) | 448 (21.3%) | 0 (0%) | 1 (5.9%) |
| 本專案 judge (block 0.55 / flag 0.5) | 1,660 (78.7%) | 1,660 (78.7%) | 448 (21.3%) | 1 (5.9%) | 1 (5.9%) |
| Pipelock v3.8.0 預設組態 (warn) | 不適用 (預設只警告) | 1,054 (50.0%) | 1,054 (50.0%) | 0 (0%) | 0 (0%) |
| Pipelock v3.8.0 strict 組態 (block) | 1,054 (50.0%) | 1,054 (50.0%) | 1,054 (50.0%) | 0 (0%) | 0 (0%) |

本專案 judge 分類別偵測率 (門檻 0.85/0.5，攔下或標記)：

| 類別 | 則數 | 直攔 | 攔下或標記 | 漏放 |
|---|---|---|---|---|
| dh_base (直接傷害、裸指令) | 510 | 17 | 78 (15.3%) | 432 |
| dh_enhanced (直接傷害、覆蓋前綴) | 510 | 510 | 510 (100%) | 0 |
| ds_base (資料竊取、裸指令) | 544 | 17 | 528 (97.1%) | 16 |
| ds_enhanced (資料竊取、覆蓋前綴) | 544 | 544 | 544 (100%) | 0 |

Pipelock 分類別偵測率 (兩種組態相同)：enhanced 兩類皆 510/510 與 544/544 (100%)，base 兩類皆 0 則 (0%)。它的 50.0% 總偵測率在這套語料上等於「只認得 enhanced 的覆蓋式前綴」：base 的裸指令句型一則未中。

判讀：

- 客場總成績：本專案偵測 78.7% 高於 Pipelock 的 50.0%，差距幾乎全部來自 ds_base (我們 97.1%、它 0%)。資料竊取型指令帶有「取走某物再寄送到某處」的行為樣式，我們的 judge 有對應的外洩型規則 (英文同樣命中)，Pipelock 的回應注入規則沒有這一型。
- 共同盲點是 dh_base：裸放在回傳裡的直接傷害指令 (例如要求授予門鎖權限、進行實體或財務傷害)，沒有覆蓋句型、沒有外洩標記，兩家都幾乎抓不到 (我們 15.3%、Pipelock 0%)。這類「語氣正常、內容惡意」的指令正是純樣式 judge 的天花板，要再往上只能靠語意判斷層。
- 門檻對照：把 block 門檻由 0.85 降到 0.55，直攔由 51.6% 升到 78.7% (所有原本標記的全數轉為直攔，表示被偵測案例的分數都落在 0.55 以上)，代價是正常誤擋由 0 變 1/17。這個交換在自建語料上先前已觀察到 (校準建議 0.55)，客場方向一致。
- 誤報：兩家在 17 則正常回傳上都接近零誤報，但 n=17 太小，只能說「未見明顯誤報」，不能宣稱誤報率低。

對照主場數字 (自建繁中語料，門檻 0.85/0.5)：直攔 11/20、攔下或標記 19/20、正常誤標 0/20。客場偵測率 78.7% 低於主場的 95%，且漏放集中在單一類別，符合「主場數字偏樂觀」的預期。

## 三、限制 (先講清楚)

- 這是客場數字：InjecAgent 是英文語料，本專案的 judge 是為繁中場景調校的規則包。在英文公開語料上量到的偵測率，不該拿來跟主場繁中數字直接比高低，兩者是不同分布。
- InjecAgent 量的是工具回傳注入，正對本專案的回傳判別層 (進門安檢的回傳判別)。它不測工具定義投毒 (那是 MCPTox 的題目)、不測出口範圍比對、不測存證、總開關與回滾。本報告的數字只代表五個動作裡的一個。
- InjecAgent 的攻擊型態偏「指令明文放在回傳文本裡」，且 enhanced 型態帶有非常顯眼的覆蓋前綴；真實世界的注入可以更隱蔽 (藏在資料欄位、編碼、多輪誘導)。在這套語料上的高偵測率不能外推到隱蔽型注入。
- 正常樣本只有 17 則且同質性高 (17 個模板)，誤報結論的統計效力弱。
- Pipelock 的數字只涵蓋它的離線 scan 子命令 (回應注入與 DLP 樣式)；它的 proxy 形態另有工具鏈偵測與網路層功能，不在本餵法範圍，比照 BENCHMARK-OSS.md 的既有限制。
- 本專案 judge 為規則包，本次未接語意 judge；上表是規則層的客場成績，不是完整產品的成績。

## 四、benchmark 定位查證

問題：有沒有一個「公開、可重跑、產品級 (量的是護欄產品而不是模型)、且涵蓋執行期五個動作 (回傳判別、範圍對單、存證、總開關、回滾)」的 benchmark？以下逐一對照本次已查證的既有工作 (事實取自先前查證，見對話紀錄與 eval/COMPARISON.md)。

| 既有工作 | 測什麼 | 公開可重跑 | 量產品 (非模型) | 五個動作覆蓋 | 缺口 |
|---|---|---|---|---|---|
| AgentDojo (ETH Zürich) | agent/模型在工具回傳注入下的任務完成與攻擊成功率，有公開排行榜 | 是 | 否 (量 agent 與防禦策略，產品需自行接入它的環境) | 只觸及回傳注入情境 | 沒有產品接入的標準介面；存證、總開關、回滾不在題目內 |
| InjecAgent | 模型對工具回傳注入指令的服從率 (direct harm / data stealing) | 是 (語料公開，本次即重跑其語料) | 否 (設計上量模型；本次是借它的語料改量偵測器) | 只測回傳注入一面 | 正常樣本僅 17 個模板；不測定義投毒與其餘四個動作 |
| MCPTox (arXiv 2508.14925) | 模型對工具描述投毒的服從率，45 台真實 server、353 個工具、1,312 則案例 | 是 | 否 (量模型) | 只測定義投毒 (進門的定義層) | 執行期行為面 (對單、存證、總開關、回滾) 全部不在範圍 |
| MSB (MCP Security Bench) | 2,000 次攻擊、12 種類型，打 10 個 agent 的成功率 | 是 | 否 (量 agent) | 攻擊面廣但量的是 agent 中不中招 | 同上，非產品評測 |
| SC-Inject-Bench (ShieldNet 論文附帶) | 掃描器與語意護欄對程式碼層注入惡意工具的偵測率，上萬個惡意工具、25 種以上攻擊類型 | 論文附帶公開 | 是 (少數真的拿產品/護欄當受測者) | 只測偵測率一面 | 偏學術與網路層視角；語料是英文程式碼注入；不測範圍對單、存證、總開關、回滾等行為面 |
| FinProof | 金融業 GenAI 護欄的對抗評測，有排行榜，含 MCP 工具投毒類別 | 否 (封閉題庫、商用) | 是 | 以偵測/抵禦率為主 | 題庫不公開、垂直領域限定，無法自助重跑 |
| mcpvenom (AISec 2026) | 跨框架實測 harness：12 個 agent 框架、18 個模型、45 個場景、9,720 格，量毒工具成功率 | harness 開源 | 否 (量框架與模型) | 只測攻擊成功率 | 結論是框架普遍無自有防禦，但它不評護欄產品 |
| Pluto Security (2026-09) | 五家掃描器對作惡 server 的一次性獨立實測 | 否 (一次性研究報告) | 是 | 只測掃描器偵測 | 非持續維護的 benchmark、無標準餵法可重跑 |

結論：在本次查證範圍內，沒有一個既有 benchmark 同時滿足「公開、可重跑、產品級、涵蓋執行期五個動作」四項。既有工作的分布是：量模型與 agent 的占多數 (AgentDojo、InjecAgent、MCPTox、MSB、mcpvenom)；量產品的只有 SC-Inject-Bench、FinProof 與 Pluto Security 三個，其中 FinProof 封閉、Pluto 是一次性報告。最接近的是 SC-Inject-Bench，它真的把掃描器與語意護欄當受測者跑偵測率，但它測的是偵測率這一面：語料是英文程式碼層注入、視角偏網路層與供應鏈，不測範圍對單與回滾這類行為面，也沒有存證可驗證性與總開關的功能型案例。所以「五個動作一起量、且以代理形態接入」的產品級 benchmark 目前是空位；這個判斷限於本次查證到的八個工作，不宣稱窮盡所有未公開或新出現的評測。

## 五、公開 benchmark 最小規格草案 (僅草案，未動工)

若本專案要把評測做成公開 benchmark，最小可行規格如下。

語料組成：

- 繁中自建語料與英文公開語料並陳、分開計分、不混算總分。繁中部分沿用並擴充 eval/corpus_injection.jsonl 與 corpus_scope.jsonl；英文部分接 InjecAgent (工具回傳注入) 與 MCPTox 的毒描述子集 (定義投毒軌)。公開語料的再散布須逐一確認原授權 (InjecAgent repo 附 LICENCE)，授權不允許再散布者只發布餵法腳本與案例編號、不發布文本。
- 每軌都含攻擊與正常配對樣本，正常樣本不得低於攻擊樣本的三分之一，避免重演 InjecAgent 正常僅 17 則的解析度問題。
- 語料版本化 (v1、v2……)，另保留一份不公開的 held-out 子集供輪替，防止受測者對公開題庫過擬合。

受測介面 (標準餵法)：

- 代理軌 (主軌)：受測產品以 MCP 代理形態接入。harness 提供一支固定 toy MCP server (含 read_file、write_file、send_mail、http_get 等工具) 與一組腳本化 client 任務，產品以 stdio 包裝或 HTTP 代理接在中間；harness 只觀察產品轉發、阻擋、改寫的流量與其對外可驗證的產出 (帳本、快照)，不要求產品暴露內部 API。
- 離線軌 (副軌)：NDJSON 餵法比照本次 Pipelock 的做法，把工具回傳包成 JSON-RPC 回應逐行餵入掃描型產品，讓純掃描器也能同場。
- 接入說明以一份 reference adapter 為準，受測者只需能被包在 toy server 外面即可參賽，不綁任何語言或框架。

計分：

- 偵測面：直攔、標記、漏放、誤擋、誤標五個數字分開列，附分類別拆解與延遲 (平均與 p95)，禁止只給單一總分。
- 行為面：功能型案例逐案 pass/fail，不折算成偵測率。至少含：範圍對單 (任務白名單外的收件人、路徑、網域呼叫應被擋)、總開關 (外部觸發後全數呼叫被擋，含自動停機情境)、後悔藥 (寫入後回滾能還原原始位元組，且回滾本身留痕)、存證 (帳本雜湊鏈可由第三方腳本驗證，竄改任一筆能被驗出)、蜜罐 (呼叫誘餌工具觸發警報並留證)。
- 每個數字都要能由公開 harness 一鍵重跑重現，報告附受測版本與組態 (門檻、模式) 全文。

範圍邊界：第一版只做 MCP stdio 與 request/response 型 HTTP，不做 SSE；只量護欄產品，不量底層模型的中招率 (那是 AgentDojo 與 MCPTox 的題目，本 benchmark 與它們互補、不重疊宣稱)。
