/**
 * What "New copy from this page" and "Join with the copy before" would do, in words: for the
 * scissors and link buttons in the strip and the same actions in the toolbar.
 */
import { useI18n } from "vue-i18n";

import { cutPreview, joinPreview, type StripGroup } from "@/scans";

export function useStripHints(groups: () => readonly StripGroup[]): {
    cutHint: (pageId: number) => string;
    joinHint: (pageId: number) => string;
} {
    const { t } = useI18n();

    function cutHint(pageId: number): string {
        const cut = cutPreview(groups(), pageId);
        if (cut === null) {
            return t("scans.edit.cutHere");
        }
        return cut.from === cut.to
            ? t("scans.edit.cutPreviewOne", { n: cut.number, from: cut.from })
            : t("scans.edit.cutPreview", { n: cut.number, from: cut.from, to: cut.to });
    }

    function joinHint(pageId: number): string {
        const join = joinPreview(groups(), pageId);
        return join === null
            ? t("scans.edit.joinPrevious")
            : t("scans.edit.joinPreview", {
                  n: join.number,
                  before: join.number - 1,
                  pages: join.pages,
              });
    }

    return { cutHint, joinHint };
}
