import { describe, expect, it } from "vitest";

import { readinessIssues, rubricBadge } from "./examState";

const READY = {
    status: "setup",
    exercise_count: 3,
    open_rubrics: 0,
    totals_differ: false,
} as const;

describe("readinessIssues", () => {
    it("is empty for a ready exam and for exams past setup", () => {
        expect(readinessIssues(READY)).toEqual([]);
        expect(readinessIssues({ ...READY, status: "grading", open_rubrics: 2 })).toEqual([]);
    });

    it("asks for exercises first", () => {
        const issues = readinessIssues({ ...READY, exercise_count: 0, totals_differ: true });
        expect(issues.map((i) => i.key)).toEqual(["exams.issues.noExercises"]);
    });

    it("lists open rubrics and different variant totals", () => {
        const issues = readinessIssues({ ...READY, open_rubrics: 2, totals_differ: true });
        expect(issues.map((i) => [i.key, i.n])).toEqual([
            ["exams.issues.openRubrics", 2],
            ["exams.issues.totalsDiffer", 0],
        ]);
    });
});

describe("rubricBadge", () => {
    it("tells confirmed, confirmed with an open draft, and not ready apart", () => {
        expect(rubricBadge({ rubric_ready: true, has_draft: false }).key).toBe(
            "exams.rubric.confirmed",
        );
        expect(rubricBadge({ rubric_ready: true, has_draft: true }).key).toBe(
            "exams.rubric.confirmedWithDraft",
        );
        expect(rubricBadge({ rubric_ready: false, has_draft: true }).color).toBe("warning");
    });
});
