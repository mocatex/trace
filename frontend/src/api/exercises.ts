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
