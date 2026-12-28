<script setup lang="ts">
/** Marks an evaluation exam: a past exam graded by hand, to measure how well the AI grades. */
import { useI18n } from "vue-i18n";

defineProps<{ size?: "sm" | "md" | "lg" }>();
const { t } = useI18n();
</script>

<template>
    <UBadge
        :label="t('exams.evaluationBadge')"
        icon="i-lucide-chart-column"
        color="secondary"
        variant="subtle"
        :size="size ?? 'md'"
        :title="t('exams.evaluationHelp')"
        data-evaluation-badge
    />
</template>
