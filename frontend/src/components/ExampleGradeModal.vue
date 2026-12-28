<script setup lang="ts">
/**
 * Grading a calibration example by hand: the answer's picture, the teacher's points per
 * criterion of the confirmed rubric and an optional comment why. Closes with the saved example.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { gradeExample, type CalibrationExample, type ExerciseCalibration } from "@/api/calibration";
import InlineCode from "@/components/InlineCode.vue";
import PointsInput from "@/components/PointsInput.vue";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ exercise: ExerciseCalibration; example: CalibrationExample }>();
const emit = defineEmits<{ close: [saved?: CalibrationExample] }>();

const { t } = useI18n();
const toast = useToast();
const format = useFormat();

/** Per criterion id; empty fields until the teacher types (or the saved points). */
const points = ref<Record<string, number | null>>(
    Object.fromEntries(
        props.exercise.criteria.map((c) => [c.id, props.example.points[c.id] ?? null]),
    ),
);
const comment = ref<string>(props.example.comment);
const saving = ref<boolean>(false);

const total = computed<number>(() =>
    Object.values(points.value).reduce<number>((sum, value) => sum + (value ?? 0), 0),
);
const complete = computed<boolean>(() =>
    Object.values(points.value).every((value) => value !== null),
);

async function save(): Promise<void> {
    if (!complete.value || saving.value) {
        return;
    }
    saving.value = true;
    try {
        const given: Record<string, number> = Object.fromEntries(
            Object.entries(points.value).map(([id, value]) => [id, value ?? 0]),
        );
        emit("close", await gradeExample(props.example.id, given, comment.value.trim()));
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('calibration.gradeTitle', { label: exercise.label })"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'max-w-4xl' }"
    >
        <template #body>
            <form
                id="example-form"
                class="grid gap-6 md:grid-cols-2"
                data-example-form
                @submit.prevent="save"
            >
                <div class="flex flex-col gap-2">
                    <template v-for="(part, index) in example.answer.parts" :key="index">
                        <img
                            v-if="part.grid_url"
                            :src="part.grid_url"
                            class="block w-full rounded-sm bg-white ring-1 ring-default"
                            :alt="t('calibration.pictureAlt', { n: index + 1 })"
                        />
                    </template>
                </div>
                <div class="flex flex-col gap-4">
                    <ul
                        class="divide-y divide-default overflow-hidden rounded-lg ring-1 ring-default"
                    >
                        <li
                            v-for="criterion in exercise.criteria"
                            :key="criterion.id"
                            class="flex items-center gap-3 p-3"
                            :data-criterion="criterion.id"
                        >
                            <InlineCode
                                class="min-w-0 flex-1 text-sm text-highlighted"
                                :text="criterion.description"
                            />
                            <PointsInput
                                v-model="points[criterion.id]!"
                                :step="exercise.point_step"
                                :max="criterion.max_points"
                                class="w-32 shrink-0"
                            />
                            <span class="w-10 shrink-0 text-sm text-muted tabular-nums">
                                / {{ format.points(criterion.max_points) }}
                            </span>
                        </li>
                    </ul>
                    <p class="text-end font-semibold text-highlighted tabular-nums" data-sum>
                        {{
                            t("results.points", {
                                points: format.points(total),
                                max: format.points(exercise.max_points),
                            })
                        }}
                    </p>
                    <UFormField :label="t('calibration.comment')" :hint="t('common.optional')">
                        <UTextarea
                            v-model="comment"
                            :rows="3"
                            :maxlength="2000"
                            :placeholder="t('calibration.commentPlaceholder')"
                            class="w-full"
                        />
                    </UFormField>
                </div>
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
                    form="example-form"
                    :label="t('common.save')"
                    :loading="saving"
                    :disabled="!complete"
                />
            </div>
        </template>
    </UModal>
</template>
