import { useToast } from "@nuxt/ui/composables";
import { computed, ref, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import { COUNTDOWN, UNDO_MS } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";

/** How a toast after a change looks: "undoable" with an Undo button for 10 seconds; "note" a
 * short note without one (the change is saved, Cmd+Z still undoes it); "undone" after Undo. */
export type ChangeToast = "undoable" | "note" | "undone";

export interface EditQueue<T> {
    /** Runs `step` once the changes before it are done: each works on what the last left. */
    enqueue: (step: () => Promise<void>) => void;
    /** The changes that can be undone, the last one last. */
    history: Ref<T[]>;
    canUndo: Readonly<Ref<boolean>>;
    /** One toast at a time: a new one replaces the last. */
    notify: (title: string, kind: ChangeToast) => void;
    /** A save failed: a warning when the data changed meanwhile (its `code`; Undo can't go
     * back past that), else the error. The caller reloads. */
    failed: (error: unknown, outdated: { code: string; title: string }) => void;
}

/**
 * Changes saved one after another, each of which can be undone: the page strip and the region
 * editor. `undo` is what the toast's Undo button does.
 */
export function useEditQueue<T>(undo: () => void): EditQueue<T> {
    const { t } = useI18n();
    const toast = useToast();
    const history = ref<T[]>([]) as Ref<T[]>;
    let queue: Promise<void> = Promise.resolve();
    let lastToast: string | number | undefined;

    function notify(title: string, kind: ChangeToast): void {
        if (lastToast !== undefined) {
            toast.remove(lastToast);
        }
        const undoable: boolean = kind === "undoable";
        lastToast = toast.add({
            title,
            icon: kind === "undone" ? "i-lucide-undo-2" : "i-lucide-check",
            duration: undoable ? UNDO_MS : kind === "note" ? 2500 : 4000,
            ...(undoable ? COUNTDOWN : {}),
            actions: undoable
                ? [
                      {
                          label: t("common.undo"),
                          icon: "i-lucide-undo-2",
                          color: "neutral",
                          variant: "outline",
                          onClick: () => {
                              undo();
                          },
                      },
                  ]
                : [],
        }).id;
    }

    function failed(error: unknown, outdated: { code: string; title: string }): void {
        const meanwhile: boolean = error instanceof ApiError && error.code === outdated.code;
        toast.add({
            title: meanwhile ? outdated.title : errorMessage(error),
            color: meanwhile ? "warning" : "error",
            icon: "i-lucide-circle-alert",
        });
        if (meanwhile) {
            history.value = [];
        }
    }

    return {
        enqueue: (step) => {
            queue = queue.then(step);
        },
        history,
        canUndo: computed<boolean>(() => history.value.length > 0),
        notify,
        failed,
    };
}
