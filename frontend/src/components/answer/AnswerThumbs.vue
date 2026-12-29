<script setup lang="ts">
/** Several answers to one exercise side by side, as small pictures, to compare them or to see
 * that they're blank. A click opens one. */
import { useI18n } from "vue-i18n";

import type { AnswerResult } from "@/api/grading";
import { useFormat } from "@/composables/useFormat";
import { showNames, whose } from "@/results";

defineProps<{
    answers: AnswerResult[];
    /** The exercise's label. */
    label: string;
    /** Shows each answer's points, out of these. */
    maxPoints?: number;
}>();
const emit = defineEmits<{ open: [sheetId: number] }>();

const { t } = useI18n();
const format = useFormat();
</script>

<template>
    <ul class="grid gap-3" style="grid-template-columns: repeat(auto-fill, minmax(11rem, 1fr))">
        <li v-for="answer in answers" :key="answer.sheet_id">
            <button
                type="button"
                class="flex w-full flex-col gap-1.5 rounded-lg p-2 text-start text-xs ring-1 ring-default transition hover:bg-elevated/60 hover:ring-primary focus-visible:outline-2 focus-visible:outline-primary"
                :data-thumb="answer.sheet_id"
                @click="emit('open', answer.sheet_id)"
            >
                <span class="flex w-full items-baseline gap-2">
                    <span class="shrink-0 font-medium text-highlighted">{{
                        t("regions.copy", { n: answer.copy_number })
                    }}</span>
                    <span
                        class="min-w-0 flex-1 truncate text-muted"
                        :class="{ 'font-mono': !(showNames && answer.student) }"
                        >{{ whose(answer, showNames) }}</span
                    >
                    <span
                        v-if="maxPoints !== undefined && answer.points !== null"
                        class="shrink-0 font-medium text-highlighted tabular-nums"
                        >{{
                            t("results.points", {
                                points: format.points(answer.points),
                                max: format.points(maxPoints),
                            })
                        }}</span
                    >
                </span>
                <template v-for="(part, index) in answer.parts" :key="index">
                    <img
                        v-if="part.grid_url"
                        :src="part.grid_url"
                        loading="lazy"
                        class="block w-full rounded-sm bg-white ring-1 ring-default"
                        :alt="
                            t('regions.check.alt', {
                                copy: answer.copy_number,
                                label,
                                n: index + 1,
                            })
                        "
                    />
                </template>
            </button>
        </li>
    </ul>
</template>
