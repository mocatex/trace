import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** The student reports of an exam: the message in all of them, and a line per copy. */
export type Reports = components["schemas"]["ReportsOut"];
export type ReportCopy = components["schemas"]["ReportCopyOut"];

export function fetchReports(examId: number): Promise<Reports> {
    return send(api.GET("/api/exams/{exam_id}/reports", { params: { path: { exam_id: examId } } }));
}

/** The teacher's own texts in every report. */
export type ReportTexts = components["schemas"]["ReportTextsIn"];

/** An empty message: none; an empty `hand_in`: the default text comes back. */
export function setReportTexts(examId: number, texts: ReportTexts): Promise<Reports> {
    return send(
        api.PUT("/api/exams/{exam_id}/report-texts", {
            params: { path: { exam_id: examId } },
            body: texts,
        }),
    );
}

/** A copy's report as a page of its own, as it would be now. */
export function reportUrl(copyId: number): string {
    return `/api/copies/${String(copyId)}/report`;
}
