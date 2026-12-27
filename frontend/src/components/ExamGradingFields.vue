<script setup lang="ts">
/**
 * The grading and report options of an exam: review sample, sample solution in reports, how
 * German feedback addresses the students, cohort pass, calibration, double grading and the
 * point step for new exercises. Used in an
 * exam's settings panel and for the defaults on the Settings page.
 */
import type { SelectItem } from "@nuxt/ui";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamSettings } from "@/api/exams";
import InfoLabel from "@/components/InfoLabel.vue";
import PointsInput from "@/components/PointsInput.vue";
import PointStepSelect from "@/components/PointStepSelect.vue";

const props = defineProps<{
    disabled?: boolean;
    /** The exam's language: German feedback says "Sie" or "du"; without one (the defaults on
     * the Settings page) the choice is always shown. */
    language?: "de" | "en";
}>();
const settings = defineModel<ExamSettings>({ required: true });

const { t } = useI18n();

const addresses = computed<SelectItem[]>(() => [
    { label: t("examSettings.addresses.sie"), value: "sie" },
    { label: t("examSettings.addresses.du"), value: "du" },
]);

/** One field of the settings, changed as a whole object, so `v-model` on the parent sees it. */
function set<K extends keyof ExamSettings>(key: K, value: ExamSettings[K]): void {
    settings.value = { ...settings.value, [key]: value };
}
</script>

<template>
    <div class="flex flex-col gap-5">
        <UFormField>
            <template #label>
                <InfoLabel
                    :label="t('examSettings.reviewSample')"
                    :info="t('examSettings.reviewSampleHint')"
                />
            </template>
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
            :disabled="disabled"
            @update:model-value="(v: boolean) => set('show_sample_solution', v)"
        />
        <UFormField v-if="props.language !== 'en'" :label="t('examSettings.address')">
            <USelect
                :model-value="settings.address"
                :items="addresses"
                :disabled="disabled"
                class="w-48"
                @update:model-value="(v) => set('address', v === 'du' ? 'du' : 'sie')"
            />
        </UFormField>
        <USwitch
            :model-value="settings.cohort_pass"
            :label="t('examSettings.cohortPass')"
            :disabled="disabled"
            @update:model-value="(v: boolean) => set('cohort_pass', v)"
        >
            <template #label>
                <InfoLabel
                    :label="t('examSettings.cohortPass')"
                    :info="t('examSettings.cohortPassHint')"
                />
            </template>
        </USwitch>
        <USwitch
            :model-value="settings.calibration"
            :label="t('examSettings.calibration')"
            :disabled="disabled"
            @update:model-value="(v: boolean) => set('calibration', v)"
        >
            <template #label>
                <InfoLabel
                    :label="t('examSettings.calibration')"
                    :info="t('examSettings.calibrationHint')"
                />
            </template>
        </USwitch>
        <div class="flex flex-col gap-3">
            <USwitch
                :model-value="settings.double_grading"
                :label="t('examSettings.doubleGrading')"
                :disabled="disabled"
                @update:model-value="(v: boolean) => set('double_grading', v)"
            >
                <template #label>
                    <InfoLabel
                        :label="t('examSettings.doubleGrading')"
                        :info="t('examSettings.doubleGradingHint')"
                    />
                </template>
            </USwitch>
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
        <UFormField>
            <template #label>
                <InfoLabel
                    :label="t('examSettings.pointStep')"
                    :info="t('examSettings.pointStepHint')"
                />
            </template>
            <PointStepSelect
                :model-value="settings.point_step"
                :disabled="disabled"
                @update:model-value="(step: number) => set('point_step', step)"
            />
        </UFormField>
    </div>
</template>
