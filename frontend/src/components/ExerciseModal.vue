<script setup lang="ts">
/**
 * An exercise's label, title and points: for a new exercise (label suggested: the next
 * number) or to change an existing one. Task and sample solution are written on the
 * exercise's page. Closes with the saved exercise, or nothing.
 */
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import {
    createExercise,
    editExercise,
    inputOf,
    suggestExerciseLabel,
    type Exercise,
} from "@/api/exercises";
import InfoLabel from "@/components/InfoLabel.vue";
import PointsInput from "@/components/PointsInput.vue";
import PointStepSelect from "@/components/PointStepSelect.vue";
import { errorMessage } from "@/i18n";

/** `pointStep`: the exam's, for a new exercise. `exercise`: the one to change. */
const props = defineProps<{ formId: number; pointStep: number; exercise?: Exercise }>();
const emit = defineEmits<{ close: [saved?: Exercise] }>();

const { t } = useI18n();

const label = ref<string>(props.exercise?.label ?? "");
const title = ref<string>(props.exercise?.title ?? "");
const maxPoints = ref<number | null>(props.exercise?.max_points ?? null);
const step = ref<number>(props.exercise?.point_step ?? props.pointStep);

const error = ref<string>();
const saving = ref<boolean>(false);

onMounted(async () => {
    if (!props.exercise) {
        try {
            label.value = await suggestExerciseLabel(props.formId);
        } catch (caught: unknown) {
            error.value = errorMessage(caught);
        }
    }
});

const complete = computed<boolean>(
    () => label.value.trim() !== "" && maxPoints.value !== null && maxPoints.value > 0,
);

async function save(): Promise<void> {
    if (!complete.value || maxPoints.value === null) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    const fields = {
        label: label.value.trim(),
        title: title.value.trim() || null,
        max_points: maxPoints.value,
        point_step: step.value,
    };
    try {
        const saved: Exercise = props.exercise
            ? await editExercise(props.exercise.id, { ...inputOf(props.exercise), ...fields })
            : await createExercise(props.formId, { ...fields, task: "", sample_solution: "" });
        emit("close", saved);
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "This form already has an exercise 2a"
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="exercise ? t('exercises.editDetails') : t('exercises.new')"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="exercise-form" class="flex flex-col gap-5" @submit.prevent="save">
                <div class="grid grid-cols-[8rem_1fr] gap-4">
                    <UFormField :label="t('exercises.label')" required>
                        <UInput v-model="label" maxlength="20" class="w-full" />
                    </UFormField>
                    <UFormField :label="t('exercises.title')" :hint="t('common.optional')">
                        <UInput
                            v-model="title"
                            :placeholder="t('exercises.titlePlaceholder')"
                            maxlength="80"
                            autofocus
                            class="w-full"
                        />
                    </UFormField>
                </div>
                <div class="flex flex-wrap gap-6">
                    <UFormField :label="t('exams.points')" required>
                        <PointsInput v-model="maxPoints" :step="step" :min="step" />
                    </UFormField>
                    <UFormField>
                        <template #label>
                            <InfoLabel
                                :label="t('exams.pointStep')"
                                :info="t('exercises.pointStepHelp')"
                            />
                        </template>
                        <PointStepSelect v-model="step" />
                    </UFormField>
                </div>
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            </form>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    type="submit"
                    form="exercise-form"
                    :label="exercise ? t('common.save') : t('common.create')"
                    :loading="saving"
                    :disabled="!complete"
                />
            </div>
        </template>
    </UModal>
</template>
