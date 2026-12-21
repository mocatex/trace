<script setup lang="ts">
import { de, en } from "@nuxt/ui/locale";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import AppSidebar from "@/components/AppSidebar.vue";

const { locale } = useI18n();
// Nuxt UI's own texts (e.g. "Close", "No data") follow the app's language.
const uiLocale = computed(() => (locale.value === "de" ? de : en));
</script>

<template>
    <UApp :locale="uiLocale">
        <!-- Sizes in rem, so the sidebar grows with the font size; grey window background. -->
        <UDashboardGroup unit="rem" class="bg-(--trace-shell)">
            <AppSidebar />
            <RouterView />
        </UDashboardGroup>
    </UApp>
</template>
