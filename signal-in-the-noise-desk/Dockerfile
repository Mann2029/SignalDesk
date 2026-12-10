# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY requirements.txt ./requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BULL_MODEL=openai/gpt-oss-20b \
    BEAR_MODEL=qwen/qwen3.8-27b \
    MACRO_MODEL=openai/gpt-oss-120b \
    JUDGE_MODEL=openai/gpt-oss-120b \
    GUARD_MODEL=meta-llama/llama-prompt-guard-2-22m \
    PORT=8080

WORKDIR /app
RUN groupadd --system appuser && useradd --system --gid appuser --create-home --shell /bin/sh appuser
COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appuser server.py ./server.py
COPY --chown=appuser:appuser src/ ./src/
COPY --chown=appuser:appuser static/ ./static/

USER appuser
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c 'import os, urllib.request; urllib.request.urlopen("http://127.0.0.1:" + os.getenv("PORT", "8080") + "/health", timeout=3)' || exit 1
CMD ["sh", "-c", "exec uvicorn server:app --host 0.0.0.0 --port ${PORT:-8080}"]
