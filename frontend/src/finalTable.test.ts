import { describe, expect, it } from "vitest";

import type { Final, FinalCopy } from "@/api/final";

import { columnText, exerciseLabels, finalRows } from "./finalTable";

function copy(
    id: number,
    name: string,
    points: [string, number | null][],
    changes: Partial<FinalCopy> = {},
): FinalCopy {
    return {
        copy_id: id,
        student: { id, last_name: name, first_name: "Kim" },
        variant: null,
        answers: points.map(([label, given], n) => ({
            exercise_id: n + 1,
            label,
            max_points: 4,
            points: given,
            vetoed: false,
        })),
        points: 5.5,
        max_points: 8,
        mark: 4.44,
        contested: false,
        report: { file_name: `${name}.html`, sent_at: null },
        ...changes,
    };
}
const FINAL: Final = {
    copies: [
        copy(1, "Zeller", [["1", 0]], { points: 0, mark: 5 }),
        copy(2, "Äbi", [
            ["1", 4],
            ["2", 0],
        ]),
    ],
    absent: [{ id: 9, last_name: "Muster", first_name: "Anna" }],
};

describe("the final table", () => {
    it("has everyone by name, also the absent", () => {
        expect(finalRows(FINAL, "de").map((row) => row.student.last_name)).toEqual([
            "Äbi",
            "Muster",
            "Zeller",
        ]);
    });

    it("copies a column in the same order, with an empty line for the absent", () => {
        const rows = finalRows(FINAL, "de");
        expect(columnText(rows, "mark")).toBe("4.44\n\n5");
        expect(columnText(rows, "points")).toBe("5.5\n\n0");
    });

    it("puts variants under the same exercise labels", () => {
        const copies = [
            copy(1, "B", [["3", 1]], { variant: "B" }),
            copy(2, "A", [["1", 2]], { variant: "A" }),
        ];
        expect(exerciseLabels(copies)).toEqual(["1", "3"]);
    });
});
