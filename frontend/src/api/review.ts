import { api } from "./client";
import { send } from "./errors";
import type { AnswerDetail } from "./grading";
import type { components } from "./schema";

/** The review set with what was decided so far, and every exercise with its answers and the
 * AI's observations. */
export type Review = components["schemas"]["ReviewOut"];
export type ReviewItem = components["schemas"]["ReviewItemOut"];
export type OwnGrade = components["schemas"]["OwnGradeIn"];
export type OverrideReason = NonNullable<OwnGrade["reason"]>;
/** An exercise's answers side by side, by criterion of its rubric. */
export type Comparison = components["schemas"]["ExerciseComparisonOut"];
export type ComparedAnswer = components["schemas"]["ComparisonAnswerOut"];
export type ExerciseRegrade = components["schemas"]["ExerciseRegradeOut"];
export type RegradeInput = components["schemas"]["ExerciseRegradeIn"];
export type FullPointsInput = components["schemas"]["FullPointsIn"];
export type FullPointsGiven = components["schemas"]["FullPointsOut"];

export function fetchReview(examId: number): Promise<Review> {
    return send(api.GET("/api/exams/{exam_id}/review", { params: { path: { exam_id: examId } } }));
}

/** Agrees with these AI grades, all or none. 409 `grade_replaced`, `grade_out_of_date`,
 * `grade_failed`, `answer_has_own_points`, `exam_not_in_review`. */
export function approveGrades(examId: number, gradeIds: number[]): Promise<Review> {
    return send(
        api.POST("/api/exams/{exam_id}/review/approve", {
            params: { path: { exam_id: examId } },
            body: { grade_ids: gradeIds },
        }),
    );
}

export function takeBackApprovals(examId: number, gradeIds: number[]): Promise<Review> {
    return send(
        api.POST("/api/exams/{exam_id}/review/take-back", {
            params: { path: { exam_id: examId } },
            body: { grade_ids: gradeIds },
        }),
    );
}

/** Ticks an AI observation off as seen, or takes that back. */
export function seeObservation(
    examId: number,
    observationId: number,
    seen: boolean,
): Promise<Review> {
    return send(
        api.PUT("/api/exams/{exam_id}/review/observations/{observation_id}", {
            params: { path: { exam_id: examId, observation_id: observationId } },
            body: { seen },
        }),
    );
}

export function fetchComparison(exerciseId: number): Promise<Comparison> {
    return send(
        api.GET("/api/exercises/{exercise_id}/comparison", {
            params: { path: { exercise_id: exerciseId } },
        }),
    );
}

/** The AI grades the exercise again with the teacher's comment: every answer (the comment then
 * extends the rubric), or only some (it's added to their notes). 409 `exercise_regrade_running`,
 * `note_names_student`, `comment_unchanged`, `answer_blank`, `grader_unavailable`. */
export function regradeExercise(exerciseId: number, input: RegradeInput): Promise<Review> {
    return send(
        api.POST("/api/exercises/{exercise_id}/regrade", {
            params: { path: { exercise_id: exerciseId } },
            body: input,
        }),
    );
}

/** Full points on some criteria (or all), as the teacher's own points; nobody loses any. 409
 * `grade_out_of_date`, `nobody_gains`. */
export function giveFullPoints(
    exerciseId: number,
    input: FullPointsInput,
): Promise<FullPointsGiven> {
    return send(
        api.POST("/api/exercises/{exercise_id}/full-points", {
            params: { path: { exercise_id: exerciseId } },
            body: input,
        }),
    );
}

/** What the answers had before counts again. 409 `points_replaced`. */
export function takePointsBack(examId: number, ownGradeIds: number[]): Promise<Review> {
    return send(
        api.POST("/api/exams/{exam_id}/review/own-grades/take-back", {
            params: { path: { exam_id: examId } },
            body: { own_grade_ids: ownGradeIds },
        }),
    );
}

/** The teacher's own points for an answer: its result from now on. 409 `points_invalid`,
 * `reason_missing`, `grade_replaced`, `exam_not_in_review`. */
export function saveOwnGrade(sheetId: number, own: OwnGrade): Promise<AnswerDetail> {
    return send(
        api.POST("/api/answer-sheets/{sheet_id}/own-grade", {
            params: { path: { sheet_id: sheetId } },
            body: own,
        }),
    );
}
