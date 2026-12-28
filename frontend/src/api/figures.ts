import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { Exercise } from "./exercises";
import type { components } from "./schema";

/** A picture an exercise's texts show, placed as `![…](figure:<name>)`. */
export type Figure = components["schemas"]["FigureOut"];
export type FigureAdded = components["schemas"]["FigureAddedOut"];

/** What a file chooser offers: the formats the AI reads. */
export const PICTURE_TYPES = "image/png,image/jpeg,image/webp";

/** "upload": chosen or dropped (named after the file); "pasted": from the clipboard (fig-1, …). */
export type PictureOrigin = "upload" | "pasted";

/** The picture as a form upload; the browser sets the boundary. */
function form(fields: Record<string, string | File>): never {
    const data = new FormData();
    for (const [key, value] of Object.entries(fields)) {
        data.append(key, value);
    }
    return data as never; // the generated type says `file: string` for the bytes
}

export function addFigure(
    exerciseId: number,
    file: File,
    origin: PictureOrigin,
): Promise<FigureAdded> {
    return send(
        api.POST("/api/exercises/{exercise_id}/figures", {
            params: { path: { exercise_id: exerciseId } },
            body: form({ file, origin }),
        }),
    );
}

/** Task and sample solution follow the new name. */
export function renameFigure(id: number, name: string): Promise<Exercise> {
    return send(
        api.PUT("/api/figures/{figure_id}", {
            params: { path: { figure_id: id } },
            body: { name },
        }),
    );
}

/** A new picture under the same name. */
export function replaceFigurePicture(id: number, file: File): Promise<Exercise> {
    return send(
        api.PUT("/api/figures/{figure_id}/picture", {
            params: { path: { figure_id: id } },
            body: form({ file }),
        }),
    );
}

export function deleteFigures(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/figures/delete", { body: { ids } }));
}

/** Where an imported figure was cut from: a page of its import and the area there. */
export type FigureSource = components["schemas"]["FigureSourceOut"];
export type PageArea = components["schemas"]["AreaInOut"];

/** What to cut a figure again from: a page of its import and the area drawn there. */
export interface FigureCut {
    page: number;
    area: PageArea;
}

export function fetchFigureSource(id: number): Promise<FigureSource> {
    return send(
        api.GET("/api/figures/{figure_id}/source", { params: { path: { figure_id: id } } }),
    );
}

/** A page of the figure's import, as a picture to draw on. */
export function figureSourcePageUrl(id: number, page: number): string {
    return `/api/figures/${String(id)}/source/pages/${String(page)}`;
}

/** Cut the figure again from `page` as drawn (its white margins trimmed); same name. */
export function recutFigure(id: number, page: number, area: PageArea): Promise<Exercise> {
    return send(
        api.PUT("/api/figures/{figure_id}/source", {
            params: { path: { figure_id: id } },
            body: { page, area },
        }),
    );
}
