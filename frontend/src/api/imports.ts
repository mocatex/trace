import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** An AI import of exercises: its files, both passes (jobs) and its notes on the whole exam. */
export type ExamImport = components["schemas"]["ImportOut"];
export type ImportNote = components["schemas"]["ImportNoteOut"];

/** What the import reads, as the file chooser's `accept`. */
export const IMPORT_ACCEPT: string =
    ".pdf,.png,.jpg,.jpeg,.webp,.tex,.md,.txt,.docx,application/pdf,image/png,image/jpeg,image/webp";

/** Starts reading `files` (blank exam material) into the form; only in setup. */
export function startImport(formId: number, files: File[]): Promise<ExamImport> {
    const data = new FormData();
    for (const file of files) {
        data.append("files", file);
    }
    return send(
        api.POST("/api/forms/{form_id}/imports", {
            params: { path: { form_id: formId } },
            body: data as never, // the generated type says `files: string[]` for the bytes
        }),
    );
}

/** The form's imports, newest first. */
export function fetchImports(formId: number): Promise<ExamImport[]> {
    return send(api.GET("/api/forms/{form_id}/imports", { params: { path: { form_id: formId } } }));
}

export function fetchImport(id: number): Promise<ExamImport> {
    return send(api.GET("/api/imports/{import_id}", { params: { path: { import_id: id } } }));
}

/** The import with its files and the exercises it created. */
export function removeImport(id: number): Promise<void> {
    return sendVoid(
        api.DELETE("/api/imports/{import_id}", { params: { path: { import_id: id } } }),
    );
}

/** Pass 2 again for the exercises whose rubric draft failed. */
export function redoDrafts(id: number): Promise<ExamImport> {
    return send(
        api.POST("/api/imports/{import_id}/drafts", { params: { path: { import_id: id } } }),
    );
}
