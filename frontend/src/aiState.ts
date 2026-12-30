import type { Ai } from "@/api/ai";

/** Whether the provider can work here: not while Claude Code is still being downloaded. */
export function isInstalled(ai: Ai): boolean {
    const kind = ai.issue?.kind;
    return ai.available && kind !== "downloading" && kind !== "download_failed";
}
