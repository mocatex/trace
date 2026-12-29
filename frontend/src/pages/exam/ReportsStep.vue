<script setup lang="ts">
/** The Reports step (spec §4.7): from the review on, everyone's report (ReportsPanel); once
 * they are out also while a late exam goes through the earlier steps. */
import { useI18n } from "vue-i18n";

import EmptyState from "@/components/EmptyState.vue";
import { reportsOut, resultsFixed } from "@/examState";

import { useExamOfPage } from "./examContext";
import ReportsPanel from "./ReportsPanel.vue";

const { t } = useI18n();
const exam = useExamOfPage();
</script>

<template>
    <template v-if="exam.data.value">
        <ReportsPanel
            v-if="
                exam.data.value.status === 'review' ||
                resultsFixed(exam.data.value) ||
                reportsOut(exam.data.value)
            "
            :exam="exam.data.value"
        />
        <EmptyState v-else icon="i-lucide-file-text" :text="t('reports.notYet')" />
    </template>
</template>
