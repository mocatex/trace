import { api } from "./client";
import type { components } from "./schema";

export type Health = components["schemas"]["Health"];
export type DataFolder = components["schemas"]["DataFolder"];

/** The backend's health, or `null` if it cannot be reached. */
export async function fetchHealth(): Promise<Health | null> {
    try {
        const { data } = await api.GET("/api/health");
        return data ?? null;
    } catch {
        return null; // fetch throws when nothing is listening at all
    }
}
