# Tudigong 一鍵體驗 image：build 完直接跑五幕 demo，證明裝得起來、跑得動。
#   docker build -t tudigong .
#   docker run --rm tudigong            # 跑 demo（預設）
#   docker run --rm tudigong tudigong --help   # 改跑 CLI
FROM python:3.12-slim

# 快照功能需要 git
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY . /app
RUN pip install . \
    && useradd --create-home tudigong \
    && chown -R tudigong:tudigong /app

USER tudigong
CMD ["python", "demo/agent_demo.py"]
