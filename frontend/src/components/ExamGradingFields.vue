<script setup lang="ts">
/**
 * The grading and report options of an exam: review sample, sample solution in reports,
 * cohort pass, calibration, double grading and the point step for new exercises. Used in an
 * exam's settings panel and for the defaults on the Settings page.
 */
import type { SelectItem } from "@nuxt/ui";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamSettings } from "@/api/exams";
import PointsInput from "@/components/PointsInput.vue";
import { useFormat } from "@/composables/useFormat";

defineProps<{ disabled?: boolean }>();
const settings = defineModel<ExamSettings>({ required: true });

const { t } = useI18n();
const format = useFormat();

/** The usual steps; another one set through the API stays selectable. */
const STEPS: number[] = [0.25, 0.5, 1];
const stepChoices = computed<SelectItem[]>(() =>
    [...new Set([...STEPS, settings.value.point_step])]
        .toSorted((a, b) => a - b)
        .map((step) => ({ label: format.points(step), value: step })),
);

/** One field of the settings, changed as a whole object, so `v-model` on the parent sees it. */
function set<K extends keyof ExamSettings>(key: K, value: ExamSettings[K]): void {
    settings.value = { ...settings.value, [key]: value };
}
</script>

<template>
    <div class="flex flex-col gap-5">
        <UFormField
            :label="t('examSettings.reviewSample')"
            :help="t('examSettings.reviewSampleHint')"
        >
            <div class="flex items-center gap-2">
                <PointsInput
                    :model-value="settings.review_sample_percent"
                    :step="1"
                    :max="100"
                    :disabled="disabled"
                    @update:model-value="(v) => set('review_sample_percent', Math.round(v ?? 0))"
                />
                <span class="text-muted">%</span>
            </div>
        </UFormField>
        <USwitch
            :model-value="settings.show_sample_solution"
            :label="t('examSettings.showSampleSolution')"
            :description="t('examSettings.showSampleSolutionHint')"
            :disabled="disabled"
            @update:model-value="(v: boolean) => set('show_sample_solution', v)"
        />
        <USwitch
            :model-value="settings.cohort_pass"
            :label="t('examSettings.cohortPass')"
            :description="t('examSettings.cohortPassHint')"
            :disabled="disabled"
            @update:model-value="(v: boolean) => set('cohort_pass', v)"
        />
        <USwitch
            :model-value="settings.calibration"
            :label="t('examSettings.calibration')"
            :description="t('examSettings.calibrationHint')"
            :disabled="disabled"
            @update:model-value="(v: boolean) => set('calibration', v)"
        />
        <div class="flex flex-col gap-3">
            <USwitch
                :model-value="settings.double_grading"
                :label="t('examSettings.doubleGrading')"
                :description="t('examSettings.doubleGradingHint')"
                :disabled="disabled"
                @update:model-value="(v: boolean) => set('double_grading', v)"
            />
            <UFormField
                v-if="settings.double_grading"
                :label="t('examSettings.threshold')"
                class="ms-12"
            >
                <div class="flex items-center gap-2">
                    <PointsInput
                        :model-value="settings.double_grading_threshold"
                        :min="0.25"
                        :disabled="disabled"
                        @update:model-value="(v) => set('double_grading_threshold', v ?? 1)"
                    />
                    <span class="text-muted">{{ t("examSettings.pointsUnit") }}</span>
                </div>
            </UFormField>
        </div>
        <UFormField :label="t('examSettings.pointStep')" :help="t('examSettings.pointStepHint')">
            <USelect
                :model-value="settings.point_step"
                :items="stepChoices"
                :disabled="disabled"
                class="w-36"
                @update:model-value="(v: unknown) => set('point_step', Number(v))"
            />
        </UFormField>
    </div>
</template>
