import { describe, expect, it } from "vitest";

import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import type { Job } from "@/api/jobs";
import type { Review, ReviewItem } from "@/api/review";

import {
    cellState,
    nextOpen,
    reviewDone,
    reviewGroups,
    reviewProgress,
    reviewStops,
} from "./review";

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
        vetoed: false,
        example: false,
        released: false,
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
        grading: [],
        copies: [],
        absent: [],
    };
}

const ids = (found: { item: ReviewItem }[]): number[] => found.map((a) => a.item.sheet_id);

describe("review groups", () => {
    it("keeps an exercise's blank answers apart", () => {
        const groups = reviewGroups(review());

        expect(groups.map((g) => [ids(g.single), ids(g.blank)])).toEqual([
            [[11], [13]],
            [[21, 22], []],
        ]);
    });

    it("counts a blank answer with own points among the others", () => {
        const groups = reviewGroups(review({ 13: "overridden" }));

        expect(ids(groups[0]?.single ?? [])).toEqual([11, 13]);
        expect(groups[0]?.blank).toEqual([]);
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
        expect(reviewStops(observed())).toEqual(["observations-1", 11, "blank-1", 21, 22]);
    });

    it("leaves out observations of an older comparison", () => {
        const old = observed();
        const exercises = old.exercises.map((e) => ({ ...e, cohort: "to_do" as const }));
        expect(reviewStops({ ...old, exercises })).toEqual([11, "blank-1", 21, 22]);
    });
});

describe("nextOpen", () => {
    const stops = reviewStops(observed());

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
            grading: [],
        };

        const progress = reviewProgress(regraded);
        expect(progress).toMatchObject({ grading: 1, outOfDate: 0 }); // it's on its way
        expect(reviewDone({ ...progress, checked: progress.answers })).toBe(false);
        expect(nextOpen(reviewStops(regraded), regraded)).toBe(22);
    });

    it("isn't done while something is out of date", () => {
        const progress = reviewProgress({
            items: [item(11, "approved")],
            exercises: [
                exercise(1, [answer(11, 1), answer(12, 2, { state: "stale" })]),
                exercise(2, [answer(21, 1, { state: "stale", own: true })], { cohort: "to_do" }),
            ],
            regrades: [],
            grading: [],
            copies: [],
            absent: [],
        });

        expect(progress.outOfDate).toBe(2); // an answer with own points is settled
        expect(reviewDone(progress)).toBe(false);
    });
});

function cellOf(changes: Partial<AnswerResult>, state?: ReviewItem["state"]): string {
    return cellState(answer(11, 1, changes), state && item(11, state));
}

const withOwnPoints = (changes: Partial<Review>): Review => ({
    ...review({}),
    items: [item(11, "overridden")],
    ...changes,
});

describe("reviewDone", () => {
    const own = [answer(11, 1, { state: "stale", own: true })];
    it("waits for a comparison held up by an answer with own points", () => {
        const waiting = withOwnPoints({ exercises: [exercise(1, own, { cohort: "waiting" })] });
        expect(reviewProgress(waiting).outOfDate).toBe(1);
        expect(reviewDone(reviewProgress(waiting))).toBe(false);
    });

    it("waits for an answer still being graded again", () => {
        const settled = { exercises: [exercise(1, own, { cohort: "off" })] };
        expect(reviewDone(reviewProgress(withOwnPoints(settled)))).toBe(true);
        const grading = [{ id: 9, status: "running" } as Job];
        expect(reviewDone(reviewProgress(withOwnPoints({ ...settled, grading })))).toBe(false);
    });
});

describe("a late exam after the release", () => {
    /** Copy 2 is late, on the class's version: only its answers are left. */
    const late = observed({ 11: "approved", 13: "approved", 21: "approved" });
    late.exercises = late.exercises.map((e) => ({
        ...e,
        answers: e.answers.map((a) => ({ ...a, released: a.copy_id !== 2 })),
    }));

    it("leads only through the late answers, not the observations dealt with", () => {
        expect(reviewStops(late)).toEqual([22]);
        expect(reviewProgress(late)).toMatchObject({ answers: 1, checked: 0, observations: 0 });
    });

    it("leaves out exercises the late student doesn't have", () => {
        const [first, second] = late.exercises;
        const released = first && {
            ...first,
            answers: first.answers.map((a) => ({ ...a, released: true })),
        };
        const exercises = [released, second].filter((e) => e !== undefined);
        expect(reviewGroups({ ...late, exercises }).map((g) => g.exercise.exercise_id)).toEqual([
            2,
        ]);
    });
});

describe("cellState", () => {
    it("tells how the points came about", () => {
        expect(cellOf({})).toBe("ai");
        expect(cellOf({}, "open")).toBe("to_check");
        expect(cellOf({}, "approved")).toBe("approved");
        expect(cellOf({ own: true }, "overridden")).toBe("own");
        expect(cellOf({ own: true }, "open")).toBe("to_check"); // full points on some criteria
    });

    it("tells when no points count yet, unless the teacher gave some", () => {
        expect(cellOf({ state: "failed", points: null }, "open")).toBe("by_hand");
        expect(cellOf({ state: "stale" })).toBe("waiting");
        expect(cellOf({ state: "stale", own: true }, "overridden")).toBe("own");
    });
});
