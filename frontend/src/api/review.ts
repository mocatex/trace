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
