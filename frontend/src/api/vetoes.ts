import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** An exercise a student contests; the old points come only once it's compared. */
export type VetoItem = components["schemas"]["VetoItemOut"];
export type Vetoes = components["schemas"]["VetoesOut"];

/** What a student handed in, as text. */
export type VetoText = components["schemas"]["VetoTextIn"];
export type VetoImport = components["schemas"]["VetoImportOut"];
export type ImportResult = VetoImport["results"][number];

export function fetchVetoes(examId: number): Promise<Vetoes> {
    return send(api.GET("/api/exams/{exam_id}/vetoes", { params: { path: { exam_id: examId } } }));
}

/** One result per file, in their order. A late one changes nothing until it's sent again with
 * `accept_late`. */
export function importVetoes(examId: number, files: VetoText[]): Promise<VetoImport> {
    return send(
        api.POST("/api/exams/{exam_id}/vetoes", {
            params: { path: { exam_id: examId } },
            body: { files },
        }),
    );
}

/** A contested answer to grade again: nothing of its old result. */
export type VetoAnswer = components["schemas"]["VetoAnswerOut"];

export function fetchVeto(itemId: number): Promise<VetoAnswer> {
    return send(api.GET("/api/vetoes/{item_id}", { params: { path: { item_id: itemId } } }));
}

/** New points for a contested answer; again: a correction, until the old ones are shown. */
export function regradeVeto(
    itemId: number,
    grade: components["schemas"]["VetoGradeIn"],
): Promise<Vetoes> {
    return send(
        api.POST("/api/vetoes/{item_id}/grade", {
            params: { path: { item_id: itemId } },
            body: grade,
        }),
    );
}

/** Shows the old points beside the new ones, which count and are fixed from then on. */
export function compareVetoes(examId: number): Promise<Vetoes> {
    return send(
        api.POST("/api/exams/{exam_id}/vetoes/compare", { params: { path: { exam_id: examId } } }),
    );
}

/** The exercise isn't contested any more. */
export function removeVeto(itemId: number): Promise<Vetoes> {
    return send(api.DELETE("/api/vetoes/{item_id}", { params: { path: { item_id: itemId } } }));
}
