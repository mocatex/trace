import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

export type ClassSummary = components["schemas"]["ClassSummaryOut"];
export type SchoolClass = components["schemas"]["ClassOut"];

/** The active classes, or with `archived` the archived ones; sorted by name. */
export function fetchClasses(archived: boolean): Promise<ClassSummary[]> {
    return send(api.GET("/api/classes", { params: { query: { archived } } }));
}

export function fetchClass(id: number): Promise<SchoolClass> {
    return send(api.GET("/api/classes/{class_id}", { params: { path: { class_id: id } } }));
}

export function createClass(name: string): Promise<SchoolClass> {
    return send(api.POST("/api/classes", { body: { name } }));
}

export function renameClass(id: number, name: string): Promise<SchoolClass> {
    return send(
        api.PUT("/api/classes/{class_id}", { params: { path: { class_id: id } }, body: { name } }),
    );
}

/** To the trash, with students, courses and exams; all or none (`exam_busy` while TRACE is
 * working on one of the exams). */
export function deleteClasses(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/classes/delete", { body: { ids } }));
}

export function archiveClasses(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/classes/archive", { body: { ids } }));
}

export function unarchiveClasses(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/classes/unarchive", { body: { ids } }));
}
