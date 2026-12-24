import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** The template regions of every form of an exam, and the margin added when cutting. */
export type Regions = components["schemas"]["RegionsOut"];
/** A template region: where an answer is on a copy's page, or a mask (hidden from the AI).
 * x, y, width and height are fractions of the page as shown, from its top left. */
export type Region = components["schemas"]["RegionOut"];
/** A region as the editor sends it: `id` null for a new one. */
export type RegionInput = components["schemas"]["RegionIn"];
export type RegionKind = Region["kind"];

export function fetchRegions(examId: number): Promise<Regions> {
    return send(api.GET("/api/exams/{exam_id}/regions", { params: { path: { exam_id: examId } } }));
}

/** The form's whole template after a change; regions with an id keep it. Undo sends the
 * regions from before. 409 `regions_changed`: a region was deleted meanwhile. */
export function saveTemplate(formId: number, regions: RegionInput[]): Promise<Regions> {
    return send(
        api.PUT("/api/forms/{form_id}/regions", {
            params: { path: { form_id: formId } },
            body: { regions },
        }),
    );
}
