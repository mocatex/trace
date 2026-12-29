import { describe, expect, it } from "vitest";

import {
    copyRubric,
    distributedPoints,
    newCriterion,
    nextCriterionId,
    problemMessage,
    problemPlaces,
    type Criterion,
    type Rubric,
} from "./rubric";

function criterion(id: string, points: number): Criterion {
    return { id, description: "", max_points: points, levels: [] };
}

describe("nextCriterionId", () => {
    it("counts on from the highest k-number and ignores other IDs", () => {
        expect(nextCriterionId([])).toBe("k1");
        expect(nextCriterionId([criterion("k3", 1), criterion("k1", 1)])).toBe("k4");
        expect(nextCriterionId([criterion("deklaration", 2), criterion("k10x", 1)])).toBe("k1");
    });
});

describe("newCriterion", () => {
    it("gets the points that are still left", () => {
        const criteria: Criterion[] = [criterion("k1", 1.5), criterion("k2", 0.1)];
        expect(distributedPoints([...criteria, criterion("k3", 0.2)])).toBe(1.8);
        expect(newCriterion(criteria, 4)).toEqual({
            id: "k3",
            description: "",
            max_points: 2.4,
            levels: [],
        });
        expect(newCriterion([criterion("k1", 5)], 4).max_points).toBe(0);
    });
});

describe("copyRubric", () => {
    it("is a deep copy", () => {
        const rubric: Rubric = {
            criteria: [criterion("k1", 1)],
            accepted_alternatives: [],
            common_mistakes: [],
            follow_on_errors: "",
            notes: "",
            clarification: "",
        };
        const copy: Rubric = copyRubric(rubric);
        expect(copy).toEqual(rubric);
        expect(copy.criteria[0]).not.toBe(rubric.criteria[0]);
    });
});

describe("problems", () => {
    it("know their field", () => {
        const places = problemPlaces([
            { code: "criterion_without_points", criterion_index: 0 },
            { code: "level_off_step", criterion_index: 1, level_index: 0 },
            { code: "mistake_without_description", mistake_index: 2 },
            { code: "points_dont_add_up", points: 3 },
        ]);
        expect([...places.criteria]).toEqual([0]);
        expect([...places.levels]).toEqual(["1:0"]);
        expect([...places.mistakes]).toEqual([2]);
    });

    it("count from 1 in their text", () => {
        const exercise = { max_points: 4, point_step: 0.5 };
        expect(
            problemMessage(
                { code: "mistake_off_step", mistake_index: 1, points: 0.25 },
                exercise,
                String,
            ),
        ).toEqual({
            key: "rubric.problems.mistake_off_step",
            params: { number: 2, points: "0.25", max: "4", step: "0.5" },
        });
    });
});
