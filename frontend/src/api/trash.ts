import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

export type TrashEntry = components["schemas"]["TrashEntryOut"];

/** Deleted classes and exams, the latest first. */
export function fetchTrash(): Promise<TrashEntry[]> {
    return send(api.GET("/api/trash"));
}

/** All or none (`class_in_trash` for an exam whose class isn't restored with it). */
export function restoreFromTrash(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/trash/restore", { body: { ids } }));
}

/** Files, grades and history: nothing can bring them back. */
export function deleteForGood(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/trash/delete", { body: { ids } }));
}
