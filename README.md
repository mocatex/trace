# TRACE - Transparent, Reviewable AI Correction of Exams

A self-hosted tool that helps a teacher grade scanned exams with AI.
The teacher reviews the AI's grades, and students can contest them for a human review.

## Development setup

You need:

- [mise](https://mise.jdx.dev): installs the pinned versions of Node.js, pnpm, uv and prek
- [Docker Desktop](https://www.docker.com/products/docker-desktop/)

Then, in the project folder:

```sh
mise install   # installs the tool versions pinned in mise.toml
```

## Backend

In `backend/`:

```sh
uv sync                  # creates .venv with Python 3.14 and all dependencies
uv run uvicorn trace_app.main:create_app --factory --reload --port 8001
# -> http://127.0.0.1:8001/api/health, API docs at /api/docs
uv run pytest            # tests
uv run ruff format .     # format
uv run ruff check .      # lint
uv run ty check          # type check (settings in ../ty.toml)
```

Native runs keep their data in `data-dev/` at the project root (change it with `TRACE_DATA_DIR`). Only one TRACE can use a data folder at a time. With `data-dev/` the developer tools are on (a demo job on the Settings page to try pausing and resuming background jobs); `TRACE_DEV_TOOLS=false` turns them off.

Fresh test data (wipes `data-dev/`; stop the dev backend first):

```sh
uv run python -m trace_app.dev_data
```

Made-up scanned exams, for tests and for trying uploads by hand (sets with a `manifest.json` each, written to `backend/tests/fixtures/generated/`):

```sh
uv run python -m trace_app.dev_scans           # about 15 seconds
uv run python -m trace_app.dev_scans --exams   # after changing tests/fixtures/exams/test1.tex (needs LaTeX)
```

Database migrations (TRACE applies them itself at startup, after a backup copy):

```sh
uv run alembic revision --autogenerate -m "add classes"   # after changing models: next numbered file
uv run alembic upgrade head                                # apply to data-dev/ by hand (backend stopped)
uv run alembic current                                     # revision of data-dev/db.sqlite
```

## Frontend

In `frontend/` (the backend must be running for the app to show "API: ok"):

```sh
pnpm install             # installs the dependencies from pnpm-lock.yaml
pnpm dev                 # -> http://localhost:5173, forwards /api to the backend on port 8001
pnpm test                # tests (Vitest)
pnpm format              # format (oxfmt)
pnpm lint                # lint (oxlint, then ESLint)
pnpm build               # production build into dist/, then type check (vue-tsc)
pnpm typecheck           # type check only; checks component props once a build has run
pnpm gen:api             # regenerate src/api/schema.d.ts after a backend API change
pnpm check:api           # check that src/api/schema.d.ts matches the backend
```

## Git hooks

Install once, in the project folder: `prek install`. The hooks are defined in `prek.toml`.

- **Before each commit:** blocks student data (scans, images, databases, files over 500 KB) and secrets (`.env`, API keys, tokens), cleans up whitespace and line endings, then runs ruff, oxlint and oxfmt. When a hook fixes a file, the commit stops: check `git diff`, add the files and commit again.
- **Before each push:** ty, pytest, the API types check, ESLint, the frontend build with vue-tsc, and Vitest, each only if its part of the code changed (about 10 seconds for everything).
- **By hand:** `prek run --all-files` (commit hooks), `prek run --stage pre-push --all-files` (push hooks).

## Docker

TRACE for real exams runs in Docker, with its own pinned Claude Code CLI (independent of any Claude Code on your computer).

First time: copy `.env.example` to `.env` and set `TRACE_GRADER_BACKEND=cli` in it (without it, a fake grader stands in for the AI). Start TRACE, then log in with your Claude account under Settings › AI › "Log in with Claude". The login is kept in a Docker volume, so it survives restarts. Instead, you can put a token into `.env` as `CLAUDE_CODE_OAUTH_TOKEN` (create it with `claude setup-token`; valid for one year).

```sh
docker compose up -d --build   # start, or update after code changes -> http://localhost:8000
docker compose stop            # stop (otherwise TRACE starts again with Docker Desktop)
docker compose logs -f         # follow the log
```

Real exams are stored in `~/TRACE-data` (change it with `TRACE_DATA_PATH` in `.env`).

Easier, and all that's needed on a new computer: double-click `start.command` (Mac) or `start.bat` (Windows, not tested yet), or run `./start.sh` (Linux). It starts Docker, asks for the data folder the first time (and writes `.env`), builds and starts TRACE, sets up "Show in Finder" and opens the browser.

For "Show in Finder" with the test data in `data-dev/`, run `./launcher/setup-link.sh data-dev` once.

Podman works too: use `podman compose` instead of `docker compose`. Podman has no background service, so after a restart of your computer you start TRACE again yourself.

For development with the real CLI (test data in `./data-dev`, backend reloads on code changes; run the frontend with `pnpm dev`):

```sh
docker compose -f compose.dev.yaml up --build
```

Both can run at the same time: real exams in the container `trace` on port 8000 with `~/TRACE-data`, development in `trace-dev` on port 8001 with `data-dev/`. Each has its own Claude login. Best keep them in separate folders too: TRACE for real exams from a downloaded version, development here.

### Updating Claude Code

TRACE runs only the Claude Code version pinned in the `Dockerfile` (`ARG CLAUDE_VERSION`), never the one on your computer. A newer version can change what TRACE relies on (Claude Code has announced that `--bare` will become the default for `-p`, which would ignore subscription logins), so update it on purpose:

1. Read [Claude Code's changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md) from the pinned version up to the new one. Look for changes to `-p`, `--bare`, `--json-schema`, `--tools`, `--safe-mode`, the `stream-json` output, logging in, and model names.
2. Change `ARG CLAUDE_VERSION` in the `Dockerfile`.
3. Run the contract test (below). It builds the image with the new version first.
4. If it passes, restart TRACE with the new image: `docker compose -f compose.dev.yaml up -d --build` (and `docker compose up -d --build` for real exams). The login stays.

### Contract test

TRACE relies on Claude Code behaving in a certain way: which options it accepts, what its output looks like, which errors it reports. The contract test checks exactly that against the real Claude Code in TRACE's image:

```sh
./scripts/contract-test.sh
```

It runs in a throwaway container with the development TRACE's login; the running TRACE isn't touched. Free checks: the version, the login, the model list, and the errors without a login, with a wrong token and with an unknown model. Then three small paid calls (about 8k tokens of your subscription): the connection check, one grade of a made-up answer, and one of an answer that tells the AI to run a command and give full points. Each call's output is kept in `data-dev/contract-test/`.

The same checks run from **Settings › AI › Self-test** ("Also test grading" adds the paid calls), for anyone using TRACE. When a check fails there, it says what to do: log in again, wait for the usage window, choose another model, or (when only a TRACE update helps) report it on GitHub with the copied report.

TRACE's ordinary tests read recorded Claude Code output (`backend/tests/fixtures/claude_cli/`). If the real output no longer matches a recording, the contract test says which one and what changed: look at the new output in `data-dev/contract-test/`, then copy it over the recording.
