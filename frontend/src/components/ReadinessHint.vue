<script setup lang="ts">
/** One line for an exam in setup or with its scans coming in: the first thing it still needs;
 * in setup "Ready for the scans" when nothing is missing. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { readinessIssues, type Issue, type Readiness } from "@/examState";

const props = defineProps<{ exam: Readiness }>();

const { t } = useI18n();
const issue = computed<Issue | undefined>(() => readinessIssues(props.exam)[0]);
</script>

<template>
    <span
        v-if="issue || exam.status === 'setup'"
        :class="[
            'flex min-w-0 items-center gap-1.5 text-sm',
            issue ? 'text-warning' : 'text-success',
        ]"
    >
        <UIcon :name="issue?.icon ?? 'i-lucide-circle-check'" class="size-4 shrink-0" />
        <span class="truncate">{{ issue ? t(issue.key, issue.n) : t("exams.ready") }}</span>
    </span>
</template>
