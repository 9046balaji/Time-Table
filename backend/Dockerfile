# syntax=docker/dockerfile:1

# ========================================================
# Stage 1: Build virtual environment with Astral uv (Ultra-Fast)
# ========================================================
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    VIRTUAL_ENV=/opt/venv

# Install official Astral uv binary
COPY --from=ghcr.io/astral-sh/uv:0.6.14@sha256:3362a526af7eca2fcd8604e6a07e873fb6e4286d8837cb753503558ce1213664 /uv /bin/uv

# Install locked, reproducible production-only dependencies (excludes dev & security groups)
# from pyproject.toml + uv.lock. Model inference dependencies live in laya_cpu.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Repoint venv interpreter symlinks from builder's /usr/local/bin/python3 to DHI's /usr/bin/python3
# so exec-form CLI entrypoints (/opt/venv/bin/celery, alembic, uvicorn) execute cleanly.
RUN ln -sf /usr/bin/python3 /opt/venv/bin/python && \
    ln -sf /usr/bin/python3 /opt/venv/bin/python3 && \
    ln -sf /usr/bin/python3.11 /opt/venv/bin/python3.11 && \
    mkdir -p /app_links/backend /app_links/data /app_links/models /app_links/time_table /app_links/logs && \
    ln -sf /app/parser /app_links/backend/parser && \
    ln -sf /app/solver /app_links/backend/solver && \
    ln -sf /app/tasks /app_links/backend/tasks && \
    ln -sf /app/app /app_links/backend/app && \
    ln -sf /app/main.py /app_links/backend/main.py

# ========================================================
# Stage 2: Docker Hardened Image (minimal glibc, non-root UID 65532, shell-less)
# Public CIS-hardened Debian 13 runtime matching CPython 3.11.18 ABI (OR-Tools manylinux).
# Note: Rollback baseline tag remains preserved as time_table-backend:v9-candidate.
# ========================================================
FROM dhi.io/python:3.11-debian13@sha256:7bb7aa2fa2feca2a02608f2818ff69cb79cc0da33b717b91b49f047121fde380 AS runner

WORKDIR /app

ARG GIT_COMMIT=""
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GIT_COMMIT="${GIT_COMMIT}" \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/opt/venv/lib/python3.11/site-packages:/app:/app/.."

# Copy virtual environment, staged directories/symlinks, and app source owned by nonroot (65532)
COPY --from=builder --chown=65532:65532 /opt/venv /opt/venv
COPY --from=builder --chown=65532:65532 /app_links /app
COPY --chown=65532:65532 . /app

# Explicit non-root runtime user (matches dhi.io/python default)
USER 65532:65532

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/ready', timeout=4)"]

CMD ["python3", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
