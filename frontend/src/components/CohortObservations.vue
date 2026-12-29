<script setup lang="ts">
/**
 * What the cohort pass found for one exercise (spec §4.5, pass 2), above its answers on the
 * Grading step: observations (a common mistake, a question read two ways, a gap in the rubric)
 * and consistency warnings, each with the answers it names (a click opens one). Those of an
 * older pass stay visible, greyed, until the next run makes a new one. On the Review step each is
 * ticked off as seen.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import InfoTip from "@/components/InfoTip.vue";
import { OBSERVATION_ICONS, showNames, whose } from "@/results";

const props = defineProps<{
    found: ExerciseAnswers;
    /** Each has a button to tick it off. */
    tickable?: boolean;
    /** Instead of "AI observations", e.g. with the exercise. */
    title?: string;
}>();
const emit = defineEmits<{ open: [sheetId: number]; seen: [id: number, seen: boolean] }>();

const { t } = useI18n();

const byPseudonym = computed<Map<string, AnswerResult>>(
    () => new Map(props.found.answers.map((answer) => [answer.pseudonym, answer])),
);

/** The observations shown belong to an older pass: the grades they're about have changed. */
const outOfDate = computed<boolean>(
    () => props.found.cohort !== "done" && props.found.cohort !== "failed",
);

/** Nothing found means nothing shown: the card appears only with something to look at. */
const shown = computed<boolean>(
    () =>
        props.found.cohort === "failed" ||
        (props.found.cohort !== "off" && props.found.observations.length > 0),
);

function openAnswer(pseudonym: string): void {
    const answer: AnswerResult | undefined = byPseudonym.value.get(pseudonym);
    if (answer) {
        emit("open", answer.sheet_id);
    }
}

function label(pseudonym: string): string {
    const answer: AnswerResult | undefined = byPseudonym.value.get(pseudonym);
    return answer ? whose(answer, showNames.value) : pseudonym;
}
</script>

<template>
    <section
        v-if="shown"
        class="flex flex-col gap-3 rounded-lg border border-default p-4"
        data-observations
    >
        <div class="flex flex-wrap items-center gap-2">
            <h3 class="font-semibold text-highlighted">{{ title ?? t("cohort.title") }}</h3>
            <InfoTip :text="t('cohort.info')" />
            <UBadge
                v-if="outOfDate"
                color="neutral"
                variant="subtle"
                size="sm"
                icon="i-lucide-history"
                :label="t('cohort.outOfDate')"
                data-out-of-date
            />
        </div>
        <p v-if="found.cohort === 'failed'" class="text-sm text-muted" data-cohort-failed>
            {{ t("cohort.failed") }}
        </p>
        <ul v-else class="flex flex-col gap-3" :class="{ 'opacity-60': outOfDate }">
            <li
                v-for="observation in found.observations"
                :key="observation.id"
                class="flex flex-col gap-1.5"
                :data-observation="observation.type"
            >
                <div class="flex flex-wrap items-start gap-x-3 gap-y-1">
                    <UBadge
                        :color="observation.type === 'consistency' ? 'warning' : 'neutral'"
                        variant="subtle"
                        size="sm"
                        :icon="OBSERVATION_ICONS[observation.type]"
                        :label="t(`cohort.types.${observation.type}`)"
                        class="shrink-0"
                    />
                    <p class="min-w-0 flex-1 text-sm text-pretty text-highlighted">
                        {{ observation.description }}
                    </p>
                    <UButton
                        v-if="tickable && !outOfDate"
                        size="xs"
                        :color="observation.acknowledged_at ? 'primary' : 'neutral'"
                        :variant="observation.acknowledged_at ? 'soft' : 'outline'"
                        :icon="observation.acknowledged_at ? 'i-lucide-check' : 'i-lucide-eye'"
                        :label="
                            observation.acknowledged_at ? t('review.seen') : t('review.markSeen')
                        "
                        :aria-pressed="observation.acknowledged_at !== null"
                        data-seen
                        @click="emit('seen', observation.id, observation.acknowledged_at === null)"
                    />
                </div>
                <div v-if="observation.pseudonyms.length > 0" class="flex flex-wrap gap-1">
                    <template v-for="pseudonym in observation.pseudonyms" :key="pseudonym">
                        <UButton
                            v-if="byPseudonym.get(pseudonym)"
                            size="xs"
                            color="neutral"
                            variant="soft"
                            :class="{ 'font-mono': !showNames }"
                            :label="label(pseudonym)"
                            data-named
                            @click="openAnswer(pseudonym)"
                        />
                        <UBadge v-else color="neutral" variant="outline" class="font-mono">
                            {{ pseudonym }}
                        </UBadge>
                    </template>
                </div>
            </li>
        </ul>
    </section>
    <p v-else-if="found.cohort === 'too_few'" class="text-sm text-muted" data-cohort-too-few>
        {{ t("cohort.tooFew") }}
    </p>
</template>
