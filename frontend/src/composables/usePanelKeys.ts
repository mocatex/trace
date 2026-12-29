/**
 * The answer panel's keys: ← and → go on, S shows the exercise; in the review Enter, E, G, P and
 * Z decide. While a form is open only Escape and ⌘/Ctrl + Enter count, the rest is typing.
 */
import { useEventListener } from "@vueuse/core";

import { FORM_ID } from "@/components/answer/panelForm";
import type { OpenForm } from "@/composables/useReviewing";

/** Which keys count now: a form's, all of the review's, or only those to look around. */
export type KeyMode = "form" | "review" | "look";

const FORM_KEYS: Readonly<Record<string, OpenForm>> = { e: "own", g: "regrade", p: "points" };

function isOn(event: KeyboardEvent, selector: string): boolean {
    return event.target instanceof HTMLElement && event.target.matches(selector);
}

export function usePanelKeys(
    /** undefined: the panel is closed. */
    mode: () => KeyMode | undefined,
    actions: {
        closeForm: () => void;
        go: (step: number) => void;
        toggleAside: () => void;
        main: () => void;
        openForm: (which: OpenForm) => void;
        takeBack: () => void;
    },
): void {
    useEventListener(document, "keydown", (event: KeyboardEvent) => {
        const now: KeyMode | undefined = mode();
        if (now && (now === "form" ? formKey(event) : panelKey(event, now))) {
            event.preventDefault();
        }
    });

    /** Whether it was one of a form's keys. */
    function formKey(event: KeyboardEvent): boolean {
        if (event.key === "Escape") {
            actions.closeForm();
            return true;
        }
        if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && !event.repeat) {
            const shown = document.getElementById(FORM_ID);
            if (shown instanceof HTMLFormElement) {
                shown.requestSubmit();
            }
            return true;
        }
        return false;
    }

    /** Whether it was one of the panel's keys. In a text field they are just typed. */
    function panelKey(event: KeyboardEvent, now: KeyMode): boolean {
        if (event.metaKey || event.ctrlKey || event.altKey || isOn(event, "input, textarea")) {
            return false;
        }
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            actions.go(event.key === "ArrowLeft" ? -1 : 1);
            return true;
        }
        const key: string = event.key.toLowerCase();
        if (event.repeat) {
            return false;
        }
        if (key === "s") {
            actions.toggleAside();
            return true;
        }
        if (now !== "review") {
            return false;
        }
        const form: OpenForm | undefined = FORM_KEYS[key];
        if (form) {
            actions.openForm(form);
        } else if (key === "z") {
            actions.takeBack();
        } else if (key === "enter" && !isOn(event, "button, a")) {
            actions.main(); // on a button, Enter presses that button
        } else {
            return false;
        }
        return true;
    }
}
