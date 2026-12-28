<script setup lang="ts">
/**
 * Calibration examples on the Grading step (shown while the exam's setting is on): per
 * exercise the answers TRACE suggested (a short, a medium and a long one), which the teacher
 * grades by hand before the run, swaps for another answer or removes (down to 2). The AI gets
 * them as worked examples (as hints) and still grades them too. Each exercise folds, and the
 * whole section too; what is ready starts folded. `changed`: the run's counts load again.
 */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import {
    fetchCalibration,
    removeExample,
    suggestExamples,
    swapExample,
    type Calibration,
    type CalibrationExample,
    type ExerciseCalibration,
} from "@/api/calibration";
import type { Exam } from "@/api/exams";
import ExampleGradeModal from "@/components/ExampleGradeModal.vue";
import InfoTip from "@/components/InfoTip.vue";
import { useFormat } from "@/composables/useFormat";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";

const props = defineProps<{ exam: Exam }>();
const emit = defineEmits<{ changed: [] }>();

const { t } = useI18n();
const toast = useToast();
const overlay = useOverlay();
const format = useFormat();

const calibration = ref<Calibration>();
/** The example whose button is working. */
const busy = ref<number | null>(null);

/** Examples can change while the exam is being graded (the backend refuses during a run). */
const changeable = computed<boolean>(
    () => props.exam.status === "grading" && !courseArchived(props.exam.course),
);
/** Exercises that get examples; the others are listed in one line. */
const needed = computed<ExerciseCalibration[]>(
    () => calibration.value?.exercises.filter((e) => e.needed) ?? [],
);
const tooFew = computed<ExerciseCalibration[]>(
    () => calibration.value?.exercises.filter((e) => !e.needed) ?? [],
);
const ready = computed<number>(() => needed.value.filter((e) => e.ready).length);

const allReady = computed<boolean>(
    () => needed.value.length > 0 && ready.value === needed.value.length,
);
/** The whole section, opened or shut by hand; else it is one line once every exercise is ready. */
const sectionToggled = ref<boolean>();
const sectionOpen = computed<boolean>(() => sectionToggled.value ?? !allReady.value);

/** Exercises folded open or shut by hand; the others follow whether they are ready. */
const toggled = ref<Map<number, boolean>>(new Map());
function isOpen(exercise: ExerciseCalibration): boolean {
    return toggled.value.get(exercise.exercise_id) ?? !exercise.ready;
}
function toggle(exercise: ExerciseCalibration): void {
    toggled.value = new Map(toggled.value).set(exercise.exercise_id, !isOpen(exercise));
}
/** "2 of 3 to grade", or "Ready". */
function remark(exercise: ExerciseCalibration): string {
    const left: number = exercise.examples.filter((e) => !e.graded).length;
    return left === 0
        ? t("calibration.exerciseReady")
        : t("calibration.toGradeCount", { left, n: exercise.examples.length });
}

function fail(error: unknown): void {
    toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
}

async function load(): Promise<void> {
    try {
        const found: Calibration = await fetchCalibration(props.exam.id);
        // TRACE suggests the examples by itself the first time, and where one is left over
        // because another turned out blank.
        const missing: boolean = found.exercises.some((e) => e.needed && e.examples.length < 2);
        calibration.value =
            missing && changeable.value ? await suggestExamples(props.exam.id) : found;
    } catch (error: unknown) {
        fail(error);
    }
}

watch(
    () => [props.exam.id, props.exam.status, props.exam.settings.calibration],
    () => void load(),
    { immediate: true },
);

/** Runs an action on one example, then loads again and tells the run card. */
async function act(example: CalibrationExample, action: () => Promise<unknown>): Promise<void> {
    if (busy.value !== null) {
        return;
    }
    busy.value = example.id;
    try {
        await action();
        await load();
        emit("changed");
    } catch (error: unknown) {
        fail(error);
    } finally {
        busy.value = null;
    }
}

async function grade(exercise: ExerciseCalibration, example: CalibrationExample): Promise<void> {
    const modal = overlay.create(ExampleGradeModal, { destroyOnClose: true });
    const saved: CalibrationExample | undefined = await modal.open({ exercise, example }).result;
    if (saved) {
        await load();
        emit("changed");
    }
}

function pointsLabel(exercise: ExerciseCalibration, example: CalibrationExample): string {
    return example.graded && example.total !== null
        ? t("results.points", {
              points: format.points(example.total),
              max: format.points(exercise.max_points),
          })
        : t("calibration.toGrade");
}
</script>

<template>
    <section
        v-if="calibration?.on && calibration.exercises.length > 0"
        class="flex flex-col gap-4"
        data-calibration
    >
        <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="flex items-center gap-2 text-lg font-semibold text-highlighted">
                <button
                    v-if="allReady"
                    type="button"
                    class="flex items-center gap-2 rounded-md"
                    :aria-expanded="sectionOpen"
                    data-toggle-calibration
                    @click="sectionToggled = !sectionOpen"
                >
                    <UIcon
                        name="i-lucide-chevron-right"
                        class="size-4 shrink-0 text-muted transition-transform"
                        :class="{ 'rotate-90': sectionOpen }"
                    />
                    {{ t("calibration.title") }}
                </button>
                <template v-else>{{ t("calibration.title") }}</template>
                <InfoTip :text="t('calibration.info')" />
            </h2>
            <UBadge
                v-if="needed.length > 0"
                :color="allReady ? 'success' : 'warning'"
                variant="subtle"
                :icon="allReady ? 'i-lucide-circle-check' : 'i-lucide-pencil'"
                :label="t('calibration.readyCount', { ready, n: needed.length })"
                data-calibration-count
            />
        </div>

        <div
            v-for="exercise in sectionOpen ? needed : []"
            :key="exercise.exercise_id"
            class="flex flex-col gap-2"
            :data-calibration-exercise="exercise.exercise_id"
        >
            <h3>
                <button
                    type="button"
                    class="flex w-full items-center gap-2 rounded-md py-1 text-start font-medium text-highlighted hover:bg-elevated/60"
                    :aria-expanded="isOpen(exercise)"
                    data-toggle-exercise
                    @click="toggle(exercise)"
                >
                    <UIcon
                        name="i-lucide-chevron-right"
                        class="size-4 shrink-0 text-muted transition-transform"
                        :class="{ 'rotate-90': isOpen(exercise) }"
                    />
                    {{ t("results.exercise") }} {{ exercise.label }}
                    <span v-if="exercise.title" class="truncate font-normal text-muted">
                        · {{ exercise.title }}
                    </span>
                    <UBadge
                        class="ms-auto shrink-0"
                        size="sm"
                        variant="subtle"
                        :color="exercise.ready ? 'success' : 'warning'"
                        :icon="exercise.ready ? 'i-lucide-circle-check' : 'i-lucide-pencil'"
                        :label="remark(exercise)"
                        data-exercise-remark
                    />
                </button>
            </h3>
            <ul
                v-if="isOpen(exercise)"
                class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3"
            >
                <li
                    v-for="example in exercise.examples"
                    :key="example.id"
                    class="flex flex-col gap-2 rounded-lg p-2 ring-1"
                    :class="example.graded ? 'ring-default' : 'ring-warning/50'"
                    :data-example="example.id"
                >
                    <div class="flex items-center gap-2 text-sm">
                        <span class="font-semibold text-highlighted">{{
                            t("regions.copy", { n: example.answer.copy_number })
                        }}</span>
                        <UBadge
                            class="ms-auto shrink-0 tabular-nums"
                            :color="example.graded ? 'success' : 'warning'"
                            :icon="example.graded ? 'i-lucide-graduation-cap' : 'i-lucide-pencil'"
                            variant="subtle"
                            :label="pointsLabel(exercise, example)"
                            data-example-points
                        />
                    </div>
                    <template v-for="(part, index) in example.answer.parts" :key="index">
                        <img
                            v-if="part.grid_url"
                            :src="part.grid_url"
                            loading="lazy"
                            class="block max-h-48 w-full rounded-sm bg-white object-cover object-top ring-1 ring-default"
                            :alt="t('calibration.pictureAlt', { n: index + 1 })"
                        />
                    </template>
                    <p
                        v-if="example.comment"
                        class="line-clamp-2 text-xs text-muted"
                        :title="example.comment"
                    >
                        {{ example.comment }}
                    </p>
                    <div v-if="changeable" class="mt-auto flex flex-wrap gap-1">
                        <UButton
                            size="sm"
                            :variant="example.graded ? 'outline' : 'solid'"
                            :color="example.graded ? 'neutral' : 'primary'"
                            icon="i-lucide-pencil"
                            :label="example.graded ? t('common.edit') : t('calibration.grade')"
                            :disabled="busy !== null"
                            data-grade-example
                            @click="grade(exercise, example)"
                        />
                        <UButton
                            size="sm"
                            variant="ghost"
                            color="neutral"
                            icon="i-lucide-shuffle"
                            :label="t('calibration.swap')"
                            :loading="busy === example.id"
                            :disabled="busy !== null"
                            data-swap-example
                            @click="act(example, () => swapExample(example.id))"
                        />
                        <UButton
                            v-if="exercise.examples.length > 2"
                            size="sm"
                            variant="ghost"
                            color="neutral"
                            icon="i-lucide-x"
                            :aria-label="t('calibration.remove')"
                            :disabled="busy !== null"
                            data-remove-example
                            @click="act(example, () => removeExample(example.id))"
                        />
                    </div>
                </li>
            </ul>
        </div>

        <p v-if="sectionOpen && tooFew.length > 0" class="text-sm text-muted" data-too-few>
            {{
                t(
                    "calibration.tooFew",
                    { labels: tooFew.map((e) => e.label).join(", ") },
                    tooFew.length,
                )
            }}
        </p>
    </section>
</template>
