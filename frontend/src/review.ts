/**
 * The Review step's order and counts (spec §4.6). The guided review goes from stop to stop: an
 * exercise's observations first, then its answers one at a time, then its blank ones together.
 * By student: every exercise's observations, then each copy's answers (blank ones among them).
 */
import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import { FINISHED } from "@/api/jobs";
import type { OverrideReason, Review, ReviewItem } from "@/api/review";

export type ReviewOrder = "exercise" | "student";

export const OVERRIDE_REASONS: readonly OverrideReason[] = [
    "misread",
    "too_strict",
    "too_generous",
    "rubric_unclear",
    "other",
];

/** What the panel shows: an answer (its sheet's id), or an exercise's observations or blank
 * answers. Plain values, so they can be compared and looked up. */
export type ExerciseStopKind = "observations" | "blank";
export type Stop = number | `${ExerciseStopKind}-${string}`;

export function exerciseStop(kind: ExerciseStopKind, exerciseId: number): Stop {
    return `${kind}-${String(exerciseId)}`;
}

/** The kind and exercise of a stop; undefined for an answer. */
export function exerciseOfStop(
    stop: Stop | undefined,
): { kind: ExerciseStopKind; exerciseId: number } | undefined {
    if (typeof stop !== "string") {
        return undefined;
    }
    const at: number = stop.indexOf("-");
    return {
        kind: stop.startsWith("blank") ? "blank" : "observations",
        exerciseId: Number(stop.slice(at + 1)),
    };
}

/** What the panel needs to let the teacher decide on what it shows. */
export interface Reviewing {
    examId: number;
    review: Review;
    /** After a decision, the next open stop comes up (the last one closes the panel). */
    goOn: boolean;
}

/** An answer to check, with the exercise it's for. */
export interface ReviewAnswer {
    item: ReviewItem;
    answer: AnswerResult;
    exercise: ExerciseAnswers;
}

export interface ReviewGroup {
    key: string;
    /** One exercise, or one copy (its first answer says whose). */
    exercise: ExerciseAnswers | undefined;
    copy: AnswerResult | undefined;
    /** Checked one at a time. */
    single: ReviewAnswer[];
    /** Blank answers, confirmed together (only by exercise). */
    blank: ReviewAnswer[];
}

/** Every answer to check, exercise by exercise and by copy number. */
export function reviewAnswers(review: Review): ReviewAnswer[] {
    const items = new Map(review.items.map((item) => [item.sheet_id, item]));
    return review.exercises.flatMap((exercise) =>
        exercise.answers.flatMap((answer) => {
            const item: ReviewItem | undefined = items.get(answer.sheet_id);
            return item ? [{ item, answer, exercise }] : [];
        }),
    );
}

/** Blank by TRACE's measure or the teacher's choice, and nobody gave it points since. */
function isBlank({ item, answer }: ReviewAnswer): boolean {
    return answer.state === "blank" && item.state !== "overridden";
}

export function reviewGroups(review: Review, order: ReviewOrder): ReviewGroup[] {
    const answers: ReviewAnswer[] = reviewAnswers(review);
    if (order === "exercise") {
        return review.exercises.map((exercise) => {
            const own = answers.filter((a) => a.exercise.exercise_id === exercise.exercise_id);
            return {
                key: `exercise-${String(exercise.exercise_id)}`,
                exercise,
                copy: undefined,
                single: own.filter((a) => !isBlank(a)),
                blank: own.filter(isBlank),
            };
        });
    }
    const copies = new Map<number, ReviewAnswer[]>();
    for (const found of answers) {
        copies.set(found.answer.copy_id, [...(copies.get(found.answer.copy_id) ?? []), found]);
    }
    return [...copies.values()]
        .map((of) => ({
            key: `copy-${String(of[0]?.answer.copy_id)}`,
            exercise: undefined,
            copy: of[0]?.answer,
            single: of,
            blank: [],
        }))
        .toSorted((a, b) => (a.copy?.copy_number ?? 0) - (b.copy?.copy_number ?? 0));
}

/** The exercise is being graded again (with the teacher's comment): its answers wait for their
 * new grades, so there's nothing to decide on them. */
export function isBeingRegraded(review: Review, exerciseId: number): boolean {
    return review.regrades.some(
        (r) => r.exercise_id === exerciseId && !FINISHED.includes(r.job.status),
    );
}

/** An exercise's current observations; those of an older cohort pass don't count. */
export function currentObservations(exercise: ExerciseAnswers): ExerciseAnswers["observations"] {
    return exercise.cohort === "done" ? exercise.observations : [];
}

function observationStops(exercise: ExerciseAnswers): Stop[] {
    return currentObservations(exercise).length > 0
        ? [exerciseStop("observations", exercise.exercise_id)]
        : [];
}

/** Everything the guided review leads through, in this order, checked or not. */
export function reviewStops(review: Review, order: ReviewOrder): Stop[] {
    const groups: ReviewGroup[] = reviewGroups(review, order);
    if (order === "student") {
        return [
            ...review.exercises.flatMap(observationStops),
            ...groups.flatMap((group) => group.single.map((a) => a.item.sheet_id)),
        ];
    }
    return groups.flatMap(({ exercise, single, blank }) => [
        ...(exercise ? observationStops(exercise) : []),
        ...single.map((a) => a.item.sheet_id),
        ...(exercise && blank.length > 0 ? [exerciseStop("blank", exercise.exercise_id)] : []),
    ]);
}

/** An exercise's blank answers in the review set. */
export function blankAnswers(review: Review, exerciseId: number): ReviewAnswer[] {
    return reviewAnswers(review).filter(
        (found) => found.exercise.exercise_id === exerciseId && isBlank(found),
    );
}

export function isOpen(review: Review, stop: Stop): boolean {
    const of = exerciseOfStop(stop);
    if (!of) {
        return review.items.some(
            (item) =>
                item.sheet_id === stop &&
                item.state === "open" &&
                !isBeingRegraded(review, item.exercise_id),
        );
    }
    if (isBeingRegraded(review, of.exerciseId)) {
        return false;
    }
    if (of.kind === "blank") {
        return blankAnswers(review, of.exerciseId).some((a) => a.item.state === "open");
    }
    return review.exercises.some(
        (exercise) =>
            exercise.exercise_id === of.exerciseId &&
            currentObservations(exercise).some((o) => o.acknowledged_at === null),
    );
}

/** The next stop of `order` still open, after `from` and then from the start. */
export function nextOpen(order: readonly Stop[], review: Review, from?: Stop): Stop | undefined {
    const at: number = from === undefined ? -1 : order.indexOf(from);
    return [...order.slice(at + 1), ...order.slice(0, Math.max(at, 0))].find((stop) =>
        isOpen(review, stop),
    );
}

export interface ReviewProgress {
    answers: number;
    checked: number;
    observations: number;
    seen: number;
    /** Answers to grade (again) and exercises to compare (again), on the Grading step. */
    outOfDate: number;
    /** Exercises being graded again from here. */
    regrading: number;
}

export function reviewProgress(review: Review): ReviewProgress {
    const observations = review.exercises.flatMap(currentObservations);
    const settled = review.exercises.filter((e) => !isBeingRegraded(review, e.exercise_id));
    return {
        answers: review.items.length,
        checked: review.items.filter((item) => item.state !== "open").length,
        observations: observations.length,
        seen: observations.filter((o) => o.acknowledged_at !== null).length,
        outOfDate:
            settled
                .flatMap((exercise) => exercise.answers)
                .filter((a) => !a.own && (a.state === "stale" || a.state === "open")).length +
            settled.filter((exercise) => exercise.cohort === "to_do").length,
        regrading: review.exercises.length - settled.length,
    };
}

export function reviewDone(progress: ReviewProgress): boolean {
    return (
        progress.checked === progress.answers &&
        progress.seen === progress.observations &&
        progress.outOfDate === 0 &&
        progress.regrading === 0
    );
}
