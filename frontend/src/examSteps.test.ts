import { describe, expect, it } from "vitest";

import type { ExamStatus } from "@/api/exams";

import { currentStep, stepsOf, stepState, type StepsOf, type StepState } from "./examSteps";

const NOTHING = {
    copies: 0,
    uploads_not_ready: 0,
    exercises_without_region: 3,
    forms_without_name_box: 1,
    copies_without_student: 0,
    copies_without_variant: 0,
    students_missing: 11,
    absent: 0,
    copies_released: 0,
    reports_to_send: 0,
};
const SCANNED = { ...NOTHING, copies: 11, copies_without_student: 11 };
const DRAWN = { ...SCANNED, exercises_without_region: 0, forms_without_name_box: 0 };
const MATCHED = { ...DRAWN, copies_without_student: 0, students_missing: 0 };
const TO_SEND = { ...MATCHED, copies_released: 11, reports_to_send: 1 };

function exam(status: ExamStatus, progress = NOTHING, isEvaluation = false): StepsOf {
    return { status, progress, is_evaluation: isEvaluation, review_done: false };
}

function states(of: StepsOf): StepState[] {
    return stepsOf(of).map((step) => stepState(step.key, of));
}

function keys(of: StepsOf): string[] {
    return stepsOf(of).map((step) => step.key);
}

describe("evaluation exams", () => {
    it("have Evaluation instead of Review, Reports and Contested, and end there", () => {
        expect(keys(exam("setup"))).toEqual([
            "exercises",
            "scans",
            "regions",
            "students",
            "grading",
            "review",
            "reports",
            "contested",
        ]);
        const evaluation: StepsOf = exam("review", MATCHED, true);
        expect(keys(evaluation)).toEqual([
            "exercises",
            "scans",
            "regions",
            "students",
            "grading",
            "evaluation",
        ]);
        expect(currentStep(evaluation)).toBe("evaluation");
        expect(states(evaluation)).toEqual(["done", "done", "done", "done", "done", "current"]);
        expect(stepState("evaluation", exam("grading", MATCHED, true))).toBe("later");
    });
});

describe("currentStep", () => {
    it("is where the work continues", () => {
        expect(currentStep(exam("setup"))).toBe("exercises");
        expect(currentStep(exam("grading"))).toBe("grading");
        expect(currentStep(exam("review"))).toBe("review");
        expect(currentStep(exam("released", TO_SEND))).toBe("reports");
        expect(currentStep(exam("released", MATCHED))).toBe("contested"); // all are sent
    });

    it("follows the work while the scans come in", () => {
        expect(currentStep(exam("ingest"))).toBe("scans");
        expect(currentStep(exam("ingest", { ...SCANNED, uploads_not_ready: 1 }))).toBe("scans");
        expect(currentStep(exam("ingest", SCANNED))).toBe("regions");
        expect(currentStep(exam("ingest", DRAWN))).toBe("students");
        expect(currentStep(exam("ingest", MATCHED))).toBe("grading"); // its confirmation
    });

    it("is the scans for a late exam after the release, until its scan is there", () => {
        const back = { ...MATCHED, copies_released: 11 };
        expect(currentStep(exam("ingest", back))).toBe("scans");
        expect(currentStep(exam("ingest", { ...back, copies: 12 }))).toBe("grading");
    });
});

describe("stepState", () => {
    it("ticks the review once everything in it is checked, before the release", () => {
        const checked: StepsOf = { ...exam("review", MATCHED), review_done: true };
        expect(currentStep(checked)).toBe("reports");
        expect(states(checked)).toEqual([...Array<string>(6).fill("done"), "current", "later"]);
        expect(states(exam("review", MATCHED)).slice(-3)).toEqual(["current", "later", "later"]);
    });

    it("marks the steps before the current one as done", () => {
        expect(states(exam("setup"))).toEqual(["current", ...Array<string>(7).fill("later")]);
        expect(states(exam("released", MATCHED))).toEqual([
            ...Array<string>(7).fill("done"),
            "current",
        ]);
    });

    it("ticks each step of the scans phase once its own work is done", () => {
        const later = Array<string>(5).fill("later");
        expect(states(exam("ingest"))).toEqual(["done", "current", "later", ...later]);
        expect(states(exam("ingest", SCANNED))).toEqual(["done", "done", "current", ...later]);
        expect(states(exam("ingest", DRAWN))).toEqual([
            "done",
            "done",
            "done",
            "current",
            "later",
            "later",
            "later",
            "later",
        ]);
        expect(stepState("students", exam("ingest", MATCHED))).toBe("done");
        // A copy of a mixed stack without its variant: Students isn't done.
        expect(
            stepState("students", exam("ingest", { ...MATCHED, copies_without_variant: 1 })),
        ).toBe("current");
        // A student with no copy, not marked absent: Students isn't done either.
        expect(stepState("students", exam("ingest", { ...MATCHED, students_missing: 1 }))).toBe(
            "current",
        );
        expect(
            stepState("students", exam("ingest", { ...MATCHED, exercises_without_region: 1 })),
        ).toBe("done");
        // Regions needs the name box too.
        expect(
            stepState("regions", exam("ingest", { ...MATCHED, forms_without_name_box: 1 })),
        ).toBe("current");
        // Every upload deleted after the regions were drawn: Scans is current again.
        expect(states(exam("ingest", { ...DRAWN, copies: 0 }))).toEqual([
            "done",
            "current",
            "done",
            ...later,
        ]);
    });

    it("has every step done once the exam is final", () => {
        expect(states(exam("final"))).toEqual(Array<string>(8).fill("done"));
    });
});
