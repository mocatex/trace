import { describe, expect, it } from "vitest";

import { moved } from "./lists";

describe("moved", () => {
    it("moves an item down and up", () => {
        expect(moved(["a", "b", "c", "d"], 0, 2)).toEqual(["b", "c", "a", "d"]);
        expect(moved(["a", "b", "c", "d"], 3, 1)).toEqual(["a", "d", "b", "c"]);
    });

    it("leaves the original list alone", () => {
        const list: string[] = ["a", "b"];
        moved(list, 0, 1);
        expect(list).toEqual(["a", "b"]);
    });

    it("changes nothing for an index outside the list", () => {
        expect(moved(["a", "b"], 5, 0)).toEqual(["a", "b"]);
    });
});
