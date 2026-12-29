import { describe, expect, it } from "vitest";

import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import type { Comparison } from "@/api/review";

import { comparedResults, differs, gaining } from "./comparison";

function compared(sheet: number, points: number[]): Comparison["answers"][number] {
    return {
        sheet_id: sheet,
        transcription: "",
        breakdown: points.map((p, index) => ({
            criterion_id: `k${String(index + 1)}`,
            points: p,
            comment: "",
        })),
        note: null,
    };
}

/** k1 has 2 points, k2 has 1; the fourth answer has none yet. */
const COMPARISON: Comparison = {
    criteria: [
        { id: "k1", description: "Loop", max_points: 2, full: 1, mean: 1.3 },
        { id: "k2", description: "Output", max_points: 1, full: 2, mean: 0.7 },
    ],
    scored: 3,
    answers: [compared(1, [2, 1]), compared(2, [0, 1]), compared(3, [2, 0]), compared(4, [])],
    clarification: "",
    to_ai: 4,
    compares: false,
};

/** How many answers gain from full points on these criteria. */
function count(...criteria: string[]): number {
    return gaining(COMPARISON.answers, COMPARISON, criteria);
}

function answer(sheet: number, state: AnswerResult["state"], own = false): AnswerResult {
    return { sheet_id: sheet, state, own } as AnswerResult;
}

describe("gaining", () => {
    it("counts the answers with fewer points on the criteria", () => {
        expect(count("k1")).toBe(1);
        expect(count("k2")).toBe(1);
        expect(count()).toBe(0);
    });

    it("counts an answer without points only for the whole exercise", () => {
        expect(count("k1", "k2")).toBe(3);
    });
});

describe("comparedResults", () => {
    const exercise = {
        answers: [
            answer(1, "graded"),
            answer(2, "blank"),
            answer(3, "blank", true),
            answer(4, "failed"),
        ],
    } as unknown as ExerciseAnswers;
    const results = comparedResults(exercise, COMPARISON);

    it("leaves out blank answers, unless the teacher gave them points", () => {
        expect(results.map((r) => r.answer.sheet_id)).toEqual([1, 3, 4]);
    });

    it("tells where the points differ; an answer without points doesn't count", () => {
        expect(differs(results, "k1")).toBe(false);
        expect(differs(results, "k2")).toBe(true);
    });
});
