import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** One copy's answer to one exercise, named by its pseudonym in every AI request. */
export type AnswerSheet = components["schemas"]["AnswerSheetOut"];
/** One picture of an answer (one per region, in reading order). */
export type AnswerPart = components["schemas"]["AnswerPartOut"];
/** Whether an answer is blank (not sent to the AI, 0 points), and why. */
export type Blank = Pick<AnswerSheet, "is_blank" | "blank_by_teacher" | "ink">;

/** A copy's answer sheets, in the order of its form's exercises; none while its variant isn't
 * known. */
export function fetchAnswerSheets(copyId: number): Promise<AnswerSheet[]> {
    return send(
        api.GET("/api/copies/{copy_id}/answer-sheets", { params: { path: { copy_id: copyId } } }),
    );
}

/** The outlier check of one exercise: every copy's answer, with what is sure to be wrong. */
export type ExerciseCheck = components["schemas"]["ExerciseCheckOut"];
export type CopyAnswer = components["schemas"]["CopyAnswerOut"];

export function fetchCheck(exerciseId: number): Promise<ExerciseCheck> {
    return send(
        api.GET("/api/exercises/{exercise_id}/check", {
            params: { path: { exercise_id: exerciseId } },
        }),
    );
}

/** The teacher's choice: blank (not sent to the AI) or not. Choosing what TRACE measured lets
 * TRACE decide again. */
export function setBlank(sheetId: number, blank: boolean): Promise<AnswerSheet> {
    return send(
        api.PUT("/api/answer-sheets/{sheet_id}/blank", {
            params: { path: { sheet_id: sheetId } },
            body: { blank },
        }),
    );
}
