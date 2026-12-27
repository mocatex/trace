<script setup lang="ts">
/**
 * One exercise's answers with their results: each answer's picture (as the AI got it) with its
 * points on it, those to grade by hand and the flagged ones first. A click opens the answer in
 * full (`open`, with the order shown, for ← and →).
 */
import type { TabsItem } from "@nuxt/ui";
import { useLocalStorage } from "@vueuse/core";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchExerciseAnswers, type AnswerResult, type ExerciseAnswers } from "@/api/grading";
import EmptyState from "@/components/EmptyState.vue";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { resultLook, resultOrder, showNames, whose } from "@/results";
import { SWITCH_UI } from "@/switches";

const props = defineProps<{
    exerciseId: number;
    /** Changes whenever the run has graded more: the grid loads again. */
    version: string;
}>();
const emit = defineEmits<{ open: [sheetId: number, order: number[]] }>();

const { t } = useI18n();
const format = useFormat();

const found = useResource<ExerciseAnswers>(() => fetchExerciseAnswers(props.exerciseId));
watch(
    () => props.exerciseId,
    () => {
        found.data.value = undefined; // not the last exercise's answers meanwhile
        void found.reload();
    },
);
watch(
    () => props.version,
    () => void found.reload(),
);

const answers = computed<AnswerResult[]>(() => resultOrder(found.data.value?.answers ?? []));

type GridSize = "s" | "m" | "l";
const size = useLocalStorage<GridSize>("trace-results-size", "m");
const WIDTH: Record<GridSize, string> = { s: "11rem", m: "17rem", l: "26rem" };
const sizes = computed<TabsItem[]>(() => [
    { label: "S", value: "s", "aria-label": t("scans.strip.small") },
    { label: "M", value: "m", "aria-label": t("scans.strip.medium") },
    { label: "L", value: "l", "aria-label": t("scans.strip.large") },
]);

/** "3 / 4", "Blank", "By hand", "Not graded yet". */
function pointsText(answer: AnswerResult): string {
    const max: number = found.data.value?.max_points ?? 0;
    if (answer.state === "failed") {
        return t("results.byHand");
    }
    if (answer.state === "open") {
        return t("results.open");
    }
    return t("results.points", {
        points: format.points(answer.points ?? 0),
        max: format.points(max),
    });
}

function open(answer: AnswerResult): void {
    emit(
        "open",
        answer.sheet_id,
        answers.value.map((a) => a.sheet_id),
    );
}
</script>

<template>
    <div class="flex flex-col gap-4" data-result-grid>
        <div class="flex flex-wrap items-center justify-between gap-3">
            <p v-if="found.data.value" class="text-sm text-muted">
                <span class="font-semibold text-highlighted">{{
                    t("regions.check.exercise", { label: found.data.value.label })
                }}</span>
                <span v-if="found.data.value.title"> · {{ found.data.value.title }}</span>
            </p>
            <div class="ms-auto flex flex-wrap items-center gap-4">
                <USwitch
                    v-model="showNames"
                    :label="t('results.showNames')"
                    size="sm"
                    data-show-names
                />
                <UTabs
                    v-model="size"
                    :items="sizes"
                    :content="false"
                    variant="pill"
                    color="neutral"
                    size="sm"
                    :ui="SWITCH_UI"
                    :aria-label="t('regions.check.size')"
                />
            </div>
        </div>

        <UAlert
            v-if="found.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(found.error.value)"
        />
        <EmptyState
            v-else-if="found.data.value && answers.length === 0"
            icon="i-lucide-layout-grid"
            :text="t('results.noAnswers')"
        />
        <ul
            v-else
            class="grid gap-4"
            :style="{ gridTemplateColumns: `repeat(auto-fill, minmax(${WIDTH[size]}, 1fr))` }"
        >
            <template v-if="!found.data.value">
                <li v-for="n in 6" :key="n"><USkeleton class="aspect-[4/3] w-full" /></li>
            </template>
            <li v-for="answer in answers" v-else :key="answer.sheet_id">
                <article
                    class="relative flex flex-col gap-2 rounded-lg p-2 ring-1 transition hover:bg-elevated/60 hover:ring-primary"
                    :class="[
                        resultLook(answer).color === 'warning'
                            ? 'ring-warning/50'
                            : resultLook(answer).color === 'error'
                              ? 'ring-error/50'
                              : 'ring-default',
                        { 'opacity-60': answer.state === 'stale' || answer.state === 'open' },
                    ]"
                    :data-answer="answer.sheet_id"
                    :data-state="answer.state"
                >
                    <div class="flex items-center gap-1.5 text-sm">
                        <!-- Covers the whole card (after:inset-0): a click anywhere opens it. -->
                        <button
                            type="button"
                            class="flex min-w-0 flex-col items-start text-start after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-primary"
                            :aria-label="t('results.openAnswer', { copy: answer.copy_number })"
                            data-open
                            @click="open(answer)"
                        >
                            <span class="font-semibold text-highlighted">{{
                                t("regions.copy", { n: answer.copy_number })
                            }}</span>
                            <span
                                class="max-w-full truncate text-xs text-muted"
                                :class="{ 'font-mono': !(showNames && answer.student) }"
                                data-whose
                                >{{ whose(answer, showNames) }}</span
                            >
                        </button>
                        <UBadge
                            class="ms-auto shrink-0 tabular-nums"
                            :color="resultLook(answer).color"
                            :icon="resultLook(answer).icon"
                            variant="subtle"
                            :label="pointsText(answer)"
                            data-points
                        />
                    </div>
                    <p v-if="answer.state === 'stale'" class="text-xs text-muted" data-stale-note>
                        {{ t("results.staleShort") }}
                    </p>
                    <!-- pointer-events-none: a click on a picture opens the answer too. -->
                    <template v-for="(part, index) in answer.parts" :key="index">
                        <img
                            v-if="part.grid_url"
                            :src="part.grid_url"
                            loading="lazy"
                            class="pointer-events-none block w-full rounded-sm bg-white ring-1 ring-default"
                            :alt="
                                t('regions.check.alt', {
                                    copy: answer.copy_number,
                                    label: found.data.value?.label ?? '',
                                    n: index + 1,
                                })
                            "
                        />
                    </template>
                </article>
            </li>
        </ul>
    </div>
</template>
