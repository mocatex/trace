<script setup lang="ts">
/** The Review step: once every answer is graded, checking the AI's grades (ReviewPanel); after
 * the release only looking at them. */
import { useI18n } from "vue-i18n";

import EmptyState from "@/components/EmptyState.vue";
import { resultsFixed } from "@/examState";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";
import ReleasedReview from "./ReleasedReview.vue";
import ReviewPanel from "./ReviewPanel.vue";

const { t } = useI18n();
const exam = useExamOfPage();
</script>

<template>
    <template v-if="exam.data.value">
        <ReviewPanel v-if="exam.data.value.status === 'review'" :exam="exam.data.value" />
        <ReleasedReview v-else-if="resultsFixed(exam.data.value)" :exam="exam.data.value" />
        <div v-else class="flex flex-col items-center gap-4">
            <EmptyState icon="i-lucide-eye" :text="t('review.notYet')" class="w-full" />
            <UButton
                icon="i-lucide-sparkles"
                color="neutral"
                variant="outline"
                :label="t('review.toGrading')"
                :to="paths.exam(exam.data.value.id, 'grading')"
            />
        </div>
    </template>
</template>
