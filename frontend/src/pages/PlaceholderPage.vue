<script setup lang="ts">
import { useI18n } from "vue-i18n";

import AppPage from "@/components/AppPage.vue";
import EmptyState from "@/components/EmptyState.vue";
import PageHeader from "@/components/PageHeader.vue";
import type { Kind } from "@/kinds";

/** A section that gets its real page in a later milestone. */
defineProps<{ titleKey: "nav.exams" | "nav.trash"; kind: Kind }>();

const { t } = useI18n();
</script>

<template>
    <AppPage>
        <PageHeader :kind="kind" :title="t(titleKey)" />
        <EmptyState icon="i-lucide-hammer" :text="t('placeholder.comingSoon')" />
    </AppPage>
</template>
