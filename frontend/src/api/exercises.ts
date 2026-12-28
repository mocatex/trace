import type { Rubric } from "@/rubric";

import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** One exercise with everything: texts (also as HTML), points, rubric versions. */
export type Exercise = components["schemas"]["ExerciseOut"];
export type NewExerciseInput = components["schemas"]["NewExerciseIn"];
export type ExerciseInput = components["schemas"]["ExerciseIn"];

export function fetchExercise(id: number): Promise<Exercise> {
    return send(api.GET("/api/exercises/{exercise_id}", { params: { path: { exercise_id: id } } }));
}

/** The label a new exercise of the form gets unless another is typed. */
export async function suggestExerciseLabel(formId: number): Promise<string> {
    const { label } = await send(
        api.GET("/api/forms/{form_id}/exercise-label-suggestion", {
            params: { path: { form_id: formId } },
        }),
    );
    return label;
}

/** The form's new last exercise, with a first rubric draft. */
export function createExercise(formId: number, exercise: NewExerciseInput): Promise<Exercise> {
    return send(
        api.POST("/api/forms/{form_id}/exercises", {
            params: { path: { form_id: formId } },
            body: exercise,
        }),
    );
}

/** All fields at once; new points that break the confirmed rubric start a draft from it. */
export function editExercise(id: number, exercise: ExerciseInput): Promise<Exercise> {
    return send(
        api.PUT("/api/exercises/{exercise_id}", {
            params: { path: { exercise_id: id } },
            body: exercise,
        }),
    );
}

/** The fields `editExercise` needs, as they are now, so a page can change only some. */
export function inputOf(exercise: Exercise): ExerciseInput {
    return {
        label: exercise.label,
        title: exercise.title,
        task: exercise.task,
        max_points: exercise.max_points,
        point_step: exercise.point_step,
        sample_solution: exercise.sample_solution,
    };
}

/** `ids`: every exercise of the form, in the new order. Labels stay as they are. */
export function reorderExercises(formId: number, ids: number[]): Promise<void> {
    return sendVoid(
        api.POST("/api/forms/{form_id}/exercise-order", {
            params: { path: { form_id: formId } },
            body: { ids },
        }),
    );
}

/** With their rubric versions; all or none, only in setup. */
export function deleteExercises(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/exercises/delete", { body: { ids } }));
}

/** Replaces the draft (unfinished is fine); without one, starts the next version. */
export function saveRubricDraft(id: number, rubric: Rubric): Promise<Exercise> {
    return send(
        api.PUT("/api/exercises/{exercise_id}/rubric-draft", {
            params: { path: { exercise_id: id } },
            body: rubric,
        }),
    );
}

/** Freezes the draft as the exercise's rubric; refused while it has problems. */
export function confirmRubric(id: number): Promise<Exercise> {
    return send(
        api.POST("/api/exercises/{exercise_id}/rubric-draft/confirm", {
            params: { path: { exercise_id: id } },
        }),
    );
}

/** Back to the confirmed rubric. */
export function discardRubricDraft(id: number): Promise<Exercise> {
    return send(
        api.POST("/api/exercises/{exercise_id}/rubric-draft/discard", {
            params: { path: { exercise_id: id } },
        }),
    );
}

/** An imported exercise was opened: "Imported: check" goes away. */
export function markExerciseChecked(id: number): Promise<Exercise> {
    return send(
        api.POST("/api/exercises/{exercise_id}/checked", {
            params: { path: { exercise_id: id } },
        }),
    );
}

export type ExerciseNote = components["schemas"]["ExerciseNoteOut"];

/** Puts the note's suggested solution or rubric in; `reopenNote` takes it back. */
export function applyNote(id: number): Promise<Exercise> {
    return send(
        api.POST("/api/exercise-notes/{note_id}/apply", { params: { path: { note_id: id } } }),
    );
}

export function dismissNote(id: number): Promise<Exercise> {
    return send(
        api.POST("/api/exercise-notes/{note_id}/dismiss", { params: { path: { note_id: id } } }),
    );
}

/** Undo of apply or dismiss: the note is open again, an applied fix is taken back. */
export function reopenNote(id: number): Promise<Exercise> {
    return send(
        api.POST("/api/exercise-notes/{note_id}/reopen", { params: { path: { note_id: id } } }),
    );
}

/** The AI drafts the rubric in the background, from `scheme` (the teacher's marking scheme in
 * plain text) if given; `ai_draft` is "waiting" until it's done. */
export function requestAiDraft(exerciseId: number, scheme: string): Promise<Exercise> {
    return send(
        api.POST("/api/exercises/{exercise_id}/ai-draft", {
            params: { path: { exercise_id: exerciseId } },
            body: { scheme },
        }),
    );
}

/** The AI drafts every exercise of the form whose rubric is still empty; how many. */
export async function requestMissingAiDrafts(formId: number): Promise<number> {
    const started = await send(
        api.POST("/api/forms/{form_id}/ai-drafts", { params: { path: { form_id: formId } } }),
    );
    return started.count;
}
