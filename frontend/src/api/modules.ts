import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

export type ModuleSummary = components["schemas"]["ModuleSummaryOut"];
export type Module = components["schemas"]["ModuleOut"];
export type ModuleInput = components["schemas"]["ModuleIn"];

/** The backend's rule for codes: they end up in exam codes and file names. */
export const MODULE_CODE_PATTERN = /^[A-Za-z0-9._-]{1,20}$/;

/** The active modules, or with `archived` the archived ones; sorted by code, each with
 * the number of courses using it. */
export function fetchModules(archived: boolean): Promise<ModuleSummary[]> {
    return send(api.GET("/api/modules", { params: { query: { archived } } }));
}

export function fetchModule(id: number): Promise<Module> {
    return send(api.GET("/api/modules/{module_id}", { params: { path: { module_id: id } } }));
}

export function createModule(module: ModuleInput): Promise<Module> {
    return send(api.POST("/api/modules", { body: module }));
}

export function editModule(id: number, module: ModuleInput): Promise<Module> {
    return send(
        api.PUT("/api/modules/{module_id}", { params: { path: { module_id: id } }, body: module }),
    );
}

/** Archived modules are read-only and can't be chosen for new courses. */
export function archiveModules(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/modules/archive", { body: { ids } }));
}

export function unarchiveModules(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/modules/unarchive", { body: { ids } }));
}

/** All or none: refused (`module_in_use`) if a course uses any of them. */
export function deleteModules(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/modules/delete", { body: { ids } }));
}
