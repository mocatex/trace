# TRACE image: the built frontend and the backend. Claude Code isn't in it: TRACE downloads the
# version pinned here from Anthropic at its first start (backend/src/trace_app/llm/claude_install.py).
# Python, Node.js, pnpm and uv versions must match backend/pyproject.toml and mise.toml
# (checked by backend/tests/unit/test_version_pins.py).
# Works with Docker and Podman; image names are written out in full, because Podman doesn't
# guess the registry for short names like `python:3.14-slim`.

ARG PYTHON_VERSION=3.14
ARG NODE_VERSION=26.15.1
ARG PNPM_VERSION=12.30.1
ARG UV_VERSION=0.14.0

# ---- 1. Build the frontend ------------------------------------------------------------

# On the building computer's own processor: the result is the same for Intel and ARM.
FROM --platform=$BUILDPLATFORM docker.io/library/node:${NODE_VERSION}-slim AS frontend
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
# bare mode ignores subscription logins. Bump only as described in docs/development.md.
ARG CLAUDE_VERSION=2.1.358

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv

# Everything runs as the unprivileged user "trace", never as root.
RUN useradd --create-home --uid 1000 trace \
    && mkdir -p /app/data /app/install /home/trace/.claude-config /home/trace/claude-code \
    && chown -R trace:trace /app /home/trace/.claude-config /home/trace/claude-code
USER trace

ENV PATH=/home/trace/claude-code/${CLAUDE_VERSION}:/app/backend/.venv/bin:$PATH \
    CLAUDE_CONFIG_DIR=/home/trace/.claude-config \
    DISABLE_AUTOUPDATER=1 \
    TRACE_CLAUDE_VERSION=${CLAUDE_VERSION} \
    TRACE_CLAUDE_DIR=/home/trace/claude-code \
    TRACE_DATA_DIR=/app/data \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never

# Python dependencies first (cached while only the code changes), then the code.
WORKDIR /app/backend
COPY --chown=trace:trace backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=trace:trace backend/src ./src
RUN uv sync --frozen --no-dev

COPY --from=frontend --chown=trace:trace /frontend/dist /app/frontend/dist
COPY --chown=trace:trace CHANGELOG.md /app/

# The files on the teacher's computer: the release's ZIP is made of them, and an update takes the
# new version's from here (launcher/update.sh). So they always fit the image.
# Empty unless a release is built (.github/workflows/release.yml, scripts/try-release.sh).
ARG TRACE_VERSION=
ENV TRACE_VERSION=${TRACE_VERSION}
COPY --chown=trace:trace LICENSE release/ start.command start.bat start.sh /app/install/
COPY --chown=trace:trace launcher/ /app/install/launcher/
RUN sed -i "s/@VERSION@/${TRACE_VERSION}/" /app/install/compose.yaml

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"]
# Stopping: open requests get 5 seconds, then TRACE closes its data in an orderly way. The compose
# files give it 30 seconds for all of that (stop_grace_period).
CMD ["uvicorn", "trace_app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--timeout-graceful-shutdown", "5"]
