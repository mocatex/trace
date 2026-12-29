<script setup lang="ts">
/** "Late exam": shown while a student without a copy can still write the exam. */
import { useI18n } from "vue-i18n";

import type { LateExams } from "@/composables/useLateExams";

defineProps<{ late: LateExams; variant: "ghost" | "outline" }>();
const { t } = useI18n();
</script>

<template>
    <UTooltip v-if="late.possible.value" :text="t('lateExams.buttonHint')">
        <UButton
            icon="i-lucide-calendar-clock"
            color="neutral"
            :variant="variant"
            size="sm"
            :label="t('lateExams.button')"
            data-late-exam
            @click="late.open"
        />
    </UTooltip>
</template>
