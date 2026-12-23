import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** Everything the Scans step shows: uploads, copies, pages (strip order), warnings. */
export type Scans = components["schemas"]["ScansOut"];
export type ScanUpload = components["schemas"]["UploadOut"];
/** One page of an upload; `copy_id` null: set aside (or not split into copies yet). */
export type ScanPage = components["schemas"]["PageOut"];
/** One student's copy: its pages in order. */
export type ScanCopy = components["schemas"]["CopyOut"];
export type ScanWarning = components["schemas"]["ScanWarningOut"];
export type UploadKind = ScanUpload["kind"];

/** What the file chooser offers. */
export const PDF_TYPE = "application/pdf";

export function fetchScans(examId: number): Promise<Scans> {
    return send(api.GET("/api/exams/{exam_id}/scans", { params: { path: { exam_id: examId } } }));
}

export interface UploadInput {
    files: File[];
    kind: UploadKind;
    /** The variant; null: a mixed stack (or the only form of a class exam). */
    formId: number | null;
    /** Required at the exam's first upload; null afterwards. */
    pagesPerCopy: number | null;
}

/** Each file becomes an upload; one job renders them and splits them into copies. */
export function uploadScans(examId: number, input: UploadInput): Promise<Scans> {
    const data = new FormData();
    for (const file of input.files) {
        data.append("files", file);
    }
    data.append("kind", input.kind);
    if (input.formId !== null) {
        data.append("form_id", String(input.formId));
    }
    if (input.pagesPerCopy !== null) {
        data.append("pages_per_copy", String(input.pagesPerCopy));
    }
    return send(
        api.POST("/api/exams/{exam_id}/uploads", {
            params: { path: { exam_id: examId } },
            body: data as never, // the generated type says `files: string[]` for the bytes
        }),
    );
}

/** Stacks that were split by the page count are split again. */
export function setPagesPerCopy(examId: number, pagesPerCopy: number): Promise<Scans> {
    return send(
        api.PUT("/api/exams/{exam_id}/pages-per-copy", {
            params: { path: { exam_id: examId } },
            body: { pages_per_copy: pagesPerCopy },
        }),
    );
}

/** With their pages and files; copies left without pages go too. */
export function deleteUploads(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/uploads/delete", { body: { ids } }));
}
