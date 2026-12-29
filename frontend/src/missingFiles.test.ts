import { beforeAll, beforeEach, expect, it, vi } from "vitest";

import { markMissingFiles } from "./missingFiles";

const fetching = vi.fn<(url: string) => Promise<{ status: number }>>();

beforeAll(() => {
    markMissingFiles();
});
beforeEach(() => {
    document.body.innerHTML = "";
    vi.stubGlobal("fetch", fetching);
    fetching.mockReset();
});

/** An image that couldn't be loaded, as the browser reports it. */
async function failing(src: string): Promise<HTMLImageElement> {
    const image = document.createElement("img");
    image.src = src;
    document.body.append(image);
    image.dispatchEvent(new Event("error"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    return image;
}

it("says that a file is missing, in the picture's place", async () => {
    fetching.mockResolvedValue({ status: 404 });
    const image = await failing("/api/pages/3/image");
    expect(image.title).toBe("File missing");
    expect(decodeURIComponent(image.src)).toContain("File missing");
});

it("leaves pictures alone that failed for another reason", async () => {
    fetching.mockResolvedValueOnce({ status: 503 }).mockRejectedValueOnce(new Error("offline"));
    for (const src of ["/api/pages/3/image", "/api/pages/4/image"]) {
        const image = await failing(src);
        expect(image.getAttribute("src")).toBe(src);
    }
    await failing("https://example.org/picture.png");
    expect(fetching).toHaveBeenCalledTimes(2);
});
