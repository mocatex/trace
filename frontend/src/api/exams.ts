import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** An exam in a list: what it is, its course, how ready it is. */
export type ExamSummary = components["schemas"]["ExamSummaryOut"];
/** One exam with its settings and its forms (one, or one per variant). */
export type Exam = components["schemas"]["ExamOut"];
export type ExamForm = components["schemas"]["FormOut"];
export type ExamStatus = ExamSummary["status"];
export type NewExamInput = components["schemas"]["NewExamIn"];
export type ExerciseSummary = components["schemas"]["ExerciseSummaryOut"];
/** Review sample, report options, grading options and the point step for new exercises. */
export type ExamSettings = components["schemas"]["ExamSettings-Output"];
export type GradeScale = components["schemas"]["GradeScaleSettings-Output"];
export type ExamInput = components["schemas"]["ExamIn"];
export type ExamCopyInput = components["schemas"]["ExamCopyIn"];

/** The exams of the active classes, or with `archived` those of the archived classes;
 * newest first. */
export function fetchExams(archived: boolean): Promise<ExamSummary[]> {
    return send(api.GET("/api/exams", { params: { query: { archived } } }));
}

export function fetchExamsOfCourse(courseId: number): Promise<ExamSummary[]> {
    return send(
        api.GET("/api/courses/{course_id}/exams", { params: { path: { course_id: courseId } } }),
    );
}

export function fetchExam(id: number): Promise<Exam> {
    return send(api.GET("/api/exams/{exam_id}", { params: { path: { exam_id: id } } }));
}

/** Module, class and the course's next number, e.g. "M319-INF23A-02"; never taken. */
export async function suggestExamCode(courseId: number): Promise<string> {
    const suggestion = await send(
        api.GET("/api/courses/{course_id}/exam-code-suggestion", {
            params: { path: { course_id: courseId } },
        }),
    );
    return suggestion.code;
}

/** Everything but its exercises; only in setup. A new code renames the marker codes. */
export function editExam(id: number, exam: ExamInput): Promise<Exam> {
    return send(api.PUT("/api/exams/{exam_id}", { params: { path: { exam_id: id } }, body: exam }));
}

/** A class exam with one empty form; refused while the class or module is archived. */
export function createExam(courseId: number, exam: NewExamInput): Promise<Exam> {
    return send(
        api.POST("/api/courses/{course_id}/exams", {
            params: { path: { course_id: courseId } },
            body: exam,
        }),
    );
}

/** A new exam in setup in the course `course_id`, made from any exam (archived ones too):
 * forms, exercises, figures, language, settings and grade scale; rubrics as drafts. */
export function copyExam(id: number, copy: ExamCopyInput): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/copy", { params: { path: { exam_id: id } }, body: copy }),
    );
}

/** Read-only and out of the normal list (`exam_busy` while there is work to do on one). */
export function archiveExams(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/exams/archive", { body: { ids } }));
}

export function unarchiveExams(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/exams/unarchive", { body: { ids } }));
}

/** To the trash; all or none (`exam_busy` while TRACE is working on one). */
export function deleteExams(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/exams/delete", { body: { ids } }));
}

/** A copy of the form `copyFrom` as the next variant; a class exam's form becomes A. */
export function addVariant(examId: number, copyFrom: number): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/variants", {
            params: { path: { exam_id: examId } },
            body: { copy_from: copyFrom },
        }),
    );
}

/** setup → ingest, once every form has an exercise (`exam_form_empty` otherwise). The exam
 * code, variants and the list of exercises are locked from then on. */
export function startScans(id: number): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/start-scans", { params: { path: { exam_id: id } } }),
    );
}

/** ingest → setup, which unlocks the code, variants and exercises again. */
export function backToSetup(id: number): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/back-to-setup", { params: { path: { exam_id: id } } }),
    );
}

/** Remove variants with their exercises; with one left, it's a class exam again. */
export function deleteForms(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/forms/delete", { body: { ids } }));
}

/** What a TRACE exam file is called; the file chooser's `accept`. */
export const EXAM_FILE_ACCEPT: string = ".zip,application/zip";

/** Where the exam's TRACE exam file (`<exam code>.trace.zip`) is downloaded from. */
export function examFileUrl(id: number): string {
    return `/api/exams/${String(id)}/file`;
}

/** A new exam in setup in the course from a TRACE exam file (rubrics as drafts). */
export function importExamFile(courseId: number, file: File): Promise<Exam> {
    const data = new FormData();
    data.append("file", file);
    return send(
        api.POST("/api/courses/{course_id}/exam-file", {
            params: { path: { course_id: courseId } },
            body: data as never, // the generated type says `file: string` for the bytes
        }),
    );
}
