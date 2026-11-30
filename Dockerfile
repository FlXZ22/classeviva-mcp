FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CLASSEVIVA_TRANSPORT=streamable-http \
    CLASSEVIVA_HOST=0.0.0.0 \
    CLASSEVIVA_PORT=8000 \
    CLASSEVIVA_ARCHIVE_DIR=/data/archive \
    CLASSEVIVA_TRUST_PROXY=1

RUN groupadd --gid 10001 appuser && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin appuser && \
    mkdir -p /app /data/archive && \
    chown -R appuser:appuser /app /data && \
    chmod 0700 /data/archive

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir . && \
    chown -R appuser:appuser /app

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; p=os.environ.get('PORT', os.environ.get('CLASSEVIVA_PORT', '8000')); urllib.request.urlopen(f'http://127.0.0.1:{p}/healthz', timeout=3)"

CMD ["sh", "-c", "exec classeviva-mcp --transport streamable-http --host 0.0.0.0 --port \"${PORT:-${CLASSEVIVA_PORT:-8000}}\""]
