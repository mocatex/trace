<script setup lang="ts">
/**
 * What an imported exercise still needs, beside its rubric badge: the AI drafting it (or
 * having failed), "Check" until it's opened, and the AI's open notes. Nothing for exercises
 * made by hand.
 */
import { useI18n } from "vue-i18n";

import type { ExerciseSummary } from "@/api/exams";

defineProps<{
    exercise: Pick<ExerciseSummary, "ai_draft" | "needs_check" | "open_note_count">;
}>();
const { t } = useI18n();
</script>

<template>
    <UBadge
        v-if="exercise.ai_draft === 'waiting'"
        :label="t('exercises.aiDrafting')"
        icon="i-lucide-loader-circle"
        color="primary"
        variant="soft"
        :ui="{ leadingIcon: 'animate-spin' }"
        data-ai-drafting
    />
    <UBadge
        v-else-if="exercise.ai_draft === 'failed'"
        :label="t('exercises.draftFailed')"
        icon="i-lucide-circle-x"
        color="error"
        variant="subtle"
        data-draft-failed
    />
    <UBadge
        v-if="exercise.needs_check"
        :label="t('exercises.check')"
        icon="i-lucide-eye"
        color="warning"
        variant="subtle"
        data-needs-check
    />
    <UBadge
        v-if="exercise.open_note_count > 0"
        :label="t('exercises.notesN', { n: exercise.open_note_count }, exercise.open_note_count)"
        icon="i-lucide-message-square-warning"
        color="warning"
        variant="outline"
        data-open-notes
    />
</template>
