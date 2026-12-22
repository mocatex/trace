<script setup lang="ts">
/** One line for an exam in setup: the first thing it still needs, or "Ready for the scans". */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamSummary } from "@/api/exams";
import { readinessIssues, type Issue } from "@/examState";

const props = defineProps<{
    exam: Pick<ExamSummary, "status" | "exercise_count" | "open_rubrics" | "totals_differ">;
}>();

const { t } = useI18n();
const issue = computed<Issue | undefined>(() => readinessIssues(props.exam)[0]);
</script>

<template>
    <span
        :class="[
            'flex min-w-0 items-center gap-1.5 text-sm',
            issue ? 'text-warning' : 'text-success',
        ]"
    >
        <UIcon :name="issue?.icon ?? 'i-lucide-circle-check'" class="size-4 shrink-0" />
        <span class="truncate">{{ issue ? t(issue.key, issue.n) : t("exams.ready") }}</span>
    </span>
</template>
