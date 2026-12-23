import { describe, expect, it } from "vitest";

import type { ExamStatus } from "@/api/exams";

import { currentStep, STEPS, stepState, type StepState } from "./examSteps";

function states(status: ExamStatus): StepState[] {
    return STEPS.map((step) => stepState(step.key, status));
}

describe("currentStep", () => {
    it("opens an exam where its work continues", () => {
        expect(currentStep("setup")).toBe("exercises");
        expect(currentStep("ingest")).toBe("scans");
        expect(currentStep("grading")).toBe("grading");
        expect(currentStep("review")).toBe("review");
        expect(currentStep("released")).toBe("reports");
    });
});

describe("stepState", () => {
    it("marks the steps before the current one as done", () => {
        expect(states("setup")).toEqual(["current", ...Array<string>(6).fill("later")]);
        expect(states("ingest")).toEqual(["done", "current", ...Array<string>(5).fill("later")]);
        expect(states("released")).toEqual([...Array<string>(6).fill("done"), "current"]);
    });

    it("has every step done once the exam is final", () => {
        expect(states("final")).toEqual(Array<string>(7).fill("done"));
    });
});
