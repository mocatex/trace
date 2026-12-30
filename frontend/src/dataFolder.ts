/**
 * Links that open TRACE's data folder in Finder, Explorer or the file manager, move it, or update
 * TRACE. A page can't do that itself: a small helper on the computer answers trace://
 * links (launcher/ in the project), and only these.
 */
import type { DataFolder } from "@/api/health";

/** The kind of computer the page is open on, for instructions. */
export function thisComputer(agent: string = navigator.userAgent): DataFolder["system"] {
    if (agent.includes("Windows")) {
        return "windows";
    }
    return agent.includes("Mac") ? "mac" : "linux";
}

/** The scans of an exam (by its code), or without one the whole data folder. */
export function folderLink(folder: DataFolder, examCode?: string): string {
    const root = `trace://open/${folder.key}`;
    return examCode === undefined ? root : `${root}/scans/${examCode}`;
}

/** Starts the update TRACE has been asked for (`requestUpdate`); it names no version. */
export function updateLink(folder: DataFolder): string {
    return `trace://update/${folder.key}`;
}

/** Moves the data folder; the computer asks for the new one. Only in a release (`can_update`). */
export function moveLink(folder: DataFolder): string {
    return `trace://move/${folder.key}`;
}
