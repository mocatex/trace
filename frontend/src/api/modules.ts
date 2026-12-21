import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

export type ModuleSummary = components["schemas"]["ModuleSummaryOut"];
export type Module = components["schemas"]["ModuleOut"];
export type ModuleInput = components["schemas"]["ModuleIn"];

/** Sorted by code, each with the number of courses using it. */
export function fetchModules(): Promise<ModuleSummary[]> {
    return send(api.GET("/api/modules"));
}

export function createModule(module: ModuleInput): Promise<Module> {
    return send(api.POST("/api/modules", { body: module }));
}

export function editModule(id: number, module: ModuleInput): Promise<Module> {
    return send(
        api.PUT("/api/modules/{module_id}", { params: { path: { module_id: id } }, body: module }),
    );
}

/** All or none: refused (`module_in_use`) if a course uses any of them. */
export function deleteModules(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/modules/delete", { body: { ids } }));
}
