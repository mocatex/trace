import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import { useConfirm } from "@/composables/useConfirm";

/**
 * Copies that were graded and then changed after "Back to the scans" (their pages, their
 * variant, set aside, their upload deleted) lose their AI grades: the grades are about the copy
 * as it was. The backend refuses such a change (409 `copies_graded`, the copies' ids) unless
 * it's sent with `delete_grades`; this asks the teacher first.
 */
export interface GradeLoss {
    /** Asks whether the grades of these copies (their numbers, "Copy 3") may be deleted. */
    confirm: (numbers: readonly number[]) => Promise<boolean>;
    /**
     * Sends `request`; if the backend refuses because graded copies would change, asks, and on
     * yes sends it again with `deleteGrades`. Resolves undefined when the teacher keeps the
     * grades; other errors are thrown on. `numberOf` gives a copy's number from its id.
     */
    send: <T>(
        request: (deleteGrades: boolean) => Promise<T>,
        numberOf: (copyId: number) => number | undefined,
    ) => Promise<T | undefined>;
}

export function useGradeLoss(): GradeLoss {
    const { t, locale } = useI18n();
    const ask = useConfirm();

    async function confirm(numbers: readonly number[]): Promise<boolean> {
        const n: number = numbers.length;
        const copies: string = new Intl.ListFormat(locale.value, { type: "conjunction" }).format(
            numbers.map(String),
        );
        return ask({
            title: t("gradeLoss.title", { copies }, n),
            description: t("gradeLoss.description", n),
            confirmLabel: t("gradeLoss.confirm"),
        });
    }

    async function send<T>(
        request: (deleteGrades: boolean) => Promise<T>,
        numberOf: (copyId: number) => number | undefined,
    ): Promise<T | undefined> {
        try {
            return await request(false);
        } catch (error: unknown) {
            if (!(error instanceof ApiError) || error.code !== "copies_graded") {
                throw error;
            }
            const numbers: number[] = error.ids
                .map(numberOf)
                .filter((n): n is number => n !== undefined)
                .toSorted((a, b) => a - b);
            return (await confirm(numbers)) ? request(true) : undefined;
        }
    }

    return { confirm, send };
}
