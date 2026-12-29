import { useToast } from "@nuxt/ui/composables";
import { useI18n } from "vue-i18n";

/** Put a text on the clipboard; a toast says `done`, or that it didn't work. */
export function useCopy(): (text: string, done: string) => Promise<void> {
    const { t } = useI18n();
    const toast = useToast();
    return async (text, done) => {
        try {
            await navigator.clipboard.writeText(text);
            toast.add({ title: done, color: "success", icon: "i-lucide-copy" });
        } catch {
            toast.add({
                title: t("common.copyFailed"),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
        }
    };
}
