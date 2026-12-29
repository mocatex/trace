/**
 * The Review step's order and counts (spec §4.6). The guided review goes from stop to stop: an
 * exercise's observations first, then its answers one at a time, then its blank ones together.
 * And the table's cells: how each answer's result came about.
 */
import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import { FINISHED } from "@/api/jobs";
import type { OverrideReason, Review, ReviewItem } from "@/api/review";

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

/** What there is to check for an exercise. */
export interface ReviewGroup {
    exercise: ExerciseAnswers;
    /** Checked one at a time. */
    single: ReviewAnswer[];
    /** Blank answers, confirmed together. */
    blank: ReviewAnswer[];
}

/** Every answer to check, exercise by exercise and by copy number. Not those whose report is out:
 * once the class has its reports, only a late exam's answers are left to check. */
export function reviewAnswers(review: Review): ReviewAnswer[] {
    const items = new Map(review.items.map((item) => [item.sheet_id, item]));
    return review.exercises.flatMap((exercise) =>
        exercise.answers.flatMap((answer) => {
            const item: ReviewItem | undefined = items.get(answer.sheet_id);
            return item && !answer.released ? [{ item, answer, exercise }] : [];
        }),
    );
}

/** Blank by TRACE's measure or the teacher's choice, and nobody gave it points since. */
function isBlank({ item, answer }: ReviewAnswer): boolean {
    return answer.state === "blank" && item.state !== "overridden";
}

/** A student has their report with an answer to it. */
function isReleased(exercise: ExerciseAnswers): boolean {
    return exercise.answers.some((answer) => answer.released);
}

/** Without the exercises whose answers are all released: nothing is left to decide there. */
export function reviewGroups(review: Review): ReviewGroup[] {
    const answers: ReviewAnswer[] = reviewAnswers(review);
    const exercises = review.exercises.filter(
        (e) => !isReleased(e) || e.answers.some((answer) => !answer.released),
    );
    return exercises.map((exercise) => {
        const own = answers.filter((a) => a.exercise.exercise_id === exercise.exercise_id);
        return {
            exercise,
            single: own.filter((a) => !isBlank(a)),
            blank: own.filter(isBlank),
        };
    });
}

/** The exercise is being graded again (with the teacher's comment): its answers wait for their
 * new grades, so there's nothing to decide on them. */
export function isBeingRegraded(review: Review, exerciseId: number): boolean {
    return review.regrades.some(
        (r) => r.exercise_id === exerciseId && !FINISHED.includes(r.job.status),
    );
}

/** An exercise's observations to look at; those of an older cohort pass don't count, nor those
 * dealt with before the release. */
export function currentObservations(exercise: ExerciseAnswers): ExerciseAnswers["observations"] {
    return exercise.cohort === "done" && !isReleased(exercise) ? exercise.observations : [];
}

/** Everything the guided review leads through, in this order, checked or not. */
export function reviewStops(review: Review): Stop[] {
    return reviewGroups(review).flatMap(({ exercise, single, blank }) => [
        ...(currentObservations(exercise).length > 0
            ? [exerciseStop("observations", exercise.exercise_id)]
            : []),
        ...single.map((a) => a.item.sheet_id),
        ...(blank.length > 0 ? [exerciseStop("blank", exercise.exercise_id)] : []),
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
    /** What is still bringing new grades: an exercise or an answer graded again, a run. */
    grading: number;
}

/** Answers of the exercise to grade (again), and its comparison if it has to be made again: also
 * when it only waits for the new grade of an answer that has own points. */
function outOfDateIn(exercise: ExerciseAnswers): number {
    const answers = exercise.answers.filter(
        (a) => !a.own && (a.state === "stale" || a.state === "open"),
    );
    const compare: boolean =
        exercise.cohort === "to_do" || (exercise.cohort === "waiting" && answers.length === 0);
    return answers.length + (compare ? 1 : 0);
}

/** Everything there was to check for the exercise is checked; false if there was nothing. */
export function groupDone(review: Review, { exercise, single, blank }: ReviewGroup): boolean {
    const observations = currentObservations(exercise);
    return (
        single.length + blank.length + observations.length > 0 &&
        [...single, ...blank].every((a) => a.item.state !== "open") &&
        observations.every((o) => o.acknowledged_at !== null) &&
        outOfDateIn(exercise) === 0 &&
        !isBeingRegraded(review, exercise.exercise_id)
    );
}

export function reviewProgress(review: Review): ReviewProgress {
    const observations = review.exercises.flatMap(currentObservations);
    const answers: ReviewAnswer[] = reviewAnswers(review);
    const settled = review.exercises.filter((e) => !isBeingRegraded(review, e.exercise_id));
    return {
        answers: answers.length,
        checked: answers.filter(({ item }) => item.state !== "open").length,
        observations: observations.length,
        seen: observations.filter((o) => o.acknowledged_at !== null).length,
        outOfDate: settled.reduce((sum, exercise) => sum + outOfDateIn(exercise), 0),
        grading: review.exercises.length - settled.length + review.grading.length,
    };
}

export function reviewDone(progress: ReviewProgress): boolean {
    return (
        progress.checked === progress.answers &&
        progress.seen === progress.observations &&
        progress.outOfDate === 0 &&
        progress.grading === 0
    );
}

/** How an answer's points in the table came about; "ai": they count as the AI gave them, and
 * nobody has to check them. The last two have no points that count yet. */
export const CELL_STATES = [
    "ai",
    "to_check",
    "approved",
    "own",
    "vetoed",
    "by_hand",
    "waiting",
] as const;
export type CellState = (typeof CELL_STATES)[number];

export function cellState(answer: AnswerResult, item: ReviewItem | undefined): CellState {
    if (answer.vetoed) {
        return "vetoed";
    }
    if (!answer.own) {
        if (answer.state === "failed") {
            return "by_hand";
        }
        if (answer.state === "stale" || answer.state === "open") {
            return "waiting";
        }
    }
    if (item?.state === "open") {
        return "to_check";
    }
    if (answer.own) {
        return "own";
    }
    return item?.state === "approved" ? "approved" : "ai";
}
