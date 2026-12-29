import { useI18n } from "vue-i18n";

import { archiveClasses, unarchiveClasses } from "@/api/classes";
import { archiveExams, unarchiveExams } from "@/api/exams";
import { archiveModules, unarchiveModules } from "@/api/modules";
import { useUndo } from "@/composables/useUndo";

const REQUESTS = {
    classes: { archive: archiveClasses, unarchive: unarchiveClasses },
    exams: { archive: archiveExams, unarchive: unarchiveExams },
    modules: { archive: archiveModules, unarchive: unarchiveModules },
};

/**
 * Archiving and unarchiving classes, exams or modules: done at once (it's reversible, so no
 * confirm dialog), with a toast whose Undo button reverses it. `after` reloads the page.
 * Usage: `const setArchived = useArchiving("classes", reload); setArchived([3, 4], true)`.
 */
export function useArchiving(
    what: keyof typeof REQUESTS,
    after: () => Promise<void>,
): (ids: number[], archived: boolean) => Promise<void> {
    const { t } = useI18n();
    const undo = useUndo();
    const { archive, unarchive } = REQUESTS[what];

    return async (ids: number[], archived: boolean): Promise<void> => {
        const [run, reverse] = archived ? [archive, unarchive] : [unarchive, archive];
        await undo.changeNow({
            done: t(`${what}.${archived ? "archived" : "unarchived"}`, ids.length),
            run: () => run(ids),
            undo: () => reverse(ids),
            after,
        });
    };
}
