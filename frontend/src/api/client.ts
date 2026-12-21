import createClient from "openapi-fetch";

import type { paths } from "./schema";

/** The only way the frontend talks to the backend. Paths and types come from schema.d.ts. */
export const api = createClient<paths>();
