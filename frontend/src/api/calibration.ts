import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** The calibration examples of an exam (spec §4.5): per exercise, the answers the teacher grades
 * by hand before the run. No exercises while the exam's setting is off. */
export type Calibration = components["schemas"]["CalibrationOut"];
export type ExerciseCalibration = Calibration["exercises"][number];
export type CalibrationExample = components["schemas"]["CalibrationExampleOut"];

export function fetchCalibration(examId: number): Promise<Calibration> {
    return send(
        api.GET("/api/exams/{exam_id}/calibration", { params: { path: { exam_id: examId } } }),
    );
}

/** Suggests examples for every exercise that needs them and has none yet. */
export function suggestExamples(examId: number): Promise<Calibration> {
    return send(
        api.POST("/api/exams/{exam_id}/calibration/suggestions", {
            params: { path: { exam_id: examId } },
        }),
    );
}

/** Another answer of about the same length instead; its points go. */
export function swapExample(exampleId: number): Promise<CalibrationExample> {
    return send(
        api.POST("/api/calibration-examples/{example_id}/swap", {
            params: { path: { example_id: exampleId } },
        }),
    );
}

/** 409 `too_few_examples`: an exercise keeps 2. */
export function removeExample(exampleId: number): Promise<void> {
    return sendVoid(
        api.DELETE("/api/calibration-examples/{example_id}", {
            params: { path: { example_id: exampleId } },
        }),
    );
}

/** The teacher's points per criterion (by id) and an optional comment. */
export function gradeExample(
    exampleId: number,
    points: Record<string, number>,
    comment: string,
): Promise<CalibrationExample> {
    return send(
        api.PUT("/api/calibration-examples/{example_id}", {
            params: { path: { example_id: exampleId } },
            body: { points, comment },
        }),
    );
}
