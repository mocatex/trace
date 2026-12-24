import { useToast } from "@nuxt/ui/composables";
import { reactive } from "vue";
import { useI18n } from "vue-i18n";

import { useConfirm, type ConfirmOptions } from "@/composables/useConfirm";
import { errorMessage } from "@/i18n";

/** How long the Undo button stays (spec §4.12). */
export const UNDO_MS = 10_000;

/** The countdown bar: our own CSS animation (`trace-countdown` in main.css), instead of
 * Nuxt UI's bar, which is moved from JavaScript in steps and stuttered. */
export const COUNTDOWN = { progress: false, ui: { root: "trace-countdown" } } as const;

/** Rows waiting to be deleted, e.g. "module:3"; lists hide them. Shared by all pages, so a
 * row stays hidden when you leave a page and come back within the 10 seconds. */
const pending = reactive(new Set<string>());

export interface DeleteOptions {
    /** What is deleted, e.g. "module"; together with an id it marks a row as pending. */
    kind: string;
    ids: number[];
    confirm: ConfirmOptions;
    /** The toast text, e.g. "3 modules deleted". */
    done: string;
    /** The request that really deletes, sent only after the 10 seconds. */
    run: (ids: number[]) => Promise<void>;
    /** Called when the request is finished, e.g. to reload the list. */
    after: () => Promise<void>;
}

export interface ChangeOptions {
    /** The toast text, e.g. "2 classes archived". */
    done: string;
    /** The change, done right away. */
    run: () => Promise<void>;
    /** The opposite change, run by the Undo button. */
    undo: () => Promise<void>;
    /** Called after the change and after an undo, e.g. to reload the list. */
    after: () => Promise<void>;
}

export interface Undo {
    /** Whether the row is waiting to be deleted (and should be hidden). */
    isPending: (kind: string, id: number) => boolean;
    /** The rows without those waiting to be deleted: what a list shows. */
    withoutPending: <T extends { id: number }>(kind: string, rows: readonly T[]) => T[];
    /** Confirm → rows disappear → toast with Undo for 10 s → only then the request (when
     * the toast closes, so it waits while the toast is paused). */
    deleteLater: (options: DeleteOptions) => Promise<void>;
    /** A reversible change: done right away; Undo runs the opposite change. */
    changeNow: (options: ChangeOptions) => Promise<void>;
}

function isPending(kind: string, id: number): boolean {
    return pending.has(`${kind}:${String(id)}`);
}

export function useUndo(): Undo {
    const { t } = useI18n();
    const toast = useToast();
    const confirm = useConfirm();

    function showError(error: unknown): void {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    }

    async function deleteLater(options: DeleteOptions): Promise<void> {
        if (!(await confirm(options.confirm))) {
            return;
        }
        const keys: string[] = options.ids.map((id) => `${options.kind}:${String(id)}`);
        for (const key of keys) {
            pending.add(key);
        }
        let undone = false;
        let finished = false;
        async function finish(): Promise<void> {
            if (undone || finished) {
                return;
            }
            finished = true;
            try {
                await options.run(options.ids);
            } catch (error: unknown) {
                showError(error); // all or nothing: then nothing was deleted
            }
            try {
                await options.after();
            } catch (error: unknown) {
                showError(error);
            } finally {
                for (const key of keys) {
                    pending.delete(key); // after the reload, so deleted rows don't flash up
                }
            }
        }
        toast.add({
            title: options.done,
            icon: "i-lucide-trash-2",
            duration: UNDO_MS,
            ...COUNTDOWN,
            // The deletion happens when the toast closes: after the 10 s, which pause while the
            // mouse is on the toast or the window is in the background, or when it's dismissed.
            // Checked a moment later, so a click on Undo (which also closes it) counts first.
            "onUpdate:open": (open: boolean) => {
                if (!open) {
                    setTimeout(() => void finish(), 0);
                }
            },
            actions: [
                {
                    label: t("common.undo"),
                    icon: "i-lucide-undo-2",
                    color: "neutral",
                    variant: "outline",
                    onClick: () => {
                        undone = true;
                        for (const key of keys) {
                            pending.delete(key);
                        }
                    },
                },
            ],
        });
    }

    async function changeNow(options: ChangeOptions): Promise<void> {
        try {
            await options.run();
        } catch (error: unknown) {
            showError(error);
            await options.after();
            return;
        }
        await options.after();
        toast.add({
            title: options.done,
            icon: "i-lucide-check",
            duration: UNDO_MS,
            ...COUNTDOWN,
            actions: [
                {
                    label: t("common.undo"),
                    icon: "i-lucide-undo-2",
                    color: "neutral",
                    variant: "outline",
                    onClick: () => {
                        void (async () => {
                            try {
                                await options.undo();
                            } catch (error: unknown) {
                                showError(error);
                            }
                            await options.after();
                        })();
                    },
                },
            ],
        });
    }

    return {
        isPending,
        withoutPending: <T extends { id: number }>(kind: string, rows: readonly T[]): T[] =>
            rows.filter((row) => !isPending(kind, row.id)),
        deleteLater,
        changeNow,
    };
}
