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

/** Fixes the results and makes everyone's report. `deadline`: the last day to contest, as
 * "2027-01-15"; null: not known yet. */
export function releaseExam(examId: number, deadline: string | null): Promise<Reports> {
    return send(
        api.POST("/api/exams/{exam_id}/release", {
            params: { path: { exam_id: examId } },
            body: { deadline },
        }),
    );
}

/** Back to the review, with the last release; only while none of its reports is ticked as sent. */
export function takeReleaseBack(examId: number): Promise<Reports> {
    return send(
        api.DELETE("/api/exams/{exam_id}/release", { params: { path: { exam_id: examId } } }),
    );
}

/** The class's reports are release 1; those of late exams come with later ones. */
export type Release = Reports["releases"][number];

export function setDeadline(
    examId: number,
    release: number,
    deadline: string | null,
): Promise<Reports> {
    return send(
        api.PUT("/api/exams/{exam_id}/releases/{number}/deadline", {
            params: { path: { exam_id: examId, number: release } },
            body: { deadline },
        }),
    );
}

export function setReportSent(copyId: number, sent: boolean): Promise<Reports> {
    return send(
        api.PUT("/api/copies/{copy_id}/report/sent", {
            params: { path: { copy_id: copyId } },
            body: { sent },
        }),
    );
}

export function setAllReportsSent(examId: number, sent: boolean): Promise<Reports> {
    return send(
        api.PUT("/api/exams/{exam_id}/reports/sent", {
            params: { path: { exam_id: examId } },
            body: { sent },
        }),
    );
}

/** A copy's report as a page of its own: as the student gets it, or a preview before that. */
export function reportUrl(copyId: number): string {
    return `/api/copies/${String(copyId)}/report`;
}

/** The file to send. */
export function reportFileUrl(copyId: number): string {
    return `${reportUrl(copyId)}?download=true`;
}

export function reportsZipUrl(examId: number): string {
    return `/api/exams/${String(examId)}/reports.zip`;
}
