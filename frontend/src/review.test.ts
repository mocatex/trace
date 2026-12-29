import { describe, expect, it } from "vitest";

import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import type { Job } from "@/api/jobs";
import type { Review, ReviewItem } from "@/api/review";

import { nextOpen, reviewDone, reviewGroups, reviewProgress, reviewStops } from "./review";

function answer(sheet: number, copy: number, changes: Partial<AnswerResult> = {}): AnswerResult {
    return {
        sheet_id: sheet,
        copy_id: copy,
        copy_number: copy,
        pseudonym: `P${String(sheet)}`,
        student: null,
        state: "graded",
        points: 3,
        flags: [],
        warnings: [],
        parts: [],
        own: false,
        example: false,
        ...changes,
    };
}

function exercise(
    id: number,
    answers: AnswerResult[],
    changes: Partial<ExerciseAnswers> = {},
): ExerciseAnswers {
    return {
        exercise_id: id,
        label: String(id),
        title: null,
        max_points: 4,
        answers,
        cohort: "done",
        observations: [],
        ...changes,
    };
}

function item(sheet: number, state: ReviewItem["state"] = "open"): ReviewItem {
    return {
        sheet_id: sheet,
        copy_id: 1,
        exercise_id: Math.floor(sheet / 10),
        grade_id: sheet,
        outcome: "graded",
        reason: "sample",
        state,
    };
}

/** Exercise 1: copies 1–3 (12 isn't to check, 13 is blank); exercise 2: copies 1 and 2. */
function review(states: Record<number, ReviewItem["state"]> = {}): Review {
    return {
        items: [11, 13, 21, 22].map((id) => item(id, states[id])),
        exercises: [
            exercise(1, [answer(11, 1), answer(12, 2), answer(13, 3, { state: "blank" })]),
            exercise(2, [answer(21, 1), answer(22, 2)]),
        ],
        regrades: [],
    };
}

const ids = (found: { item: ReviewItem }[]): number[] => found.map((a) => a.item.sheet_id);

describe("review groups", () => {
    it("keeps an exercise's blank answers apart", () => {
        const groups = reviewGroups(review(), "exercise");

        expect(groups.map((g) => [ids(g.single), ids(g.blank)])).toEqual([
            [[11], [13]],
            [[21, 22], []],
        ]);
    });

    it("counts a blank answer with own points among the others", () => {
        const groups = reviewGroups(review({ 13: "overridden" }), "exercise");

        expect(ids(groups[0]?.single ?? [])).toEqual([11, 13]);
        expect(groups[0]?.blank).toEqual([]);
    });

    it("goes by copy number for the order by student", () => {
        const groups = reviewGroups(review(), "student");

        expect(groups.map((g) => [g.copy?.copy_number, ids(g.single)])).toEqual([
            [1, [11, 21]],
            [2, [22]],
            [3, [13]],
        ]);
    });
});

const OBSERVATION = {
    id: 1,
    type: "common_mistake",
    description: "",
    pseudonyms: [],
    acknowledged_at: null,
};

/** As `review`, with an observation on exercise 1. */
function observed(states: Record<number, ReviewItem["state"]> = {}, seenAt?: string): Review {
    const found: Review = review(states);
    const [first, ...rest] = found.exercises;
    const observations = [{ ...OBSERVATION, acknowledged_at: seenAt ?? null }];
    return {
        ...found,
        exercises: [exercise(1, first?.answers ?? [], { observations }), ...rest],
    };
}

describe("reviewStops", () => {
    it("leads through an exercise's observations, its answers, then its blank ones", () => {
        expect(reviewStops(observed(), "exercise")).toEqual([
            "observations-1",
            11,
            "blank-1",
            21,
            22,
        ]);
    });

    it("starts with all observations by student, whose blank answers come one by one", () => {
        expect(reviewStops(observed(), "student")).toEqual(["observations-1", 11, 21, 22, 13]);
    });

    it("leaves out observations of an older comparison", () => {
        const old = observed();
        const exercises = old.exercises.map((e) => ({ ...e, cohort: "to_do" as const }));
        expect(reviewStops({ ...old, exercises }, "exercise")).toEqual([11, "blank-1", 21, 22]);
    });
});

describe("nextOpen", () => {
    const stops = reviewStops(observed(), "exercise");

    it("takes the next open one, then starts over", () => {
        const found = observed({ 11: "approved" });
        expect(nextOpen(stops, found)).toBe("observations-1");
        expect(nextOpen(stops, found, "observations-1")).toBe("blank-1");
        expect(nextOpen(stops, found, 22)).toBe("observations-1");
    });

    it("never gives the one just decided, nor what is done", () => {
        const found = observed(
            { 11: "approved", 13: "approved", 21: "overridden" },
            "2026-12-30T10:00:00Z",
        );
        expect(nextOpen(stops, found)).toBe(22);
        expect(nextOpen(stops, found, 22)).toBeUndefined();
    });
});

describe("reviewProgress", () => {
    const all = { 11: "approved", 13: "approved", 21: "overridden", 22: "approved" } as const;

    it("is done once every answer is checked and every observation seen", () => {
        const found: Review = review(all);
        expect(reviewDone(reviewProgress(found))).toBe(true);

        const unseen = reviewProgress(observed(all));
        expect(unseen).toMatchObject({ observations: 1, seen: 0 });
        expect(reviewDone(unseen)).toBe(false);
    });

    it("leaves an exercise that is being graded again for later", () => {
        const found: Review = observed({ 21: "approved" });
        const regraded: Review = {
            ...found,
            exercises: found.exercises.map((e) =>
                e.exercise_id === 1 ? { ...e, cohort: "to_do" } : e,
            ),
            regrades: [{ exercise_id: 1, job: { id: 9, status: "running" } as Job }],
        };

        const progress = reviewProgress(regraded);
        expect(progress).toMatchObject({ regrading: 1, outOfDate: 0 }); // it's on its way
        expect(reviewDone({ ...progress, checked: progress.answers })).toBe(false);
        expect(nextOpen(reviewStops(regraded, "exercise"), regraded)).toBe(22);
    });

    it("isn't done while something is out of date", () => {
        const progress = reviewProgress({
            items: [item(11, "approved")],
            exercises: [
                exercise(1, [answer(11, 1), answer(12, 2, { state: "stale" })]),
                exercise(2, [answer(21, 1, { state: "stale", own: true })], { cohort: "to_do" }),
            ],
            regrades: [],
        });

        expect(progress.outOfDate).toBe(2); // an answer with own points is settled
        expect(reviewDone(progress)).toBe(false);
    });
});
