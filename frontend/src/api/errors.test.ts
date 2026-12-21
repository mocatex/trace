import { describe, expect, it } from "vitest";

import { ApiError, send, sendVoid } from "./errors";

/** What openapi-fetch would return for a response with this status and body. */
function result<T>(
    status: number,
    body?: T,
): Promise<{ data?: T; error?: unknown; response: Response }> {
    const response = new Response(null, { status });
    return Promise.resolve(response.ok ? { data: body, response } : { error: body, response });
}

describe("send", () => {
    it("returns the data of a successful response", async () => {
        await expect(send(result(200, { id: 1 }))).resolves.toEqual({ id: 1 });
    });

    it("turns the backend's error into an ApiError with code and ids", async () => {
        const failed = send(result(409, { detail: "…", code: "module_in_use", ids: [3, 5] }));
        await expect(failed).rejects.toMatchObject({ code: "module_in_use", ids: [3, 5] });
    });

    it("reports invalid input (422) and other errors with their own codes", async () => {
        await expect(send(result(422, { detail: [] }))).rejects.toMatchObject({
            code: "invalid_input",
        });
        await expect(send(result(500, "oops"))).rejects.toMatchObject({ code: "unexpected" });
    });

    it("reports an unreachable backend", async () => {
        const failed = send(Promise.reject(new TypeError("Failed to fetch")));
        await expect(failed).rejects.toEqual(new ApiError("unreachable"));
    });
});

describe("sendVoid", () => {
    it("accepts an empty answer (204)", async () => {
        await expect(sendVoid(result(204))).resolves.toBeUndefined();
    });
});
