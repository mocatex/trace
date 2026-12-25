import { useToast } from "@nuxt/ui/composables";
import { ref, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import { setBlank, type AnswerSheet } from "@/api/answerSheets";
import { errorMessage } from "@/i18n";

export interface BlankChoice {
    /** The answer sheet being saved, for a spinner on its badge. */
    saving: Ref<number | undefined>;
    /** Marks the answer blank or not, saved at once. The saved answer, for the caller's list;
     * undefined if it failed (shown as a toast). */
    choose: (sheetId: number, blank: boolean) => Promise<AnswerSheet | undefined>;
}

/** The teacher's choice whether an answer is blank, from the outlier check and "What the AI
 * sees". No Undo toast: choosing again undoes it, and the badge shows the choice at once. */
export function useBlankChoice(): BlankChoice {
    const { t } = useI18n();
    const toast = useToast();
    const saving = ref<number>();

    async function choose(sheetId: number, blank: boolean): Promise<AnswerSheet | undefined> {
        saving.value = sheetId;
        try {
            return await setBlank(sheetId, blank);
        } catch (caught) {
            toast.add({
                title: t("regions.blank.failed"),
                description: errorMessage(caught),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
            return undefined;
        } finally {
            saving.value = undefined;
        }
    }

    return { saving, choose };
}
