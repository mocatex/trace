<script setup lang="ts">
/** What's new since the version this TRACE was updated from. */
import { useI18n } from "vue-i18n";

import type { VersionNotes as Notes } from "@/api/updates";
import VersionNotes from "@/components/VersionNotes.vue";

defineProps<{ versions: Notes[] }>();

const { t } = useI18n();
</script>

<template>
    <UModal
        :title="t('updates.newsTitle', { version: versions[0]?.version ?? '' })"
        scrollable
        :ui="{ content: 'sm:max-w-3xl' }"
    >
        <template #body>
            <VersionNotes :versions="versions" :empty="t('updates.newsEmpty')" data-news />
        </template>
    </UModal>
</template>
