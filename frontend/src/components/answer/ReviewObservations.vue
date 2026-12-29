<script setup lang="ts">
/**
 * A stop of the guided review: what the AI found across the class for one exercise. One
 * observation is unfolded at a time, with the answers it names side by side, criterion by
 * criterion; the bar below decides what to do about it (nothing, grade again with a comment, give
 * full points), and the form for that opens here.
 */
import { computed, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { ExerciseAnswers } from "@/api/grading";
import {
    fetchComparison,
    type Comparison,
    type FullPointsInput,
    type RegradeInput,
} from "@/api/review";
import { comparedResults, isBlank, type ComparedResult } from "@/comparison";
import type { Scope } from "@/composables/useActionScope";
import { useResource } from "@/composables/useResource";
import type { Observation, OpenForm } from "@/composables/useReviewing";
import { errorMessage } from "@/i18n";
import { OBSERVATION_ICONS } from "@/results";
import { currentObservations } from "@/review";

import AnswerComparison from "./AnswerComparison.vue";
import FullPointsForm from "./FullPointsForm.vue";
import RegradeForm from "./RegradeForm.vue";

const props = defineProps<{
    exercise: ExerciseAnswers;
    /** The one unfolded. */
    open: Observation | undefined;
    form: OpenForm | undefined;
    busy: boolean;
}>();
const emit = defineEmits<{
    unfold: [observationId: number];
    openAnswer: [sheetId: number];
    seen: [id: number, seen: boolean];
    regrade: [input: RegradeInput];
    points: [input: FullPointsInput];
}>();

const { t } = useI18n();

const observations = computed<Observation[]>(() => currentObservations(props.exercise));

const comparison = useResource<Comparison>(() => fetchComparison(props.exercise.exercise_id));
watch(
    () => props.exercise,
    (now, before) => {
        if (now.exercise_id !== before.exercise_id) {
            comparison.data.value = undefined; // else the old one stays until the new one is in
        }
        void comparison.reload();
    },
);
const results = computed<ComparedResult[]>(() =>
    comparison.data.value ? comparedResults(props.exercise, comparison.data.value) : [],
);
const blank = computed<number[]>(() =>
    props.exercise.answers.filter(isBlank).map((a) => a.sheet_id),
);

/** Sheets the observation names. */
const named = computed<number[]>(() =>
    props.exercise.answers
        .filter((a) => props.open?.pseudonyms.includes(a.pseudonym) && !isBlank(a))
        .map((a) => a.sheet_id),
);
const picked = ref<number[]>([]);
watch(
    () => props.open?.id,
    () => {
        picked.value = named.value;
    },
    { immediate: true },
);
/** Alike answers with different points are about those answers; the rest is about the rule. */
const scope = computed<Scope>(() => (props.open?.type === "consistency" ? "picked" : "everyone"));

const list = useTemplateRef<HTMLElement>("list");
watch(
    () => [props.open?.id, props.form],
    () => {
        const at = list.value?.querySelector(
            props.form ? "form" : `[data-observation="${String(props.open?.id)}"]`,
        );
        at?.scrollIntoView({ behavior: "smooth", block: props.form ? "center" : "nearest" });
    },
    { flush: "post" },
);
</script>

<template>
    <ul ref="list" class="flex flex-col gap-3" data-review-observations>
        <li
            v-for="observation in observations"
            :key="observation.id"
            class="rounded-lg ring-1 ring-default"
            :data-observation="observation.id"
            :data-unfolded="observation.id === open?.id"
        >
            <button
                v-if="observation.id !== open?.id"
                type="button"
                class="flex w-full items-center gap-3 rounded-lg p-3 text-start text-sm hover:bg-elevated/60 focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50"
                :disabled="form !== undefined"
                aria-expanded="false"
                @click="emit('unfold', observation.id)"
            >
                <UBadge
                    :color="observation.type === 'consistency' ? 'warning' : 'neutral'"
                    variant="subtle"
                    size="sm"
                    :icon="OBSERVATION_ICONS[observation.type]"
                    :label="t(`cohort.types.${observation.type}`)"
                    class="shrink-0"
                />
                <span class="min-w-0 flex-1 truncate">{{ observation.description }}</span>
                <span
                    v-if="observation.acknowledged_at"
                    class="flex shrink-0 items-center gap-1 text-primary"
                >
                    <UIcon name="i-lucide-check" class="size-4" />{{ t("review.seen") }}
                </span>
                <UIcon name="i-lucide-chevron-down" class="size-4 shrink-0 text-muted" />
            </button>
            <div v-else class="flex flex-col gap-5 p-5">
                <div class="flex flex-col gap-2">
                    <div class="flex items-center gap-2">
                        <UBadge
                            :color="observation.type === 'consistency' ? 'warning' : 'neutral'"
                            variant="subtle"
                            :icon="OBSERVATION_ICONS[observation.type]"
                            :label="t(`cohort.types.${observation.type}`)"
                        />
                        <UButton
                            v-if="observation.acknowledged_at"
                            class="ms-auto"
                            size="xs"
                            variant="soft"
                            icon="i-lucide-check"
                            :label="t('review.seen')"
                            aria-pressed="true"
                            :disabled="busy"
                            data-seen
                            @click="emit('seen', observation.id, false)"
                        />
                    </div>
                    <p class="text-lg text-pretty text-highlighted">
                        {{ observation.description }}
                    </p>
                    <p class="text-sm text-pretty text-muted" data-question>
                        {{ t(`cohort.questions.${observation.type}`) }}
                    </p>
                </div>

                <UAlert
                    v-if="comparison.error.value"
                    color="error"
                    variant="subtle"
                    icon="i-lucide-circle-alert"
                    :title="errorMessage(comparison.error.value)"
                />
                <USkeleton v-else-if="!comparison.data.value" class="h-72 w-full" />
                <template v-else>
                    <AnswerComparison
                        :key="observation.id"
                        v-model:picked="picked"
                        :results="results"
                        :named="named"
                        :comparison="comparison.data.value"
                        :label="exercise.label"
                        :max-points="exercise.max_points"
                        @open="(id) => emit('openAnswer', id)"
                    />
                    <section
                        v-if="form === 'regrade' || form === 'points'"
                        class="flex flex-col gap-4 rounded-lg bg-elevated/40 p-4 ring-1 ring-default"
                    >
                        <h3 class="font-semibold text-highlighted">
                            {{
                                t(
                                    form === "regrade"
                                        ? "observationActions.regrade"
                                        : "observationActions.points",
                                )
                            }}
                        </h3>
                        <RegradeForm
                            v-if="form === 'regrade'"
                            :comparison="comparison.data.value"
                            :picked="picked"
                            :scope="scope"
                            @send="(input) => emit('regrade', input)"
                        />
                        <FullPointsForm
                            v-else
                            :comparison="comparison.data.value"
                            :picked="picked"
                            :blank="blank"
                            :scope="scope"
                            @give="(input) => emit('points', input)"
                        />
                    </section>
                </template>
            </div>
        </li>
    </ul>
</template>
