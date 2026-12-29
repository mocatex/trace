import { useToast } from "@nuxt/ui/composables";
import { ref, type Ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchGrading } from "@/api/grading";
import { FINISHED } from "@/api/jobs";
import { backToScans } from "@/api/pseudonymization";
import { useConfirm } from "@/composables/useConfirm";
import { reportsOut } from "@/examState";
import { errorMessage } from "@/i18n";

/** Whether the exam has a run on its way (also waiting for its start), as of now. */
async function onItsWay(id: number): Promise<boolean> {
    try {
        const run = (await fetchGrading(id)).run;
        return run !== null && !FINISHED.includes(run.status);
    } catch {
        return false; // the dialog then just doesn't mention it; going back still works
    }
}

/**
 * grading, review or released → ingest, for a late scan, then on to `to`. It asks first: scans, regions,
 * students and exercises open again, the exam needs a new confirmation, and a run on its way
 * is cancelled. `changed` loads the exam again.
 */
export function useBackToScans(changed: () => Promise<void>): {
    busy: Ref<boolean>;
    goBack: (exam: Exam, to: string) => Promise<void>;
} {
    const { t } = useI18n();
    const toast = useToast();
    const router = useRouter();
    const confirm = useConfirm();
    const busy = ref<boolean>(false);

    async function goBack(exam: Exam, to: string): Promise<void> {
        if (busy.value) {
            return;
        }
        busy.value = true;
        const running: boolean = await onItsWay(exam.id);
        busy.value = false;
        const sure: boolean = await confirm({
            title: t("gate.done.backTitle"),
            description: [
                t(reportsOut(exam) ? "gate.done.backReleased" : "gate.done.backHelp"),
                ...(running ? [t("gate.done.backRunning")] : []),
            ].join(" "),
            confirmLabel: t("gate.done.back"),
        });
        if (!sure) {
            return;
        }
        busy.value = true;
        try {
            await backToScans(exam.id);
            await changed();
            toast.add({ title: t("gate.done.backDone"), icon: "i-lucide-check" });
            await router.push(to);
        } catch (error: unknown) {
            toast.add({
                title: errorMessage(error),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
            await changed();
        } finally {
            busy.value = false;
        }
    }

    return { busy, goBack };
}
