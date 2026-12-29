<script setup lang="ts">
/** An exercise's blank answers in the review: small pictures, confirmed all at once. One that
 * isn't blank opens on click, to get own points. Once confirmed, they fold into one line. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import AnswerThumbs from "@/components/answer/AnswerThumbs.vue";
import InfoTip from "@/components/InfoTip.vue";
import type { ReviewAnswer } from "@/review";

const props = defineProps<{ answers: ReviewAnswer[]; busy: boolean }>();
const emit = defineEmits<{
    open: [sheetId: number];
    confirm: [gradeIds: number[]];
    undo: [gradeIds: number[]];
}>();

const { t } = useI18n();

const open = computed<ReviewAnswer[]>(() => props.answers.filter((a) => a.item.state === "open"));

function ids(answers: ReviewAnswer[]): number[] {
    return answers.map((a) => a.item.grade_id);
}
</script>

<template>
    <div class="flex flex-col gap-3 rounded-lg p-3 ring-1 ring-default" data-blank-answers>
        <div class="flex flex-wrap items-center gap-2 text-sm">
            <UIcon name="i-lucide-circle-slash" class="size-4 text-muted" />
            <span class="font-medium text-highlighted">{{
                t("review.blank", { n: answers.length }, answers.length)
            }}</span>
            <InfoTip :text="t('review.blankHint')" />
            <UButton
                v-if="open.length > 0"
                class="ms-auto"
                size="sm"
                icon="i-lucide-check"
                :label="t('review.confirmBlank', { n: open.length }, open.length)"
                :loading="busy"
                data-confirm-blank
                @click="emit('confirm', ids(open))"
            />
            <template v-else>
                <span class="ms-auto flex items-center gap-1.5 font-medium text-primary">
                    <UIcon name="i-lucide-check" class="size-4" />{{ t("review.blankConfirmed") }}
                </span>
                <UButton
                    size="xs"
                    color="neutral"
                    variant="ghost"
                    :label="t('review.undoBlank')"
                    :disabled="busy"
                    data-undo-blank
                    @click="emit('undo', ids(answers))"
                />
            </template>
        </div>
        <AnswerThumbs
            v-if="open.length > 0"
            :answers="open.map((a) => a.answer)"
            :label="open[0]?.exercise.label ?? ''"
            @open="(id) => emit('open', id)"
        />
    </div>
</template>
