import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { Exam } from "./exams";
import type { components } from "./schema";

/** A student of the exam's class without a copy: they write the exam later (`late_form_id`:
 * which version), or could. */
export type LateStudent = components["schemas"]["LateStudentOut"];

export function fetchLateStudents(examId: number): Promise<LateStudent[]> {
    return send(
        api.GET("/api/exams/{exam_id}/late-students", { params: { path: { exam_id: examId } } }),
    );
}

/** These students write the version `formId` later; null: they don't any more (just absent). */
export function planLateExam(
    examId: number,
    studentIds: number[],
    formId: number | null,
): Promise<void> {
    return sendVoid(
        api.PUT("/api/exams/{exam_id}/late-students", {
            params: { path: { exam_id: examId } },
            body: { student_ids: studentIds, form_id: formId },
        }),
    );
}

/** A new variant for these students, a copy of the form `copyFrom`: it can change until its
 * first scan arrives, also while the others are graded or reviewed. */
export function addLateVariant(
    examId: number,
    studentIds: number[],
    copyFrom: number,
): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/late-variants", {
            params: { path: { exam_id: examId } },
            body: { student_ids: studentIds, copy_from: copyFrom },
        }),
    );
}
