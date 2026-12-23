import { describe, expect, it } from "vitest";

import { courseArchived, examChangeable, readinessIssues, rubricBadge } from "./examState";

const ACTIVE_COURSE = { school_class: { archived_at: null }, module: { archived_at: null } };
const ARCHIVED = "2026-12-01T10:00:00Z";

describe("courseArchived and examChangeable", () => {
    it("treat an archived class or an archived module alike", () => {
        const classArchived = { ...ACTIVE_COURSE, school_class: { archived_at: ARCHIVED } };
        const moduleArchived = { ...ACTIVE_COURSE, module: { archived_at: ARCHIVED } };
        expect([ACTIVE_COURSE, classArchived, moduleArchived].map(courseArchived)).toEqual([
            false,
            true,
            true,
        ]);
        expect(examChangeable({ status: "setup", course: moduleArchived })).toBe(false);
    });

    it("let an exam change only in setup", () => {
        expect(examChangeable({ status: "setup", course: ACTIVE_COURSE })).toBe(true);
        expect(examChangeable({ status: "grading", course: ACTIVE_COURSE })).toBe(false);
    });
});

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
