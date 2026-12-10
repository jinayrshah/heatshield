# HeatShield: one image with the API and the built web app.
# Build: docker build -t heatshield .   (docker compose does this for you)

# ---- 1. Build the web app (static files in web/dist) --------------------------
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. Python service ---------------------------------------------------------
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY heatshield/ heatshield/
COPY backend/ backend/
COPY alembic.ini ./
COPY scripts/ scripts/
COPY --from=web /web/dist web/dist

# Run as an unprivileged user.
RUN useradd --system --uid 10001 heatshield && chown -R heatshield /app
USER heatshield

EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/api/stats', timeout=4)" || exit 1

# Exactly ONE worker, on purpose. The alert job (APScheduler) runs inside the web
# process, so every extra worker would start its own copy of the job and race to
# send the same alerts twice. The unique (user, kind, day, slot) key stops
# duplicate rows, but not two workers both sending before either commits.
# One worker is plenty for this load; scale by moving the job out first.
# Migrations run on start (backend/db.py: alembic upgrade head).
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
