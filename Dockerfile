FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8765 \
    MAX_ROOMS=16 \
    MAX_ROOMS_PER_IP=3 \
    ROOM_IDLE_TTL_S=600 \
    PUBLIC_MODE=1

COPY . /app

# 程式檔留給 root 擁有，執行身分 arena 只能讀；bots 目錄先建好，唯讀檔案系統下才不會在啟動時失敗
RUN groupadd --system --gid 10001 arena \
 && useradd --system --uid 10001 --gid arena --no-create-home --shell /usr/sbin/nologin arena \
 && mkdir -p bots/incoming bots/uploaded \
 && chmod -R a+rX /app

USER arena

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3)"

CMD ["python", "-u", "server.py"]
