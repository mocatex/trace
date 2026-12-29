import { describe, expect, it } from "vitest";

import type { Exam } from "@/api/exams";

import { gateChecks, gateReady } from "./gate";

const READY = {
    copies: 10,
    uploads_not_ready: 0,
    exercises_without_region: 0,
    forms_without_name_box: 0,
    copies_without_student: 0,
    copies_without_variant: 0,
    students_missing: 0,
    absent: 1,
    copies_released: 0,
    reports_to_send: 0,
};

function exam(progress: Partial<typeof READY> = {}, rest: Partial<Exam> = {}): Exam {
    return {
        forms: [{ id: 1 }],
        open_rubrics: 0,
        totals_differ: false,
        progress: { ...READY, ...progress },
        ...rest,
    } as unknown as Exam;
}

function failed(of: Exam): string[] {
    return gateChecks(of)
        .filter((check) => !check.ok)
        .map((check) => check.key);
}

describe("gateChecks", () => {
    it("lists every item done, in the order of the steps", () => {
        expect(gateChecks(exam()).map((c) => [c.key, c.step])).toEqual([
            ["copies", "scans"],
            ["nameBox", "regions"],
            ["regions", "regions"],
            ["students", "students"],
            ["everyoneWithAbsent", "students"],
            ["rubrics", "exercises"],
        ]);
        expect(gateReady(exam())).toBe(true);
    });

    it("says what is still missing, and blocks the confirmation", () => {
        const open = exam(
            { forms_without_name_box: 1, copies_without_student: 2, students_missing: 1 },
            { open_rubrics: 3 },
        );
        expect(failed(open)).toEqual([
            "nameBoxMissing",
            "studentsOpen",
            "studentsMissing",
            "rubricsOpen",
        ]);
        expect(gateChecks(open).find((c) => c.key === "rubricsOpen")?.n).toBe(3);
        expect(gateReady(open)).toBe(false);
        expect(failed(exam({ copies: 0 }))).toEqual(["noCopies"]);
        expect(failed(exam({ uploads_not_ready: 1 }))).toEqual(["uploadsNotReady"]);
    });

    it("needs a scan of the late exam once the others have their reports", () => {
        expect(failed(exam({ copies_released: 10 }))).toEqual(["noNewCopies"]);
        expect(failed(exam({ copies_released: 9 }))).toEqual([]);
    });

    it("checks variants and their totals only for an exam with variants", () => {
        const variants = { forms: [{ id: 1 }, { id: 2 }] } as Partial<Exam>;
        expect(gateChecks(exam({}, variants)).map((c) => c.key)).toContain("totals");
        expect(
            failed(exam({ copies_without_variant: 2 }, { ...variants, totals_differ: true })),
        ).toEqual(["variantsOpen", "totalsDiffer"]);
    });
});
