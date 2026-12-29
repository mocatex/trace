<script setup lang="ts">
/** An answer to check, as one line on the Review step: why it's there, whose it is (or which
 * exercise), its points and what was decided. A click opens it. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { useFormat } from "@/composables/useFormat";
import { showNames, whose } from "@/results";
import type { ReviewAnswer } from "@/review";

const props = defineProps<{
    of: ReviewAnswer;
    /** The heading above names the student: show the exercise. */
    byStudent: boolean;
}>();
const emit = defineEmits<{ open: [] }>();

const { t } = useI18n();
const format = useFormat();

const ICONS = {
    flag: "i-lucide-flag",
    consistency: "i-lucide-scale",
    sample: "i-lucide-dices",
    blank: "i-lucide-circle-slash",
} as const;
const why = computed(() => {
    const { answer, item } = props.of;
    const reason = answer.state === "blank" ? "blank" : item.reason;
    return reason ? { icon: ICONS[reason], text: t(`review.why.${reason}`) } : undefined;
});
const points = computed<string>(() =>
    props.of.answer.points === null
        ? t("results.byHand")
        : t("results.points", {
              points: format.points(props.of.answer.points),
              max: format.points(props.of.exercise.max_points),
          }),
);
</script>

<template>
    <button
        type="button"
        class="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-start text-sm ring-1 ring-default transition hover:bg-elevated/60 hover:ring-primary focus-visible:outline-2 focus-visible:outline-primary"
        :class="{ 'bg-elevated/40': of.item.state !== 'open' }"
        :aria-label="
            t('review.openAnswer', {
                copy: of.answer.copy_number,
                label: of.exercise.label,
                state: t(`review.state.${of.item.state}`),
            })
        "
        :data-review-answer="of.item.sheet_id"
        :data-review-state="of.item.state"
        @click="emit('open')"
    >
        <UIcon
            v-if="why"
            :name="why.icon"
            class="size-4 shrink-0"
            :class="
                of.item.state !== 'open'
                    ? 'text-dimmed'
                    : of.item.reason === 'sample' || of.answer.state === 'blank'
                      ? 'text-muted'
                      : 'text-warning'
            "
            :title="why.text"
        />
        <span v-else class="size-4 shrink-0" />
        <span v-if="byStudent" class="min-w-0 flex-1 truncate font-medium text-highlighted">
            {{ t("regions.check.exercise", { label: of.exercise.label }) }}
        </span>
        <span v-else class="flex min-w-0 flex-1 items-baseline gap-2">
            <span class="shrink-0 font-medium text-highlighted">{{
                t("regions.copy", { n: of.answer.copy_number })
            }}</span>
            <span
                class="truncate text-xs text-muted"
                :class="{ 'font-mono': !(showNames && of.answer.student) }"
                >{{ whose(of.answer, showNames) }}</span
            >
        </span>
        <span
            class="shrink-0 tabular-nums"
            :class="of.answer.points === null ? 'font-medium text-error' : 'text-highlighted'"
            >{{ points }}</span
        >
        <UIcon
            :name="
                of.item.state === 'approved'
                    ? 'i-lucide-check'
                    : of.item.state === 'overridden'
                      ? 'i-lucide-pen-line'
                      : 'i-lucide-chevron-right'
            "
            class="size-4 shrink-0"
            :class="of.item.state === 'open' ? 'text-dimmed' : 'text-primary'"
        />
    </button>
</template>
