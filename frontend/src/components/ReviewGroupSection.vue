<script setup lang="ts">
/** What there is to check for one exercise, on the Review step: a line each for the AI's
 * observations, the answers and the blank ones, in the guided review's order. Once everything is
 * checked it folds into its heading, which opens it again. */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import ReviewAnswerCard from "@/components/ReviewAnswerCard.vue";
import ReviewStopLine from "@/components/ReviewStopLine.vue";
import { currentObservations, exerciseStop, type ReviewGroup, type Stop } from "@/review";

const props = defineProps<{
    group: ReviewGroup;
    /** With its variant. */
    title: string;
    /** Everything is checked. */
    done: boolean;
}>();
const emit = defineEmits<{ open: [stop: Stop] }>();

const { t } = useI18n();

const id = computed<number>(() => props.group.exercise.exercise_id);
const answers = computed(() => [...props.group.single, ...props.group.blank]);
const checked = computed<number>(() => answers.value.filter((a) => a.item.state !== "open").length);
const observations = computed(() => currentObservations(props.group.exercise));
const seen = computed<number>(
    () => observations.value.filter((o) => o.acknowledged_at !== null).length,
);
const empty = computed<boolean>(() => answers.value.length + observations.value.length === 0);

/** Opened again although everything is checked. */
const unfolded = ref<boolean>(false);
const open = computed<boolean>(() => !props.done || unfolded.value);
</script>

<template>
    <section class="flex flex-col gap-3" :data-review-group="id">
        <component
            :is="done ? 'button' : 'div'"
            :type="done ? 'button' : undefined"
            :aria-expanded="done ? open : undefined"
            class="flex w-full items-center gap-2 text-start"
            :class="{
                'rounded-lg px-3 py-2 ring-1 ring-default transition hover:bg-elevated/60 focus-visible:outline-2 focus-visible:outline-primary':
                    done,
            }"
            :data-fold="done"
            @click="unfolded = done && !unfolded"
        >
            <UIcon v-if="done" name="i-lucide-check" class="size-4 shrink-0 text-primary" />
            <h2 class="flex min-w-0 flex-1 items-baseline gap-2 font-semibold text-highlighted">
                <span class="shrink-0">{{ title }}</span>
                <span class="min-w-0 truncate text-sm font-normal text-muted">{{
                    group.exercise.title
                }}</span>
            </h2>
            <span v-if="answers.length > 0" class="shrink-0 text-sm text-muted tabular-nums">{{
                t("review.groupProgress", { n: checked, of: answers.length })
            }}</span>
            <UIcon
                v-if="done"
                name="i-lucide-chevron-down"
                class="size-4 shrink-0 text-muted transition"
                :class="{ 'rotate-180': open }"
            />
        </component>
        <template v-if="open">
            <p v-if="empty" class="text-sm text-muted">{{ t("review.nothing") }}</p>
            <ul
                v-else
                class="grid gap-2"
                style="grid-template-columns: repeat(auto-fill, minmax(19rem, 1fr))"
            >
                <li v-if="observations.length > 0">
                    <ReviewStopLine
                        icon="i-lucide-lightbulb"
                        :label="t('cohort.title')"
                        :state="t('review.seenOf', { n: seen, of: observations.length })"
                        :done="seen === observations.length"
                        data-observations-line
                        @open="emit('open', exerciseStop('observations', id))"
                    />
                </li>
                <li v-for="found in group.single" :key="found.item.sheet_id">
                    <ReviewAnswerCard :of="found" @open="emit('open', found.item.sheet_id)" />
                </li>
                <li v-if="group.blank.length > 0">
                    <ReviewStopLine
                        icon="i-lucide-circle-slash"
                        :label="t('review.blank', { n: group.blank.length }, group.blank.length)"
                        :done="group.blank.every((a) => a.item.state !== 'open')"
                        data-blank-line
                        @open="emit('open', exerciseStop('blank', id))"
                    />
                </li>
            </ul>
            <p
                v-if="group.exercise.cohort === 'failed'"
                class="text-sm text-muted"
                data-cohort-failed
            >
                {{ t("cohort.failed") }}
            </p>
        </template>
    </section>
</template>
