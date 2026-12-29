import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** A finished exam: everyone's final result, and who didn't write it. Empty before that. */
export type Final = components["schemas"]["FinalOut"];
export type FinalCopy = components["schemas"]["FinalCopyOut"];

const ofExam = (examId: number) => ({ params: { path: { exam_id: examId } } });

export function fetchFinal(examId: number): Promise<Final> {
    return send(api.GET("/api/exams/{exam_id}/final", ofExam(examId)));
}

/** Makes the final reports; the exam is read-only from then on. */
export function finishExam(examId: number): Promise<Final> {
    return send(api.POST("/api/exams/{exam_id}/final", ofExam(examId)));
}

/** Back to the contested exercises; the final reports are deleted. */
export function reopenExam(examId: number): Promise<Final> {
    return send(api.DELETE("/api/exams/{exam_id}/final", ofExam(examId)));
}

export function setFinalSent(copyId: number, sent: boolean): Promise<Final> {
    return send(
        api.PUT("/api/copies/{copy_id}/final-report/sent", {
            params: { path: { copy_id: copyId } },
            body: { sent },
        }),
    );
}

/** Of everyone who contested something. */
export function setContestedSent(examId: number, sent: boolean): Promise<Final> {
    return send(
        api.PUT("/api/exams/{exam_id}/final-reports/sent", { ...ofExam(examId), body: { sent } }),
    );
}

export function finalReportUrl(copyId: number): string {
    return `/api/copies/${String(copyId)}/final-report`;
}

export function finalReportsZipUrl(examId: number): string {
    return `/api/exams/${String(examId)}/final-reports.zip`;
}
