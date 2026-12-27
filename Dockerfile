# TRACE image: the built frontend, the backend and a pinned Claude Code CLI.
# Python, Node.js, pnpm and uv versions must match backend/pyproject.toml and mise.toml
# (checked by backend/tests/unit/test_version_pins.py).
# Works with Docker and Podman; image names are written out in full, because Podman doesn't
# guess the registry for short names like `python:3.14-slim`.

ARG PYTHON_VERSION=3.14
ARG NODE_VERSION=26.15.1
ARG PNPM_VERSION=12.30.1
ARG UV_VERSION=0.14.0

# ---- 1. Build the frontend ------------------------------------------------------------

FROM docker.io/library/node:${NODE_VERSION}-slim AS frontend
ARG PNPM_VERSION
RUN npm install --global --allow-scripts=pnpm pnpm@${PNPM_VERSION}
WORKDIR /frontend
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm exec vite build

# ---- 2. uv, from its official image ---------------------------------------------------

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---- 3. The image that runs TRACE ------------------------------------------------------

FROM docker.io/library/python:${PYTHON_VERSION}-slim

# Pinned on purpose: a future release is announced to make --bare the default for -p, and
# bare mode ignores subscription logins. Bump only as described in README › Updating Claude Code.
ARG CLAUDE_VERSION=2.1.358

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv

# Everything runs as the unprivileged user "trace", never as root.
RUN useradd --create-home --uid 1000 trace \
    && mkdir -p /app/data /home/trace/.claude-config \
    && chown -R trace:trace /app /home/trace/.claude-config
USER trace

ENV PATH=/home/trace/.local/bin:/app/backend/.venv/bin:$PATH \
    CLAUDE_CONFIG_DIR=/home/trace/.claude-config \
    DISABLE_AUTOUPDATER=1 \
    TRACE_CLAUDE_VERSION=${CLAUDE_VERSION} \
    TRACE_DATA_DIR=/app/data \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Claude Code CLI for the user "trace", before the app code, so code changes don't reinstall it.
RUN curl -fsSL https://claude.ai/install.sh | bash -s ${CLAUDE_VERSION} \
    && claude --version

# Python dependencies first (cached while only the code changes), then the code.
WORKDIR /app/backend
COPY --chown=trace:trace backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=trace:trace backend/src ./src
RUN uv sync --frozen --no-dev

COPY --from=frontend --chown=trace:trace /frontend/dist /app/frontend/dist

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"]
CMD ["uvicorn", "trace_app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
