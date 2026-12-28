import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** The teacher's own points of one student in an evaluation exam, by exercise id. */
export type StudentPoints = components["schemas"]["StudentPointsOut"];
/** What an uploaded points file says, each row matched to a student; nothing saved yet. */
export type PointsFile = components["schemas"]["PointsFileOut"];
export type PointsFileRow = components["schemas"]["FileRowOut"];
export type PointsFileProblem = components["schemas"]["FileProblemOut"];

/** The AI's grades next to the teacher's points: per exercise, overall, per student, and every
 * compared answer. */
export type Evaluation = components["schemas"]["EvaluationOut"];
export type EvaluationMetrics = components["schemas"]["MetricsOut"];
export type ComparedAnswer = components["schemas"]["ComparedAnswerOut"];
export type StudentMarks = components["schemas"]["StudentMarksOut"];

/** The file chooser's `accept` for a points file. */
export const POINTS_FILE_ACCEPT: string = ".csv,.txt,text/csv,text/plain";

/** Where the CSV file to fill in is downloaded from (the class, the exercises, any points). */
export function pointsTemplateUrl(examId: number): string {
    return `/api/exams/${String(examId)}/reference-points/template`;
}

export function fetchReferencePoints(examId: number): Promise<StudentPoints[]> {
    return send(
        api.GET("/api/exams/{exam_id}/reference-points", {
            params: { path: { exam_id: examId } },
        }),
    );
}

/** Reads a filled-in points file; saves nothing. */
export function readPointsFile(examId: number, file: File): Promise<PointsFile> {
    const data = new FormData();
    data.append("file", file);
    return send(
        api.POST("/api/exams/{exam_id}/reference-points/file", {
            params: { path: { exam_id: examId } },
            body: data as never, // the generated type says `file: string` for the bytes
        }),
    );
}

/** Replaces all of the exam's points. */
export function saveReferencePoints(
    examId: number,
    students: { student_id: number; points: Record<string, number> }[],
): Promise<StudentPoints[]> {
    return send(
        api.PUT("/api/exams/{exam_id}/reference-points", {
            params: { path: { exam_id: examId } },
            body: { students },
        }),
    );
}

export function deleteReferencePoints(examId: number): Promise<void> {
    return sendVoid(
        api.DELETE("/api/exams/{exam_id}/reference-points", {
            params: { path: { exam_id: examId } },
        }),
    );
}

export function fetchEvaluation(examId: number): Promise<Evaluation> {
    return send(
        api.GET("/api/exams/{exam_id}/evaluation", { params: { path: { exam_id: examId } } }),
    );
}
