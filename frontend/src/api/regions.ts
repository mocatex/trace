import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** The regions of every form of an exam (each form's template, then the copies' own), and the
 * margin added when cutting. */
export type Regions = components["schemas"]["RegionsOut"];
/** Where an answer is on a copy's page, or a mask (hidden from the AI): the form's template
 * (`submission_id` null) or a copy's own, which replaces a template region for the copy
 * (`replaces_id`) or adds one. x, y, width and height are fractions of the page as shown,
 * from its top left. */
export type Region = components["schemas"]["RegionOut"];
/** A region as the editor sends it: `id` null for a new one; `replaces_id` only for a copy's
 * own. */
export type RegionInput = components["schemas"]["CopyRegionIn"];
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

/** A copy's own regions after a change ("only this copy"). 409 `copy_variant_unknown`,
 * `region_replacement_differs`, `regions_changed`. */
export function saveCopyRegions(copyId: number, regions: RegionInput[]): Promise<Regions> {
    return send(
        api.PUT("/api/copies/{copy_id}/regions", {
            params: { path: { copy_id: copyId } },
            body: { regions },
        }),
    );
}
