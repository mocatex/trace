import { describe, expect, it } from "vitest";

import type { Final, FinalCopy } from "@/api/final";

import { exerciseLabels, finalRows, spreadsheetText, type ColumnNames } from "./finalTable";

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
        copy(1, "Zeller", [
            ["1", 2.5],
            ["2", 3],
        ]),
        copy(2, "Äbi", [
            ["1", 4],
            ["2", 0],
        ]),
    ],
    absent: [{ id: 9, last_name: "Muster", first_name: "Anna" }],
};
const NAMES: ColumnNames = {
    lastName: "Last",
    firstName: "First",
    variant: "Variant",
    exercise: (label) => `Ex ${label}`,
    total: "Total",
    mark: "Mark",
};
const text = (what: "all" | "namesAndMarks" | "marks", final = FINAL): string[] =>
    spreadsheetText(what, finalRows(final, "de"), NAMES).split("\n");

describe("the table for a spreadsheet", () => {
    it("has everyone by name, the absent with empty cells", () => {
        expect(text("all")).toEqual([
            "Last\tFirst\tEx 1\tEx 2\tTotal\tMark",
            "Äbi\tKim\t4\t0\t5.5\t4.44",
            "Muster\tAnna\t\t\t\t",
            "Zeller\tKim\t2.5\t3\t5.5\t4.44",
        ]);
    });

    it("can have only names and marks, or only the marks", () => {
        expect(text("namesAndMarks")[1]).toBe("Äbi\tKim\t4.44");
        expect(text("marks")).toEqual(["4.44", "", "4.44"]);
    });

    it("puts variants under the same exercise labels", () => {
        const copies = [
            copy(1, "B", [["3", 1]], { variant: "B" }),
            copy(2, "A", [["1", 2]], { variant: "A" }),
        ];
        expect(exerciseLabels(copies)).toEqual(["1", "3"]);
        expect(text("all", { copies, absent: [] })).toEqual([
            "Last\tFirst\tVariant\tEx 1\tEx 3\tTotal\tMark",
            "A\tKim\tA\t2\t\t5.5\t4.44",
            "B\tKim\tB\t\t1\t5.5\t4.44",
        ]);
    });

    it("keeps a name in its cell and out of formulas", () => {
        const copies = [copy(1, "=1+1\tx", [["1", 1]])];
        expect(text("namesAndMarks", { copies, absent: [] })[1]).toBe("'=1+1 x\tKim\t4.44");
    });
});
