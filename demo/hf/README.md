# HF Spaces 展示場

線上展示：https://huggingface.co/spaces/DeepLearning101/tudigong-demo

部署方式是 Gradio SDK (免費 ZeroGPU)，不是 Docker。Space repo 的根目錄檔案與本目錄的對應：

- 根目錄 `app.py` = 本目錄的 `space_app.py` (進入點；含 ZeroGPU 啟動偵測所需的 @spaces.GPU 函式，本體是 CPU 程式)
- 根目錄 `README.md` = 本目錄的 `SPACE_README_GRADIO.md`
- 根目錄 `requirements.txt` = 本目錄的 `requirements.txt`
- 其餘檔案與 GitHub repo 同路徑 (`demo/hf/app.py`、`demo/hf/core.py`、`tudigong/`、`tests/`)

本機先驗證再上傳：用 venv 裝 gradio 與 pyyaml 後跑 `python demo/hf/app.py` (本機 7860 埠)，五幕、帳本、自帶裁判端點都可在本機點測。
