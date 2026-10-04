# syntax=docker/dockerfile:1

# ========================================================
# Stage 1: Build virtual environment with Astral uv (Ultra-Fast)
# ========================================================
FROM python:3.11-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    VIRTUAL_ENV=/opt/venv

# Install official Astral uv binary
COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /bin/uv

# Create virtual environment
RUN uv venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install production dependencies using uv pip
# Uses PyTorch CPU wheel index to avoid downloading 5-10GB of unused NVIDIA CUDA runtime packages
COPY backend/requirements.txt requirements.txt
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --no-cache --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

# ========================================================
# Stage 2: Ultra-lightweight & secure production runner
# ========================================================
FROM python:3.11-slim AS runner

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app:/app/.."

# Install uv in runner for CLI/task ergonomics
COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /bin/uv

# Create non-privileged system user for zero-trust security
RUN groupadd -g 10001 appgroup && \
    useradd -u 10001 -g appgroup -s /sbin/nologin -d /app appuser

# Pre-create runtime directories with appuser permissions
RUN mkdir -p /app/backend /app/data /app/models /app/time_table /app/logs && \
    chown -R appuser:appgroup /app

# Copy virtual environment from builder stage
COPY --from=builder --chown=appuser:appgroup /opt/venv /opt/venv

# Copy app source code with proper ownership
COPY --chown=appuser:appgroup . .

# Create internal directory structure link for module imports
RUN ln -sf /app/parser /app/backend/parser && \
    ln -sf /app/solver /app/backend/solver && \
    ln -sf /app/tasks /app/backend/tasks && \
    ln -sf /app/app /app/backend/app && \
    ln -sf /app/main.py /app/backend/main.py

# Switch to non-root user
USER appuser:appgroup

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
