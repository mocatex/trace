import { describe, expect, it } from "vitest";

import type { ComparedAnswer, StudentMarks } from "@/api/evaluation";

import {
    binWidth,
    byMarkGap,
    differenceBins,
    disagreements,
    markPosition,
    scatterPoints,
} from "./evaluationView";

function compared(copy: number, teacher: number, ai: number, step = 0.5): ComparedAnswer {
    return {
        answer: {
            sheet_id: copy * 10,
            copy_id: copy,
            copy_number: copy,
            pseudonym: `P${String(copy)}`,
            student: null,
            state: "graded",
            points: ai,
            flags: [],
            warnings: [],
            parts: [],
            own: false,
            vetoed: false,
            example: false,
            released: false,
        },
        exercise_id: 1,
        teacher_points: teacher,
        ai_points: ai,
        difference: ai - teacher,
        point_step: step,
    };
}

const ANSWERS: ComparedAnswer[] = [
    compared(1, 2, 2),
    compared(2, 2, 2),
    compared(3, 3, 4, 1),
    compared(4, 4, 2.5),
];

describe("evaluation charts", () => {
    it("merges answers with the same points into one dot", () => {
        expect(scatterPoints(ANSWERS)).toEqual([
            { teacher: 2, ai: 2, count: 2 },
            { teacher: 3, ai: 4, count: 1 },
            { teacher: 4, ai: 2.5, count: 1 },
        ]);
    });

    it("counts the differences in bars of the smallest point step, 0 in the middle", () => {
        expect(binWidth(ANSWERS)).toBe(0.5);
        expect(differenceBins(ANSWERS)).toEqual([
            { difference: -1.5, count: 1 },
            { difference: -1, count: 0 },
            { difference: -0.5, count: 0 },
            { difference: 0, count: 2 },
            { difference: 0.5, count: 0 },
            { difference: 1, count: 1 },
            { difference: 1.5, count: 0 },
        ]);
        expect(differenceBins([compared(1, 2, 2)])).toEqual([
            { difference: -0.5, count: 0 },
            { difference: 0, count: 1 },
            { difference: 0.5, count: 0 },
        ]);
    });

    it("lists the answers that differ, furthest apart first", () => {
        expect(disagreements(ANSWERS).map((a) => a.answer.copy_number)).toEqual([4, 3]);
    });

    it("sorts students by their mark gap and places marks on the 1–6 track", () => {
        const marks: StudentMarks[] = [
            {
                student_id: 1,
                teacher_points: 5,
                ai_points: 5,
                teacher_mark: 4,
                ai_mark: 4,
                mark_difference: 0,
            },
            {
                student_id: 2,
                teacher_points: 4,
                ai_points: 5,
                teacher_mark: 3.5,
                ai_mark: 4,
                mark_difference: 0.5,
            },
            {
                student_id: 3,
                teacher_points: 6,
                ai_points: 4,
                teacher_mark: 4.5,
                ai_mark: 4,
                mark_difference: -0.5,
            },
        ];
        const names: Record<number, string> = { 1: "Anna", 2: "Ben", 3: "Alex" };
        expect(byMarkGap(marks, (id) => names[id] ?? "").map((m) => m.student_id)).toEqual([
            3, 2, 1,
        ]);
        expect([markPosition(1), markPosition(3.5), markPosition(6), markPosition(7)]).toEqual([
            0, 0.5, 1, 1,
        ]);
    });
});
