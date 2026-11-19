# ---- build stage: install dependencies into a virtualenv --------------------
FROM python:3.12.16-slim-trixie AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-compile -r requirements.txt \
 # The runtime never installs anything: drop pip from the venv.
 && /opt/venv/bin/pip uninstall -y pip

# ---- runtime stage: just the venv and the app code -------------------------
FROM python:3.12.16-slim-trixie AS runtime
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    INVENTORY_PATH=/app/data/inventory.json \
    DATABASE_URL=sqlite:////data/gauntlet.db \
    API_KEY_FILE=/secrets/api_key \
    MAX_WORKERS=4

# Apply Debian security updates (base images lag behind them), remove the base
# image's pip (smaller attack surface), then add an unprivileged user that owns
# only the two writable directories.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data /secrets /app/data \
 && chown app:app /data /secrets \
 && chmod 0750 /data \
 && chmod 0755 /secrets

COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=root:root app ./app

USER app
EXPOSE 8000
VOLUME ["/data", "/secrets"]

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--limit-concurrency", "200", "--timeout-keep-alive", "5"]
