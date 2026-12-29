<script setup lang="ts">
/**
 * A stop of the guided review: what the AI found across the class for one exercise, each with
 * the answers it names side by side. The first one not seen yet is framed: the main button (and
 * Enter) ticks that one off.
 */
import { computed, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import { OBSERVATION_ICONS } from "@/results";
import { currentObservations } from "@/review";

import AnswerThumbs from "./AnswerThumbs.vue";

const props = defineProps<{ exercise: ExerciseAnswers; busy: boolean }>();
const emit = defineEmits<{ open: [sheetId: number]; seen: [id: number, seen: boolean] }>();

const { t } = useI18n();

const observations = computed(() => currentObservations(props.exercise));
const first = computed<number | undefined>(
    () => observations.value.find((o) => o.acknowledged_at === null)?.id,
);

const list = useTemplateRef<HTMLElement>("list");
watch(
    first,
    (id, before) => {
        // Ticked one off: the next one may be further down.
        if (id !== undefined && before !== undefined) {
            list.value
                ?.querySelector(`[data-observation="${String(id)}"]`)
                ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
    },
    { flush: "post" },
);

function named(pseudonyms: string[]): AnswerResult[] {
    return pseudonyms.flatMap(
        (pseudonym) => props.exercise.answers.find((a) => a.pseudonym === pseudonym) ?? [],
    );
}
</script>

<template>
    <ul ref="list" class="flex flex-col gap-4" data-review-observations>
        <li
            v-for="observation in observations"
            :key="observation.id"
            class="flex flex-col gap-3 rounded-lg p-4"
            :class="observation.id === first ? 'ring-2 ring-primary' : 'ring-1 ring-default'"
            :data-observation="observation.id"
        >
            <div class="flex flex-wrap items-start gap-x-3 gap-y-2">
                <UBadge
                    :color="observation.type === 'consistency' ? 'warning' : 'neutral'"
                    variant="subtle"
                    :icon="OBSERVATION_ICONS[observation.type]"
                    :label="t(`cohort.types.${observation.type}`)"
                    class="shrink-0"
                />
                <p class="min-w-60 flex-1 text-pretty text-highlighted">
                    {{ observation.description }}
                </p>
                <UButton
                    size="sm"
                    :color="observation.acknowledged_at ? 'primary' : 'neutral'"
                    :variant="observation.acknowledged_at ? 'soft' : 'outline'"
                    :icon="observation.acknowledged_at ? 'i-lucide-check' : 'i-lucide-eye'"
                    :label="observation.acknowledged_at ? t('review.seen') : t('review.markSeen')"
                    :aria-pressed="observation.acknowledged_at !== null"
                    :disabled="busy"
                    data-seen
                    @click="emit('seen', observation.id, observation.acknowledged_at === null)"
                />
            </div>
            <AnswerThumbs
                v-if="named(observation.pseudonyms).length > 0"
                :answers="named(observation.pseudonyms)"
                :label="exercise.label"
                :max-points="exercise.max_points"
                @open="(id) => emit('open', id)"
            />
        </li>
    </ul>
</template>
