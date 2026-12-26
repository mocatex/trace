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
/** The whole page strip as arranged by hand (see stripEdits.ts). */
export type StripIn = components["schemas"]["StripIn"];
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
    /** With fewer pages than before: delete the regions on the pages after them (the teacher
     * agreed; see useFewerPages). */
    dropRegions?: boolean;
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
    if (input.dropRegions === true) {
        data.append("drop_regions", "true");
    }
    return send(
        api.POST("/api/exams/{exam_id}/uploads", {
            params: { path: { exam_id: examId } },
            body: data as never, // the generated type says `files: string[]` for the bytes
        }),
    );
}

/** Stacks that were split by the page count are split again, unless changed by hand. 409
 * `pages_per_copy_regions` when template regions lie after the new count, unless
 * `dropRegions` (see useFewerPages). */
export function setPagesPerCopy(
    examId: number,
    pagesPerCopy: number,
    dropRegions = false,
    deleteGrades = false,
): Promise<Scans> {
    return send(
        api.PUT("/api/exams/{exam_id}/pages-per-copy", {
            params: { path: { exam_id: examId } },
            body: {
                pages_per_copy: pagesPerCopy,
                drop_regions: dropRegions,
                delete_grades: deleteGrades,
            },
        }),
    );
}

/** With their pages and files; copies left without pages go too. 409 `copies_graded`
 * unless `deleteGrades`. */
export function deleteUploads(ids: number[], deleteGrades = false): Promise<void> {
    return sendVoid(
        api.POST("/api/uploads/delete", { body: { ids, delete_grades: deleteGrades } }),
    );
}

/** The strip after a change by hand (turn, cut, join, move, set aside, bring back); Undo
 * sends the strip from before. 409 `strip_changed`: an upload came or went meanwhile. */
export function arrangeStrip(examId: number, strip: StripIn): Promise<Scans> {
    return send(
        api.PUT("/api/exams/{exam_id}/strip", {
            params: { path: { exam_id: examId } },
            body: strip,
        }),
    );
}

/** The teacher looked at the pages TRACE turned: they aren't pointed out any more. */
export function checkTurnedPages(examId: number): Promise<Scans> {
    return send(
        api.POST("/api/exams/{exam_id}/turned-pages-checked", {
            params: { path: { exam_id: examId } },
        }),
    );
}
