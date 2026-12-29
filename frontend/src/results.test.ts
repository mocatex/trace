import { describe, expect, it } from "vitest";

import type { AnswerResult } from "@/api/grading";

import { resultLook, resultOrder, whose } from "./results";

function answer(copy: number, changes: Partial<AnswerResult> = {}): AnswerResult {
    return {
        sheet_id: copy * 10,
        copy_id: copy,
        copy_number: copy,
        pseudonym: `P${String(copy)}`,
        student: { id: copy, last_name: "Keller", first_name: "Ben" },
        state: "graded",
        points: 3,
        flags: [],
        warnings: [],
        parts: [],
        own: false,
        vetoed: false,
        example: false,
        released: false,
        ...changes,
    };
}

const FLAG = { type: "ambiguous", reason: "", region_hint: "" };

describe("results", () => {
    it("shows answers to grade by hand first, then flagged ones, the ungraded last", () => {
        const order = resultOrder([
            answer(1, { state: "open", points: null }),
            answer(2),
            answer(3, { flags: [FLAG] }),
            answer(4, { state: "failed", points: null }),
            answer(5, { state: "blank", points: 0 }),
            answer(6, { state: "stale" }),
        ]);
        expect(order.map((a) => a.copy_number)).toEqual([4, 3, 2, 5, 6, 1]);
    });

    it("marks flagged answers as a warning and those to grade by hand as an error", () => {
        expect(resultLook(answer(1)).color).toBe("primary");
        expect(resultLook(answer(1, { flags: [FLAG] })).color).toBe("warning");
        expect(resultLook(answer(1, { state: "failed" })).color).toBe("error");
        expect(resultLook(answer(1, { state: "stale" })).icon).toBe("i-lucide-history");
    });

    it("shows an answer with own points as settled, whatever the AI said", () => {
        const own = answer(1, { state: "failed", points: 2, own: true });

        expect(resultLook(own)).toEqual({ color: "primary", icon: "i-lucide-pen-line" });
        expect(resultOrder([own, answer(2, { flags: [FLAG] })]).map((a) => a.copy_number)).toEqual([
            2, 1,
        ]);
    });

    it("names the student only when names are shown", () => {
        expect(whose(answer(7), false)).toBe("P7");
        expect(whose(answer(7), true)).toBe("Keller Ben");
        expect(whose(answer(7, { student: null }), true)).toBe("P7");
    });
});
