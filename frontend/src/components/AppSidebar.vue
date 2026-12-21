<script setup lang="ts">
import type { NavigationMenuItem } from "@nuxt/ui";
import { de, en } from "@nuxt/ui/locale";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import ApiStatus from "@/components/ApiStatus.vue";

const { t, locale } = useI18n();

const items = computed<NavigationMenuItem[]>(() => [
    { label: t("nav.classes"), icon: "i-lucide-users", to: "/classes" },
    { label: t("nav.modules"), icon: "i-lucide-book-open", to: "/modules" },
    { label: t("nav.exams"), icon: "i-lucide-file-text", to: "/exams" },
    { label: t("nav.settings"), icon: "i-lucide-settings", to: "/settings" },
    { label: t("nav.trash"), icon: "i-lucide-trash-2", to: "/trash" },
]);
</script>

<template>
    <UDashboardSidebar>
        <template #header>
            <span class="text-lg font-semibold">TRACE</span>
        </template>

        <UNavigationMenu :items="items" orientation="vertical" />

        <template #footer>
            <div class="flex w-full flex-col gap-2">
                <ApiStatus />
                <ULocaleSelect v-model="locale" :locales="[en, de]" />
                <UColorModeSelect />
            </div>
        </template>
    </UDashboardSidebar>
</template>
