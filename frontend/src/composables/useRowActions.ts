import type { DropdownMenuItem } from "@nuxt/ui";
import { useI18n } from "vue-i18n";

interface RowAction {
    /** How many rows are selected. */
    n: number;
    disabled?: boolean;
    run: () => Promise<void>;
}

export interface RowActions {
    /** "Archive", or "Unarchive" for rows that are archived. */
    archiveItem: (action: RowAction & { archived: boolean }) => DropdownMenuItem;
    /** "Delete", or `label`, e.g. to say why it's disabled. */
    deleteItem: (action: RowAction & { label?: string }) => DropdownMenuItem;
}

/** The entries every list's menu ends with. */
export function useRowActions(): RowActions {
    const { t } = useI18n();

    function archiveItem({ n, disabled, run, archived }: RowAction & { archived: boolean }) {
        const key = archived ? "common.unarchive" : "common.archive";
        return {
            label: n === 1 ? t(key) : t(`${key}N`, { n }),
            icon: archived ? "i-lucide-archive-restore" : "i-lucide-archive",
            disabled,
            onSelect: () => void run(),
        };
    }

    function deleteItem({ n, disabled, run, label }: RowAction & { label?: string }) {
        return {
            label: label ?? (n === 1 ? t("common.delete") : t("common.deleteN", { n })),
            icon: "i-lucide-trash-2",
            color: "error" as const,
            disabled,
            onSelect: () => void run(),
        };
    }

    return { archiveItem, deleteItem };
}
