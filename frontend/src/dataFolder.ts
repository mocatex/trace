/**
 * Links that open TRACE's data folder in Finder, Explorer or the file manager. A page can't open
 * folders itself: a small helper on the computer answers trace:// links (launcher/ in the
 * project), and only for the folders named here.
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
