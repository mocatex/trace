import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** A course's marks: a row per student, a column per exam, and the module mark. */
export type Gradebook = components["schemas"]["GradebookOut"];
export type GradebookExam = Gradebook["exams"][number];
export type GradebookRow = Gradebook["rows"][number];

export function fetchGradebook(courseId: number): Promise<Gradebook> {
    return send(
        api.GET("/api/courses/{course_id}/gradebook", {
            params: { path: { course_id: courseId } },
        }),
    );
}

/** How much an exam counts for the module mark; 0: not at all. */
export function setExamWeight(examId: number, weight: number): Promise<Gradebook> {
    return send(
        api.PUT("/api/exams/{exam_id}/weight", {
            params: { path: { exam_id: examId } },
            body: { weight },
        }),
    );
}
