import { useEventListener } from "@vueuse/core";

/** Whether the drag carries files from the computer (not text, nor pages of the strip). */
export function draggingFiles(event: DragEvent): boolean {
    return event.dataTransfer?.types.includes("Files") ?? false;
}

/**
 * For the whole app (App.vue): a file dropped beside a drop area, or where there is none,
 * would make the browser open it and leave TRACE, losing what isn't saved. Drop areas take
 * their files before this runs (the event reaches the window last); the Scans page also
 * opens its upload dialog for a drop anywhere.
 */
export function useFileDropGuard(): void {
    for (const type of ["dragover", "drop"] as const) {
        useEventListener(window, type, (event: DragEvent) => {
            if (draggingFiles(event)) {
                event.preventDefault();
            }
        });
    }
}
