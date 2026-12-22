import { useToast } from "@nuxt/ui/composables";
import { useEventListener } from "@vueuse/core";
import { nextTick, watch } from "vue";

/**
 * Two fixes around Nuxt UI's toasts; call once, in App.vue.
 *
 * 1. A toast pauses its countdown while the mouse is on the toasts. If a toast closes under a
 *    resting mouse (e.g. after a click on Undo), the toast library (Reka UI) never sees the
 *    mouse leave and stays paused: the next toast doesn't count down and shows no bar until
 *    the mouse passes over it. So when a toast appears and neither the mouse nor the keyboard
 *    focus is on the toasts, we tell the library that the mouse has left.
 * 2. The Undo toasts' countdown bar is a CSS animation (`trace-countdown` in main.css). It
 *    pauses on `:hover` and `:focus-within`; for "window in the background" it needs the class
 *    `trace-window-inactive`, set here, like the library pauses on the window's blur.
 */
export function useToastFixes(): void {
    const { toasts } = useToast();
    watch(
        () => toasts.value.length,
        async (count: number, before: number) => {
            if (count > before) {
                await nextTick(); // the new toast is on the page
                requestAnimationFrame(releaseStalePause);
            }
        },
    );

    const root: HTMLElement = document.documentElement;
    useEventListener(window, "blur", () => {
        root.classList.add("trace-window-inactive");
    });
    useEventListener(window, "focus", () => {
        root.classList.remove("trace-window-inactive");
    });
}

function releaseStalePause(): void {
    const viewport = document.querySelector<HTMLElement>('[data-slot="viewport"]');
    if (!viewport || !document.hasFocus()) {
        return; // window in the background: paused on purpose
    }
    const mouseOnToasts: boolean = viewport.matches(":hover");
    const focusInToasts: boolean = viewport.contains(document.activeElement);
    if (!mouseOnToasts && !focusInToasts) {
        viewport.dispatchEvent(new PointerEvent("pointerleave"));
    }
}
