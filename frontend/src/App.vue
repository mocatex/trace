<script setup lang="ts">
import { de, en } from "@nuxt/ui/locale";
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import AppSidebar from "@/components/AppSidebar.vue";
import { useToastFixes } from "@/composables/useToastFixes";

const { locale } = useI18n();
const route = useRoute();
// Nuxt UI's own texts (e.g. "Close", "No data") follow the app's language.
const uiLocale = computed(() => (locale.value === "de" ? de : en));
useToastFixes();
</script>

<template>
    <!-- Only the Undo toasts show a countdown bar (their own one, see useUndo.ts). -->
    <UApp :locale="uiLocale" :toaster="{ progress: false }">
        <!-- Sizes in rem, so the sidebar grows with the font size; grey window background. -->
        <UDashboardGroup unit="rem" class="bg-(--trace-shell)">
            <AppSidebar />
            <!-- keyed by path: another class or module gets a fresh page that loads its data -->
            <RouterView :key="route.path" />
        </UDashboardGroup>
    </UApp>
</template>
