<script setup lang="ts">
/** A grade's points per criterion and its feedback to the student: the AI's or the teacher's. */
import { useI18n } from "vue-i18n";

import type { CriterionPoints as CriterionPointsType } from "@/api/grading";
import InfoTip from "@/components/InfoTip.vue";

import CriterionPoints from "./CriterionPoints.vue";

defineProps<{
    title: string;
    breakdown: CriterionPointsType[];
    feedback: string;
    /** After the title, in grey. */
    about?: string;
}>();

const { t } = useI18n();
</script>

<template>
    <section v-if="breakdown.length > 0" class="flex flex-col gap-2">
        <h3 class="font-semibold text-highlighted">
            {{ title }}
            <span v-if="about" class="font-normal text-muted">· {{ about }}</span>
        </h3>
        <CriterionPoints :items="breakdown" />
    </section>

    <section v-if="feedback" class="flex flex-col gap-2">
        <h3 class="flex items-center gap-1.5 font-semibold text-highlighted">
            {{ t("results.feedback") }}
            <InfoTip :text="t('results.feedbackHint')" />
        </h3>
        <p
            class="rounded-lg p-3 text-sm whitespace-pre-wrap text-highlighted ring-1 ring-default"
            data-feedback
        >
            {{ feedback }}
        </p>
    </section>
</template>
