<script setup lang="ts">
/**
 * The Grading step. While the scans come in: the gate before grading (GatePanel). Once the
 * pseudonymization is confirmed: that it is, "Back to the scans" for a late scan, and what
 * the AI gets. The grading run itself comes with M7.
 */
import { useToast } from "@nuxt/ui/composables";
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { backToScans } from "@/api/pseudonymization";
import AiSamples from "@/components/AiSamples.vue";
import EmptyState from "@/components/EmptyState.vue";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";
import GatePanel from "./GatePanel.vue";

const { t } = useI18n();
const toast = useToast();
const router = useRouter();
const exam = useExamOfPage();
const busy = ref<boolean>(false);

/** grading → ingest, then on to the Scans step: that's where a late scan goes. */
async function back(): Promise<void> {
    const id: number | undefined = exam.data.value?.id;
    if (id === undefined || busy.value) {
        return;
    }
    busy.value = true;
    try {
        await backToScans(id);
        await exam.reload();
        toast.add({ title: t("gate.done.backDone"), icon: "i-lucide-check" });
        await router.push(paths.exam(id, "scans"));
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        await exam.reload();
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <template v-if="exam.data.value">
        <div v-if="exam.data.value.status === 'setup'" class="flex flex-col items-center gap-4">
            <EmptyState icon="i-lucide-sparkles" :text="t('gate.notStarted')" class="w-full" />
            <UButton
                icon="i-lucide-scan-line"
                color="neutral"
                variant="outline"
                :label="t('regions.toScans')"
                :to="paths.exam(exam.data.value.id, 'scans')"
            />
        </div>
        <GatePanel
            v-else-if="exam.data.value.status === 'ingest'"
            :exam="exam.data.value"
            @changed="void exam.reload()"
        />
        <div v-else class="flex flex-col gap-10">
            <section
                class="flex flex-col gap-4 rounded-xl border border-success/40 bg-success/5 p-6"
                data-confirmed
            >
                <div class="flex items-start gap-3">
                    <UIcon
                        name="i-lucide-shield-check"
                        class="mt-0.5 size-6 shrink-0 text-success"
                    />
                    <div class="flex min-w-0 flex-col gap-1">
                        <h2 class="text-lg font-semibold text-highlighted">
                            {{ t("gate.done.title") }}
                        </h2>
                        <p class="text-pretty text-muted">{{ t("gate.done.text") }}</p>
                    </div>
                </div>
                <div
                    v-if="
                        exam.data.value.status === 'grading' &&
                        !courseArchived(exam.data.value.course)
                    "
                    class="flex flex-wrap items-center gap-x-4 gap-y-2 ps-9"
                >
                    <UButton
                        icon="i-lucide-undo-2"
                        color="neutral"
                        variant="outline"
                        :label="t('gate.done.back')"
                        :loading="busy"
                        data-back-to-scans
                        @click="back"
                    />
                    <span class="text-sm text-muted">{{ t("gate.done.backHelp") }}</span>
                </div>
            </section>

            <div
                class="flex flex-col items-center gap-3 rounded-xl border border-dashed border-default px-6 py-10 text-center"
            >
                <p class="max-w-xl text-muted">{{ t("steps.about.grading") }}</p>
                <UBadge
                    :label="t('steps.later')"
                    color="neutral"
                    variant="subtle"
                    icon="i-lucide-hourglass"
                />
            </div>

            <AiSamples :exam="exam.data.value" />
        </div>
    </template>
</template>
