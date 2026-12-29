import { useOverlay, useToast } from "@nuxt/ui/composables";
import { ref, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import {
    releaseExam,
    setAllReportsSent,
    setDeadline,
    setReportSent,
    takeReleaseBack,
    type Release,
    type Reports,
} from "@/api/reports";
import DeadlineModal from "@/components/DeadlineModal.vue";
import { useConfirm } from "@/composables/useConfirm";
import { errorMessage } from "@/i18n";

/**
 * What the teacher does with an exam's reports: release them, take that back, set the deadline
 * and tick off what was sent. `changed` gets the reports afterwards; `moved` loads the exam
 * again, whose status or progress changed.
 */
export function useRelease(
    examId: () => number,
    changed: (reports: Reports) => void,
    moved: () => Promise<void>,
): {
    busy: Ref<boolean>;
    release: (n: number) => Promise<void>;
    takeBack: () => Promise<void>;
    changeDeadline: (release: Release) => Promise<void>;
    markSent: (copyId: number, sent: boolean) => Promise<void>;
    markAllSent: (sent: boolean) => Promise<void>;
} {
    const { t } = useI18n();
    const toast = useToast();
    const overlay = useOverlay();
    const confirm = useConfirm();
    const busy = ref<boolean>(false);

    async function run(action: () => Promise<Reports>, done?: string): Promise<boolean> {
        if (busy.value) {
            return false;
        }
        busy.value = true;
        try {
            changed(await action());
            if (done !== undefined) {
                toast.add({ title: done, icon: "i-lucide-check" });
            }
            return true;
        } catch (error: unknown) {
            toast.add({
                title: errorMessage(error),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
            return false;
        } finally {
            busy.value = false;
        }
    }

    async function askDeadline(texts: {
        title: string;
        description: string;
        confirmLabel: string;
        deadline: string | null;
    }): Promise<{ deadline: string | null } | undefined> {
        const modal = overlay.create(DeadlineModal, { destroyOnClose: true });
        return modal.open(texts).result;
    }

    async function release(n: number): Promise<void> {
        const chosen = await askDeadline({
            title: t("reports.releaseTitle", { n }, n),
            description: t("reports.releaseHelp"),
            confirmLabel: t("reports.releaseConfirm"),
            deadline: null,
        });
        if (chosen) {
            await run(() => releaseExam(examId(), chosen.deadline), t("reports.releaseDone"));
            await moved(); // also after an error: something changed meanwhile
        }
    }

    async function takeBack(): Promise<void> {
        const sure: boolean = await confirm({
            title: t("reports.takeBackTitle"),
            description: t("reports.takeBackHelp"),
            confirmLabel: t("reports.takeBack"),
        });
        if (sure) {
            await run(() => takeReleaseBack(examId()), t("reports.takeBackDone"));
            await moved();
        }
    }

    async function changeDeadline({ number, deadline: now }: Release): Promise<void> {
        const chosen = await askDeadline({
            title: t("reports.deadlineTitle"),
            description: t("reports.deadlineLater"),
            confirmLabel: t("common.save"),
            deadline: now,
        });
        if (chosen && chosen.deadline !== now) {
            await run(
                () => setDeadline(examId(), number, chosen.deadline),
                t("reports.deadlineDone"),
            );
        }
    }

    async function markSent(copyId: number, sent: boolean): Promise<void> {
        await run(() => setReportSent(copyId, sent));
        await moved(); // once all are sent, it's the next step's turn
    }

    async function markAllSent(sent: boolean): Promise<void> {
        await run(() => setAllReportsSent(examId(), sent));
        await moved();
    }

    return { busy, release, takeBack, changeDeadline, markSent, markAllSent };
}
