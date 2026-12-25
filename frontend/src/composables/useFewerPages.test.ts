import { mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { useConfirm } from "@/composables/useConfirm";
import { i18n } from "@/i18n";

import { useFewerPages } from "./useFewerPages";

vi.mock("@/composables/useConfirm", () => ({ useConfirm: vi.fn() }));
const confirm = vi.fn<(options: { title: string; description: string }) => Promise<boolean>>();
vi.mocked(useConfirm).mockReturnValue(confirm);

type Run = ReturnType<typeof useFewerPages>;

function setUp(): Run {
    let run: Run | undefined;
    mount(
        defineComponent(() => {
            run = useFewerPages();
            return () => h("div");
        }),
        { global: { plugins: [i18n] } },
    );
    if (run === undefined) {
        throw new Error("not set up");
    }
    return run;
}

afterEach(() => {
    confirm.mockReset();
});

describe("useFewerPages", () => {
    it("sends the change once when no region is in the way", async () => {
        const request = vi.fn<(drop: boolean) => Promise<string>>().mockResolvedValue("saved");

        expect(await setUp()(2, request)).toBe("saved");
        expect(request.mock.calls).toEqual([[false]]);
        expect(confirm).not.toHaveBeenCalled();
    });

    it("asks before deleting the regions after the new count, then sends it again", async () => {
        const request = vi
            .fn<(drop: boolean) => Promise<string>>()
            .mockRejectedValueOnce(new ApiError("pages_per_copy_regions", [5, 6]))
            .mockResolvedValue("saved");
        confirm.mockResolvedValue(true);

        expect(await setUp()(2, request)).toBe("saved");
        expect(request.mock.calls).toEqual([[false], [true]]);
        expect(confirm.mock.calls[0]?.[0].description).toBe(
            "2 regions lie on pages after page 2. With 2 pages per copy they would show on no " +
                "page, so they are deleted.",
        );
    });

    it("keeps everything when the teacher declines, and passes other errors on", async () => {
        const refused = vi
            .fn<(drop: boolean) => Promise<string>>()
            .mockRejectedValue(new ApiError("pages_per_copy_regions", [5]));
        confirm.mockResolvedValue(false);
        const run: Run = setUp();

        expect(await run(2, refused)).toBeUndefined();
        expect(refused.mock.calls).toEqual([[false]]);
        const failing = vi
            .fn<(drop: boolean) => Promise<string>>()
            .mockRejectedValue(new ApiError("exam_locked"));
        await expect(run(2, failing)).rejects.toThrow("exam_locked");
    });
});
