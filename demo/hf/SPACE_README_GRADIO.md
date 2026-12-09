---
title: Tudigong Demo
emoji: "🏯"
sdk: gradio
sdk_version: 6.33.0
app_file: app.py
license: agpl-3.0
---

# Tudigong：AI Agent 的土地公 (互動展示場)

卡在 AI Agent 與 MCP 工具中間的執行層護欄：進門安檢、出門對單、全程存證、總開關、後悔藥。

展示場跑的是專案本體的真程式：五幕攻防情境、即時寫入的雜湊鏈帳本 (可親手竄改驗證)、
可自帶裁判端點的 Jev-like 判別介面 (BYOK)。這是展示場，不是託管代理產品；
每個訪客有自己的一份暫存工作區。

新功能：「接你的 Agent」頁籤可產生一條專屬 MCP 端點網址，把你自己的 Agent
(任何支援 MCP 的工具) 接進來，呼叫會真的經過護欄管線，工具端是內建練習
server (寄信為模擬)、政策固定。端點的裁判是 Decision 3.0 (System One)
分類模型 (Space 未設定金鑰時退回內建規則包，端點產生時與帳本都會標示
目前裁判)。你的 Hermes、你的 agent，當場就能試「原生沒擋到、土地公
擋得到」的差別，而且每一筆判決都記在你專屬的存證帳本裡，回頁籤就能看。

原始碼：[GitHub repo](https://github.com/Deep-Learning-101/AI-TudiGong-Guard) (本 Space 的檔案是同一份程式)，授權 AGPL-3.0-or-later。

延伸閱讀：[Deep Learning 101 的 LLM 護欄知識頁](https://deep-learning-101.github.io/cyber/LLM-Guard.html?utm_source=huggingface&utm_medium=space&utm_campaign=tudigong-demo)｜選型研究：[AI 資料護欄工具選型 (twman.org)](https://www.twman.org/Cyber/LLM-Guard-Selection.html?utm_source=huggingface&utm_medium=space&utm_campaign=tudigong-demo)｜作者網站：[twman.org](https://www.twman.org/?utm_source=huggingface&utm_medium=space&utm_campaign=tudigong-demo)
