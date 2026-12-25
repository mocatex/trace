import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** One copy's answer to one exercise, named by its pseudonym in every AI request. */
export type AnswerSheet = components["schemas"]["AnswerSheetOut"];
/** One picture of an answer (one per region, in reading order). */
export type AnswerPart = components["schemas"]["AnswerPartOut"];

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
