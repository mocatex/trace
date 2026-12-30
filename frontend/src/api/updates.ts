import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** TRACE's version, what's new in it, and newer versions. */
export type Updates = components["schemas"]["UpdatesOut"];
/** What's new in one version, as HTML from the backend's Markdown renderer. */
export type VersionNotes = components["schemas"]["NotesOut"];

export function fetchUpdates(): Promise<Updates> {
    return send(api.GET("/api/updates"));
}

/** Whether TRACE asks once a day for newer versions. */
export function saveUpdateCheck(enabled: boolean): Promise<Updates> {
    return send(api.PUT("/api/updates", { body: { enabled } }));
}

export function checkForUpdates(): Promise<Updates> {
    return send(api.POST("/api/updates/check"));
}

/** Names the version for the trace://update link, which is opened right after. */
export function requestUpdate(): Promise<void> {
    return sendVoid(api.POST("/api/updates/request"));
}
