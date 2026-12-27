<script setup lang="ts">
/**
 * The Scans step. In setup: what the exam needs before the scans, what starting them locks,
 * and "Start scans". Afterwards: the uploaded scans and their copies (ScansPanel), and "Back
 * to setup" while nothing is uploaded.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { backToSetup, startScans, type Exam } from "@/api/exams";
import { courseArchived, readyForScans } from "@/examState";
import { errorMessage } from "@/i18n";

import { useExamOfPage } from "./examContext";
import ScansPanel from "./ScansPanel.vue";

const { t } = useI18n();
const toast = useToast();
const exam = useExamOfPage();

interface Check {
    key: string;
    n: number;
    /** ok: done; warn: needed before grading, not before the scans; missing: blocks. */
    state: "ok" | "warn" | "missing";
}

const LOOK: Record<Check["state"], { icon: string; color: string }> = {
    ok: { icon: "i-lucide-circle-check", color: "text-success" },
    warn: { icon: "i-lucide-circle-alert", color: "text-warning" },
    missing: { icon: "i-lucide-circle-x", color: "text-error" },
};

/** Every form needs an exercise before the scans; rubrics and equal totals before grading. */
const checks = computed<Check[]>(() => {
    const current: Exam | undefined = exam.data.value;
    if (!current) {
        return [];
    }
    const variants: boolean = current.forms.length > 1;
    const list: Check[] = [
        current.exercise_count === 0
            ? { key: "scans.checks.noExercises", n: 0, state: "missing" }
            : current.empty_forms > 0
              ? { key: "scans.checks.emptyVariants", n: current.empty_forms, state: "missing" }
              : {
                    key: variants ? "scans.checks.exercisesPerVariant" : "scans.checks.exercises",
                    n: current.exercise_count,
                    state: "ok",
                },
        current.open_rubrics > 0
            ? { key: "scans.checks.openRubrics", n: current.open_rubrics, state: "warn" }
            : { key: "scans.checks.rubrics", n: 0, state: "ok" },
    ];
    if (variants) {
        list.push(
            current.totals_differ
                ? { key: "scans.checks.totalsDiffer", n: 0, state: "warn" }
                : { key: "scans.checks.totals", n: 0, state: "ok" },
        );
    }
    return list;
});

const archived = computed<boolean>(() =>
    exam.data.value ? courseArchived(exam.data.value.course) : false,
);
const canStart = computed<boolean>(
    () => !archived.value && exam.data.value !== undefined && readyForScans(exam.data.value),
);

const busy = ref<boolean>(false);

/** setup → ingest or back; the header and the step bar follow at once. */
async function change(to: (id: number) => Promise<Exam>, done: string): Promise<void> {
    const current: Exam | undefined = exam.data.value;
    if (!current || busy.value) {
        return;
    }
    busy.value = true;
    try {
        await to(current.id);
        await exam.reload();
        toast.add({ title: done, icon: "i-lucide-check" });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        await exam.reload();
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <div v-if="exam.data.value" class="flex flex-col gap-6">
        <section
            v-if="exam.data.value.status === 'setup'"
            class="flex flex-col gap-6 rounded-xl border border-default p-6"
        >
            <div class="flex flex-col gap-1">
                <h2 class="text-lg font-semibold text-highlighted">{{ t("scans.startTitle") }}</h2>
                <p class="text-muted">{{ t("scans.startIntro") }}</p>
            </div>

            <ul class="flex flex-col gap-2.5">
                <li v-for="check in checks" :key="check.key" class="flex items-start gap-2.5">
                    <UIcon
                        :name="LOOK[check.state].icon"
                        :class="['mt-0.5 size-5 shrink-0', LOOK[check.state].color]"
                    />
                    <span :class="check.state === 'ok' ? 'text-toned' : 'text-highlighted'">
                        {{ t(check.key, { n: check.n }, check.n) }}
                    </span>
                </li>
            </ul>

            <div class="grid gap-3 rounded-lg bg-elevated/60 p-4 text-sm sm:grid-cols-2">
                <div class="flex items-start gap-2.5">
                    <UIcon name="i-lucide-lock" class="mt-0.5 size-4 shrink-0 text-muted" />
                    <p>
                        <span class="font-medium text-highlighted">{{ t("scans.locks") }}</span>
                        <br />
                        <span class="text-muted">{{ t("scans.locksWhat") }}</span>
                    </p>
                </div>
                <div class="flex items-start gap-2.5">
                    <UIcon name="i-lucide-pencil" class="mt-0.5 size-4 shrink-0 text-muted" />
                    <p>
                        <span class="font-medium text-highlighted">{{ t("scans.stillOpen") }}</span>
                        <br />
                        <span class="text-muted">{{ t("scans.stillOpenWhat") }}</span>
                    </p>
                </div>
            </div>

            <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
                <UTooltip :text="t('scans.startHint')" :disabled="archived">
                    <UButton
                        icon="i-lucide-scan-line"
                        size="lg"
                        :label="t('scans.start')"
                        :disabled="!canStart"
                        :loading="busy"
                        @click="change(startScans, t('scans.started'))"
                    />
                </UTooltip>
                <span v-if="archived" class="text-sm text-muted">
                    {{ t("exams.archivedReadOnly") }}
                </span>
            </div>
        </section>

        <ScansPanel v-else :exam="exam.data.value" @changed="void exam.reload()">
            <template #actions="{ hasScans }">
                <UTooltip
                    v-if="exam.data.value.status === 'ingest'"
                    :text="hasScans ? t('scans.backToSetupBlocked') : t('scans.backToSetupHint')"
                >
                    <UButton
                        icon="i-lucide-undo-2"
                        color="neutral"
                        variant="outline"
                        :label="t('scans.backToSetup')"
                        :disabled="archived || hasScans"
                        :loading="busy"
                        @click="change(backToSetup, t('scans.backInSetup'))"
                    />
                </UTooltip>
            </template>
        </ScansPanel>
    </div>
</template>
