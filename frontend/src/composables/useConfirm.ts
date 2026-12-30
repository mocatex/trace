import { useOverlay } from "@nuxt/ui/composables";

import ConfirmModal from "@/components/ConfirmModal.vue";

export interface ConfirmOptions {
    title: string;
    description: string;
    /** What it is about, a line each, above the description. */
    items?: string[];
    /** The label of the red button, e.g. "Remove 3 students". */
    confirmLabel: string;
    /** The label of the "no" button, if "Cancel" would be confusing. */
    cancelLabel?: string;
}

/** Ask a yes/no question in a dialog: `if (await confirm({ ... })) { ... }`.
 * Closing the dialog (Esc, click outside, ×) counts as no. */
export function useConfirm(): (options: ConfirmOptions) => Promise<boolean> {
    const overlay = useOverlay();
    return async (options: ConfirmOptions): Promise<boolean> => {
        const modal = overlay.create(ConfirmModal, { destroyOnClose: true });
        return (await modal.open(options).result) === true;
    };
}
