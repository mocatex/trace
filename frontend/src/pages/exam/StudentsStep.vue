<script setup lang="ts">
/** The Students step: needs the scans started (StudentsPanel matches the copies). */
import { useI18n } from "vue-i18n";

import EmptyState from "@/components/EmptyState.vue";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";
import StudentsPanel from "./StudentsPanel.vue";

const { t } = useI18n();
const exam = useExamOfPage();
</script>

<template>
    <template v-if="exam.data.value">
        <div v-if="exam.data.value.status === 'setup'" class="flex flex-col items-center gap-4">
            <EmptyState
                icon="i-lucide-user-check"
                :text="t('matching.notStarted')"
                class="w-full"
            />
            <UButton
                icon="i-lucide-scan-line"
                color="neutral"
                variant="outline"
                :label="t('regions.toScans')"
                :to="paths.exam(exam.data.value.id, 'scans')"
            />
        </div>
        <StudentsPanel v-else :exam="exam.data.value" @changed="void exam.reload()" />
    </template>
</template>
