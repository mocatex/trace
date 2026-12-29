<script setup lang="ts">
import { de, en } from "@nuxt/ui/locale";
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import AppSidebar from "@/components/AppSidebar.vue";
import { useFileDropGuard } from "@/composables/useFileDropGuard";
import { useToastFixes } from "@/composables/useToastFixes";
import { paths } from "@/router/paths";

const { locale } = useI18n();
const route = useRoute();
// Nuxt UI's own texts (e.g. "Close", "No data") follow the app's language.
const uiLocale = computed(() => (locale.value === "de" ? de : en));
useToastFixes();
useFileDropGuard(); // a file dropped beside a drop area doesn't leave TRACE

/** A fresh page for every address, so another class or module loads its own data; but an
 * exam's steps share one frame (ExamLayout), which isn't loaded again on every step. */
const pageKey = computed<string>(() =>
    route.meta.step ? paths.exam(Number(route.params.id)) : route.path,
);
</script>

<template>
    <!-- Only the Undo toasts show a countdown bar (their own one, see useUndo.ts). At the top:
         the panels and the pages have their main buttons at the bottom right. -->
    <UApp :locale="uiLocale" :toaster="{ progress: false, position: 'top-center' }">
        <!-- Sizes in rem, so the sidebar grows with the font size; grey window background. -->
        <UDashboardGroup unit="rem" class="bg-(--trace-shell)">
            <AppSidebar />
            <RouterView :key="pageKey" />
        </UDashboardGroup>
    </UApp>
</template>
