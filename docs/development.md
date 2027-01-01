# Development

How to get TRACE running is in the [README](../README.md#for-developers).

## Backend

In `backend/` (the first two lines run it without Docker, and so without Claude Code):

```sh
uv sync                  # creates .venv with Python 3.14 and all dependencies
uv run uvicorn trace_app.main:create_app --factory --reload --port 8001
# -> http://127.0.0.1:8001/api/health, API docs at /api/docs (only with the developer tools on)
uv run pytest -n auto    # tests, on all processor cores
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
- **Before each push:** ty, pytest, the API types check, ESLint, the frontend build with vue-tsc, and Vitest, each only if its part of the code changed (the backend tests take 2 to 3 minutes, the rest is quick).
- **For each pull request into `main`:** GitHub runs all checks and tests (`.github/workflows/tests.yml`). The result is shown at the bottom of the pull request.
- **By hand:** `prek run --all-files` (commit hooks), `prek run --stage pre-push --all-files` (push hooks).

## Docker

The image doesn't contain Claude Code: TRACE downloads the version pinned in the `Dockerfile` from Anthropic at the first start (about 130 MB) and keeps it in a Docker volume. It's independent of any Claude Code on your computer.

To grade with Claude, set `TRACE_GRADER_BACKEND=cli` in `.env` and log in under Settings › AI. The login is kept in a Docker volume too. Instead, you can put a token into `.env` as `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`, valid for one year).

TRACE for real exams and the one for development can run at the same time:

|           | Real exams                                                                | Development                                     |
| --------- | ------------------------------------------------------------------------- | ----------------------------------------------- |
| Start     | a downloaded release, or `./start.command` here to build it from the code | `docker compose -f compose.dev.yaml up --build` |
| Address   | <http://localhost:8723> (`TRACE_PORT` in `.env` changes it)               | <http://localhost:5173>, backend on 8001        |
| Container | `trace`                                                                   | `trace-dev`                                     |
| Data      | `~/TRACE-data`, or `TRACE_DATA_PATH` in `.env`                            | `data-dev/`                                     |

For "Show in Finder" with the test data, run `./launcher/setup-link.sh data-dev` once. Podman works too (`podman compose`), but doesn't start TRACE again after a restart of the computer.

## Releases

A release is what people download and start: a small ZIP with the start files, and the finished image (`ghcr.io/mocatex/trace`), built by GitHub. Neither has the tests, the development files or your data in it.

### Publish a version

1. Add a section to `CHANGELOG.md`: `## 0.2.0`, and below it what's new. TRACE shows this text with the update, and GitHub on the release's page.
2. Set the same version in the backend and the frontend:

   ```sh
   (cd backend && uv version 0.2.0)
   (cd frontend && npm pkg set version=0.2.0)
   ```

3. Try it on your computer (below), then commit and push.
4. Give the commit its version tag, and push the tag:

   ```sh
   git tag v0.2.0
   git push origin v0.2.0
   ```

GitHub then checks that tag, versions and changelog fit, runs all tests while it builds the image, and makes the release only if both worked (`.github/workflows/release.yml`, under "Actions" on GitHub). If something fails, nobody gets the version: fix it, commit, and move the tag with `git tag -f v0.2.0 && git push -f origin v0.2.0`. Once people have a version, don't change it any more; make the next one.

A new version should also go through the [setup checklist](setup-checklist.md) when the start scripts changed.

### Try a release without publishing it

```sh
./scripts/try-release.sh          # builds 0.0.1 and an update to 0.0.2, and unpacks 0.0.1 in dist/
open dist/TRACE/start.command     # starts it like anyone would -> http://localhost:8002
./scripts/try-release.sh clean    # removes it again
```

It runs next to your real TRACE, with its own data and login, and shows the newest section of `CHANGELOG.md` as the news of 0.0.2.

### Try it on GitHub

A tag like `v0.2.0-rc.1` ("release candidate") makes a test version: GitHub marks it "Pre-release", and TRACE never offers it to people with a normal version. Someone who runs a test version is offered the next one. Delete it with `gh release delete v0.2.0-rc.1 --cleanup-tag`, and its image under Packages.

### Updating Claude Code

TRACE runs only the Claude Code version pinned in the `Dockerfile` (`ARG CLAUDE_VERSION`), never the one on your computer. A newer version can change what TRACE relies on (Claude Code has announced that `--bare` will become the default for `-p`, which would ignore subscription logins), so update it on purpose:

1. Read [Claude Code's changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md) from the pinned version up to the new one. Look for changes to `-p`, `--bare`, `--json-schema`, `--tools`, `--safe-mode`, the `stream-json` output, logging in, and model names.
2. Change `ARG CLAUDE_VERSION` in the `Dockerfile`.
3. Run the contract test (below). It builds the image and downloads the new version first.
4. If it passes, restart TRACE with the new image: `docker compose -f compose.dev.yaml up -d --build` (and `docker compose up -d --build` for real exams). The login stays.

### Contract test

TRACE relies on Claude Code behaving in a certain way: which options it accepts, what its output looks like, which errors it reports. The contract test checks exactly that against the real Claude Code in TRACE's image:

```sh
./scripts/contract-test.sh
```

It runs in a throwaway container with the development TRACE's login; the running TRACE isn't touched. Free checks: the version, the login, the model list, and the errors without a login, with a wrong token and with an unknown model. Then three small paid calls (about 8k tokens of your subscription): the connection check, one grade of a made-up answer, and one of an answer that tells the AI to run a command and give full points. Each call's output is kept in `data-dev/contract-test/`.

The same checks run from **Settings › AI › Self-test** ("Also test grading" adds the paid calls), for anyone using TRACE. When a check fails there, it says what to do: log in again, wait for the usage window, choose another model, or (when only a TRACE update helps) report it on GitHub with the copied report.

TRACE's ordinary tests read recorded Claude Code output (`backend/tests/fixtures/claude_cli/`). If the real output no longer matches a recording, the contract test says which one and what changed: look at the new output in `data-dev/contract-test/`, then copy it over the recording.
