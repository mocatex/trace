<script setup lang="ts">
/**
 * On the Grading step once the pseudonymization is confirmed: one line saying so, and "Back to
 * the scans" for a late scan. That asks first: scans, regions, students and exercises open
 * again, the exam needs a new confirmation, and a run on its way is cancelled.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchGrading } from "@/api/grading";
import { FINISHED } from "@/api/jobs";
import { backToScans } from "@/api/pseudonymization";
import { useConfirm } from "@/composables/useConfirm";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";

const props = defineProps<{ exam: Exam }>();

const { t } = useI18n();
const toast = useToast();
const router = useRouter();
const confirm = useConfirm();
const shared = useExamOfPage();
const busy = ref<boolean>(false);

const canGoBack = computed<boolean>(
    () => ["grading", "review"].includes(props.exam.status) && !courseArchived(props.exam.course),
);

/** Whether the exam has a run on its way (also waiting for its start), as of now. */
async function onItsWay(id: number): Promise<boolean> {
    try {
        const run = (await fetchGrading(id)).run;
        return run !== null && !FINISHED.includes(run.status);
    } catch {
        return false; // the dialog then just doesn't mention it; going back still works
    }
}

/** grading → ingest, then on to the Scans step: that's where a late scan goes. */
async function back(): Promise<void> {
    const id: number = props.exam.id;
    if (busy.value) {
        return;
    }
    busy.value = true;
    const running: boolean = await onItsWay(id);
    busy.value = false;
    const sure: boolean = await confirm({
        title: t("gate.done.backTitle"),
        description: running
            ? `${t("gate.done.backHelp")} ${t("gate.done.backRunning")}`
            : t("gate.done.backHelp"),
        confirmLabel: t("gate.done.back"),
    });
    if (!sure) {
        return;
    }
    busy.value = true;
    try {
        await backToScans(id);
        await shared.reload();
        toast.add({ title: t("gate.done.backDone"), icon: "i-lucide-check" });
        await router.push(paths.exam(id, "scans"));
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        await shared.reload();
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <!-- One line: what matters on this step is the run and its results below it. -->
    <section
        class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-success/40 bg-success/5 px-4 py-3"
        data-confirmed
    >
        <UIcon name="i-lucide-shield-check" class="size-5 shrink-0 text-success" />
        <p class="min-w-0 flex-1 text-pretty">
            <span class="font-medium text-highlighted">{{ t("gate.done.title") }}:</span>
            {{ " " }}
            <span class="text-muted">{{ t("gate.done.text") }}</span>
        </p>
        <UButton
            v-if="canGoBack"
            icon="i-lucide-undo-2"
            color="neutral"
            variant="outline"
            size="sm"
            :label="t('gate.done.back')"
            :loading="busy"
            data-back-to-scans
            @click="back"
        />
    </section>
</template>
