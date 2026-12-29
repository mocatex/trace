import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** An exercise a student contests; without points: it's graded again without the old ones. */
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

/** The exercise isn't contested any more. */
export function removeVeto(itemId: number): Promise<Vetoes> {
    return send(api.DELETE("/api/vetoes/{item_id}", { params: { path: { item_id: itemId } } }));
}
