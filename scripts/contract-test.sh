#!/bin/sh
# Contract test: does the Claude Code pinned in TRACE's image still behave the way TRACE relies
# on? Run it before every change of the pinned version (README: "Updating Claude Code").
#
# Builds the dev image if needed, then runs the tests marked `llm` (backend/tests/llm) in a
# throwaway container from it: the same Claude Code and the same login (the claude-config volume)
# as the development TRACE, with your current backend code. The running TRACE container isn't touched; each
# call's output is kept in data-dev/contract-test/. Besides free checks it makes three small
# paid calls (about 8k tokens of your subscription).
#
#   ./scripts/contract-test.sh                    # everything
#   ./scripts/contract-test.sh -k connection      # more arguments go to pytest
#   TRACE_CONTRACT_MODEL=claude-sonnet-5-6 ./scripts/contract-test.sh
set -eu
cd "$(dirname "$0")/.."

color=no
if [ -t 1 ]; then color=yes; fi

exec docker compose -f compose.dev.yaml run --rm --build --no-deps -T \
    --volume "$PWD/backend/tests:/app/backend/tests:ro" \
    --env PYTHONDONTWRITEBYTECODE=1 \
    --env "TRACE_CONTRACT_MODEL=${TRACE_CONTRACT_MODEL:-}" \
    trace sh -c '
        uv sync --frozen --quiet &&
        python -m trace_app.llm.claude_install &&
        exec pytest -m llm -p no:cacheprovider --color="$0" -v tests/llm "$@"
    ' "$color" "$@"
