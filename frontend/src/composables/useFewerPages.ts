import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import { useConfirm } from "@/composables/useConfirm";

/**
 * A change of the page count (the Scans step, or an upload after all were deleted) that may
 * leave template regions on no page: the backend refuses it (409 `pages_per_copy_regions`,
 * the regions' ids). This asks the teacher, and if they agree sends it again, deleting them.
 * Resolves undefined when they decline; other errors are thrown on.
 */
export function useFewerPages(): <T>(
    pagesPerCopy: number,
    request: (dropRegions: boolean) => Promise<T>,
) => Promise<T | undefined> {
    const { t } = useI18n();
    const confirm = useConfirm();
    return async <T>(
        pagesPerCopy: number,
        request: (dropRegions: boolean) => Promise<T>,
    ): Promise<T | undefined> => {
        try {
            return await request(false);
        } catch (error: unknown) {
            if (!(error instanceof ApiError) || error.code !== "pages_per_copy_regions") {
                throw error;
            }
            const n: number = error.ids.length;
            const agreed: boolean = await confirm({
                title: t("scans.fewerPages.title", { per: pagesPerCopy }),
                description: t("scans.fewerPages.description", { n, per: pagesPerCopy }, n),
                confirmLabel: t("scans.fewerPages.confirm"),
            });
            return agreed ? request(true) : undefined;
        }
    };
}
