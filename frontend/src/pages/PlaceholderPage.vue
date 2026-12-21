<script setup lang="ts">
import { useI18n } from "vue-i18n";

defineProps<{ titleKey: "nav.classes" | "nav.exams" | "nav.settings" | "nav.trash" }>();

const { t } = useI18n();
</script>

<template>
    <UDashboardPanel>
        <template #header>
            <UDashboardNavbar :title="t(titleKey)" />
        </template>
        <template #body>
            <p class="text-muted">{{ t("placeholder.comingSoon") }}</p>
        </template>
    </UDashboardPanel>
</template>
