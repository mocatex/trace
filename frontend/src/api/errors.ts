/** A request that failed. `code` picks the translated message (see `errorMessage` in i18n). */
export class ApiError extends Error {
    /** The backend's code (e.g. "class_name_taken"), or "unreachable", "invalid_input", "unexpected". */
    readonly code: string;
    /** The items that caused it, e.g. the students of a batch that can't be removed. */
    readonly ids: number[];

    constructor(code: string, ids: number[] = [], message: string = code) {
        super(message);
        this.name = "ApiError";
        this.code = code;
        this.ids = ids;
    }
}

/** What openapi-fetch returns: `data` on success, `error` otherwise. */
interface Result<T> {
    data?: T;
    error?: unknown;
    response: Response;
}

/** For requests that answer with data: returns the data, or throws an ApiError. */
export async function send<T>(request: Promise<Result<T>>): Promise<T> {
    const { data } = await settle(request);
    if (data === undefined) {
        throw new ApiError("unexpected", [], "The response had no data");
    }
    return data;
}

/** For requests that answer with "204 No Content": throws an ApiError if they fail. */
export async function sendVoid(request: Promise<Result<unknown>>): Promise<void> {
    await settle(request);
}

async function settle<T>(request: Promise<Result<T>>): Promise<Result<T>> {
    let result: Result<T>;
    try {
        result = await request;
    } catch {
        throw new ApiError("unreachable"); // fetch throws when nothing is listening at all
    }
    if (result.response.ok) {
        return result;
    }
    const error: unknown = result.error;
    if (isErrorOut(error)) {
        throw new ApiError(error.code, error.ids, error.detail);
    }
    if (result.response.status === 422) {
        throw new ApiError("invalid_input"); // the backend's input check, e.g. a name too long
    }
    throw new ApiError("unexpected", [], `HTTP ${String(result.response.status)}`);
}

/** The backend's error shape (ErrorOut): `{ detail, code, ids }`. */
function isErrorOut(error: unknown): error is { detail: string; code: string; ids: number[] } {
    return (
        typeof error === "object" &&
        error !== null &&
        "code" in error &&
        typeof error.code === "string" &&
        "ids" in error &&
        Array.isArray(error.ids)
    );
}
