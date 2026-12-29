import { describe, expect, it } from "vitest";

import type { ExamForm } from "@/api/exams";

import {
    contentChangeable,
    courseArchived,
    formContentChangeable,
    formsInUse,
    formStructureChangeable,
    preparationIssues,
    readinessIssues,
    readyForScans,
    rubricBadge,
    statusLook,
    structureChangeable,
    type Readiness,
} from "./examState";

const ACTIVE_COURSE = { school_class: { archived_at: null }, module: { archived_at: null } };
const ARCHIVED = "2026-12-01T10:00:00Z";

describe("courseArchived", () => {
    it("treats an archived class or an archived module alike", () => {
        const classArchived = { ...ACTIVE_COURSE, school_class: { archived_at: ARCHIVED } };
        const moduleArchived = { ...ACTIVE_COURSE, module: { archived_at: ARCHIVED } };
        expect([ACTIVE_COURSE, classArchived, moduleArchived].map(courseArchived)).toEqual([
            false,
            true,
            true,
        ]);
        expect(structureChangeable({ status: "setup", course: moduleArchived })).toBe(false);
        expect(contentChangeable({ status: "setup", course: classArchived, forms: [] })).toBe(
            false,
        );
    });
});

/** [structure, content] changeable for an exam of an active course in this status. */
function changes(status: "setup" | "ingest" | "grading", released = false): boolean[] {
    const forms = [{ in_preparation: false, released }];
    return [
        structureChangeable({ status, course: ACTIVE_COURSE }),
        contentChangeable({ status, course: ACTIVE_COURSE, forms }),
    ];
}

describe("structureChangeable and contentChangeable", () => {
    it("lock the structure with the scans and the content with grading", () => {
        expect(changes("setup")).toEqual([true, true]);
        expect(changes("ingest")).toEqual([false, true]);
        expect(changes("grading")).toEqual([false, false]);
        expect(changes("ingest", true)).toEqual([false, false]); // back for a late exam
    });
});

const READY: Readiness = {
    status: "setup",
    exercise_count: 3,
    empty_forms: 0,
    open_rubrics: 0,
    totals_differ: false,
};

describe("readinessIssues", () => {
    it("is empty for a ready exam and once grading has started", () => {
        expect(readinessIssues(READY)).toEqual([]);
        expect(readinessIssues({ ...READY, status: "grading", open_rubrics: 2 })).toEqual([]);
    });

    it("asks for exercises first", () => {
        const issues = readinessIssues({ ...READY, exercise_count: 0, totals_differ: true });
        expect(issues.map((i) => [i.key, i.before])).toEqual([
            ["exams.issues.noExercises", "scans"],
        ]);
    });

    it("needs exercises in every variant before the scans, the rest before grading", () => {
        const issues = readinessIssues({
            ...READY,
            empty_forms: 1,
            open_rubrics: 2,
            totals_differ: true,
        });
        expect(issues.map((i) => [i.key, i.n, i.before])).toEqual([
            ["exams.issues.emptyVariants", 1, "scans"],
            ["exams.issues.openRubrics", 2, "grading"],
            ["exams.issues.totalsDiffer", 0, "grading"],
        ]);
    });

    it("still lists what grading needs while the scans come in", () => {
        const issues = readinessIssues({ ...READY, status: "ingest", open_rubrics: 1 });
        expect(issues.map((i) => i.key)).toEqual(["exams.issues.openRubrics"]);
    });
});

describe("readyForScans", () => {
    it("needs setup and an exercise in every form; drafts don't matter", () => {
        expect(readyForScans({ ...READY, open_rubrics: 3, totals_differ: true })).toBe(true);
        expect(readyForScans({ ...READY, empty_forms: 1 })).toBe(false);
        expect(readyForScans({ ...READY, exercise_count: 0, empty_forms: 1 })).toBe(false);
        expect(readyForScans({ ...READY, status: "ingest" })).toBe(false);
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

describe("statusLook", () => {
    it("shows a graded evaluation exam as graded, others by their status", () => {
        expect(statusLook({ status: "review", is_evaluation: true })).toEqual({
            key: "graded",
            color: "success",
        });
        expect(statusLook({ status: "grading", is_evaluation: true }).key).toBe("grading");
        expect(statusLook({ status: "review", is_evaluation: false })).toEqual({
            key: "review",
            color: "warning",
        });
    });
});

describe("a variant for a late exam", () => {
    const written = { in_preparation: false, released: false };
    const prepared = { in_preparation: true, released: false };
    const released = { in_preparation: false, released: true };

    it("can change until its first scan, while the others are graded and reviewed", () => {
        for (const status of ["ingest", "grading", "review", "released"] as const) {
            const exam = { status, course: ACTIVE_COURSE };
            expect(formStructureChangeable(exam, prepared)).toBe(true);
            expect(formContentChangeable(exam, prepared)).toBe(true);
            expect(formStructureChangeable(exam, written)).toBe(false);
        }
        expect(formContentChangeable({ status: "grading", course: ACTIVE_COURSE }, written)).toBe(
            false,
        );
        expect(formContentChangeable({ status: "final", course: ACTIVE_COURSE }, prepared)).toBe(
            false,
        );
    });

    it("changes nothing of a version with reports, once its scans are open again", () => {
        const exam = { status: "ingest" as const, course: ACTIVE_COURSE };
        expect(formContentChangeable(exam, released)).toBe(false);
        expect(formContentChangeable(exam, written)).toBe(true); // the late student's own
    });

    it("isn't in use yet, and says what it still needs", () => {
        const a = { id: 1, in_preparation: false, total: 10, exercises: [] };
        const exercises = [{ rubric_ready: false }, { rubric_ready: true }];
        const b = { id: 2, in_preparation: true, total: 8, exercises };
        const forms = [a, b] as unknown as [ExamForm, ExamForm];
        expect(formsInUse({ forms }).map((f) => f.id)).toEqual([1]);
        expect(preparationIssues({ forms }, forms[1]).map((i) => [i.key, i.n])).toEqual([
            ["exams.issues.openRubrics", 1],
            ["exams.issues.totalsDiffer", 0],
        ]);
    });
});
