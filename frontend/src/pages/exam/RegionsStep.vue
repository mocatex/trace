<script setup lang="ts">
/** The Regions step: drawn on a scanned copy, so it needs the scans started (RegionsPanel has
 * the editor). */
import { useI18n } from "vue-i18n";

import EmptyState from "@/components/EmptyState.vue";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";
import RegionsPanel from "./RegionsPanel.vue";

const { t } = useI18n();
const exam = useExamOfPage();
</script>

<template>
    <template v-if="exam.data.value">
        <div v-if="exam.data.value.status === 'setup'" class="flex flex-col items-center gap-4">
            <EmptyState icon="i-lucide-crop" :text="t('regions.notStarted')" class="w-full" />
            <UButton
                icon="i-lucide-scan-line"
                color="neutral"
                variant="outline"
                :label="t('regions.toScans')"
                :to="paths.exam(exam.data.value.id, 'scans')"
            />
        </div>
        <RegionsPanel v-else :exam="exam.data.value" @changed="void exam.reload()" />
    </template>
</template>
