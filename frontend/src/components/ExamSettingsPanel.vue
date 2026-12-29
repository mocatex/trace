<script setup lang="ts">
/**
 * An exam's settings in a side panel: title, date, code, language, the points for a 6 with
 * the mark table, and the grading and report options. Nothing is stored until "Save";
 * closing with unsaved changes asks first. The code is locked once the scans have started;
 * everything is read-only once grading has started or while the class or module is archived.
 * Closes with the saved exam, or nothing.
 */
import type { SelectItem } from "@nuxt/ui";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { editExam, type Exam, type ExamSettings } from "@/api/exams";
import DateInput from "@/components/DateInput.vue";
import ExamGradingFields from "@/components/ExamGradingFields.vue";
import InfoLabel from "@/components/InfoLabel.vue";
import MarkScale from "@/components/MarkScale.vue";
import PointsInput from "@/components/PointsInput.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { examTotal, finestPointStep } from "@/examState";
import { pointsPlural } from "@/format";
import { errorMessage } from "@/i18n";

const props = defineProps<{
    exam: Exam;
    readOnly: boolean;
    /** The scans have started: scans and regions know the exam by its code. */
    codeLocked: boolean;
}>();
const emit = defineEmits<{ close: [saved?: Exam] }>();

const { t } = useI18n();
const format = useFormat();
const confirm = useConfirm();

/** The form: a copy of the exam's values, so nothing changes until "Save". */
function valuesOf(exam: Exam) {
    return {
        title: exam.title,
        examDate: exam.exam_date,
        examCode: exam.exam_code,
        language: exam.language,
        settings: { ...exam.settings } satisfies ExamSettings,
        pointsForTopMark: exam.grade_scale.points_for_top_mark ?? null,
        isEvaluation: exam.is_evaluation,
    };
}
const initial = valuesOf(props.exam);
const form = ref(valuesOf(props.exam));

const saving = ref<boolean>(false);
const error = ref<string>();

const changed = computed<boolean>(() => JSON.stringify(form.value) !== JSON.stringify(initial));
const complete = computed<boolean>(
    () =>
        form.value.title.trim() !== "" &&
        form.value.examDate !== "" &&
        form.value.examCode.trim() !== "",
);

const languages = computed<SelectItem[]>(() => [
    { label: t("exams.languages.de"), value: "de" },
    { label: t("exams.languages.en"), value: "en" },
]);

const total = computed<number>(() => examTotal(props.exam));
/** Empty: the total gives a 6. */
const topMark = computed<number>(() => form.value.pointsForTopMark ?? total.value);
/** The difference to the total, shown next to the field. */
const given = computed<number>(() => total.value - topMark.value);

const pointStep = computed<number>(() =>
    finestPointStep(props.exam, form.value.settings.point_step),
);

async function close(): Promise<void> {
    if (
        changed.value &&
        !(await confirm({
            title: t("examSettings.discardTitle"),
            description: t("examSettings.discardText"),
            confirmLabel: t("examSettings.discard"),
        }))
    ) {
        return;
    }
    emit("close");
}

async function save(): Promise<void> {
    if (!complete.value || props.readOnly) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    const top: number | null = form.value.pointsForTopMark;
    try {
        const saved: Exam = await editExam(props.exam.id, {
            title: form.value.title.trim(),
            exam_date: form.value.examDate,
            exam_code: form.value.examCode.trim(),
            language: form.value.language,
            settings: form.value.settings,
            // the total itself is stored as "follow the total", so it moves with the exercises
            grade_scale: { kind: "swiss", points_for_top_mark: top === total.value ? null : top },
            is_evaluation: form.value.isEvaluation,
        });
        emit("close", saved);
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "This code is already used by another exam"
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <USlideover
        :title="t('examSettings.title')"
        :description="exam.title"
        :dismissible="false"
        :close="{ onClick: () => void close() }"
        :ui="{ content: 'sm:max-w-xl' }"
        @close:prevent="close"
    >
        <template #body>
            <form id="exam-settings" class="flex flex-col gap-8" @submit.prevent="save">
                <UAlert
                    v-if="readOnly"
                    color="neutral"
                    variant="subtle"
                    icon="i-lucide-lock"
                    :title="t('examSettings.readOnly')"
                />

                <section class="flex flex-col gap-5">
                    <h3 class="font-semibold text-highlighted">{{ t("examSettings.exam") }}</h3>
                    <UFormField :label="t('exams.title')" required>
                        <UInput
                            v-model="form.title"
                            maxlength="100"
                            :disabled="readOnly"
                            class="w-full"
                        />
                    </UFormField>
                    <div class="grid gap-5 sm:grid-cols-2">
                        <UFormField :label="t('exams.date')" required>
                            <DateInput v-model="form.examDate" :disabled="readOnly" />
                        </UFormField>
                        <UFormField>
                            <template #label>
                                <InfoLabel
                                    :label="t('examSettings.language')"
                                    :info="t('examSettings.languageInfo')"
                                />
                            </template>
                            <USelect
                                v-model="form.language"
                                :items="languages"
                                :disabled="readOnly"
                                class="w-full"
                            />
                        </UFormField>
                    </div>
                    <UFormField
                        :help="codeLocked ? t('examSettings.codeLocked') : t('exams.codeRules')"
                        required
                    >
                        <template #label>
                            <InfoLabel
                                :label="t('exams.code')"
                                :info="t('examSettings.codeInfo')"
                            />
                        </template>
                        <UInput
                            v-model="form.examCode"
                            maxlength="20"
                            :disabled="readOnly || codeLocked"
                            class="w-full"
                            :ui="{ base: 'font-mono uppercase' }"
                        />
                    </UFormField>
                    <USwitch
                        v-model="form.isEvaluation"
                        :label="t('exams.evaluation')"
                        :description="t('exams.evaluationHelp')"
                        :disabled="readOnly"
                        data-evaluation-switch
                    />
                </section>

                <section class="flex flex-col gap-5">
                    <h3 class="font-semibold text-highlighted">{{ t("examSettings.marks") }}</h3>
                    <UFormField :label="t('examSettings.pointsForSix')">
                        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
                            <PointsInput
                                v-model="form.pointsForTopMark"
                                :step="pointStep"
                                :min="0.25"
                                :placeholder="format.points(total)"
                                :disabled="readOnly"
                            />
                            <span v-if="total === 0" class="text-sm text-muted">
                                {{ t("examSettings.noTotal") }}
                            </span>
                            <span v-else-if="given < 0" class="text-sm text-warning">
                                {{ t("examSettings.aboveTotal", { total: format.points(total) }) }}
                            </span>
                            <span v-else class="text-sm text-muted">
                                {{ t("examSettings.ofTotal", { total: format.points(total) }) }} ·
                                <span :class="given > 0 ? 'font-medium text-highlighted' : ''">
                                    {{
                                        t(
                                            "examSettings.pointsGiven",
                                            { n: format.points(given) },
                                            pointsPlural(given),
                                        )
                                    }}
                                </span>
                            </span>
                        </div>
                    </UFormField>
                    <MarkScale :points-for-top-mark="topMark" :point-step="pointStep" />
                </section>

                <section class="flex flex-col gap-5">
                    <h3 class="font-semibold text-highlighted">{{ t("examSettings.grading") }}</h3>
                    <ExamGradingFields
                        v-model="form.settings"
                        :language="form.language"
                        :disabled="readOnly"
                    />
                </section>
            </form>
        </template>
        <template #footer>
            <!-- In the footer, so an error is seen however far the form is scrolled. -->
            <div class="flex w-full flex-col gap-3">
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
                <div class="flex justify-end gap-2">
                    <UButton
                        color="neutral"
                        variant="ghost"
                        :label="readOnly ? t('common.close') : t('common.cancel')"
                        @click="close"
                    />
                    <UButton
                        v-if="!readOnly"
                        type="submit"
                        form="exam-settings"
                        :label="t('common.save')"
                        :loading="saving"
                        :disabled="!changed || !complete"
                    />
                </div>
            </div>
        </template>
    </USlideover>
</template>
