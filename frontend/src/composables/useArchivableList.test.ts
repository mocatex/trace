import { flushPromises } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import { useArchivableList } from "./useArchivableList";

describe("useArchivableList", () => {
    it("loads both tabs at once and switches without loading again", async () => {
        const load = vi.fn((archived: boolean) =>
            Promise.resolve(archived ? ["INF21a"] : ["INF23a", "INF23b"]),
        );
        const list = useArchivableList(load);
        await flushPromises();

        expect(load).toHaveBeenCalledTimes(2);
        expect(list.rows.value).toEqual(["INF23a", "INF23b"]);
        expect(list.archived.data.value).toHaveLength(1); // the switch's count

        list.tab.value = "archived";
        expect(list.rows.value).toEqual(["INF21a"]);
        expect(load).toHaveBeenCalledTimes(2);
    });

    it("reloads both tabs, e.g. after archiving", async () => {
        const load = vi.fn(() => Promise.resolve([]));
        const list = useArchivableList(load);
        await flushPromises();

        await list.reload();

        expect(load.mock.calls).toEqual([[false], [true], [false], [true]]);
    });
});
