# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
# Dependencies first: this layer is cached until requirements.txt (hash-pinned) changes.
COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes --no-deps -r requirements.txt
COPY pyproject.toml README.md LICENSE alembic.ini ./
COPY src ./src
COPY migrations ./migrations
RUN pip install --no-cache-dir --no-deps .

FROM python:3.12-slim AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="FileVault" \
      org.opencontainers.image.description="Self-hosted encrypted file storage" \
      org.opencontainers.image.source="https://github.com/Prabhath003/FileVault" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}"
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FILEVAULT_DATABASE_URL="sqlite:////data/filevault.db" \
    FILEVAULT_STORAGE_LOCAL_PATH="/data/blobs"
RUN groupadd --system --gid 10001 filevault \
 && useradd --system --uid 10001 --gid filevault --home-dir /data --shell /usr/sbin/nologin filevault \
 && mkdir /data && chown filevault:filevault /data
COPY --from=builder /opt/venv /opt/venv
USER filevault
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).status==200 else 1)"
# Migrations run on start so upgrades are a simple image swap; they are idempotent.
CMD ["sh", "-c", "filevault migrate && exec filevault serve --host 0.0.0.0 --port 8000"]
