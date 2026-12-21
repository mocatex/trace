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
uv run uvicorn trace_app.main:create_app --factory --reload
# -> http://127.0.0.1:8000/api/health, API docs at /api/docs
uv run pytest            # tests
uv run ruff format .     # format
uv run ruff check .      # lint
uv run ty check          # type check (settings in ../ty.toml)
```

## Frontend

In `frontend/` (the backend must be running for the app to show "API: ok"):

```sh
pnpm install             # installs the dependencies from pnpm-lock.yaml
pnpm dev                 # -> http://localhost:5173, forwards /api to the backend on port 8000
pnpm test                # tests (Vitest)
pnpm format              # format (oxfmt)
pnpm lint                # lint (oxlint, then ESLint)
pnpm build               # production build into dist/, then type check (vue-tsc)
pnpm typecheck           # type check only; checks component props once a build has run
pnpm gen:api             # regenerate src/api/schema.d.ts after a backend API change
```
