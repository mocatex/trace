import type { Schedule } from "@/schedule";

import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** How many of the exam's answers have which result, and its latest grading run. */
export type Grading = components["schemas"]["GradingOut"];

export function fetchGrading(examId: number): Promise<Grading> {
    return send(api.GET("/api/exams/{exam_id}/grading", { params: { path: { exam_id: examId } } }));
}

/** A run that grades every answer without a current result: now, or at a set time (and
 * pausing by itself at an end time). 409 `grading_running`, `exam_not_grading`,
 * `grader_unavailable`, `job_end_before_start`. */
export function startGrading(examId: number, schedule?: Schedule): Promise<Grading> {
    return send(
        api.POST("/api/exams/{exam_id}/grading/run", {
            params: { path: { exam_id: examId } },
            body: schedule ?? {},
        }),
    );
}
