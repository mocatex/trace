<script setup lang="ts">
/**
 * What the grading found, on the Grading step: a table of the exercises (per variant) with
 * their average points, how their answers were graded and what the cohort pass found; below
 * it, the chosen exercise's answers as pictures with their points; a click opens one in full.
 */
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { fetchResults, type ExerciseResult } from "@/api/grading";
import { fetchReview, type Review } from "@/api/review";
import AnswerResultPanel from "@/components/AnswerResultPanel.vue";
import ResultGrid from "@/components/ResultGrid.vue";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { formsInUse, resultsFixed } from "@/examState";
import { errorMessage } from "@/i18n";
import type { Reviewing, Stop } from "@/review";

const props = defineProps<{
    exam: Exam;
    /** Changes whenever the run has graded more: everything loads again. */
    version: string;
}>();
const emit = defineEmits<{
    /** An answer was graded again or its note changed: the run's counts load again. */
    changed: [];
}>();

const { t } = useI18n();
const format = useFormat();

const results = useResource<ExerciseResult[]>(() => fetchResults(props.exam.id));
watch(
    () => props.version,
    () => void results.reload(),
);

/** While the exam is reviewed, answers can be decided on here too. */
const review = useResource<Review | null>(() =>
    props.exam.status === "review" && !props.exam.is_evaluation
        ? fetchReview(props.exam.id)
        : Promise.resolve(null),
);
const reviewing = computed<Reviewing | undefined>(() =>
    review.data.value
        ? { examId: props.exam.id, review: review.data.value, goOn: false }
        : undefined,
);

/** "A", "B" for an exam with variants; nothing for a class exam. */
const variantOf = computed<Map<number, string>>(() => {
    const labels = new Map<number, string>();
    if (formsInUse(props.exam).length < 2) {
        return labels;
    }
    for (const form of props.exam.forms) {
        if (form.kind === "variant" && form.label) {
            labels.set(form.id, form.label);
        }
    }
    return labels;
});

const chosen = ref<number>();
const exerciseId = computed<number | undefined>(
    () => chosen.value ?? results.data.value?.[0]?.exercise_id,
);

/** The answer open in the side panel, and the grid's order for ← and →. */
const openSheet = ref<Stop>();
/** Counts up when the answer panel changed an answer (graded again, its note). */
const panelChanges = ref<number>(0);
function panelChanged(): void {
    panelChanges.value++;
    void results.reload();
    void review.reload();
    emit("changed");
}
const order = ref<number[]>([]);

function openAnswer(sheetId: number, shown: number[]): void {
    order.value = shown;
    openSheet.value = sheetId;
}

interface Column {
    key: "graded" | "flagged" | "by_hand" | "blank" | "stale" | "open";
    label: string;
}

const allColumns = computed<Column[]>(() => [
    { key: "graded", label: t("grading.counts.graded") },
    { key: "flagged", label: t("grading.counts.flagged") },
    { key: "by_hand", label: t("grading.counts.byHand") },
    { key: "blank", label: t("grading.counts.blank") },
    { key: "stale", label: t("grading.counts.stale") },
    { key: "open", label: t("grading.counts.open") },
]);
/** Only the columns with a number other than 0 in some row; the graded answers always. */
const columns = computed<Column[]>(() =>
    allColumns.value.filter(
        ({ key }) => key === "graded" || results.data.value?.some((r) => r[key] > 0),
    ),
);

/** The average as a share of the maximum, for the small bar. */
function share(result: ExerciseResult): number {
    return result.mean_points === null ? 0 : (result.mean_points / result.max_points) * 100;
}
</script>

<template>
    <section class="flex flex-col gap-4" data-grading-results>
        <h2 class="text-lg font-semibold text-highlighted">{{ t("results.title") }}</h2>

        <UAlert
            v-if="results.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(results.error.value)"
        />
        <USkeleton v-else-if="!results.data.value" class="h-32 w-full" />
        <template v-else>
            <div class="overflow-x-auto rounded-lg border border-default">
                <table class="w-full text-sm">
                    <thead class="bg-elevated text-muted">
                        <tr>
                            <th class="px-3 py-2 text-start font-medium">
                                {{ t("results.exercise") }}
                            </th>
                            <th class="px-3 py-2 text-start font-medium">
                                {{ t("results.average") }}
                            </th>
                            <th
                                v-for="column in columns"
                                :key="column.key"
                                class="px-3 py-2 text-end font-medium"
                            >
                                {{ column.label }}
                            </th>
                            <th class="px-3 py-2 text-end font-medium">
                                {{ t("cohort.column") }}
                            </th>
                        </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                        <tr
                            v-for="result in results.data.value"
                            :key="result.exercise_id"
                            class="cursor-pointer transition hover:bg-elevated/60"
                            :class="{ 'bg-primary/10': result.exercise_id === exerciseId }"
                            :data-selected="result.exercise_id === exerciseId"
                            :data-exercise="result.exercise_id"
                            @click="chosen = result.exercise_id"
                        >
                            <td class="px-3 py-2">
                                <button
                                    type="button"
                                    class="flex flex-col items-start text-start focus-visible:outline-2 focus-visible:outline-primary"
                                    @click.stop="chosen = result.exercise_id"
                                >
                                    <span class="font-medium text-highlighted">
                                        <UBadge
                                            v-if="variantOf.get(result.form_id)"
                                            :label="variantOf.get(result.form_id)"
                                            color="neutral"
                                            variant="soft"
                                            size="sm"
                                            class="me-1"
                                        />
                                        {{ t("regions.check.exercise", { label: result.label }) }}
                                    </span>
                                    <span v-if="result.title" class="text-muted">{{
                                        result.title
                                    }}</span>
                                </button>
                            </td>
                            <td class="px-3 py-2">
                                <div class="flex min-w-32 flex-col gap-1">
                                    <span class="tabular-nums text-highlighted" data-average>{{
                                        result.mean_points === null
                                            ? "–"
                                            : t("results.points", {
                                                  points: format.points(result.mean_points),
                                                  max: format.points(result.max_points),
                                              })
                                    }}</span>
                                    <UProgress
                                        :model-value="share(result)"
                                        size="xs"
                                        :color="result.mean_points === null ? 'neutral' : 'primary'"
                                    />
                                </div>
                            </td>
                            <td
                                v-for="column in columns"
                                :key="column.key"
                                class="px-3 py-2 text-end tabular-nums"
                                :class="
                                    result[column.key] === 0 ? 'text-dimmed' : 'text-highlighted'
                                "
                                :data-count="column.key"
                            >
                                {{ result[column.key] }}
                            </td>
                            <td
                                class="px-3 py-2 text-end tabular-nums"
                                :class="
                                    result.cohort === 'failed'
                                        ? 'text-error'
                                        : result.observations > 0
                                          ? 'text-highlighted'
                                          : 'text-dimmed'
                                "
                                :title="t(`cohort.states.${result.cohort}`)"
                                data-count="observations"
                            >
                                <UIcon
                                    v-if="result.cohort === 'failed'"
                                    name="i-lucide-circle-alert"
                                    class="size-4 align-middle"
                                    :aria-label="t('cohort.states.failed')"
                                />
                                <template v-else>{{
                                    result.cohort === "done" ? result.observations : "–"
                                }}</template>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>

            <ResultGrid
                v-if="exerciseId !== undefined"
                :exercise-id="exerciseId"
                :version="`${version}-${String(panelChanges)}`"
                @open="openAnswer"
            />
        </template>

        <AnswerResultPanel
            v-model:stop="openSheet"
            :order="order"
            :reviewing="reviewing"
            :locked="resultsFixed(exam)"
            @changed="panelChanged"
            @reviewed="(found) => (review.data.value = found)"
        />
    </section>
</template>
