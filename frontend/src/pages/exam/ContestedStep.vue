<script setup lang="ts">
/** The Contested step (spec §4.8): what students contest, once reports are out; also while a
 * late exam goes through the earlier steps. The exam is finished here too. */
import { useI18n } from "vue-i18n";

import EmptyState from "@/components/EmptyState.vue";
import { reportsOut } from "@/examState";

import ContestedPanel from "./ContestedPanel.vue";
import { useExamOfPage } from "./examContext";

const { t } = useI18n();
const exam = useExamOfPage();
</script>

<template>
    <template v-if="exam.data.value">
        <ContestedPanel
            v-if="reportsOut(exam.data.value)"
            :exam="exam.data.value"
            @moved="exam.reload"
        />
        <EmptyState v-else icon="i-lucide-message-square-warning" :text="t('contested.notYet')" />
    </template>
</template>
