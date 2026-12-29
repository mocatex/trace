<script setup lang="ts">
/** The review once the reports are out: everyone's points and marks to look at, no changes. */
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { fetchReview, type Review } from "@/api/review";
import AnswerResultPanel from "@/components/AnswerResultPanel.vue";
import ReadOnlyLine from "@/components/ReadOnlyLine.vue";
import ReviewTable from "@/components/ReviewTable.vue";
import { useResource } from "@/composables/useResource";
import { formsInUse } from "@/examState";
import { errorMessage } from "@/i18n";
import { showNames } from "@/results";
import type { Stop } from "@/review";

const props = defineProps<{ exam: Exam }>();

const { t } = useI18n();
const review = useResource<Review>(() => fetchReview(props.exam.id));

const shown = ref<Stop>();
const order = ref<Stop[]>([]);
function open(stop: Stop, among: Stop[]): void {
    order.value = among;
    shown.value = stop;
}
</script>

<template>
    <div class="flex flex-col gap-6" data-released-review>
        <div class="flex flex-wrap items-center justify-between gap-4">
            <ReadOnlyLine :text="t('review.released')" />
            <USwitch v-model="showNames" :label="t('results.showNames')" size="sm" />
        </div>
        <UAlert
            v-if="review.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(review.error.value)"
        />
        <USkeleton v-else-if="!review.data.value" class="h-64 w-full" />
        <ReviewTable
            v-else
            :forms="formsInUse(exam)"
            :review="review.data.value"
            @open="open"
            @renamed="review.reload"
        />
        <AnswerResultPanel v-model:stop="shown" :order="order" locked />
    </div>
</template>
