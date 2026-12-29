/**
 * Deciding on what the panel shows, in the review: approving an AI grade or entering own points,
 * confirming an exercise's blank answers, and what to do about each of its observations (nothing,
 * having it graded again with a comment, giving full points); and taking the last of these back.
 * After a decision the next open stop comes up; an answer opened from an exercise's observations
 * or blank answers leads back there.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref, watch, type ComputedRef, type Ref } from "vue";

import type { AnswerDetail, ExerciseAnswers } from "@/api/grading";
import {
    approveGrades,
    giveFullPoints,
    regradeExercise,
    saveOwnGrade,
    seeObservation,
    takeBackApprovals,
    takePointsBack,
    type FullPointsInput,
    type OwnGrade,
    type RegradeInput,
    type Review,
    type ReviewItem,
} from "@/api/review";
import { isRegrading } from "@/composables/useRegrades";
import { errorMessage } from "@/i18n";
import {
    blankAnswers,
    currentObservations,
    exerciseOfStop,
    nextOpen,
    type ExerciseStopKind,
    type ReviewAnswer,
    type Reviewing,
    type Stop,
} from "@/review";

/** What the main button (and Enter) does with what is shown. */
export type MainAction = "approve" | "own" | "seen" | "blank" | "next";

/** The form that is open: own points for an answer; or, about an observation, a comment to grade
 * the exercise again with, or full points for several answers. */
export type OpenForm = "own" | "regrade" | "points";

export type Observation = ExerciseAnswers["observations"][number];

/** An exercise's observations or blank answers, when the panel shows them. */
export interface ExerciseShown {
    kind: ExerciseStopKind;
    exercise: ExerciseAnswers;
    blank: ReviewAnswer[];
}

export interface ReviewActions {
    /** The answer's place in the review set; undefined: not in it, and nothing decided. */
    item: ComputedRef<ReviewItem | undefined>;
    exerciseShown: ComputedRef<ExerciseShown | undefined>;
    /** undefined: nothing to do here (e.g. checked already, outside the Review step). */
    main: ComputedRef<MainAction | undefined>;
    /** Blank answers not confirmed yet. */
    openBlank: ComputedRef<ReviewAnswer[]>;
    /** The observation that is unfolded: the first one not seen yet, unless one was clicked. */
    observation: ComputedRef<Observation | undefined>;
    unfold: (observationId: number) => void;
    form: Ref<OpenForm | undefined>;
    busy: Ref<boolean>;
    /** What `takeBack` undoes: the approval of what is shown, or the last decision made here. */
    canTakeBack: ComputedRef<"shown" | "last" | undefined>;
    /** Where the answer shown was opened from. */
    cameFrom: ComputedRef<Stop | undefined>;
    /** Opens an answer from the stop shown, to come back to it. */
    openFrom: (sheetId: number) => void;
    /** Leaves the stop shown without deciding. */
    leave: (to: Stop) => void;
    approve: () => Promise<void>;
    see: (observationId: number, seen: boolean) => Promise<void>;
    confirmBlank: () => Promise<void>;
    /** The exercise goes to the AI again; the review goes on with the others. */
    gradeAgain: (input: RegradeInput) => Promise<void>;
    givePoints: (input: FullPointsInput) => Promise<void>;
    takeBack: () => Promise<void>;
    saveOwn: (own: OwnGrade) => Promise<void>;
    next: () => void;
}

/** Something decided in this panel, to take back. */
interface Decision {
    key: string;
    stop: Stop;
    undo: (examId: number) => Promise<Review>;
    /** Undoing it gives answers other points. */
    points?: boolean;
}

const gradeKey = (gradeId: number): string => `grade-${String(gradeId)}`;
const seenKey = (observationId: number): string => `seen-${String(observationId)}`;

/** What is told in passing: the AI is on it, or how many answers have more points now. */
export interface Told {
    regrading: (exercise: ExerciseAnswers) => void;
    points: (answers: number) => void;
}

export function useReviewing(options: {
    reviewing: () => Reviewing | undefined;
    stop: () => Stop | undefined;
    order: () => Stop[];
    detail: Ref<AnswerDetail | null | undefined>;
    /** Shows this stop; undefined closes the panel. */
    show: (stop: Stop | undefined) => void;
    /** The answer shown may have changed: load it again. */
    reload: () => void;
    /** The review after a decision. */
    reviewed: (review: Review) => void;
    /** An answer has other points now. */
    changed: () => void;
    told: Told;
    /** The last open stop is decided. */
    finished: () => void;
}): ReviewActions {
    const { reviewing, stop, order, detail } = options;
    const toast = useToast();
    const form = ref<OpenForm>();
    const unfolded = ref<number>();
    const busy = ref<boolean>(false);
    /** The last one last. */
    const decisions = ref<Decision[]>([]);
    const detour = ref<{ from: Stop; to: number }>();

    watch(stop, () => {
        form.value = undefined;
        unfolded.value = undefined;
    });
    const item = computed<ReviewItem | undefined>(() =>
        reviewing()?.review.items.find((i) => i.sheet_id === stop()),
    );
    const exerciseShown = computed<ExerciseShown | undefined>(() => {
        const of = exerciseOfStop(stop());
        const review: Review | undefined = reviewing()?.review;
        const exercise = review?.exercises.find((e) => e.exercise_id === of?.exerciseId);
        return of && review && exercise
            ? { kind: of.kind, exercise, blank: blankAnswers(review, of.exerciseId) }
            : undefined;
    });
    const openBlank = computed<ReviewAnswer[]>(
        () => exerciseShown.value?.blank.filter((a) => a.item.state === "open") ?? [],
    );
    const observations = computed<Observation[]>(() =>
        exerciseShown.value?.kind === "observations"
            ? currentObservations(exerciseShown.value.exercise)
            : [],
    );
    const unseen = computed<Observation[]>(() =>
        observations.value.filter((o) => o.acknowledged_at === null),
    );
    const observation = computed<Observation | undefined>(
        () =>
            observations.value.find((o) => o.id === unfolded.value) ??
            unseen.value[0] ??
            observations.value[0],
    );
    function unfold(observationId: number): void {
        if (form.value === undefined) {
            unfolded.value = observationId;
        }
    }
    const cameFrom = computed<Stop | undefined>(() =>
        detour.value?.to === stop() ? detour.value?.from : undefined,
    );

    /** Something is left after this one. */
    const goesOn = computed<MainAction | undefined>(() => {
        const now: Reviewing | undefined = reviewing();
        const to = cameFrom.value ?? (now?.goOn && nextOpen(order(), now.review, stop()));
        return to ? "next" : undefined;
    });
    const main = computed<MainAction | undefined>(() => {
        if (!reviewing()) {
            return undefined;
        }
        if (exerciseShown.value) {
            if (exerciseShown.value.kind === "blank") {
                return openBlank.value.length > 0 ? "blank" : goesOn.value;
            }
            if (observation.value?.acknowledged_at === null) {
                return "seen";
            }
            return unseen.value.length > 0 ? "next" : goesOn.value;
        }
        const shown = detail.value;
        if (!shown?.grade) {
            return undefined;
        }
        if (item.value?.state === "open" && shown.own_grade && shown.answer.state !== "stale") {
            return "approve"; // full points on some criteria, given to several: the rest isn't checked
        }
        if (shown.own_grade || item.value?.state === "approved") {
            return goesOn.value;
        }
        if (shown.answer.state === "failed" || shown.answer.state === "stale") {
            return "own";
        }
        return isRegrading(shown) ? undefined : "approve";
    });

    function leave(to: Stop | undefined): void {
        detour.value = undefined;
        options.show(to);
    }

    function openFrom(sheetId: number): void {
        const from: Stop | undefined = stop();
        detour.value = from === undefined ? undefined : { from, to: sheetId };
        options.show(sheetId);
    }

    /** Back to where the answer was opened from, else on to the next open stop; none is left:
     * the panel closes. */
    function goOn(review: Review | undefined): void {
        if (cameFrom.value !== undefined) {
            leave(cameFrom.value);
        } else if (review && reviewing()?.goOn) {
            const to: Stop | undefined = nextOpen(order(), review, stop());
            leave(to);
            if (to === undefined) {
                options.finished();
            }
        }
    }

    async function decide(action: (examId: number) => Promise<void>): Promise<void> {
        const examId: number | undefined = reviewing()?.examId;
        if (busy.value || examId === undefined) {
            return;
        }
        busy.value = true;
        try {
            await action(examId);
        } catch (error: unknown) {
            toast.add({
                title: errorMessage(error),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
        } finally {
            busy.value = false;
        }
    }

    function forget(key: string): void {
        decisions.value = decisions.value.filter((d) => d.key !== key);
    }

    async function approve(): Promise<void> {
        const shown = detail.value;
        if (!shown?.grade || main.value !== "approve") {
            return;
        }
        const gradeId: number = shown.grade.id;
        const sheetId: number = shown.answer.sheet_id;
        await decide(async (examId) => {
            try {
                const found: Review = await approveGrades(examId, [gradeId]);
                decisions.value.push({
                    key: gradeKey(gradeId),
                    stop: sheetId,
                    undo: (id) => takeBackApprovals(id, [gradeId]),
                });
                options.reviewed(found);
                goOn(found);
            } catch (error: unknown) {
                options.reload(); // e.g. the AI graded it again meanwhile
                throw error;
            }
        });
    }

    /** Ticks an observation off; after the exercise's last one it goes on. */
    async function see(observationId: number, seen: boolean): Promise<void> {
        const at: Stop | undefined = stop();
        await decide(async (examId) => {
            const found: Review = await seeObservation(examId, observationId, seen);
            forget(seenKey(observationId));
            unfolded.value = seen ? undefined : observationId; // seen: the next one opens
            if (seen && at !== undefined) {
                decisions.value.push({
                    key: seenKey(observationId),
                    stop: at,
                    undo: (id) => seeObservation(id, observationId, false),
                });
            }
            const last: boolean = unseen.value.every((o) => o.id === observationId);
            options.reviewed(found);
            if (seen && last) {
                goOn(found);
            }
        });
    }

    async function confirmBlank(): Promise<void> {
        const at: Stop | undefined = stop();
        const gradeIds: number[] = openBlank.value.map((a) => a.item.grade_id);
        if (gradeIds.length === 0 || at === undefined) {
            return;
        }
        await decide(async (examId) => {
            const found: Review = await approveGrades(examId, gradeIds);
            decisions.value.push({
                key: String(at),
                stop: at,
                undo: (id) => takeBackApprovals(id, gradeIds),
            });
            options.reviewed(found);
            goOn(found);
        });
    }

    async function gradeAgain(input: RegradeInput): Promise<void> {
        const exercise: ExerciseAnswers | undefined = exerciseShown.value?.exercise;
        if (!exercise) {
            return;
        }
        await decide(async () => {
            const found: Review = await regradeExercise(exercise.exercise_id, input);
            form.value = undefined;
            options.reviewed(found);
            options.told.regrading(exercise);
            leave(nextOpen(order(), found, stop())); // nothing else open: the panel closes
        });
    }

    /** The points, and the observation they were about is dealt with. */
    async function givePoints(input: FullPointsInput): Promise<void> {
        const at: Stop | undefined = stop();
        const about: Observation | undefined = observation.value;
        const exercise: ExerciseAnswers | undefined = exerciseShown.value?.exercise;
        if (at === undefined || !about || !exercise) {
            return;
        }
        await decide(async (examId) => {
            const given = await giveFullPoints(exercise.exercise_id, {
                ...input,
                observation_id: about.id,
            });
            decisions.value.push({
                key: `points-${given.own_grade_ids.join("-")}`,
                stop: at,
                undo: async (id) => {
                    const back: Review = await takePointsBack(id, given.own_grade_ids);
                    return about.acknowledged_at === null
                        ? seeObservation(id, about.id, false)
                        : back;
                },
                points: true,
            });
            form.value = undefined;
            options.reviewed(given.review);
            options.told.points(given.own_grade_ids.length);
            options.changed();
            if (about.acknowledged_at === null) {
                options.reviewed(await seeObservation(examId, about.id, true));
                unfolded.value = about.id; // stays open: its new points show in the comparison
            }
        });
    }

    /** The approval of what is shown: an answer, or an exercise's blank ones together. */
    const approvalShown = computed<Decision | undefined>(() => {
        const shown: ReviewItem | undefined = item.value;
        if (shown?.state === "approved") {
            return {
                key: gradeKey(shown.grade_id),
                stop: shown.sheet_id,
                undo: (id) => takeBackApprovals(id, [shown.grade_id]),
            };
        }
        const at: Stop | undefined = stop();
        const blank = exerciseShown.value?.kind === "blank" ? exerciseShown.value.blank : [];
        if (at === undefined || blank.length === 0 || openBlank.value.length > 0) {
            return undefined;
        }
        const gradeIds: number[] = blank.map((a) => a.item.grade_id);
        return { key: String(at), stop: at, undo: (id) => takeBackApprovals(id, gradeIds) };
    });
    const toTakeBack = computed<Decision | undefined>(
        () => approvalShown.value ?? decisions.value.at(-1),
    );

    async function takeBack(): Promise<void> {
        const last: Decision | undefined = toTakeBack.value;
        if (!last) {
            return;
        }
        await decide(async (examId) => {
            forget(last.key); // also if it can't be undone any more, e.g. graded again meanwhile
            options.reviewed(await last.undo(examId));
            if (last.points) {
                options.changed();
            }
            if (last.stop !== stop()) {
                leave(last.stop);
            } else if (last.points) {
                options.reload();
            }
        });
    }

    async function saveOwn(own: OwnGrade): Promise<void> {
        const shown = detail.value;
        if (!shown) {
            return;
        }
        await decide(async () => {
            const saved: AnswerDetail = await saveOwnGrade(shown.answer.sheet_id, own);
            forget(gradeKey(own.ai_grade_id));
            const ownId: number | undefined = saved.own_grade?.id;
            if (ownId !== undefined) {
                decisions.value.push({
                    key: `points-${String(ownId)}`,
                    stop: shown.answer.sheet_id,
                    undo: (id) => takePointsBack(id, [ownId]),
                    points: true,
                });
            }
            form.value = undefined;
            detail.value = saved;
            options.changed();
            goOn(reviewing()?.review);
        });
    }

    return {
        item,
        exerciseShown,
        main,
        openBlank,
        observation,
        unfold,
        form,
        busy,
        canTakeBack: computed(() => {
            if (reviewing() === undefined || toTakeBack.value === undefined) {
                return undefined;
            }
            return approvalShown.value ? "shown" : "last";
        }),
        cameFrom,
        openFrom,
        leave,
        approve,
        see,
        confirmBlank,
        gradeAgain,
        givePoints,
        takeBack,
        saveOwn,
        next: () => {
            if (exerciseShown.value && unseen.value.length > 0) {
                unfolded.value = undefined; // this exercise's next one first
            } else {
                goOn(reviewing()?.review);
            }
        },
    };
}
