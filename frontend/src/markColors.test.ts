import { describe, expect, it } from "vitest";

import { markColor } from "./markColors";

describe("markColor", () => {
    it("changes exactly at the limits; 4 is the first pass", () => {
        const marks = [6, 5.5, 5.49, 5, 4.5, 4, 3.99, 3.5, 3.49, 1];
        const bands = marks.map((mark) => markColor(mark));

        expect(bands[0]).toBe(bands[1]);
        expect(bands[2]).toBe(bands[3]);
        expect(bands[6]).toBe(bands[7]);
        expect(bands[8]).toBe(bands[9]);
        expect(new Set(bands).size).toBe(6);
        expect(markColor(4)).not.toBe(markColor(3.99));
    });
});
