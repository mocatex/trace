"""Print the API's OpenAPI description as JSON, without starting a server.

The frontend's `pnpm gen:api` generates its TypeScript types from this output.
Run it with: uv run python -m trace_app.openapi_schema
"""

import json

from trace_app.main import create_app


def main() -> None:
    print(json.dumps(create_app().openapi(), indent=2))


if __name__ == "__main__":
    main()
