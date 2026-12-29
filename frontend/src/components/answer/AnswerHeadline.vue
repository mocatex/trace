<script setup lang="ts">
/** An answer's points in large, and whose result they are or what's open about it. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerDetail } from "@/api/grading";
import { useFormat } from "@/composables/useFormat";
import { resultLook } from "@/results";

const props = defineProps<{ detail: AnswerDetail; canRegrade: boolean }>();
const emit = defineEmits<{ regrade: [] }>();

const { t } = useI18n();
const format = useFormat();

const STATE_KEYS = {
    graded: "results.state.graded",
    blank: "results.state.blank",
    failed: "results.state.failed",
    stale: "results.state.stale",
    open: "results.state.open",
} as const;

const answer = computed(() => props.detail.answer);
const stateLabel = computed<string>(() => {
    if (answer.value.own) {
        return t("review.yourPoints");
    }
    return answer.value.state === "graded" && answer.value.flags.length > 0
        ? t("grading.counts.flagged")
        : t(STATE_KEYS[answer.value.state]);
});
</script>

<template>
    <div class="flex flex-wrap items-center gap-3">
        <p
            v-if="answer.points !== null"
            class="text-3xl font-semibold text-highlighted tabular-nums"
            data-total
        >
            {{
                t("results.points", {
                    points: format.points(answer.points),
                    max: format.points(detail.max_points),
                })
            }}
        </p>
        <UBadge
            :color="resultLook(answer).color"
            :icon="resultLook(answer).icon"
            variant="subtle"
            :label="stateLabel"
            data-state-badge
        />
        <UButton
            v-if="canRegrade"
            class="ms-auto"
            size="sm"
            color="neutral"
            variant="outline"
            icon="i-lucide-refresh-cw"
            :label="t('notes.gradeAgain')"
            data-grade-again
            @click="emit('regrade')"
        />
    </div>
</template>
